"""The cache is disposable. Only server-rendered PDF bytes live in the job table."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import CompatibleUuid as Uuid


class PdfJob(Base):
    __tablename__ = "commercial_pdf_jobs"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    state: Mapped[str] = mapped_column(String(16))
    seat: Mapped[int | None] = mapped_column(Integer, unique=True)
    worker: Mapped[int | None] = mapped_column(Integer, unique=True)
    attempt: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(64))
    queued: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    result: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)


class PdfTicket(Base):
    __tablename__ = "commercial_pdf_tickets"
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    job_key: Mapped[str] = mapped_column(String(64), index=True)
    actor_id: Mapped[UUID] = mapped_column(Uuid())
    session_id: Mapped[UUID] = mapped_column(Uuid())
    project_id: Mapped[UUID] = mapped_column(Uuid())
    pack_id: Mapped[UUID] = mapped_column(Uuid())
    revision: Mapped[int] = mapped_column(Integer)
    document: Mapped[str] = mapped_column(String(20))
    content_digest: Mapped[str] = mapped_column(String(64))
    final: Mapped[str | None] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(String(64))
