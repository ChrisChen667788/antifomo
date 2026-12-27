"""Internal commercial handoffs. External registration and sending are deliberately unavailable."""

from copy import deepcopy
from datetime import UTC, datetime
from http.client import HTTPException as RemoteException
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import and_, select

from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_channels_uk as uk
from app.services import commercial_work_record as records
from app.services import commercial_v3_radar_lease as quota
from app.services.commercial_business import _opportunity
from app.services.commercial_list_scope import project_list
from app.services.commercial_people import project_roles, require_project_role
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

KIND = "r21_channels"
MARKETS = {
    "GB": {
        "zone": "Europe/London",
        "currency": "GBP",
        "procurement": "FTS",
        "checks": ["authority", "conditions", "lot_scope", "addenda"],
        "deployment": "local_only",
    },
    "SG": {
        "zone": "Asia/Singapore",
        "currency": "SGD",
        "procurement": "manual",
        "checks": ["authority", "supplier_route", "submission_language", "milestones"],
        "deployment": "local_only",
    },
}
OPERATE = {"sales", "partner", "manager"}
CLOSED = {"withdrawn", "declined"}
PERMISSIONS = {"attest": {"legal"}, "eligible": {"partner"}}


def clock():
    return datetime.now(UTC)


def ensure(test, code, status=409):
    if not test:
        raise HTTPException(status, {"code": code})


def _load(db, actor, opp):
    rows = records.documents(
        db, actor, opp.space_id, KIND, opp.id, object_key=str(opp.id)
    )
    return rows[0] if rows else {"revision": 0, "data": {}}


def _rev(window):
    key = window.opp.signal_id
    if key in window.revisions:
        return str(window.revisions[key][1])
    from app.services.commercial_intelligence import get_signal

    return get_signal(window.db, window.actor, key)["revision_id"]


def _remote(db, actor, ocid):
    try:
        return quota.read(db, actor, ocid, clock())
    except (
        RemoteException,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
    ):
        raise HTTPException(502, {"code": "fts_incomplete"}) from None


def _check_fetch(db, actor, oid, revision=None):
    with project_list(db, actor, oid) as ctx:
        require_project_role(db, actor, ctx.opp, *OPERATE)
        board = _load(db, actor, ctx.opp)
        ensure(board["data"].get("market") == "GB", "gb_required")
        if revision is not None:
            ensure(board["revision"] == revision, "stale")
        if board["revision"]:
            ctx.watch(board["id"], board["revision"])
        return board["revision"]


def preview(db, actor, oid, ocid):
    revision = _check_fetch(db, actor, oid)
    db.rollback()  # Never hold a DB transaction while waiting for the public network.
    source = _remote(db, actor, ocid)
    _check_fetch(db, actor, oid, revision)
    return uk.triage(source, clock())


def _lot_state(state, lot, at):
    process = state.get("uk")
    if lot is None:
        return True
    return bool(
        process
        and any(
            r["lot"] == lot and r["decision"] == "screen"
            for r in uk.triage(process, at)["current"]
        )
    )


def _flag(db, actor, opp, state, item, signal, now):
    if item["state"] in CLOSED:
        return item["state"]
    if datetime.fromisoformat(item["expires"]) <= now:
        return "expired"
    if item["market"] != state["market"] or item["source"] != signal:
        return "changed"
    if item.get("lot") is not None:
        if item.get("pin") != (state.get("uk") or {}).get("fingerprint"):
            return "changed"
        if not _lot_state(state, item["lot"], now):
            return "lot_review"
    if item.get("legal") and "legal" not in project_roles(
        db, actor, opp, UUID(item["legal"])
    ):
        return "changed"
    if item.get("registrar") and "partner" not in project_roles(
        db, actor, opp, UUID(item["registrar"])
    ):
        return "changed"
    return None


def _present(db, actor, opp, state, item, signal, now):
    issue = _flag(db, actor, opp, state, item, signal, now)
    # Only a fixed, internal receipt. No source, partner, customer or invitation identifiers.
    summary = (
        item["state"] == "eligible"
        and not issue
        and item["permission"] == "status_only"
    )
    return {
        **item,
        "issue": issue,
        "internal_status": ("eligibility_checked" if summary else None),
    }


def read(db, actor, oid):
    with project_list(db, actor, oid) as ctx:
        opp = ctx.opp
        roles = project_roles(db, actor, opp)
        ensure(roles.intersection(OPERATE | {"legal"}), "channel_job_required", 403)
        record = _load(db, actor, opp)
        if record["revision"]:
            ctx.watch(record["id"], record["revision"])
        state = record["data"]
        now = clock()
        signal = _rev(ctx)
        invitations = [
            _present(db, actor, opp, state, x, signal, now)
            for x in state.get("referrals", [])
        ]
        return {
            "revision": record["revision"],
            "market": state.get("market"),
            "markets": MARKETS,
            "roles": sorted(roles),
            "signal_revision": signal,
            "as_of": now.isoformat(),
            "referrals": invitations,
            "events": state.get("events", []),
            "uk": uk.triage(state["uk"], now) if state.get("uk") else None,
            "checked_at": state.get("checked_at"),
            "quota": quota.describe(db, actor, now) if state.get("market") == "GB" else None,
            "external_action": False,
        }


def _bind(state, process, now):
    current = state.get("uk")
    if current:
        ensure(current["ocid"] == process["ocid"], "different_process")
        ensure(
            {n["notice"] for n in current["notices"]}
            <= {n["notice"] for n in process["notices"]},
            "fts_partial",
        )
    state["uk"] = process
    state["checked_at"] = now.isoformat()


