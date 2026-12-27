"""Product demand decisions and like-for-like pipeline reviews for space owners."""

from datetime import date, datetime
from typing import Annotated, Literal
from unicodedata import normalize
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.commercial_citations import gaps, readable
from app.db.session import get_db
from app.models.commercial_business import CommercialOpportunity
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_work_record as records, commercial_frozen_pipeline as frozen
from app.services import commercial_demand_check as checks
from app.services.commercial_business import _opportunity
from app.services.commercial_identity import (
    Principal,
    current_principal,
    require_role,
    utc,
)
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

router = APIRouter(
    prefix="/api/commercial/spaces/{space_id}/portfolio", tags=["commercial-portfolio"]
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
ZONE = ZoneInfo("Asia/Shanghai")
DECISION = "portfolio_demand_decision"
SNAPSHOT = "portfolio_checkpoint"


class Command(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")


class Choice(Command):
    basis: str = Field(pattern=r"^[a-f0-9]{64}$")
    expected_revision: int = Field(ge=0)
    choice: Literal["investigate", "schedule", "defer"]
    reason: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    review_on: date
    alternative: str = Field(default="", max_length=500)
    verify: str = Field(default="", max_length=500)
    checked_accounts: list[UUID] = Field(default_factory=list)


def visible_basis(db, actor, space_id, sources, historical):
    current = {s["citation_id"]: s for s in sources}
    for cid, revision in historical.items():
        ref = current.get(cid)
        if ref is None:
            return False
        if ref["revision"] != revision:
            try:
                oid = UUID(ref["opportunity_id"])
                prior = records.lookup(
                    db,
                    actor,
                    space_id,
                    "project_citation",
                    UUID(cid),
                    oid,
                    version=revision,
                )
                readable(
                    db, actor, _opportunity(db, actor, oid), records.output(*prior)
                )
            except HTTPException as exc:
                if exc.status_code in (403, 404, 410):
                    return False
                raise
    return True


def demand_rows(db, actor, space_id):
    require_role(db, space_id, actor, "owner")
    grouped = gaps(space_id, db, actor)["items"]
    ids = {UUID(oid) for group in grouped for oid in group["opportunities"]}
    projects = {}
    if ids:
        query = select(
            CommercialOpportunity.id,
            CommercialOpportunity.title,
            CommercialOpportunity.account_id,
        )
        # Bound the IN parameters when a space has more projects than a single SQLite bind list.
        ordered = sorted(ids)
        for start in range(0, len(ordered), 400):
            for oid, title, account in db.execute(
                query.where(
                    CommercialOpportunity.space_id == space_id,
                    CommercialOpportunity.id.in_(ordered[start : start + 400]),
                )
            ):
                projects[str(oid)] = (title, str(account))
    saved = {
        d["data"]["key"]: d for d in records.documents(db, actor, space_id, DECISION)
    }
    rows = []
    for group in grouped:
        key = group.get("event_group") or digest(" ".join(normalize("NFKC", group["question"]).casefold().split()))
        pins = {i["citation_id"]: i["revision"] for i in group["items"]}
        basis = digest(sorted(pins.items()))
        accounts = {
            oid: checks.account(db, actor, UUID(projects[oid][1]))
            for oid in group["opportunities"] if group.get("event_group")
        }
        members = {
            i["citation_id"]: {
                "oid": i["opportunity_id"], "recipient": i["event"]["reporter_id"],
                "account_id": accounts[i["opportunity_id"]]["account_id"],
                "account_basis": accounts[i["opportunity_id"]]["account_basis"],
            } for i in group["items"] if i.get("event")
        }
        if members:
            basis = digest([sorted(pins.items()), sorted(members.items())])
        decision = saved.get(key)
        last = decision["data"] if decision else {}
        # A free-text decision can refer to every source pinned at decision time.
        # Withhold it in full if any historical citation is no longer in scope.
        visible = bool(decision) and visible_basis(
            db, actor, space_id, group["items"], last["pins"]
        )
        rows.append(
            {
                "key": key,
                "question": group["question"],
                "basis": basis,
                "revision": decision["revision"] if decision else 0,
                "accounts": len({v["account_id"] for v in accounts.values()}) if accounts else len({projects[k][1] for k in group["opportunities"]}),
                "projects": len(group["opportunities"]),
                "occurrences": len(pins),
                "sources": [
                    {
                        "opportunity_id": i["opportunity_id"],
                        "title": projects[i["opportunity_id"]][0],
                        "citation_id": i["citation_id"],
                        "citation_revision": i["revision"],
                        "follow_up": i["follow_up"],
                        **({"event": i["event"], **accounts[i["opportunity_id"]]} if i.get("event") else {}),
                        **({"verification": checks.result(
                            db, actor, space_id, decision, i["citation_id"], i["event"]["reporter_id"], i["opportunity_id"]
                        )} if visible and members and last["basis"] == basis and last.get("members") else {}),
                    }
                    for i in group["items"]
                ],
                "decision": (
                    {
                        "choice": last["choice"],
                        **({"alternative": last["alternative"], "verify": last["verify"]} if last.get("members") else {}),
                        "reason": last["reason"],
                        "review_on": last["review_on"],
                        "actor_id": decision["actor_id"],
                        "current": last["basis"] == basis,
                    }
                    if visible
                    else None
                ),
            }
        )
    return sorted(
        rows,
        key=lambda row: (
            -row["accounts"],
            -row["projects"],
            -row["occurrences"],
            row["key"],
        ),
    )


@router.get("/demands")
def demands(space_id: UUID, db: DB, actor: Actor):
    return {"items": demand_rows(db, actor, space_id)}


@router.post("/demands/{key}")
def choose(space_id: UUID, key: str, payload: Choice, db: DB, actor: Actor):
    require_role(db, space_id, actor, "owner")
    require_open_space(db, space_id)
    row = next((r for r in demand_rows(db, actor, space_id) if r["key"] == key), None)
    if row is None:
        raise HTTPException(409, "Demand is unavailable")
    if row["basis"] != payload.basis:
        raise HTTPException(409, "Demand evidence changed. Review the current group.")
    pins = {s["citation_id"]: s["citation_revision"] for s in row["sources"]}
    members = {
        s["citation_id"]: {"oid": s["opportunity_id"], "recipient": s["event"]["reporter_id"], "account_id": s["account_id"], "account_basis": s["account_basis"]}
        for s in row["sources"] if s.get("event")
    }
    if members:
        if any(s["identity_status"] == "restricted" for s in row["sources"]):
            raise HTTPException(409, "合并关系不可见，请先核对账户授权")
        required = {s["account_id"] for s in row["sources"] if s["identity_status"] != "strong"}
        if required != {str(a) for a in payload.checked_accounts}:
            raise HTTPException(422, "请逐户核对候选档案，名称相似不能自动归并")
        checks.recipients(db, space_id, members)
    if members and (not payload.alternative or not payload.verify):
        raise HTTPException(422, "请填写可分享的替代步骤和原场景复验标准")
    record = records.write(
        db,
        actor,
        space_id=space_id,
        opportunity_id=None,
        kind=DECISION,
        object_key=key,
        command=payload,
        expected=payload.expected_revision,
        role="owner",
        create_data=lambda _id, _old: {
            "key": key,
            **({"group_id": key, "checked_accounts": sorted(required), "members": members, "alternative": payload.alternative, "verify": payload.verify} if members else {}),
            "pins": pins,
            "basis": row["basis"],
            "choice": payload.choice,
            "reason": payload.reason.strip(),
            "review_on": payload.review_on.isoformat(),
        },
    )
    return {"id": record["id"], "revision": record["revision"]}


@router.post("/demands/{key}/draft")
def method_draft(space_id: UUID, key: str, payload: checks.Method, db: DB, actor: Actor, request: Request):
    require_role(db, space_id, actor, "owner")
    require_open_space(db, space_id)
    row = next((r for r in demand_rows(db, actor, space_id) if r["key"] == key), None)
    return checks.draft(db, actor, space_id, row, payload, request.app.state.commercial_memory_runtime)


def pipeline(db, actor, space_id, business_day: date):
    require_role(db, space_id, actor, "owner")
    query = select(CommercialOpportunity.id).where(
        CommercialOpportunity.space_id == space_id
    )
    rows = {}
    for oid in db.scalars(query.order_by(CommercialOpportunity.id)):
        try:
            opp = _opportunity(db, actor, oid)
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        due = utc(opp.deadline).astimezone(ZONE).date() if opp.deadline else None
        if opp.stage in ("won", "lost"):
            follow = "closed"
        elif not due:
            follow = "undated"
        else:
            follow = "overdue" if due < business_day else "scheduled"
        rows[str(oid)] = {
            "opportunity_id": str(oid),
            "title": opp.title,
            "revision": opp.revision,
            "stage": opp.stage,
            "followup": follow,
            "due": due.isoformat() if due else None,
        }
    return rows


@router.get("/pipeline")
def live_pipeline(space_id: UUID, db: DB, actor: Actor, basis_for: UUID | None = None, signal_id: UUID | None = None):
    if basis_for:
        require_role(db, space_id, actor, "owner")
        return frozen.choices(db, actor, space_id, basis_for, signal_id)
    business_day = datetime.now(ZONE).date()
    rows = pipeline(db, actor, space_id, business_day)
    counts = {"overdue": 0, "undated": 0, "scheduled": 0, "closed": 0}
    for row in rows.values():
        counts[row["followup"]] += 1
    recent = records.documents(db, actor, space_id, SNAPSHOT)
    return {
        "business_day": business_day,
        "counts": counts,
        "items": list(rows.values()),
        "checkpoints": [
            {"id": snap["id"], "created_at": snap["created_at"]} for snap in recent
        ],
    }


@router.post("/checkpoints")
def checkpoint(space_id: UUID, payload: frozen.Checkpoint, db: DB, actor: Actor):
    require_role(db, space_id, actor, "owner")
    require_open_space(db, space_id)
    now = datetime.now(ZONE)
    rows = pipeline(db, actor, space_id, now.date())
    record = records.write(
        db,
        actor,
        space_id=space_id,
        opportunity_id=None,
        kind=SNAPSHOT,
        object_key=records.new_object_key(space_id, actor, payload.idempotency_key),
        # Preserve the original request digest when the old client saves an empty baseline.
        command=payload if payload.facts else Command(idempotency_key=payload.idempotency_key),
        expected=0,
        role="owner",
        create_data=lambda _id, _old: frozen.build(db, actor, space_id, rows, payload, now, SNAPSHOT),
    )
    return {"id": record["id"], "created_at": record["created_at"]}


@router.get("/checkpoints/{cid}")
def compare(space_id: UUID, cid: UUID, db: DB, actor: Actor,
            from_checkpoint: UUID | None = None, to_checkpoint: UUID | None = None, review_on: date | None = None):
    current = pipeline(db, actor, space_id, datetime.now(ZONE).date())
    if from_checkpoint and from_checkpoint != cid:
        raise HTTPException(422, "起始快照不匹配")
    if to_checkpoint:
        return frozen.compare(db, actor, space_id, current, SNAPSHOT, cid, to_checkpoint,
                              review_on)
    _, snapshot = records.lookup(db, actor, space_id, SNAPSHOT, cid)
    before = frozen.project(db, actor, space_id, snapshot.data, current)
    counts = {"matched": 0, "changed": 0, "added": 0, "unchanged": 0}
    items = []
    for oid, row in current.items():
        old = before.get(oid)
        if old is None:
            kind = "added"
        else:
            counts["matched"] += 1
            kind = (
                "changed"
                if any(row[k] != old[k] for k in ("stage", "followup", "due"))
                else "unchanged"
            )
        counts[kind] += 1
        if kind != "unchanged":
            items.append({**row, "before": old, "change": kind})
    return {"id": str(cid), "counts": counts, "items": items}


def archive_item(db, actor, space_id, row, item):
    require_role(db, space_id, actor, "owner")
    if row.kind == SNAPSHOT:
        visible = pipeline(db, actor, space_id, datetime.now(ZONE).date())
        states = frozen.project(db,actor,space_id,item["data"],visible)
        return {**item, "data": {**item["data"], "states": states}}
    group = next(
        (
            g
            for g in gaps(space_id, db, actor)["items"]
            if (g.get("event_group") or digest(" ".join(normalize("NFKC", g["question"]).casefold().split())))
            == item["data"]["key"]
        ),
        None,
    )
    if item["data"].get("members"):
        if row.revision != item["revision"] or not checks.live(db, space_id, item):
            return None
        tracking = {
            cid: checks.result(db, actor, space_id, item, cid, meta["recipient"], meta["oid"])
            for cid, meta in item["data"]["members"].items()
        }
        return {**item, "callbacks": tracking, "verified": sum(v["status"] == "verified" for v in tracking.values())}
    return (
        item
        if group
        and visible_basis(db, actor, space_id, group["items"], item["data"]["pins"])
        else None
    )
