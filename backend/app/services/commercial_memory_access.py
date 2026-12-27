"""Bounded, request-local reads for approved commercial experience.

A new pass after provider I/O rechecks the original IDs and digests, never a
previous authorization result. No ACL result is stored on the service/session.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from copy import copy
from dataclasses import dataclass
from datetime import UTC, datetime
import os
import re
import unicodedata
from typing import TYPE_CHECKING
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Bundle, Session

from app.models.collector_evidence_entities import CollectorDocumentRevision as Document
from app.models.commercial_intelligence import (
    CommercialEvidenceScope as EvidenceScope,
    IntelligenceSignal as Signal,
    IntelligenceSignalRevision as Edition,
    SourceRegistration as Source,
)
from app.models.commercial_memory_entities import CommercialMemoryRecord
from app.schemas.commercial_memory import MemoryScope, MemorySourceRef
from app.services.commercial_identity import Principal, require_role
from app.services.commercial_experience_rank import _NOISE, concepts, terms

if TYPE_CHECKING:
    from app.services.commercial_memory import CommercialMemoryService

_BATCH = 200
_STAGES = frozenset(("lead", "discovery", "qualified", "solution", "proposal", "won"))
_STAGE_HEADER = re.compile(r"^适用情形：[^\S\n]*【仅限阶段=([a-z]+)】", re.M)
# ASCII and ordinary CJK are stable under NFKC + case folding (punctuation
# below can only normalize to separators). Err on the side of full eligibility
# for everything else, including full-width Latin letters, ligatures and emoji.
_UNCERTAIN = "[^\t\r\n -~㐀-鿿，。！？；、：（）「」“”‘’【】《》]"


def _in_stage(record, stage):
    """A signed, explicit restriction on a procedure. Never infer it from role or prose."""
    if (stage is None or record.kind != "procedure"
            or not record.content.lstrip().startswith("适用岗位：")):
        return True
    markers = _STAGE_HEADER.findall(record.content)
    return len(markers) != 1 or markers[0] not in _STAGES or markers[0] == stage


def _necessary_word(query):
    """A plain one-term search has a constant IDF contribution across all hits.

    The ranker drops every non-overlapping card before forming features. Do
    not do this for domain concepts, noise, or multi-word queries where corpus
    size can change the order. Provider and semantic search always opt out.
    """
    normalized = unicodedata.normalize("NFKC", query).casefold().strip()
    words = terms(normalized)
    if len(words) == 1 and not words.intersection(_NOISE) and not concepts(normalized):
        return next(iter(words))
    return None


def _contains_word(column, dialect, word):
    # A substring is a necessary condition, not a match. Token boundaries,
    # authorization and exact ranking remain the responsibility of the usual path.
    if dialect == "postgresql":
        content = column.collate("C")
        return or_(func.strpos(func.lower(content), word) > 0, content.op("~")(_UNCERTAIN))
    if dialect == "sqlite":
        return or_(func.instr(func.lower(column), word) > 0, column.op("GLOB")("*" + _UNCERTAIN + "*"))
    return None


def readable_evidence(db: Session, space_id: UUID, project_id: UUID | None,
                      principal: Principal, refs: Iterable[MemorySourceRef]) -> set[MemorySourceRef]:
    """Current, readable revisions only. Shared by proposal, promotion and recall."""
    from app.services.commercial_business import _opportunity
    from app.services.commercial_intelligence import require_revision_url

    by_id: dict[UUID, set[MemorySourceRef]] = {}
    decisions = set()
    for ref in refs:
        if project_id and ref.resource_type == "review" and ref.resource_id.startswith("demand:"):
            decisions.add(ref)
        if ref.resource_type == "evidence":
            try:
                by_id.setdefault(UUID(ref.resource_id), set()).add(ref)
            except (ValueError, AttributeError, TypeError):
                continue
    if not by_id and not decisions:
        return set()
    try:
        require_role(db, space_id, principal)
        project = _opportunity(db, principal, project_id) if project_id is not None else None
        if project is not None and project.space_id != space_id:
            return set()
    except HTTPException:
        return set()

    stmt = (
        select(Document.id, Document.normalized_sha256, Signal.version,
               Bundle("source", Source.owner_id, Source.config), Edition.payload["url"].as_string())
        .select_from(Document)
        .join(EvidenceScope, EvidenceScope.source_item_id == Document.source_item_id)
        .join(Source, Source.id == EvidenceScope.source_id)
        .join(Signal, and_(Signal.source_item_id == Document.source_item_id,
                           Signal.source_id == Source.id, Signal.current_revision_id == Document.id))
        .join(Edition, and_(Edition.signal_id == Signal.id, Edition.revision_id == Document.id,
                            Edition.version == Signal.version))
        .where(EvidenceScope.space_id == space_id, Source.space_id == space_id,
               Signal.space_id == space_id, Source.access_revoked.is_(False))
        .execution_options(populate_existing=True)
    )
    if project is not None:
        stmt = stmt.where(Signal.id == project.signal_id)

    visible = set()
    if decisions:
        from app.services.commercial_demand_check import eligible_ref
        visible.update(ref for ref in decisions if eligible_ref(db, principal, space_id, project_id, ref))
    ids = list(by_id)
    for start in range(0, len(ids), _BATCH):
        for key, digest, version, source, url in db.execute(stmt.where(Document.id.in_(ids[start:start + _BATCH]))):
            audience = source.config.get("audience") if isinstance(source.config, dict) else None
            if audience != "space" and not (audience == "owner" and source.owner_id == principal.user_id):
                continue
            try:
                require_revision_url(source, url)
            except (KeyError, ValueError, TypeError, AttributeError):
                continue  # a malformed current source grant cannot authorize its own revisions
            except HTTPException as exc:
                if exc.status_code in (403, 404):
                    continue
                raise
            visible.update(ref for ref in by_id[key] if ref.revision == version and ref.content_digest == digest)
    return visible


def _source_refs(rows: list[CommercialMemoryRecord]) -> set[MemorySourceRef]:
    refs = set()
    for record in rows:
        try:
            refs.update(MemorySourceRef.model_validate(ref) for ref in record.source_refs)
        except (ValueError, TypeError):
            continue  # _approved rejects the whole malformed card even if some refs were valid
    return refs


def _review_ids(rows: list[CommercialMemoryRecord]) -> list[UUID]:
    ids = []
    for record in rows:
        try:
            ids.append(UUID(record.review_ref or ""))
        except (ValueError, AttributeError, TypeError):
            continue  # invalid reference cannot resolve to a proof
    return ids


def checked_batches(service: CommercialMemoryService, db: Session, scope: MemoryScope,
                    principal: Principal, cursor, *, reviews: bool = False,
                    original: Mapping[UUID, str] | None = None, stage: str | None = None):
    """Read once per request/pass. Consume each batch before advancing the cursor."""
    from app.services.commercial_intelligence import source_guard
    from app.services.commercial_memory_bridge import CommercialMemoryRuntime

    # Only the built-in conjunctive evidence guard may be decomposed. Preserve the
    # exact per-card contract for arbitrary callers' injected guards.
    check = copy(service)
    if service.source_guard is source_guard:
        access: dict[MemorySourceRef, bool] = {}

        def checked_sources(session, actor, partition, refs):
            return (session is db and actor == principal and partition == scope
                    and bool(refs) and all(access.get(ref, False) for ref in refs))

        check.source_guard = checked_sources

    review = service.review_guard
    runtime = getattr(review, "__self__", None)
    bulk = (reviews and type(runtime) is CommercialMemoryRuntime
            and getattr(review, "__func__", None) is CommercialMemoryRuntime.review_guard)

    for batch in cursor.partitions(_BATCH):
        rows = [r for r in batch if (original is None or original.get(r.id) == r.content_digest)
                and _in_stage(r, stage)]
        if service.source_guard is source_guard:
            pending = _source_refs(rows) - access.keys()
            if pending:
                visible = readable_evidence(db, scope.space_id, scope.project_id, principal, pending)
                access.update((ref, ref in visible) for ref in pending)
        if bulk:
            proofs = runtime.review_rows(db, _review_ids(rows))

            def checked_review(session, actor, row, ref, digest, revision, _proofs=proofs):
                return runtime.check_review(session, actor, row, ref, digest, revision, _proofs.get(UUID(ref)))

            check.review_guard = checked_review
        yield check, rows


@dataclass
class ApprovalScan:
    """Request-local pagination marker. Holds no records or access grants."""
    multiple_pages: bool = False
    word: str | None = None
    stage: str | None = None
    narrowed: bool = False

    @classmethod
    def local(cls, query, stage):
        if os.getenv("ANTIFOMO_MEMORY_FULL_SCAN") == "1":
            return cls()
        return cls(word=_necessary_word(query), stage=stage if stage in _STAGES else None)

    @property
    def requires_recheck(self):
        # A large ledger can become a single page after narrowing. Revalidate
        # displayed rows even in that case, including changes made during rank.
        return self.multiple_pages or self.narrowed or self.stage is not None

    def revalidate(self, service, db, scope, principal, destinations, audiences, displayed):
        if not self.requires_recheck or not displayed:
            return displayed
        versions = {r.id: (r.revision, r.content_digest) for r in displayed}
        service._authorize(db, scope, principal)
        current = {
            r.id: r for r in approved_records(
                service, db, scope, principal, destinations, audiences,
                {key: value[1] for key, value in versions.items()},
            ) if r.revision == versions[r.id][0]
        }
        # Preserve rank and never fill a withdrawn slot with an unchecked result.
        return [current[key] for key in versions if key in current]


def approved_records(service: CommercialMemoryService, db: Session, scope: MemoryScope,
                     principal: Principal, destinations: set[str], audiences: set[str],
                     original: Mapping[UUID, str] | None = None, *,
                     scan: ApprovalScan | None = None) -> Iterator[CommercialMemoryRecord]:
    """Called immediately after service._authorize, once per authorization pass."""
    record = CommercialMemoryRecord
    stmt = select(record).where(
        record.space_id == scope.space_id, record.project_id == scope.project_id,
        record.status == "approved", record.revoked_at.is_(None),
        or_(record.expires_at.is_(None), record.expires_at > datetime.now(UTC)),
        record.destination.in_(destinations), record.audience.in_(audiences),
        or_(record.audience == "project", record.owner_user_id == principal.user_id),
    ).order_by(record.approved_at.desc(), record.id).execution_options(populate_existing=True, yield_per=_BATCH)

    if original is not None and len(original) <= 50:
        stmt = stmt.where(record.id.in_(original.keys()))
    if scan is not None and scan.word is not None and original is None:
        predicate = _contains_word(record.content, db.get_bind().dialect.name, scan.word)
        if predicate is not None:
            # Probing just beyond a small scope is cheaper than running a
            # second full proof round for one or two cards. Project IDs only.
            probe = (stmt.with_only_columns(record.id).order_by(None)
                     .offset(min(32, _BATCH)).limit(1).prefix_with("/* candidate-size */"))
            if db.execute(probe).first() is not None:
                stmt = stmt.where(predicate)
                scan.narrowed = True
    batches = 0
    with db.scalars(stmt) as cursor:
        for check, rows in checked_batches(service, db, scope, principal, cursor, reviews=True,
                                           original=original, stage=scan.stage if scan else None):
            batches += 1
            for row in rows:
                if check._approved(db, scope, principal, row):
                    yield row
    # The last source page may be entirely served by an earlier page's source map.
    # Recheck the active session and membership even when no more source SQL ran.
    if scan is not None and batches > 1:
        scan.multiple_pages = True
    if batches > 1 or original is not None or (scan is not None and scan.requires_recheck):
        service._authorize(db, scope, principal)
