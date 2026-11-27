"""Consent-bound transfers of legacy material into a team workspace."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid


class MigrationGrant(Base):
    __tablename__ = "commercial_migration_grants"
    __table_args__ = (UniqueConstraint("space_id", "active_key", name="uq_cm_migration_consent"),)
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("decision_knowledge_spaces.id"), nullable=False)
    owner_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(32))
    source_id: Mapped[UUID] = mapped_column(Uuid())
    purpose: Mapped[str] = mapped_column(String(64))
    source_digest: Mapped[str] = mapped_column(String(64))
    active_key: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MigrationManifest(Base):
    __tablename__ = "commercial_migration_manifests"
    __table_args__ = (UniqueConstraint("space_id", "idempotency_key", name="uq_cm_migration_request"),)
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("decision_knowledge_spaces.id"))
    actor_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"))
    purpose: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    snapshot_digest: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MigrationItem(Base):
    __tablename__ = "commercial_migration_items"
    __table_args__ = (UniqueConstraint("active_grant_id", name="uq_cm_migration_live_import"),)
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    manifest_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("commercial_migration_manifests.id"))
    grant_id: Mapped[UUID | None] = mapped_column(Uuid(), ForeignKey("commercial_migration_grants.id"))
    active_grant_id: Mapped[UUID | None] = mapped_column(Uuid(), ForeignKey("commercial_migration_grants.id"))
    source_kind: Mapped[str] = mapped_column(String(32))
    source_id: Mapped[UUID] = mapped_column(Uuid())
    source_digest: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32))
    snapshot: Mapped[dict | None] = mapped_column(JSON)
