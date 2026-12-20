"""Project review and role-level learning. Never distribute or copy a project narrative."""

from copy import deepcopy
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.models.commercial_work_record import WorkRecord, WorkRecordRevision as Rev
from app.schemas.commercial_skill_use import Pin
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_business as business
from app.services import commercial_playbook as tasks
from app.services import commercial_promises as promises
from app.services import commercial_r7_sales as sales
from app.services import commercial_skill_use as skills
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

KIND = "r21_lessons"
# Closed vocabulary. No user text, money, contract or customer identifiers in cross-project output.
CHECKS = {
    "sales": "sponsor",
    "sa": "evidence",
    "finance": "payment",
    "legal": "clause",
    "delivery": "acceptance",
    "service": "shift",
    "manager": "scope",
}


class Base(StrictModel):
    expected_revision: int = Field(ge=0, strict=True)
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")


class Observe(Base):
    action: Literal["observe"]
    job: Literal["sales", "sa", "finance", "legal", "delivery", "service", "manager"]
    impact: Literal["prevented_rework", "no_change", "needs_revision"]
    proposal_revision: int = Field(ge=1, strict=True)
    source_revision: UUID
    procedure: Pin | None = None


class Review(Base):
    action: Literal["approve", "withdraw"]
    entry: UUID


Command = Annotated[Observe | Review, Field(discriminator="action")]


def check(condition, code, status=409):
    if not condition:
        raise HTTPException(status, {"code": "lesson_" + code})


def results(summary):
    # Human-reported impact and recorded operational milestones are separate dimensions.
    handoff = summary["handoff"]
    return {
        "issued": summary["usable"],
        "handoff": handoff["status"] if handoff else "none",
        "signed": summary["signed"],
        "paid": summary["paid"],
        "service": bool(summary["ticket"]),
    }


def entries(db, actor, opp):
    docs = records.documents(db, actor, opp.space_id, KIND, opp.id, object_key=str(opp.id))
    if not docs:
        return 0, []
    return docs[0]["revision"], docs[0]["data"]["entries"]


def local_card(db, actor, sid, oid, pin, *, lock=False):
    return (
        skills.current(db, actor, sid, oid, pin, lock=lock)
        and db.scalar(select(skills.Card.destination).where(skills.Card.id == pin.memory_id)) == "local"
    )


def current(db, actor, opp, entry, summary, authority):
    # An old project, reassigned role, replaced evidence or stale promise cannot endorse a new project.
    valid = (
        entry["proposal_revision"] == summary["revision"]
        and entry["source_revision"] == summary["signal"]["revision_id"]
        and entry["basis"] == digest(results(summary))
        and summary["state"] != "stale"
        and authority.pin(entry["author"], entry["job"]) == entry["author_pin"]
    )
    if valid and entry.get("approver"):
        valid = authority.pin(entry["approver"], "manager") == entry["approver_pin"]
    if valid and entry["procedure"]:
        valid = bool(local_card(db, actor, opp.space_id, opp.id, Pin(**entry["procedure"])))
    return valid


def suggestions(db, actor, opp, roles):
    # Last 30 OTHER project ledgers. Re-authorise both projects, never surface suppressed counts.
    totals = {}
    prior = db.scalars(
        select(WorkRecord.opportunity_id)
        .join(Rev, (Rev.record_id == WorkRecord.id) & (Rev.revision == WorkRecord.revision))
        .where(
            WorkRecord.space_id == opp.space_id,
            WorkRecord.kind == KIND,
            WorkRecord.opportunity_id != opp.id,
        )
        .order_by(Rev.created_at.desc(), WorkRecord.id.desc())
        .limit(30)
    ).all()
    for oid in prior:
        try:
            other = business._opportunity(db, actor, oid, "reviewer")
            if other.space_id != opp.space_id:
                continue
            summary = promises.read(db, actor, oid)
            auth = promises.Authority(db, actor, other)
            _, rows = entries(db, actor, other)
            for row in rows:
                if (
                    row["job"] not in roles.intersection(auth.roles)
                    or row["status"] != "approved"
                    or not current(db, actor, other, row, summary, auth)
                ):
                    continue
                counts = totals.setdefault(
                    row["job"], {"prevented_rework": 0, "no_change": 0, "needs_revision": 0}
                )
                counts[row["impact"]] += 1
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409, 410, 422):
                raise
    return totals


