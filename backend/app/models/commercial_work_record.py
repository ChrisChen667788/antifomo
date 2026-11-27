"""A work record has stable identity and a history of separately attributable revisions."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid


class WorkRecord(Base):
    __tablename__ = "commercial_work_records"
    __table_args__ = (UniqueConstraint("space_id", "kind", "object_key", name="uq_commercial_work_object"),)
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("decision_knowledge_spaces.id"), index=True)
    opportunity_id: Mapped[UUID | None] = mapped_column(
        Uuid(), ForeignKey("commercial_opportunities.id"), index=True
    )
    kind: Mapped[str] = mapped_column(String(42))
    object_key: Mapped[str] = mapped_column(String(160))
    revision: Mapped[int] = mapped_column(Integer)


class WorkRecordRevision(Base):
    __tablename__ = "commercial_work_record_revisions"
    __table_args__ = (
        UniqueConstraint("record_id", "revision", name="uq_commercial_work_revision"),
        UniqueConstraint("record_id", "actor_id", "request_key", name="uq_commercial_work_request"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    record_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("commercial_work_records.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"))
    request_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
