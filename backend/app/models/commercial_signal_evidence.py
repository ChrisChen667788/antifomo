from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import DateTime, ForeignKey, Integer, JSON, LargeBinary, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid


class SignalAttachmentRevision(Base):
    __tablename__ = "commercial_signal_attachment_revisions"
    __table_args__ = (UniqueConstraint("signal_id", "url_key", "version", name="uq_cm_attachment_version"),)
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    signal_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("commercial_intelligence_signals.id"))
    revision_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("collector_document_revisions.id"))
    actor_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"))
    url_key: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer())
    sha256: Mapped[str] = mapped_column(String(64))
    request_digest: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary())
    details: Mapped[dict] = mapped_column(JSON())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SignalDuplicateDecision(Base):
    __tablename__ = "commercial_signal_duplicate_decisions"
    __table_args__ = (UniqueConstraint("left_id", "right_id", "version", name="uq_cm_signal_pair_version"),)
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("decision_knowledge_spaces.id"))
    left_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("commercial_intelligence_signals.id"))
    right_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("commercial_intelligence_signals.id"))
    actor_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"))
    version: Mapped[int] = mapped_column(Integer())
    decision: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
