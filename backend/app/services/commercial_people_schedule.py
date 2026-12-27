"""Presales time windows. Never return another project's title, ID or reserved hours."""

import unicodedata
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, select

from app.models.commercial_business import CommercialOpportunity as Opportunity
from app.models.commercial_work_record import WorkRecord
from app.models.commercial_work_record import WorkRecordRevision as Rev
from app.services import commercial_people as people
from app.services.commercial_list_scope import project_list
from app.services.commercial_pursuit_logic import overlaps


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def tags(items):
    return list(dict.fromkeys(normalized(v) for v in items))


def update(data, cmd, users):
    uid = str(cmd.user_id) if cmd.user_id else None
    people.guard(uid in users or uid is None, "active_member_required")
    if cmd.action == "escalation":
        if uid:
            roles = people.effective(users, data, {}, people.clock())[uid]
            people.guard(roles.intersection({"sa", "manager"}), "coordinator_required")
        data["escalation"] = {
            "user_id": uid,
            "wait_minutes": cmd.wait_minutes,
            "pin": users[uid]["pin"] if uid else None,
        }
        return
    try:
        ZoneInfo(cmd.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        people.guard(False, "unknown_zone")
    people.guard(
        cmd.opens < cmd.closes and len(cmd.days) == len(set(cmd.days)), "invalid_shift"
    )
    people.guard(all(item.start < item.end for item in cmd.away), "invalid_window")
    profile = cmd.model_dump(
        mode="json",
        exclude={"action", "user_id", "idempotency_key", "expected_revision"},
    )
    profile.update(
        skills=tags(cmd.skills), languages=tags(cmd.languages), pin=users[uid]["pin"]
    )
    data.setdefault("shifts", {})[uid] = profile


def profile_of(users, org, uid):
    item = org.get("shifts", {}).get(uid, {})
    return item if people.pin_ok(users, uid, item) else {}


def escalation(snapshot, oid, slot, at):
    """Compute from the live policy, never claiming or publishing anything as a side effect."""
    if slot.get("state") != "request" or "requested_at" not in slot:
        return None
    users, org, _ = snapshot
    policy = org.get("escalation", {})
    start = datetime.fromisoformat(slot["start"])
    requested = datetime.fromisoformat(slot["requested_at"])
    cutoff = min(
        start - timedelta(minutes=15),
        requested + timedelta(minutes=policy.get("wait_minutes", 30)),
    )
    recipient = policy.get("user_id")
    if not people.pin_ok(users, recipient, policy) or recipient not in (
        people.assigned(snapshot, oid, "sa", at)
        | people.assigned(snapshot, oid, "manager", at)
    ):
        recipient = slot["requester"]
    repeated = slot.get("returns", 0) >= 2
    return {
        "due": max(requested, cutoff).isoformat(),
        "coordinator": recipient,
        "active": not slot.get("dispatched")
        and at < start
        and (repeated or at >= cutoff),
        "repeated": repeated,
        "dispatched": bool(slot.get("dispatched")),
    }


def occupied(db, opp, now):
    current = Rev.data["slot"]
    q = (
        select(current)
        .join(
            WorkRecord,
            and_(WorkRecord.id == Rev.record_id, WorkRecord.revision == Rev.revision),
        )
        .join(Opportunity, WorkRecord.opportunity_id == Opportunity.id)
        .where(
            WorkRecord.space_id == opp.space_id,
            WorkRecord.kind == "r19_discovery",
            WorkRecord.opportunity_id != opp.id,
            Opportunity.space_id == opp.space_id,
            Opportunity.stage.notin_(("won", "lost")),
            current["state"].as_string() == "accept",
        )
    )
    rows = {}
    for slot in db.scalars(q):
        if datetime.fromisoformat(slot["end"]) > now:
            rows.setdefault(slot["assignee"], []).append(slot)
    return rows


def profile_issues(profile, slot):
    reasons = []
    for field in ("skill", "language"):
        wanted = normalized(slot.get(field, ""))
        if wanted and wanted not in profile.get(field + "s", []):
            reasons.append(field)
    if profile:
        zone = ZoneInfo(profile["timezone"])
        start = datetime.fromisoformat(slot["start"])
        end = datetime.fromisoformat(slot["end"])
        local = start.astimezone(zone)
        finish = end.astimezone(zone)
        if (
            local.isoweekday() not in profile["days"]
            or local.date() != finish.date()
            or local.time() < time.fromisoformat(profile["opens"])
            or finish.time() > time.fromisoformat(profile["closes"])
            or local.utcoffset() != finish.utcoffset()
        ):
            reasons.append("hours")
        if any(
            datetime.fromisoformat(span["start"]) < end
            and datetime.fromisoformat(span["end"]) > start
            for span in profile["away"]
        ):
            reasons.append("away")
    return reasons


def rank(db, opp, snapshot, slot, now, *, reserved=None):
    users, org, _ = snapshot
    start = datetime.fromisoformat(slot["start"])
    end = datetime.fromisoformat(slot["end"])
    full = people.assigned(snapshot, opp.id, at=start) & people.assigned(
        snapshot, opp.id, at=end - timedelta(microseconds=1)
    )
    if reserved is None:
        reserved = occupied(db, opp, now)
    rows = []
    for uid in people.assigned(snapshot, opp.id, at=now) - {slot["requester"]}:
        profile = profile_of(users, org, uid)
        busy = reserved.get(uid, [])
        reasons = profile_issues(profile, slot)
        if uid not in full:
            reasons.append("expiry")
        if profile and len(busy) >= profile["max_load"]:
            reasons.append("capacity")
        if any(overlaps(item, dict(slot, assignee=uid)) for item in busy):
            reasons.append("conflict")
        rows.append(
            {
                "user_id": uid,
                "name": users[uid]["name"],
                "reasons": reasons,
                "configured": bool(profile),
                "load": len(busy),
                "limit": profile.get("max_load"),
                "timezone": profile.get("timezone"),
                "skills": profile.get("skills", []),
                "languages": profile.get("languages", []),
            }
        )
    return sorted(
        rows,
        key=lambda r: (
            bool(r["reasons"]),
            not r["configured"],
            r["load"] / (r["limit"] or 1),
            r["load"],
            r["user_id"],
        ),
    )


def require_slot(db, actor, opp, slot, now, strict=True):
    snapshot = people.scoped_personnel(db, actor, opp.space_id, opp.id)
    rows = rank(db, opp, snapshot, slot, now)
    for row in rows:
        if slot.get("assignee") and slot["assignee"] != row["user_id"]:
            continue
        if not row["reasons"]:
            return
        if not strict and row["reasons"] == ["conflict"] and not row["configured"]:
            # Legacy appointments are proposals, not confirmed reservations.
            return
    people.guard(False, "no_available_specialist", 409)


def overview(db, actor, oid, start=None, minutes=60, skill="", language=""):
    from app.services import commercial_pursuit as pursuit

    with project_list(db, actor, oid) as scope:
        opp = scope.opp
        snapshot = people.scoped_personnel(db, actor, opp.space_id, oid)
        item = pursuit.board(db, actor, opp)
        if item["revision"]:
            scope.watch(item["id"], item["revision"])
        now = people.clock()
        revision = pursuit.intel.get_signal(db, actor, opp.signal_id)["revision_id"]
        data = item["data"]
        facts = data.get("facts", {})
        shared = pursuit.shared_sources(db, opp)
        ready = (
            shared
            and "pain" in facts
            and bool({"constraint", "metric"} & facts.keys())
            and opp.stage not in ("won", "lost")
            and (not data.get("plan") or bool(data["plan"].get("revisit")))
        )
        current = data.get("slot") or {}
        state = current.get("state")
        open_slot = state in ("request", "accept")
        live = (
            open_slot
            and datetime.fromisoformat(
                current["start" if state == "request" else "end"]
            )
            > now
        )
        stale = open_slot and (
            current["signal_revision"] != revision
            or current["basis"] != facts
            or not shared
        )
        summary = {
            k: v
            for k, v in current.items()
            if k
            in (
                "state",
                "requester",
                "assignee",
                "start",
                "end",
                "skill",
                "language",
                "deliverable",
                "returns",
                "reason",
            )
        }
        result = {
            "revision": item["revision"],
            "signal_revision": revision,
            "ready": ready,
            "shared": shared,
            "slot": summary or None,
            "live": bool(live),
            "stale": bool(stale),
            "rows": [],
            "escalation": escalation(snapshot, oid, current, now)
            if live and not stale
            else None,
        }
        if not shared:
            result["slot"] = None
            return result
        if live and not stale:
            slot = current
        elif start:
            people.guard(now < start and start.year <= 9997, "invalid_window")
            slot = {
                "requester": str(actor.user_id),
                "start": start.astimezone(UTC).isoformat(),
                "end": (start.astimezone(UTC) + timedelta(minutes=minutes)).isoformat(),
                "skill": skill,
                "language": language,
            }
        else:
            return result
        result["rows"] = rank(db, opp, snapshot, slot, now)
        return result
