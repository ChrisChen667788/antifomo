"""Report source-bound retention conflicts to space owners; no destructive route."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from app.api.commercial_bidroom import DB, Actor, BidRoute
from app.models.commercial_business import CommercialOpportunity
from app.review.references import Address, Hex, Record
from app.services import commercial_business as business
from app.services import commercial_wave_evidence as evidence
from app.services import commercial_wave_partner as partners
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest
from fastapi import APIRouter, HTTPException, Request
from pydantic import AwareDatetime, Field, field_validator
from sqlalchemy import select

router = APIRouter(prefix="/api/commercial", route_class=BidRoute)
KIND = "wave_retention_hold"
PATH = "/opportunities/{oid}/review-lab/retention"
Key = Annotated[str, Field(pattern="^[a-zA-Z0-9_-]{8,64}$")]


class Report(Record):
    action: Literal["report"]
    address: Address
    idempotency_key: Key
    keep_until: AwareDatetime | None = None
    erase_by: AwareDatetime
    legal_hold: bool = False

    @field_validator("keep_until", "erase_by", mode="before")
    @classmethod
    def parse(cls, v):
        if v is None:
            return None
        if not isinstance(v, str) or "T" not in v:
            raise ValueError("ISO timestamp required")
        return datetime.fromisoformat(v)


class Ack(Record):
    action: Literal["ack"]
    ticket: Hex
    expected: int = Field(ge=1)
    idempotency_key: Key


def item(row):
    return {"revision": row["revision"], "can_delete": False, **row["data"]}


@router.post(PATH)
def send(
    oid: UUID,
    request: Request,
    command: Annotated[Report | Ack, Field(discriminator="action")],
    db: DB,
    actor: Actor,
):
    opp = locked_opp(db, actor, oid)
    sid = opp.space_id
    require_open_space(db, sid)
    if isinstance(command, Report):
        a = command.address
        if (a.space_id, a.project_id) != (str(sid), str(oid)):
            raise HTTPException(403, "scope")
        if not command.legal_hold and (
            not command.keep_until or command.keep_until <= command.erase_by
        ):
            raise HTTPException(422, "no_conflict")
        # Re-resolve with live credentials. Never store text or transmit it.
        evidence.review(
            db,
            actor,
            oid,
            evidence.Command(action="open", lot=a.lot, revision=a.revision, address=a),
        )
        data = {
            "lot": a.lot,
            "document": a.document,
            "basis": a.revision,
            "hold": command.legal_hold,
            "keep_until": command.keep_until.astimezone(UTC).isoformat()
            if command.keep_until
            else None,
            "erase_by": command.erase_by.astimezone(UTC).isoformat(),
        }
        key = digest([str(sid), str(oid), data])
        # Never accept a filesystem path from the request. Pin prior to notification;
        # a later failed database commit leaves the safety hold intact.
        targets = getattr(request.app.state, "retention_stores", {}).get(
            (str(sid), str(oid), a.lot, a.document), ()
        )
        if targets:
            from sqlite3 import Error as StoreError

            from derived_store import freeze_team_store

            try:
                for subject, path in targets:
                    freeze_team_store(path, subject, a)
            except (ValueError, OSError, StoreError, RuntimeError):
                raise HTTPException(409, "store_hold_unconfirmed") from None
        role = "reviewer"
        expected = 0

        def change(_, old):
            return {
                **data,
                "ticket": key,
                "status": "frozen",
                "recipient": "owner",
                "acknowledged": False,
            }
    else:
        require_role(db, sid, actor, "owner")
        role = "owner"
        key = command.ticket
        expected = command.expected
        # Reauthorize BEFORE idempotent replay, including previously acknowledged tickets.
        receipts = records.documents(db, actor, sid, KIND, oid, object_key=key)
        if not receipts:
            raise HTTPException(409, "refresh")
        prior = receipts[0]["data"]
        current = evidence.snapshot(db, actor, oid)
        if prior["lot"] not in current or prior["basis"] != current[prior["lot"]][0]:
            raise HTTPException(409, "review_current_source")

        def change(_, old):
            if old.get("ticket") != key or old["acknowledged"]:
                raise HTTPException(409, "refresh")
            current = evidence.snapshot(db, actor, oid)
            if old["lot"] not in current or old["basis"] != current[old["lot"]][0]:
                raise HTTPException(409, "review_current_source")
            return {**old, "acknowledged": True}

    return item(
        records.write(
            db,
            actor,
            space_id=sid,
            opportunity_id=oid,
            kind=KIND,
            object_key=key,
            command=command,
            expected=expected,
            create_data=change,
            role=role,
        )
    )


@router.get(PATH)
def inbox(oid: UUID, db: DB, actor: Actor):
    sid = business._opportunity(db, actor, oid, "owner").space_id
    current = evidence.snapshot(db, actor, oid)
    rows = records.documents(db, actor, sid, KIND, oid)
    return {
        "can_delete": False,
        "items": [
            {**item(r), "current": current[r["data"]["lot"]][0] == r["data"]["basis"]}
            for r in rows
            if r["data"]["lot"] in current
        ],
    }


@router.get("/spaces/{sid}/review-lab/partner-migration")
def migration(
    sid: UUID,
    db: DB,
    actor: Actor,
    after: UUID | None = None,
    limit: Annotated[int, Field(ge=1, le=50)] = 10,
):
    """Owner-only page of current exposure. No references to inaccessible source text."""
    require_role(db, sid, actor, "owner")
    query = select(CommercialOpportunity.id).where(
        CommercialOpportunity.space_id == sid
    )
    if after is not None:
        query = query.where(CommercialOpportunity.id > after)
    ids = list(db.scalars(query.order_by(CommercialOpportunity.id).limit(limit + 1)))
    rows = []
    unavailable = 0
    for oid in ids[:limit]:
        try:
            project = business._opportunity(db, actor, oid, "owner")
            context = partners.contexts(db, actor, project)
            exposure = partners.exposure(db, actor, oid, context)
            lots = evidence.snapshot(db, actor, oid)
        except HTTPException as exc:
            if exc.status_code not in {403, 404, 409, 410}:
                raise
            unavailable += 1
            continue
        files = [
            {"lot": lot, "documents": sorted({e["document"] for e in entries})}
            for lot, (_, entries) in lots.items()
        ]
        rows.append(
            {
                "project": str(oid),
                **exposure,
                "volumes": files,
                "visible_lots": sorted(set(exposure["legacy_lots"]) | set(lots)),
            }
        )
    return {
        "scope": "authorized_space_preview",
        "mutated": False,
        "projects": rows,
        "unavailable": unavailable,
        "after": str(ids[limit - 1]) if len(ids) > limit else None,
    }
