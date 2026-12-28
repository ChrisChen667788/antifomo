"""V3 isolated extension workflow. Use native assignments, never client recipients."""

from typing import Annotated, Literal
from uuid import UUID, uuid4

from app.api.commercial_bidroom import DB, Actor, BidRoute, private
from app.services import commercial_bidroom as bids
from app.services import commercial_business as business
from app.services import commercial_v3_volumes as volumes
from app.services import commercial_v3_volumes_access as access
from app.services import commercial_wave_bid_pages as pages
from app.services import commercial_work_record as records
from app.services.commercial_bidroom import ensure
from app.services.commercial_identity import Principal
from app.services.commercial_list_scope import project_list
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest
from app.services.commercial_wave_bid import Dates, Lot
from app.services.commercial_wave_bid_quote import Strict
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab",
    route_class=BidRoute,
    dependencies=[Depends(private)],
    tags=["proof-inbox"],
)
KIND = "wave_proof_inbox"
LABELS = {
    "deadline": "投标截止",
    "opening": "开标",
    "performance": "履约",
    "gap": "连续覆盖",
}


class ListInbox(Strict):
    action: Literal["list"]
    lot: Lot


class Write(Strict):
    lot: Lot
    stamp: str = Field(pattern=r"^[a-f0-9]{64}$")
    revision: int = Field(ge=0)
    idempotency_key: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    confirmed: bool


class Notify(Write):
    action: Literal["notify"]
    dates: Dates


class Acknowledge(Write):
    action: Literal["ack"]
    notice: str = Field(pattern=r"^[a-f0-9]{32}$")


Command = Annotated[ListInbox | Notify | Acknowledge, Field(discriminator="action")]


def renewed(vol, proofs, dates):
    """Only previously covered, independently reviewed rows count as new expiries."""
    try:
        findings = pages.delay(vol, proofs, dates)["tasks"]
    except (ValueError, KeyError):
        raise HTTPException(422, {"code": "proof_inbox_schedule_invalid"}) from None
    return [task for task in findings if task["reason"] == "renew"], sum(
        task["reason"] != "renew" for task in findings
    )


def notice(task, dates, ticket):
    position = task["position"]
    missing = "、".join(
        LABELS[key] + (" " + dates[key] if key in dates else "")
        for key in task["missing"]
    )
    return {
        "notice": uuid4().hex,
        "recipient": ticket,
        "position": {key: position[key] for key in ("part", "page", "line", "ref")},
        "missing": task["missing"],
        "message": f"第 {position['part']} 卷第 {position['page']} 页第 {position['line']} 行 · 延期后证明不足（{missing}）。请在 {dates['deadline']} 前复核续期并补齐证明。",
        "acknowledged_at": None,
    }


def dispatch(cmd, old, uid, stamp, vol, current, auth, raw, now, in_project):
    lot = cmd.lot
    issuer = bids.ticket(auth, uid, ["manager"])
    dates = cmd.dates.model_dump()
    ensure(
        old.get("stamp") != stamp
        or old["dates"] != dates
        or not bids.valid(auth, old["issuer"]),
        "duplicate_schedule",
    )
    tasks, prior = renewed(vol, current["proofs"], dates)
    by_ref = {row["ref"]: row for row in vol["rows"]}
    recipients = {}
    notices = []
    for task in tasks:
        owner = task["owner"]
        if owner not in recipients:
            ensure(in_project(owner), "proof_recipient", 403)
            lots = access.allowed(raw, auth, owner, now)
            ensure(lots is None or lot in lots, "volume_grant", 403)
            allowed = None if lots is None else access._proof_keys(raw, lots)
            recipients[owner] = (bids.ticket(auth, owner, volumes.ALL), allowed)
        ticket, allowed = recipients[owner]
        row = by_ref[task["position"]["ref"]]
        ensure(
            allowed is None or allowed.issuperset(row["response"]["proofs"]),
            "volume_grant",
            403,
        )
        notices.append(notice(task, dates, ticket))
    return {
        "stamp": stamp,
        "dates": dates,
        "issuer": issuer,
        "at": now.isoformat(),
        "items": notices,
        "manual": prior,
    }