def _add(db, opp, actor, state, cmd, now, signal):
    ensure(cmd.expires > now, "expired", 422)
    ensure(len(state["referrals"]) < 50, "referral_limit", 422)
    ensure(_lot_state(state, cmd.lot, now), "lot_review")
    who = cmd.partner.upper()
    # Provider references are global to a network; direct references are partner-specific.
    key = digest(
        [cmd.network, who if cmd.network == "direct" else "", cmd.reference.upper()]
    )
    duplicate = db.scalar(
        select(WorkRecord.id)
        .join(
            WorkRecordRevision,
            and_(
                WorkRecord.id == WorkRecordRevision.record_id,
                WorkRecord.revision == WorkRecordRevision.revision,
            ),
        )
        .where(
            WorkRecord.space_id == opp.space_id,
            WorkRecord.kind == KIND,
            WorkRecordRevision.data["keys"][key].as_string().is_not(None),
        )
        .limit(1)
    )
    ensure(key not in state["keys"] and not duplicate, "reference_unavailable")
    rid = str(uuid4())
    state["keys"][key] = rid
    state["referrals"].append(
        {
            "id": rid,
            "market": state["market"],
            "partner": who,
            "reference": cmd.reference.upper(),
            "network": cmd.network,
            "permission": cmd.permission,
            "expires": cmd.expires.isoformat(),
            "state": "received",
            "source": signal,
            "creator": str(actor.user_id),
            "lot": cmd.lot,
            "pin": state["uk"]["fingerprint"] if cmd.lot is not None else None,
        }
    )
    return rid


def _move(db, opp, actor, state, cmd, now, signal):
    key = str(cmd.referral)
    item = next((x for x in state["referrals"] if x["id"] == key), None)
    ensure(item is not None, "unknown_invitation", 404)
    current = item["state"]
    ensure(current not in CLOSED, "closed")
    who = str(actor.user_id)
    if cmd.action == "withdraw":
        item["state"] = "withdrawn"
        return key
    if cmd.action == "decline":
        ensure(current == "received", "transition")
        item["state"] = "declined"
        return key
    flag = _flag(db, actor, opp, state, item, signal, now)
    if cmd.action == "recheck":
        ensure(flag == "changed" and item["market"] == state["market"], "transition")
        ensure(_lot_state(state, item.get("lot"), now), "lot_review")
        for k in ("legal", "approval", "contracting", "taken_by", "registrar"):
            item.pop(k, None)
        item.update(
            state="received",
            source=signal,
            pin=state["uk"]["fingerprint"] if item["lot"] is not None else None,
        )
        return key
    ensure(not flag, flag or "unavailable")
    if cmd.action == "take":
        ensure(current == "received", "transition")
        others = [
            other
            for other in state["referrals"]
            if other["id"] != key
            and other["state"] in ("taken", "attested", "eligible")
            and datetime.fromisoformat(other["expires"]) > now
            and (
                other["lot"] is None
                or item["lot"] is None
                or other["lot"] == item["lot"]
            )
        ]
        ensure(not others, "other_partner_active")
        item.update(state="taken", taken_by=who)
    elif cmd.action == "attest":
        ensure(current == "taken", "transition")
        ensure(
            who not in (item["creator"], item["taken_by"]), "independent_review", 403
        )
        item.update(
            state="attested",
            legal=who,
            contracting=cmd.contracting,
            approval=cmd.approval,
        )
    elif cmd.action == "eligible":
        ensure(
            current == "attested" and item["contracting"] == "ours", "contract_holder"
        )
        ensure(who != item["legal"], "independent_review", 403)
        item.update(state="eligible", registrar=who)
    else:
        raise HTTPException(422, {"code": "unknown_command"})
    return key


def write(db, actor, oid, cmd):
    process = None
    if cmd.action == "link":
        _check_fetch(db, actor, oid)
        db.rollback()
        process = _remote(db, actor, cmd.ocid)
        ensure(process["fingerprint"] == cmd.fingerprint, "fts_changed")
    opp = _opportunity(db, actor, oid, "reviewer")
    require_open_space(db, opp.space_id)
    opp = locked_opp(db, actor, oid)
    require_project_role(db, actor, opp, *PERMISSIONS.get(cmd.action, OPERATE))
    with project_list(db, actor, oid) as ctx:
        signal = _rev(ctx)
        ensure(signal == str(cmd.signal_revision), "source_changed")

    def apply(_id, old):
        state = deepcopy(old) if old else {"keys": {}, "referrals": [], "events": []}
        now = clock()
        ref = None
        if cmd.action == "region":
            ensure(
                not state.get("uk")
                and not any(i["state"] not in CLOSED for i in state["referrals"]),
                "region_in_use",
            )
            state["market"] = cmd.market
        else:
            ensure(state.get("market"), "region_required")
            if cmd.action == "link":
                ensure(state["market"] == "GB", "gb_required")
                _bind(state, process, now)
            elif cmd.action == "invite":
                ref = _add(db, opp, actor, state, cmd, now, signal)
            else:
                ref = _move(db, opp, actor, state, cmd, now, signal)
        state["events"] = [
            *state["events"][-19:],
            {
                "action": cmd.action,
                "referral": ref,
                "at": now.isoformat(),
                "actor": str(actor.user_id),
                "revision": cmd.expected_revision + 1,
            },
        ]
        return state

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=str(oid),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )
    return read(db, actor, oid)
