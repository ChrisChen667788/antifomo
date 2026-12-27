"""Authenticated opportunity inbox. Follow-up dates are internal, not official deadlines."""

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.commercial_intelligence import IntelligenceSignal
from app.models.commercial_triage import CommercialSignalTriage as Triage, CommercialSignalTriageEvent as Event
from app.schemas.commercial_workspace import StrictModel
from app.services.commercial_business import _opportunity, _owner
from app.services.commercial_identity import Principal, current_principal, require_role, utc
from app.services.commercial_intelligence import get_signal, list_signals
from app.services.commercial_runtime import digest
from app.services.commercial_notice_fields import notice_deadlines

router = APIRouter(prefix="/api/commercial/signal-inbox", tags=["commercial-signal-inbox"])


class TriageRequest(StrictModel):
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)
    status: Literal["assigned", "research_only", "needs_evidence", "linked", "stopped"]
    reason: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    owner_id: UUID | None = None
    opportunity_id: UUID | None = None
    due_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_targets(self):
        if self.status == "assigned" and self.owner_id is None:
            raise ValueError("Select a team member to assign")
        if (self.status == "linked") != (self.opportunity_id is not None):
            raise ValueError("An opportunity is required only for a link decision")
        return self


def inbox_row(signal, row, *, now=None):
    deadline = notice_deadlines(signal).get("submission") or {}
    official_at = deadline.get("at")
    ended = signal.get("kind") == "procurement" and (
        signal.get("notice_kind") in {"termination", "result"}
        or (official_at is not None and official_at <= (now or datetime.now(UTC)))
    )
    return dict(
        notice_submission_at=official_at,
        notice_closed=ended,
        signal_id=signal["id"],
        revision_id=signal["revision_id"],
        source_id=signal["source_id"],
        title=signal["title"],
        status=row.status if row else "new",
        reason=row.reason if row else "",
        revision=row.revision if row else 0,
        due_at=utc(row.due_at) if row and row.due_at else None,
        owner_id=row.owner_id if row else None,
        opportunity_id=row.opportunity_id if row else None,
    )


def check_link(db, actor, row, space_id):
    if row and row.opportunity_id:
        opportunity = _opportunity(db, actor, row.opportunity_id)
        if opportunity.space_id != space_id:
            raise HTTPException(403, "Linked opportunity belongs to another space")


@router.get("")
def inbox(
    space_id: UUID,
    view: Literal["all", "mine", "due", "stopped"] = "all",
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    now = datetime.now(UTC)
    deadline = now + timedelta(days=7)
    items = []
    require_role(db, space_id, principal)
    # Assigned work stays findable after a newer republication becomes the cluster representative.
    assigned = {
        str(row.signal_id): row
        for row in db.scalars(
            select(Triage)
            .join(IntelligenceSignal, IntelligenceSignal.id == Triage.signal_id)
            .where(IntelligenceSignal.space_id == space_id)
        )
    }
    candidates = [
        (s, None)
        for s in list_signals(db, principal, space_id, limit=None)
        if not any(k in assigned for k in (s["id"], *s.get("duplicate_signal_ids", [])))
    ]
    for row in assigned.values():
        try:
            candidates.append((get_signal(db, principal, row.signal_id), row))
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
    for signal, row in candidates:
        try:
            check_link(db, principal, row, space_id)
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        item = inbox_row(signal, row, now=now)
        stopped = item["notice_closed"] or item["status"] == "stopped"
        if view == "mine" and (not row or row.owner_id != principal.user_id or stopped):
            continue
        follow_up = item["due_at"]
        official = item["notice_submission_at"]
        if view == "due" and (stopped or not ((follow_up and follow_up <= deadline) or (official and official <= deadline))):
            continue
        if view == "stopped" and not stopped:
            continue
        items.append(item)
    return {"items": items}


@router.post("/{signal_id}/triage")
def triage(
    signal_id: UUID,
    payload: TriageRequest,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    signal = get_signal(db, principal, signal_id)
    space_id = UUID(signal["space_id"])
    require_role(db, space_id, principal, "reviewer")
    if payload.owner_id:
        _owner(db, principal, space_id, payload.owner_id)
    check_link(db, principal, payload, space_id)
    row = db.get(Triage, signal_id)
    check_link(db, principal, row, space_id)
    key = select(Event).where(
        Event.signal_id == signal_id,
        Event.actor_id == principal.user_id,
        Event.request_key == payload.idempotency_key,
    )
    fingerprint = digest(payload.model_dump(mode="json"))

    def replay(event):
        if event.request_digest != fingerprint:
            raise HTTPException(409, "Idempotency key already used with a different request")
        check_link(db, principal, event, space_id)
        return inbox_row({**signal, "revision_id": str(event.evidence_revision_id)}, event)

    prior = db.scalar(key)
    if prior:
        return replay(prior)
    current = row.revision if row else 0
    if current != payload.expected_revision:
        raise HTTPException(409, "Inbox item changed. Refresh before retrying.")
    if (
        row
        and payload.status == row.status == "linked"
        and payload.opportunity_id == row.opportunity_id
        and payload.reason.strip() == row.reason
        and payload.owner_id == row.owner_id
        and payload.due_at == (utc(row.due_at) if row.due_at else None)
    ):
        return inbox_row(signal, row)
    from app.services.commercial_r10_work import dispatched
    if row and (payload.owner_id != row.owner_id or payload.opportunity_id != row.opportunity_id) and dispatched(db, space_id, str(signal_id)):
        raise HTTPException(409, "已按包派工，主责和项目请从岗位协作变更")
    values = dict(
        status=payload.status,
        reason=payload.reason.strip(),
        owner_id=payload.owner_id,
        opportunity_id=payload.opportunity_id,
        # SQLite drops offsets. Store UTC in both the record and its replay event.
        due_at=utc(payload.due_at) if payload.due_at else None,
        revision=current + 1,
    )
    try:
        if row:
            updated = db.execute(
                update(Triage).where(Triage.signal_id == signal_id, Triage.revision == current).values(**values)
            )
            if updated.rowcount != 1:
                raise HTTPException(409, "Concurrent inbox edit")
        else:
            db.add(Triage(signal_id=signal_id, **values))
            db.flush()
        event = Event(
            signal_id=signal_id,
            actor_id=principal.user_id,
            request_key=payload.idempotency_key,
            request_digest=fingerprint,
            evidence_revision_id=UUID(signal["revision_id"]),
            **values,
        )
        db.add(event)
        db.commit()
    except IntegrityError:
        db.rollback()
        previous = db.scalar(key)
        if previous:
            return replay(previous)
        raise HTTPException(409, "Concurrent inbox edit") from None
    return inbox_row(signal, event)
