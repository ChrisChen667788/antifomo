"""Shared public-provider quota, without request text, documents or credentials."""

from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ProviderLease(Base):
    __tablename__ = "commercial_provider_leases"
    provider: Mapped[str] = mapped_column(String(40), primary_key=True)
    generation: Mapped[str] = mapped_column(String(36))
    scope_hash: Mapped[str] = mapped_column(String(64))
    holder_hash: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(16))
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
