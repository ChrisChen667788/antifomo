"""Application-owned experience ledger; provider stores are optional projections."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid


class CommercialMemoryRecord(Base):
    __tablename__ = "commercial_memory_records"
    __table_args__ = (
        UniqueConstraint("space_id", "owner_user_id", "idempotency_key", name="uq_commercial_memory_request"),
        Index("idx_commercial_memory_scope", "space_id", "project_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    space_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("decision_knowledge_spaces.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    audience: Mapped[str] = mapped_column(String(20), nullable=False)
    destination: Mapped[str] = mapped_column(String(20), nullable=False, default="local")
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_refs: Mapped[list] = mapped_column(JSON, nullable=False)
    content_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="candidate")
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True)
    review_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    approved_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revocation_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CommercialMemoryReceipt(Base):
    __tablename__ = "commercial_memory_receipts"
    __table_args__ = (UniqueConstraint("memory_id", name="uq_commercial_memory_projection"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    memory_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("commercial_memory_records.id", ondelete="CASCADE"), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    binding_key: Mapped[str] = mapped_column(String(128), nullable=False)
    operation_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    remote_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    last_error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    reconciler_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True)
    reconciliation_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class CommercialMemoryFeedback(Base):
    __tablename__ = "commercial_memory_feedback"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    memory_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("commercial_memory_records.id", ondelete="CASCADE"), nullable=False)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False)
    outcome: Mapped[str] = mapped_column(String(30), nullable=False)
    task_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CommercialSkillEvent(Base):
    """Immutable field receipts and separate vote streams. No source content."""

    __tablename__ = "commercial_skill_events"
    __table_args__ = (
        UniqueConstraint("stream", "position", name="uq_skill_event_position"),
        Index("ix_skill_event_project", "space_id", "project_id", "memory_id"),
        Index("ix_skill_event_target", "record_id", "position"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    space_id: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("decision_knowledge_spaces.id"))
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("commercial_opportunities.id"))
    memory_id: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("commercial_memory_records.id"))
    card_revision: Mapped[int] = mapped_column(Integer)
    content_digest: Mapped[str] = mapped_column(String(64))
    actor_id: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("users.id"))
    task_ref: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(24))
    stream: Mapped[str] = mapped_column(String(64))
    position: Mapped[int] = mapped_column(Integer)
    previous: Mapped[uuid.UUID | None] = mapped_column(Uuid())
    record_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(), ForeignKey("commercial_work_records.id"))
    details: Mapped[dict] = mapped_column(JSON)
    request_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommercialConnectorEvent(Base):
    """Append-only operational data. No provider payloads, remote IDs or queries."""
    __tablename__ = "commercial_connector_events"
    __table_args__ = (
        UniqueConstraint("request_id", "provider", "binding_hash", "attempt", name="uq_connector_probe"),
        Index("ix_connector_event_scope", "space_id", "project_id", "provider", "started_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid())
    space_id: Mapped[uuid.UUID] = mapped_column(Uuid())
    project_id: Mapped[uuid.UUID | None] = mapped_column(Uuid())
    provider: Mapped[str] = mapped_column(String(16))
    binding_hash: Mapped[str] = mapped_column(String(64))
    operation: Mapped[str] = mapped_column(String(16))
    attempt: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    metrics: Mapped[dict] = mapped_column(JSON)
