"""R3 workspace configuration and revision-bound review metadata.

KnowledgeSpace and KnowledgeReviewThread remain the permission/review owners.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid


class OrganizationProfile(Base):
    __tablename__ = "commercial_organization_profiles"
    space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("decision_knowledge_spaces.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class OrganizationProfileRevision(Base):
    __tablename__ = "commercial_profile_revisions"
    __table_args__ = (UniqueConstraint("space_id", "revision", name="uq_cm_profile_revision"), UniqueConstraint("space_id", "idempotency_key", name="uq_cm_profile_key"))
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("decision_knowledge_spaces.id"), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommercialDraft(Base):
    __tablename__ = "commercial_drafts"
    __table_args__ = (UniqueConstraint("space_id", "idempotency_key", name="uq_cm_draft_key"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("decision_knowledge_spaces.id"), nullable=False, index=True)
    owner_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    kind: Mapped[str] = mapped_column(String(50), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    content: Mapped[dict] = mapped_column(JSON, nullable=False)
    content_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommercialDraftRevision(Base):
    __tablename__ = "commercial_draft_revisions"
    __table_args__ = (UniqueConstraint("draft_id", "revision", name="uq_cm_draft_revision"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    draft_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("commercial_drafts.id"), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[dict] = mapped_column(JSON, nullable=False)
    content_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommercialReviewBinding(Base):
    __tablename__ = "commercial_review_bindings"
    __table_args__ = (UniqueConstraint("draft_id", "draft_revision", "purpose", name="uq_cm_review_target"),)
    review_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("decision_review_threads.id"), primary_key=True)
    draft_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("commercial_drafts.id"), nullable=False)
    draft_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    content_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[str] = mapped_column(String(30), nullable=False)
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
