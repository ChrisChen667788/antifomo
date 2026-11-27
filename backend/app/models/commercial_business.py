from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid


class CommercialAccount(Base):
    __tablename__ = 'commercial_accounts'
    __table_args__ = (UniqueConstraint('space_id', 'identity_key', name='uq_cm_account_identity'), UniqueConstraint('space_id', 'idempotency_key', name='uq_cm_account_request'))
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('decision_knowledge_spaces.id'), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    identity_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    identifier_scheme: Mapped[str | None] = mapped_column(String(40), nullable=True)
    identifier_value: Mapped[str | None] = mapped_column(String(240), nullable=True)
    parent_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_accounts.id'), nullable=True)
    merged_into_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_accounts.id'), nullable=True)
    owner_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    signal_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    aliases: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommercialAccountMerge(Base):
    __tablename__ = 'commercial_account_merges'
    __table_args__ = (UniqueConstraint('source_id', 'idempotency_key', name='uq_cm_account_merge_key'),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    source_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_accounts.id'), nullable=False)
    target_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_accounts.id'), nullable=False)
    source_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    undo_actor_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=True)
    undo_reason: Mapped[str] = mapped_column(Text, nullable=False, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommercialOpportunity(Base):
    __tablename__ = 'commercial_opportunities'
    __table_args__ = (UniqueConstraint('space_id', 'signal_id', 'account_id', name='uq_cm_opp_source'), UniqueConstraint('space_id', 'idempotency_key', name='uq_cm_opp_key'))
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('decision_knowledge_spaces.id'), nullable=False, index=True)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_accounts.id'), nullable=False)
    # Signal scope is verified by the source service; no implicit legacy-item join.
    signal_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    owner_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=False)
    stage: Mapped[str] = mapped_column(String(30), nullable=False, default='lead')
    next_action: Mapped[str] = mapped_column(Text, nullable=False)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommercialStageEvent(Base):
    __tablename__ = 'commercial_stage_events'
    __table_args__ = (UniqueConstraint('opportunity_id', 'idempotency_key', name='uq_cm_stage_key'),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    opportunity_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_opportunities.id'), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    from_stage: Mapped[str] = mapped_column(String(30), nullable=False)
    to_stage: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    action_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommercialAction(Base):
    __tablename__ = 'commercial_actions'
    __table_args__ = (UniqueConstraint('opportunity_id', 'opportunity_revision', name='uq_cm_action_revision'),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    opportunity_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_opportunities.id'), nullable=False)
    opportunity_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    owner_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommercialAssessment(Base):
    __tablename__ = 'commercial_assessments'
    __table_args__ = (UniqueConstraint('opportunity_id', 'idempotency_key', name='uq_cm_assessment_key'),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    opportunity_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_opportunities.id'), nullable=False)
    opportunity_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=False)
    input_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    result_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    profile_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    policy_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommercialProcurementDeadline(Base):
    __tablename__ = 'commercial_procurement_deadlines'
    __table_args__ = (UniqueConstraint('opportunity_id', 'idempotency_key', name='uq_cm_deadline_key'),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    opportunity_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_opportunities.id'), nullable=False)
    notice_signal_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    evidence: Mapped[dict] = mapped_column(JSON, nullable=False)
    replaces_deadline_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_procurement_deadlines.id'), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default='active')
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
