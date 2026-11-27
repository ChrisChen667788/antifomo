"""Persistent execution records for opt-in commercial workflows.

These tables do not migrate or replace legacy ResearchJob records. Business
queue state lives on CommercialRun; LangGraph checkpoints are technical state.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid


class CommercialRun(Base):
    __tablename__ = "commercial_runs"
    __table_args__ = (
        UniqueConstraint("space_id", "idempotency_key", name="uq_commercial_run_idempotency"),
        UniqueConstraint("task_envelope_id", name="uq_commercial_run_envelope"),
        CheckConstraint("status IN ('queued','running','succeeded','failed','cancelled','reconcile_required')", name="commercial_run_status"),
        CheckConstraint("budget_minor_units >= 0 AND spent_minor_units >= 0 AND reserved_minor_units >= 0", name="commercial_run_budget"),
        CheckConstraint("max_tool_calls >= 0 AND tool_calls_used >= 0 AND fence >= 0 AND revision > 0", name="commercial_run_counters"),
        Index("idx_commercial_runs_queue", "status", "lease_expires_at"),
        Index("idx_commercial_runs_space_created", "space_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("decision_knowledge_spaces.id", ondelete="RESTRICT"), nullable=False)
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    task_envelope_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("task_envelopes.task_id", ondelete="RESTRICT"), nullable=False)
    envelope_epoch: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    workflow_key: Mapped[str] = mapped_column(String(100), nullable=False)
    stages_payload: Mapped[list] = mapped_column(JSON, nullable=False)
    input_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="queued")
    worker_id: Mapped[str | None] = mapped_column(String(120))
    fence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    budget_minor_units: Mapped[int] = mapped_column(Integer, nullable=False)
    spent_minor_units: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reserved_minor_units: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_tool_calls: Mapped[int] = mapped_column(Integer, nullable=False)
    tool_calls_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    output_payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_digest: Mapped[str | None] = mapped_column(String(64))
    error_code: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CommercialStageCheckpoint(Base):
    __tablename__ = "commercial_stage_checkpoints"
    __table_args__ = (
        UniqueConstraint("run_id", "stage_key", name="uq_commercial_stage_key"),
        CheckConstraint("status IN ('running','completed','failed')", name="commercial_stage_status"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("commercial_runs.id", ondelete="CASCADE"), nullable=False)
    stage_key: Mapped[str] = mapped_column(String(100), nullable=False)
    stage_version: Mapped[str] = mapped_column(String(40), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    fence: Mapped[int] = mapped_column(Integer, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    input_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    output_payload: Mapped[dict | None] = mapped_column(JSON)
    output_digest: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CommercialToolCall(Base):
    __tablename__ = "commercial_tool_calls"
    __table_args__ = (
        UniqueConstraint("run_id", "stage_key", "idempotency_key", name="uq_commercial_tool_idempotency"),
        CheckConstraint("status IN ('reserved','succeeded','failed','unknown')", name="commercial_tool_status"),
        CheckConstraint("cost_ceiling >= 0 AND actual_cost >= 0 AND actual_cost <= cost_ceiling", name="commercial_tool_cost"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("commercial_runs.id", ondelete="CASCADE"), nullable=False)
    stage_key: Mapped[str] = mapped_column(String(100), nullable=False)
    tool_key: Mapped[str] = mapped_column(String(100), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    fence: Mapped[int] = mapped_column(Integer, nullable=False)
    effect: Mapped[str] = mapped_column(String(20), nullable=False, default="read")
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    cost_ceiling: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_cost: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_payload: Mapped[dict | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(100))
    reconciliation_payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CommercialGraphCheckpoint(Base):
    __tablename__ = "commercial_graph_checkpoints"
    __table_args__ = (UniqueConstraint("run_id", "fence", "checkpoint_id", name="uq_commercial_graph_checkpoint"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("commercial_runs.id", ondelete="CASCADE"), nullable=False)
    fence: Mapped[int] = mapped_column(Integer, nullable=False)
    checkpoint_id: Mapped[str] = mapped_column(String(100), nullable=False)
    parent_checkpoint_id: Mapped[str | None] = mapped_column(String(100))
    checkpoint_json: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CommercialGraphWrite(Base):
    __tablename__ = "commercial_graph_writes"
    __table_args__ = (UniqueConstraint("run_id", "fence", "checkpoint_id", "task_id", "write_index", name="uq_commercial_graph_write"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("commercial_runs.id", ondelete="CASCADE"), nullable=False)
    fence: Mapped[int] = mapped_column(Integer, nullable=False)
    checkpoint_id: Mapped[str] = mapped_column(String(100), nullable=False)
    task_id: Mapped[str] = mapped_column(String(100), nullable=False)
    write_index: Mapped[int] = mapped_column(Integer, nullable=False)
    channel: Mapped[str] = mapped_column(String(160), nullable=False)
    value_json: Mapped[str] = mapped_column(Text, nullable=False)
