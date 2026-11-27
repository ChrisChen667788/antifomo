"""Space-scoped intelligence, reusing Collector raw/revision/span evidence."""
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid

class SourceRegistration(Base):
    __tablename__ = 'commercial_sources'
    __table_args__ = (UniqueConstraint('space_id', 'idempotency_key', name='uq_commercial_source_request'),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('decision_knowledge_spaces.id'), nullable=False)
    owner_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    config: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    access_revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_status: Mapped[str] = mapped_column(String(30), nullable=False, default='never_fetched')
    error_code: Mapped[str | None] = mapped_column(String(100))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class SourceConfigRevision(Base):
    __tablename__ = 'commercial_source_config_revisions'
    __table_args__ = (UniqueConstraint('source_id', 'revision', name='uq_commercial_source_revision'),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    source_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_sources.id'), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=False)
    config: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class CommercialEvidenceScope(Base):
    __tablename__ = 'commercial_evidence_scopes'
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('decision_knowledge_spaces.id'), nullable=False)
    source_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_sources.id'), nullable=False)
    source_item_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('collector_source_items.id'), unique=True, nullable=False)

class IntelligenceEntity(Base):
    __tablename__ = 'commercial_intelligence_entities'
    __table_args__ = (UniqueConstraint('space_id', 'identity_key', name='uq_commercial_entity_identity'),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('decision_knowledge_spaces.id'), nullable=False)
    identity_key: Mapped[str] = mapped_column(String(160), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    identifier_scheme: Mapped[str | None] = mapped_column(String(40))
    identifier_value: Mapped[str | None] = mapped_column(String(100))
    resolution: Mapped[str] = mapped_column(String(20), nullable=False)

class IntelligenceSignal(Base):
    __tablename__ = 'commercial_intelligence_signals'
    __table_args__ = (UniqueConstraint('space_id', 'canonical_key', name='uq_commercial_signal_identity'),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('decision_knowledge_spaces.id'), nullable=False)
    source_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_sources.id'), nullable=False)
    source_item_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('collector_source_items.id'), nullable=False, unique=True)
    canonical_key: Mapped[str] = mapped_column(String(160), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    current_revision_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('collector_document_revisions.id'))
    entity_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_intelligence_entities.id'))
    project_key: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state: Mapped[str] = mapped_column(String(30), nullable=False, default='needs_verification')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class IntelligenceSignalRevision(Base):
    __tablename__ = 'commercial_signal_revisions'
    __table_args__ = (UniqueConstraint('signal_id', 'revision_id', name='uq_commercial_signal_revision'), UniqueConstraint('signal_id', 'version', name='uq_commercial_signal_version'))
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    signal_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_intelligence_signals.id'), nullable=False)
    revision_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('collector_document_revisions.id'), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class IntelligenceWatchlist(Base):
    __tablename__ = 'commercial_watchlists'
    __table_args__ = (UniqueConstraint('space_id', 'idempotency_key', name='uq_commercial_watchlist_request'),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('decision_knowledge_spaces.id'), nullable=False)
    owner_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    source_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    keywords: Mapped[list] = mapped_column(JSON, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

class SourceFetchAttempt(Base):
    __tablename__ = 'commercial_source_fetch_attempts'
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    source_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_sources.id'), nullable=False)
    run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_runs.id'), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(100))
    captured: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class SourceImportReceipt(Base):
    __tablename__ = 'commercial_source_import_receipts'
    __table_args__ = (UniqueConstraint('source_id','idempotency_key',name='uq_commercial_source_import'),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    source_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_sources.id'), nullable=False)
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    signal_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_intelligence_signals.id'), nullable=False)
    revision_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('collector_document_revisions.id'), nullable=False)

class IntelligenceFeedback(Base):
    __tablename__ = 'commercial_intelligence_feedback'
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    signal_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('commercial_intelligence_signals.id'), nullable=False)
    revision_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('collector_document_revisions.id'), nullable=False)
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'), nullable=False)
    target_user_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey('users.id'))
    outcome: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
