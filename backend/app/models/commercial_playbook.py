from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid


class PlaybookRevision(Base):
    __tablename__ = "commercial_playbook_revisions"
    __table_args__ = (
        UniqueConstraint("opportunity_id", "revision", name="uq_playbook_revision"),
        UniqueConstraint("opportunity_id", "actor_id", "request_key", name="uq_playbook_save"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    opportunity_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("commercial_opportunities.id"))
    migration_item_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("commercial_migration_items.id"))
    actor_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"))
    request_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ActionAssignment(Base):
    __tablename__ = "commercial_action_assignments"
    __table_args__ = (UniqueConstraint("opportunity_id", "origin_key", name="uq_assignment_origin"),)
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    opportunity_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("commercial_opportunities.id"))
    playbook_id: Mapped[UUID | None] = mapped_column(Uuid(), ForeignKey("commercial_playbook_revisions.id"))
    origin_key: Mapped[str] = mapped_column(String(180))
    title: Mapped[str] = mapped_column(String(400))
    owner_id: Mapped[UUID | None] = mapped_column(Uuid(), ForeignKey("users.id"))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int] = mapped_column(Integer)
    in_focus: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(String(25))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AssignmentEvent(Base):
    __tablename__ = "commercial_assignment_events"
    __table_args__ = (
        UniqueConstraint("assignment_id", "revision", name="uq_assignment_event_revision"),
        UniqueConstraint("opportunity_id", "actor_id", "request_key", name="uq_assignment_request"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    assignment_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("commercial_action_assignments.id"))
    opportunity_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("commercial_opportunities.id"))
    revision: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(25))
    reason: Mapped[str] = mapped_column(String(1000))
    request_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
