"""No prompts, excerpts, account credentials, or model-generated text."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid


class InferenceHost(Base):
    __tablename__ = "commercial_inference_hosts"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    serial: Mapped[int] = mapped_column(Integer)
    state: Mapped[dict] = mapped_column(JSON)


class InferenceJob(Base):
    __tablename__ = "commercial_inference_jobs"
    __table_args__ = (
        Index("idx_inference_queue", "status", "created_at"),
        UniqueConstraint(
            "actor_id", "project_id", "request_key", name="uq_inference_job_request"
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(Uuid())
    project_id: Mapped[UUID] = mapped_column(Uuid())
    request_key: Mapped[str] = mapped_column(String(64))
    model_key: Mapped[str] = mapped_column(String(64))
    basis: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    manifest: Mapped[dict] = mapped_column(JSON)
    metrics: Mapped[dict] = mapped_column(JSON)
