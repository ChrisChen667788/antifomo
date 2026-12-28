"""Opt-in service coverage checks. Presence is scoped to a logged-in session and a service case."""

from copy import deepcopy
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from app.api.commercial_bidroom import DB, Actor, BidRoute, private
from app.models.commercial_identity import CommercialSession
from app.services import commercial_business as business
from app.services import commercial_people as people
from app.services import commercial_service_cases as cases
from app.services import commercial_work_record as records
from app.services.commercial_identity import utc
from app.services.commercial_playbook import locked_opp
from app.services.commercial_promises import Authority
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

KIND = "wave_service_cover_v1"
TTL_SECONDS = 90
router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab",
    route_class=BidRoute,
    dependencies=[Depends(private)],
    tags=["team-service"],
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Inbox(Strict):
    action: Literal["inbox"]


class Status(Strict):
    action: Literal["status"]
    case_id: UUID


class Write(Strict):
    case_id: UUID
    idempotency_key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,96}$")


class Configure(Write):
    action: Literal["configure"]
    case_revision: int = Field(strict=True, gt=0)
    expected_revision: int = Field(strict=True, ge=0)
    backup: UUID
    lead: UUID


class Check(Write):
    action: Literal["heartbeat", "evaluate"]
    roster_id: UUID


class Acknowledge(Write):
    action: Literal["acknowledge"]
    roster_id: UUID
    task_id: UUID


def clock():
    return datetime.now(UTC)


def require(ok, status=409):
    if not ok:
        raise HTTPException(status, {"code": "service_coverage_unavailable"})


def read_case(db, actor, oid, cid):
    case = cases.get(db, actor, oid, cid)
    require(case["data"]["purpose"] == "service" and case["data"]["state"] != "closed")
    return case


def pins(authority, members):
    require(len(set(members.values())) == 3, 422)
    result = {
        post: authority.pin(uid, "manager" if post == "lead" else "service")
        for post, uid in members.items()
    }
    require(all(result.values()), 403)
    return result


def binding(case):
    return {
        "case_id": case["id"],
        "case_revision": case["revision"],
        "baseline": case["baseline"]["digest"],
        "primary": case["data"]["owner_id"],
    }


def check(data, case, authority):
    require(binding(case) == data["binding"])
    require(pins(authority, data["members"]) == data["pins"], 403)


def presence(db, data, now):
    # Match live sessions by a roster-specific digest. No token or session identifier in the ledger.
    users = [UUID(data["members"][p]) for p in ("primary", "backup")]
    sessions = db.execute(
        select(
            CommercialSession.user_id,
            CommercialSession.id,
            CommercialSession.expires_at,
        ).where(
            CommercialSession.user_id.in_(users),
            CommercialSession.revoked_at.is_(None),
            CommercialSession.expires_at > now,
        )
    )
    live = {
        (str(uid), digest([data["roster_id"], str(sid)]))
        for uid, sid, expires in sessions
        if utc(expires) > now
    }
    result = {}
    for post in ("primary", "backup"):
        beats = data["beats"].get(post)
        active = {
            sid: at
            for sid, at in (beats or {}).items()
            if (data["members"][post], sid) in live
            and 0 <= (now - datetime.fromisoformat(at)).total_seconds() < TTL_SECONDS
        }
        result[post] = (
            "online" if active else ("unknown" if beats is None else "offline")
        )
        if beats is not None:
            data["beats"][post] = active
    return result


def inbox(db, actor, opp, authority):
    pending = []
    for row in records.documents(db, actor, opp.space_id, KIND, opp.id):
        data = row["data"]
        task = data["task"]
        if (
            not task
            or task["owner_id"] != str(actor.user_id)
            or task["status"] != "pending"
        ):
            continue
        try:
            case = read_case(db, actor, opp.id, UUID(data["binding"]["case_id"]))
            check(data, case, authority)
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409):
                raise
            continue
        pending.append({**task, "roster_id": data["roster_id"], "case_id": case["id"]})
    return {"pending": pending}


