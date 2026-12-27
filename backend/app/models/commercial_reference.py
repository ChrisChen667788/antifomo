"""Append-only shadow mappings. The reference cannot grant access to a source."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid


class CommercialReference(Base):
    __tablename__ = "commercial_reference_mappings"
    __table_args__ = (
        UniqueConstraint(
            "space_id",
            "project_id",
            "basis",
            "legacy_key",
            name="uq_commercial_ref_legacy",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    space_id: Mapped[UUID] = mapped_column(
        Uuid(), ForeignKey("decision_knowledge_spaces.id")
    )
    project_id: Mapped[UUID] = mapped_column(
        Uuid(), ForeignKey("commercial_opportunities.id")
    )
    basis: Mapped[str] = mapped_column(String(64))
    legacy_key: Mapped[str] = mapped_column(String(64))
    document_digest: Mapped[str] = mapped_column(String(64))
    text_digest: Mapped[str] = mapped_column(String(64))
    locator_digest: Mapped[str] = mapped_column(String(64))
    batch_id: Mapped[str] = mapped_column(String(64))
    actor_id: Mapped[UUID] = mapped_column(Uuid())
    revision: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