def snapshot(db, actor, oid, cmd, old, *, write):
    uid = str(actor.user_id)
    current = volumes.read(db, actor, oid)
    lot = cmd.lot
    vol = next((item for item in current["volumes"] if item["lot"] == lot), None)
    ensure(vol, "volume_grant", 403)
    with project_list(db, actor, oid) as ctx:
        auth, _, basis = bids.source(ctx)
        revision, raw = volumes._load(ctx, basis, raw=True)
        ensure((revision, basis) == (current["revision"], current["basis"]), "basis")
        ensure(ctx.opp.stage not in ("lost", "won"), "closed")
        stamp = digest([str(oid), ctx.opp.revision, lot, vol["id"], basis, revision])
        manager = "manager" in auth.roles
        now = bids.clock()
        eligible = {uid: True}

        def in_project(person):
            # A valid assignment alone does not confer access to the linked source.
            if person not in eligible:
                try:
                    business._opportunity(db, Principal(UUID(person)), oid, "reviewer")
                except HTTPException as exc:
                    if exc.status_code not in (403, 404, 409, 410):
                        raise
                    eligible[person] = False
                else:
                    eligible[person] = True
            return eligible[person]

        if write:
            ensure(cmd.confirmed, "proof_confirmation", 403)
            ensure(cmd.stamp == stamp, "basis")
        data = old
        if write and isinstance(cmd, Notify):
            data = dispatch(
                cmd, old, uid, stamp, vol, current, auth, raw, now, in_project
            )
        live = bool(
            data
            and data.get("stamp") == stamp
            and bids.valid(auth, data["issuer"])
            and in_project(data["issuer"]["actor"])
        )
        items = []
        if live:
            # Never expose a line whose assignment, proof author or approver lost authority.
            rows = {r["ref"]: r for r in vol["rows"]}
            for item in data["items"]:
                who = item["recipient"]
                if not manager and who["actor"] != uid:
                    continue
                row = rows.get(item["position"]["ref"])
                allowed = access.allowed(raw, auth, who["actor"], now)
                if (
                    row
                    and row["owner"] == who["actor"]
                    and bids.valid(auth, who)
                    and in_project(who["actor"])
                    and (allowed is None or lot in allowed)
                    and not pages.issue(row)
                ):
                    items.append(item)
        if write and isinstance(cmd, Acknowledge):
            target = next(
                (item for item in items if item["notice"] == cmd.notice), None
            )
            ensure(
                target and target["recipient"]["actor"] == uid, "proof_recipient", 403
            )
            ensure(not target["acknowledged_at"], "proof_duplicate")
            data = {
                **data,
                "items": [
                    {**item, "acknowledged_at": now.isoformat()}
                    if item is target
                    else item
                    for item in data["items"]
                ],
            }
        bids.reconfirm(ctx, auth, basis)
        allowed = access.allowed(raw, auth, uid, bids.clock())
        ensure(allowed is None or lot in allowed, "volume_grant", 403)
        if write:
            return data
        result = {
            "can_notify": manager,
            "stamp": stamp,
            "lot": lot,
            "items": [],
            "external_delivery": False,
        }
        for item in items:
            public = {k: v for k, v in item.items() if k != "recipient"}
            public.update(
                mine=uid == item["recipient"]["actor"],
                job=item["recipient"]["job"],
                dates=data["dates"],
                sent_at=data["at"],
            )
            if manager:
                public["owner"] = item["recipient"]["actor"]
            result["items"].append(public)
        if manager:
            result.update(
                stale=bool(data) and (not live or len(items) != len(data["items"])),
                manual=data["manual"] if live else None,
                dates=data["dates"] if live else None,
            )
        return result


def read_inbox(db, actor, oid, cmd, key):
    with project_list(db, actor, oid) as ctx:
        rows = records.documents(db, actor, ctx.opp.space_id, KIND, oid, object_key=key)
        if rows:
            ctx.watch(rows[0]["id"], rows[0]["revision"])
        view = snapshot(
            db, actor, oid, cmd, rows[0]["data"] if rows else {}, write=False
        )
        return {**view, "revision": rows[0]["revision"] if rows else 0}


@router.post("/proof-inbox")
def inbox(oid: UUID, cmd: Command, db: DB, actor: Actor):
    key = digest([str(oid), cmd.lot])
    if isinstance(cmd, Write):
        opp = locked_opp(db, actor, oid)
        require_open_space(db, opp.space_id)
        # Guard before the record layer, including idempotent replay and conflict paths.
        previous = read_inbox(db, actor, oid, cmd, key)
        ensure(cmd.confirmed, "proof_confirmation", 403)
        ensure(cmd.stamp == previous["stamp"], "basis")
        if isinstance(cmd, Notify):
            ensure(previous["can_notify"], "job", 403)
        else:
            ensure(
                any(i["mine"] and i["notice"] == cmd.notice for i in previous["items"]),
                "proof_recipient",
                403 if cmd.revision == previous["revision"] else 409,
            )
        records.write(
            db,
            actor,
            space_id=opp.space_id,
            opportunity_id=oid,
            kind=KIND,
            object_key=key,
            command=cmd,
            expected=cmd.revision,
            create_data=lambda _, old: snapshot(db, actor, oid, cmd, old, write=True),
        )
    return read_inbox(db, actor, oid, cmd, key)
