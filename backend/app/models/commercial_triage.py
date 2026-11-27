from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid


class CommercialSignalTriage(Base):
    __tablename__ = "commercial_signal_triage"
    signal_id: Mapped[UUID] = mapped_column(
        Uuid(), ForeignKey("commercial_intelligence_signals.id"), primary_key=True
    )
    owner_id: Mapped[UUID | None] = mapped_column(Uuid(), ForeignKey("users.id"))
    opportunity_id: Mapped[UUID | None] = mapped_column(Uuid(), ForeignKey("commercial_opportunities.id"))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)


class CommercialSignalTriageEvent(Base):
    __tablename__ = "commercial_signal_triage_events"
    __table_args__ = (
        UniqueConstraint("signal_id", "actor_id", "request_key", name="uq_triage_event_key"),
        UniqueConstraint("signal_id", "revision", name="uq_triage_event_revision"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    signal_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("commercial_signal_triage.signal_id"))
    actor_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"))
    evidence_revision_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("collector_document_revisions.id"))
    revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32))
    owner_id: Mapped[UUID | None] = mapped_column(Uuid(), ForeignKey("users.id"))
    opportunity_id: Mapped[UUID | None] = mapped_column(Uuid(), ForeignKey("commercial_opportunities.id"))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(Text)
    request_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