def read(db, actor, oid):
    opp = business._opportunity(db, actor, oid, "reviewer")
    summary = promises.read(db, actor, oid)
    authority = promises.Authority(db, actor, opp)
    roles = authority.roles & CHECKS.keys()
    version, rows = entries(db, actor, opp)
    output = []
    who = str(actor.user_id)
    for row in reversed(rows):
        valid = current(db, actor, opp, row, summary, authority)
        output.append(
            {k: row[k] for k in ("id", "job", "impact", "proposal_revision", "status", "at", "result")}
            | {
                "valid": valid,
                "with_procedure": bool(row["procedure"]),
                "may_approve": valid
                and row["author"] != who
                and "manager" in roles
                and row["status"] == "pending",
                "may_withdraw": row["status"] != "withdrawn"
                and (row["author"] == who or "manager" in roles),
            }
        )
    counts = suggestions(db, actor, opp, roles)
    require_role(db, opp.space_id, actor, "reviewer")
    return {
        "revision": version,
        "jobs": sorted(roles),
        "proposal_revision": summary["revision"],
        "source_revision": summary["signal"]["revision_id"],
        "source_version": summary["signal"]["version"],
        "can_record": bool(
            roles
            and summary["proposal"]
            and summary["state"] not in ("empty", "stale")
            and (summary["handoff"] or summary["state"] == "blocked")
        ),
        "result": results(summary),
        "entries": output,
        "patterns": counts,
    }


def write(db, actor, oid, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    sales.require_open_space(db, opp.space_id)
    opp = tasks.locked_opp(db, actor, oid)
    who = str(actor.user_id)

    def apply(_key, old):
        summary = promises.read(db, actor, oid)
        auth = promises.Authority(db, actor, opp)
        rows = deepcopy(old.get("entries", []))
        now = datetime.now(UTC).isoformat()
        if cmd.action == "observe":
            check(cmd.job in auth.roles, "role", 403)
            check(
                summary["revision"] == cmd.proposal_revision
                and str(cmd.source_revision) == summary["signal"]["revision_id"],
                "stale",
            )
            check(
                summary["proposal"]
                and summary["state"] not in ("empty", "stale")
                and (summary["handoff"] or summary["state"] == "blocked"),
                "outcome_required",
            )
            check(
                not any(
                    e["job"] == cmd.job
                    and e["status"] != "withdrawn"
                    and e["proposal_revision"] == summary["revision"]
                    for e in rows
                ),
                "already_observed",
            )
            if cmd.procedure:
                check(local_card(db, actor, opp.space_id, oid, cmd.procedure, lock=True), "procedure")
            observed = results(summary)
            rows.append(
                dict(
                    id=str(uuid4()),
                    author=who,
                    author_pin=auth.pin(who, cmd.job),
                    job=cmd.job,
                    at=now,
                    proposal_revision=summary["revision"],
                    source_revision=str(cmd.source_revision),
                    impact=cmd.impact,
                    status="pending",
                    result=observed,
                    basis=digest(observed),
                    procedure=cmd.procedure.model_dump(mode="json") if cmd.procedure else None,
                )
            )
        else:
            row = next((r for r in rows if r["id"] == str(cmd.entry)), None)
            check(row and row["status"] != "withdrawn", "entry")
            if cmd.action == "withdraw":
                check(who == row["author"] or "manager" in auth.roles, "authority", 403)
                row.update(status="withdrawn", withdrawn_at=now)
            else:
                check("manager" in auth.roles and who != row["author"], "separation", 403)
                check(row["status"] == "pending" and current(db, actor, opp, row, summary, auth), "stale")
                row.update(
                    status="approved", approver=who, approver_pin=auth.pin(who, "manager"), approved_at=now
                )
        return {"entries": rows}

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=opp.id,
        kind=KIND,
        object_key=str(oid),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )
    return read(db, actor, oid)