def load(db, actor, oid, cmd):
    require(actor.session_id is not None, 401)
    opp = business._opportunity(db, actor, oid, "reviewer")
    if isinstance(cmd, Write):
        require_open_space(db, opp.space_id)
        opp = locked_opp(db, actor, oid)
    authority = Authority(db, actor, opp)
    if isinstance(cmd, Inbox):
        return inbox(db, actor, opp, authority)
    case = read_case(db, actor, oid, cmd.case_id)
    key = digest([str(oid), str(cmd.case_id)])
    rows = records.documents(db, actor, opp.space_id, KIND, oid, object_key=key)
    old = deepcopy(rows[0]["data"]) if rows else None
    revision = rows[0]["revision"] if rows else 0
    uid = str(actor.user_id)
    owner = people.admin(db, actor, opp.space_id)
    now = clock()

    if isinstance(cmd, Configure):
        require(owner, 403)
        require(cmd.case_revision == case["revision"])
        members = {
            "primary": case["data"]["owner_id"],
            "backup": str(cmd.backup),
            "lead": str(cmd.lead),
        }
        current = pins(authority, members)

        def configure(_id, _old):
            if old and old["task"] and old["task"]["status"] == "pending":
                # Never silently drop a current lead's unacknowledged task.
                try:
                    check(old, case, authority)
                except HTTPException as exc:
                    if exc.status_code not in (403, 409):
                        raise
                else:
                    require(False)
            return {
                "roster_id": str(uuid4()),
                "members": members,
                "pins": current,
                "binding": binding(case),
                "beats": {},
                "task": None,
            }

        expected = cmd.expected_revision
        update = configure
    else:
        require(old is not None, 404)
        members = old["members"]
        require(owner or uid in members.values(), 403)
        if isinstance(cmd, Status) and owner:
            try:
                check(old, case, authority)
            except HTTPException as exc:
                if exc.status_code not in (403, 409):
                    raise
                return {"revision": revision, "reconfigure": True}
        else:
            check(old, case, authority)
        state = presence(db, old, now)
        if isinstance(cmd, Status):
            return {
                "revision": revision,
                "roster_id": old["roster_id"],
                "presence": state,
                "ttl_seconds": TTL_SECONDS,
                "task": old["task"],
            }
        require(old["roster_id"] == str(cmd.roster_id))
        task = old["task"]
        if cmd.action == "heartbeat":
            post = next((p for p in ("primary", "backup") if members[p] == uid), None)
            require(post is not None, 403)
            session = digest([old["roster_id"], str(actor.session_id)])
            beats = old["beats"].setdefault(post, {})
            require(session in beats or len(beats) < 16, 429)
            beats[session] = now.isoformat()
            if task and task["status"] == "acknowledged":
                old["task"] = None
            elif task:
                # A fresh outage can start between first recovery and the lead reading the alert.
                task["recovered_at"] = now.isoformat()
        elif cmd.action == "evaluate":
            require(owner or members["lead"] == uid, 403)
            ready = task is None or (
                task["status"] == "acknowledged" and "recovered_at" in task
            )
            if ready and all(v == "offline" for v in state.values()):
                old["task"] = {
                    "id": str(uuid4()),
                    "owner_id": members["lead"],
                    "status": "pending",
                    "created_at": now.isoformat(),
                    "reason": "both_offline",
                }
        else:
            require(members["lead"] == uid, 403)
            require(task and task["id"] == str(cmd.task_id))
            task.update(status="acknowledged", acknowledged_at=now.isoformat())
        expected = revision

        def update(_id, _old):
            if isinstance(cmd, Acknowledge):
                require(_old["task"]["status"] == "pending")
            return old

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=key,
        command=cmd,
        expected=expected,
        create_data=update,
    )
    db.expire_all()
    return load(db, actor, oid, Status(action="status", case_id=cmd.case_id))


@router.post("/escalate-team")
def escalation(
    oid: UUID,
    cmd: Inbox | Status | Configure | Check | Acknowledge,
    db: DB,
    actor: Actor,
):
    try:
        return load(db, actor, oid, cmd)
    except HTTPException as exc:
        raise HTTPException(
            exc.status_code, {"code": "service_coverage_unavailable"}
        ) from None
    except (KeyError, TypeError, ValueError, OverflowError):
        raise HTTPException(422, {"code": "service_coverage_invalid"}) from None
