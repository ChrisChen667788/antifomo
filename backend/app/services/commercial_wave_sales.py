"""Project follow-up: evidence, work hand-backs and fixed forecasts. No messaging."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import and_, select

from app.models.commercial_business import CommercialOpportunity as Opportunity
from app.models.commercial_work_record import WorkRecord
from app.models.commercial_work_record import WorkRecordRevision as Revision
from app.services import commercial_business as business
from app.services import commercial_work_record as records
from app.services.commercial_identity import utc
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space

KIND = "wave_followup"
GAPS = {"lead": 48, "discovery": 72, "qualified": 72, "solution": 120, "proposal": 48}
TOPICS = Literal["discovery", "demo", "pricing", "bid", "acceptance", "service"]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal[
        "offer",
        "take",
        "decline",
        "return",
        "reclaim",
        "contact",
        "verify",
        "void",
        "forecast",
        "outcome",
    ]
    idempotency_key: str = Field(
        min_length=8, max_length=96, pattern=r"^[a-zA-Z0-9_-]+$"
    )
    expected: int = Field(strict=True, ge=0)
    project_revision: int = Field(strict=True, ge=1)
    topic: TOPICS
    member: UUID | None = None
    at: AwareDatetime | None = None
    note: str | None = Field(default=None, min_length=2, max_length=220)
    channel: Literal["call", "meeting", "mail", "visit"] | None = None
    currency: Literal["CNY", "EUR", "USD", "GBP", "SGD"] | None = None
    cents: int | None = Field(default=None, strict=True, ge=0, le=99999999999999)


def must(ok, code="review_changed", status=409):
    if not ok:
        raise HTTPException(status, {"code": code})


def now():
    return datetime.now(UTC)


def active(row, opp, t):
    return (
        row.get("source_owner") == str(opp.owner_id)
        and utc(datetime.fromisoformat(row["until"])) > t
    )


def apply(db, actor, opp, cmd, old):
    state = deepcopy(old)
    t = now()
    user = str(actor.user_id)
    key = cmd.topic
    action = cmd.action
    must(opp.revision == cmd.project_revision)
    owner = user == str(opp.owner_id)
    task = state.setdefault("assignments", {}).get(key)
    author = task and task["member"] == user
    live = task and task["state"] in ("offered", "accepted")
    if action == "offer":
        must(owner, "owner_required", 403)
        must(not live)
        must(
            cmd.member
            and cmd.member != actor.user_id
            and cmd.at
            and t < cmd.at <= t + timedelta(days=30)
            and cmd.note,
            "invalid_handoff",
            422,
        )
        business._owner(db, actor, opp.space_id, cmd.member)
        state["assignments"][key] = {
            "member": str(cmd.member),
            "source_owner": user,
            "until": utc(cmd.at).isoformat(),
            "state": "offered",
            "note": cmd.note,
            "changed": t.isoformat(),
        }
    elif action in ("take", "decline", "return", "reclaim"):
        must(live)
        if action == "reclaim":
            must(owner, "owner_required", 403)
        else:
            must(author, "assignee_required", 403)
            must(active(task, opp, t), "offer_expired")
            must(task["state"] == ("accepted" if action == "return" else "offered"))
        if action != "take":
            must(cmd.note, "reason_required", 422)
            task["reason"] = cmd.note
        task.update(
            state={
                "take": "accepted",
                "decline": "declined",
                "return": "returned",
                "reclaim": "reclaimed",
            }[action],
            changed=t.isoformat(),
        )
    elif action in ("contact", "verify", "void"):
        contacts = state.setdefault("contacts", {})
        slot = contacts.setdefault(key, {})
        if action == "contact":
            must(not slot.get("pending"))
            must(
                cmd.channel
                and cmd.note
                and cmd.at
                and t - timedelta(days=366) <= cmd.at <= t,
                "invalid_contact",
                422,
            )
            if slot.get("verified"):
                must(
                    utc(cmd.at) > datetime.fromisoformat(slot["verified"]["at"]),
                    "old_contact",
                )
            slot["pending"] = {
                "at": utc(cmd.at).isoformat(),
                "author": user,
                "channel": cmd.channel,
                "note": cmd.note,
                "account": str(opp.account_id),
            }
        elif action == "verify":
            pending = slot.get("pending")
            must(pending and pending["account"] == str(opp.account_id))
            must(pending["author"] != user, "independent_review_required", 403)
            business._owner(db, actor, opp.space_id, UUID(pending["author"]))
            slot["verified"] = {
                **slot.pop("pending"),
                "verifier": user,
                "verified_at": t.isoformat(),
            }
        else:
            item = slot.get("pending") or slot.get("verified")
            must(item and cmd.note)
            must(owner or item["author"] == user, "owner_required", 403)
            slot.pop("pending" if slot.get("pending") else "verified")
            slot["withdrawal"] = {"reason": cmd.note, "at": t.isoformat()}
    else:
        must(owner, "owner_required", 403)
        must(
            cmd.currency and cmd.cents is not None and cmd.note, "amount_required", 422
        )
        if action == "forecast":
            must(
                not state.get("forecast") and opp.stage in GAPS and cmd.cents > 0,
                "forecast_locked",
            )
            state["forecast"] = {
                "currency": cmd.currency,
                "cents": cmd.cents,
                "at": t.isoformat(),
                "stage": opp.stage,
                "note": cmd.note,
                "revision": opp.revision,
            }
        else:
            start = state.get("forecast")
            must(
                start
                and not state.get("outcome")
                and start["currency"] == cmd.currency
                and opp.stage in ("won", "lost")
                and start["revision"] < opp.revision
            )
            must(opp.stage != "lost" or cmd.cents == 0, "lost_has_no_award", 422)
            state["outcome"] = {
                "cents": cmd.cents,
                "at": t.isoformat(),
                "stage": opp.stage,
                "note": cmd.note,
                "revision": opp.revision,
                "variance_cents": cmd.cents - start["cents"],
            }
    state["last_change"] = {
        "by": user,
        "action": action,
        "at": t.isoformat(),
        "topic": key,
    }
    return state


def overlaps(db, actor, opp, t):
    query = (
        select(Opportunity.id, Revision.data)
        .join(
            WorkRecord,
            and_(
                WorkRecord.opportunity_id == Opportunity.id,
                WorkRecord.space_id == Opportunity.space_id,
            ),
        )
        .join(
            Revision,
            and_(
                Revision.record_id == WorkRecord.id,
                Revision.revision == WorkRecord.revision,
            ),
        )
        .where(
            Opportunity.space_id == opp.space_id,
            Opportunity.account_id == opp.account_id,
            WorkRecord.kind == KIND,
            Opportunity.id != opp.id,
        )
        .order_by(Revision.created_at.desc(), WorkRecord.id)
        .limit(101)
    )
    rows = list(db.execute(query))
    hits = []
    for oid, data in rows[:100]:
        try:
            other = business._opportunity(db, actor, oid, "reviewer")
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 410):
                raise
            continue
        if other.account_id != opp.account_id:
            continue
        for key, row in data.get("contacts", {}).items():
            event = row.get("verified")
            if (
                event
                and event["account"] == str(opp.account_id)
                and t - timedelta(hours=48) <= datetime.fromisoformat(event["at"]) <= t
            ):
                hits.append(
                    {
                        "topic": key,
                        "at": event["at"],
                        "channel": event["channel"],
                        "project": str(oid),
                    }
                )
    return hits, len(rows) > 100


def review(db, actor, oid, cmd=None):
    opp = business._opportunity(db, actor, oid, "reviewer")
    if cmd:
        require_open_space(db, opp.space_id)
        locked_opp(db, actor, oid)
        db.refresh(opp)
        business._opportunity(db, actor, oid, "reviewer")
        records.write(
            db,
            actor,
            space_id=opp.space_id,
            opportunity_id=oid,
            kind=KIND,
            object_key=str(oid),
            command=cmd,
            expected=cmd.expected,
            create_data=lambda _, old: apply(db, actor, opp, cmd, old),
        )
        db.expire_all()
        opp = business._opportunity(db, actor, oid, "reviewer")
    docs = records.documents(db, actor, opp.space_id, KIND, oid, object_key=str(oid))
    item = docs[0] if docs else {"revision": 0, "data": {}}
    data = deepcopy(item["data"])
    t = now()
    for task in data.get("assignments", {}).values():
        if task["state"] in ("offered", "accepted"):
            if not active(task, opp, t):
                task["state"] = "reclaim_due"
            else:
                try:
                    business._owner(db, actor, opp.space_id, UUID(task["member"]))
                except HTTPException as exc:
                    if exc.status_code not in (403, 404, 409, 422):
                        raise
                    task["state"] = "reclaim_due"
    for slot in data.get("contacts", {}).values():
        for key in ("verified", "pending"):
            if key in slot and slot[key]["account"] != str(opp.account_id):
                del slot[key]
    latest = max(
        (
            r["verified"]["at"]
            for r in data.get("contacts", {}).values()
            if r.get("verified")
        ),
        default=None,
    )
    gap = GAPS.get(opp.stage)
    due = (
        datetime.fromisoformat(latest) + timedelta(hours=gap)
        if gap and latest
        else None
    )
    hits, partial = overlaps(db, actor, opp, t)
    return {
        "revision": item["revision"],
        "project_revision": opp.revision,
        "stage": opp.stage,
        "owner": str(opp.owner_id),
        "me": str(actor.user_id),
        "data": data,
        "overlaps": hits,
        "partial": partial,
        "followup": {
            "hours": gap,
            "last": latest,
            "due": due,
            "state": "closed"
            if not gap
            else "unknown"
            if not latest
            else "due"
            if due <= t
            else "current",
        },
    }
