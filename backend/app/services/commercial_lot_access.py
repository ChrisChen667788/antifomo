"""Least-privilege bid excerpts. Grants never elevate the workspace role."""

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy import select

from app.models.commercial_business import CommercialOpportunity
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.models.decision_studio_entities import KnowledgeSpaceMembership
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_reference_ledger as ledger
from app.services import commercial_work_record as records
from app.services.commercial_identity import Principal, require_role
from app.services.commercial_runtime import digest

KIND = "reference_lot_share"


class Grant(StrictModel):
    action: Literal["grant", "revoke"]
    member: UUID
    lot: str = Field(min_length=1, max_length=160)
    expected_revision: int = Field(strict=True, ge=0)
    snapshot: ledger.Hash | None = None
    references: list[ledger.Hash] = Field(default_factory=list, max_length=80)
    until: AwareDatetime | None = None
    idempotency_key: str = Field(min_length=1, max_length=120)


def key(oid, member, lot):
    return digest([str(oid), str(member), lot])


def allowed_viewer(db, sid, member):
    require_role(db, sid, member)
    row = db.execute(
        select(KnowledgeSpaceMembership.id, KnowledgeSpaceMembership.role).where(
            KnowledgeSpaceMembership.space_id == sid,
            KnowledgeSpaceMembership.member_id == str(member.user_id),
        )
    ).one_or_none()
    if row is None or row.role != "viewer":
        raise HTTPException(403, {"code": "reference_viewer_only"})
    # A new membership for the same user must not inherit a previous grant.
    return str(row.id)


def selection(plan, lot, refs):
    entries = [
        r
        for r in plan["entries"]
        if r["kind"] == "bid"
        and r["lot"] == lot
        and r["ref"] in refs
        and not r.get("event")
    ]
    if not refs or len(entries) != len(refs) or len(set(refs)) != len(refs):
        ledger.fail("reference_selection_unavailable")
    return [
        {k: r.get(k) for k in ("ref", "line", "lot", "page", "location", "text")}
        for r in entries
    ]


def manage(db, actor, oid, cmd):
    sid = ledger.business._opportunity(db, actor, oid, "owner").space_id
    if not ledger.get_settings().commercial_reference_rehearsal:
        raise HTTPException(404)
    ledger.require_open_space(db, sid)

    def change(_, old):
        if cmd.action == "revoke":
            if not old or cmd.references or cmd.until:
                ledger.fail()
            return {"revoked": True}
        membership = allowed_viewer(db, sid, Principal(cmd.member))
        ledger.business._opportunity(db, Principal(cmd.member), oid)
        plan = ledger.read(db, actor, oid)
        now = datetime.now(UTC)
        if (
            cmd.snapshot != plan["snapshot"]
            or not cmd.until
            or not now < cmd.until <= now + timedelta(days=30)
        ):
            ledger.fail()
        selection(plan, cmd.lot, cmd.references)
        return {
            "lot": cmd.lot,
            "membership": membership,
            "references": cmd.references,
            "snapshot": cmd.snapshot,
            "until": cmd.until.isoformat(),
        }

    out = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=oid,
        kind=KIND,
        object_key=key(oid, cmd.member, cmd.lot),
        expected=cmd.expected_revision,
        command=cmd,
        create_data=change,
        role="owner",
    )
    return {"revision": out["revision"], "revoked": bool(out["data"].get("revoked"))}


def excerpts(db, actor, oid, lot):
    """Rebuild under the live grantor, expose only explicitly shared fields to a viewer."""
    try:
        if not ledger.get_settings().commercial_reference_rehearsal:
            raise HTTPException(404)
        sid = db.scalar(
            select(CommercialOpportunity.space_id).where(
                CommercialOpportunity.id == oid
            )
        )
        if sid is None:
            raise HTTPException(404)
        membership = allowed_viewer(db, sid, actor)
        ledger.business._opportunity(db, actor, oid)
        query = (
            select(
                WorkRecordRevision.id,
                WorkRecordRevision.data,
                WorkRecordRevision.actor_id,
            )
            .join(
                WorkRecord,
                (WorkRecord.id == WorkRecordRevision.record_id)
                & (WorkRecord.revision == WorkRecordRevision.revision),
            )
            .where(
                WorkRecord.space_id == sid,
                WorkRecord.opportunity_id == oid,
                WorkRecord.kind == KIND,
                WorkRecord.object_key == key(oid, actor.user_id, lot),
            )
        )
        grant = db.execute(query).one_or_none()
        if (
            not grant
            or grant.data.get("lot") != lot
            or grant.data.get("membership") != membership
        ):
            raise HTTPException(404)
        owner = Principal(grant.actor_id)
        require_role(db, sid, owner, "owner")
        plan = ledger.read(db, owner, oid)
        if plan["snapshot"] != grant.data["snapshot"]:
            raise HTTPException(404)
        rows = selection(plan, lot, grant.data["references"])
        require_role(db, sid, owner, "owner")
        if allowed_viewer(db, sid, actor) != membership:
            raise HTTPException(404)
        ledger.business._opportunity(db, actor, oid)
        if db.execute(query).one_or_none() != grant or datetime.fromisoformat(
            grant.data["until"]
        ) <= datetime.now(UTC):
            raise HTTPException(404)
        return {"lot": lot, "entries": rows, "until": grant.data["until"]}
    except (HTTPException, KeyError, TypeError, ValueError):
        raise HTTPException(404, {"code": "reference_unavailable"}) from None
