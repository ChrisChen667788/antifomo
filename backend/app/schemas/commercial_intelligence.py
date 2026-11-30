from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

class SourceConfig(Strict):
    name: str = Field(min_length=1, max_length=120)
    entry_url: str = Field(min_length=1, max_length=2000)
    kind: Literal['industry','company','policy','procurement']
    parser_key: Literal['html','rss','ccgp','ggzy','gov_policy','hebut','tibet_nr','shenzhen_hsa'] = 'html'
    approved_domains: list[str] = Field(min_length=1, max_length=10)
    authorization_ref: str = Field(min_length=1, max_length=500)
    readable_scope: Literal["body_only","body_and_attachments"] = "body_only"
    collection_method: Literal["registered_http","authorized_import","both"] = "both"
    origin_mode: Literal["registered_column", "known_link", "member_submission", "authorized_push"] = "registered_column"
    audience: Literal['space','owner'] = 'space'
    status: Literal['draft','active','paused'] = 'draft'
    max_pages: int = Field(default=1, ge=1, le=5)
    max_items: int = Field(default=10, ge=1, le=30)
    max_bytes: int = Field(default=131072, ge=1024, le=262144)
    interval_minutes: int = Field(default=60, ge=5, le=10080)
    column_name: str = Field(default="", max_length=180)
    path_prefixes: list[str] = Field(default_factory=list, max_length=24)
    operator_id: UUID | None = None

    @field_validator("path_prefixes")
    @classmethod
    def column_paths(cls, values):
        import re
        paths = set()
        for value in values:
            path = value.strip()
            if not re.fullmatch(r"/[\w./~-]{0,400}", path) or "//" in path or any(v in {".", ".."} for v in path.split("/")):
                raise ValueError("Each column path must be an absolute path without traversal or a query.")
            paths.add(path.rstrip("/") or "/")
        return sorted(paths)

    @field_validator('approved_domains')
    @classmethod
    def domains(cls, values):
        result = []
        for value in values:
            host = value.lower().rstrip('.').encode('idna').decode('ascii')
            if not host or any(c in host for c in '/:@*?#') or '.' not in host:
                raise ValueError('Explicit DNS hostnames required.')
            result.append(host)
        return sorted(set(result))

class SourceCreate(SourceConfig):
    space_id: UUID
    idempotency_key: str = Field(min_length=1, max_length=120)

class SourceUpdate(SourceConfig):
    expected_revision: int = Field(ge=1)
    access_revoked: bool = False

class FetchRequest(Strict):
    idempotency_key: str = Field(min_length=1, max_length=120)
    watchlist_id: UUID | None = None

class ManualImport(Strict):
    idempotency_key: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=2000)
    title: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=262144)
    native_id: str | None = Field(default=None, max_length=300)
    published_at: datetime | None = None
    authorization_ref: str = Field(min_length=1, max_length=500)
    @field_validator('published_at')
    @classmethod
    def timezone_required(cls, value):
        if value is not None and value.tzinfo is None:
            raise ValueError('Publication timestamp requires timezone.')
        return value

class WatchlistCreate(Strict):
    space_id: UUID
    idempotency_key: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=120)
    source_ids: list[UUID] = Field(min_length=1, max_length=30)
    keywords: list[str] = Field(default_factory=list, max_length=30)
    enabled: bool = True
    @field_validator('keywords')
    @classmethod
    def terms(cls, values):
        if any(not v.strip() or len(v) > 100 for v in values):
            raise ValueError('Keywords must be 1–100 characters.')
        return sorted(set(v.strip() for v in values))

class WatchlistUpdate(Strict):
    expected_revision: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=120)
    source_ids: list[UUID] = Field(min_length=1, max_length=30)
    keywords: list[str] = Field(default_factory=list, max_length=30)
    enabled: bool
    _terms = field_validator('keywords')(WatchlistCreate.terms.__func__)

class SignalFeedbackCreate(Strict):
    revision_id: UUID
    outcome: Literal['useful','duplicate','not_relevant','expired','research_only','handoff','needs_evidence']
    target_user_id: UUID | None = None
    reason: str = Field(min_length=1,max_length=1000)
