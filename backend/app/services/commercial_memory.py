"""Scoped experience ledger with opt-in, injected Memmy/MemOS projections.

Mutations own their transaction. No connector is configured, started or discovered here.
Transport implementations must make a single bounded request, with no write retries.
The source guard must check live permissions AND the pinned revision/digest of every
input. An absent/failed guard denies access. Provider text is never rendered as evidence.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import quote
from uuid import UUID, uuid4, uuid5

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.commercial_memory_entities import CommercialMemoryFeedback, CommercialMemoryReceipt, CommercialMemoryRecord
from app.services.commercial_skill_view import skill_fields, ttl_ms
from app.schemas.commercial_memory import MemoryCandidateCreate, MemoryRecallItem, MemoryRecallResult, MemoryScope, MemorySourceRef
from app.services.commercial_connector import decision as connector_decision
from app.services.commercial_experience_rank import GUIDANCE, rank_experience
from app.services.commercial_experience_terms import current_plan as plan_experience
from app.services.commercial_authority_guard import hold_for_review
from app.services.commercial_experience_guidance import source_guide
from app.services import commercial_experience_match as methods
from app.services import commercial_experience_followup as followup
from app.services import commercial_skill_search as search
from app.services.commercial_skill_view import promise_conflict
from app.services import commercial_connector_health as health
from app.services.commercial_identity import Principal, require_role, utc
from app.services.commercial_memory_access import ApprovalScan, approved_records

@dataclass(frozen=True)
class MemoryReviewProof:
    reviewer_user_id: UUID
    review_ref: str
    content_digest: str
    revision: int


SourceGuard = Callable[[Session, Principal, MemoryScope, Sequence[MemorySourceRef]], bool]
ReviewGuard = Callable[[Session, Principal, CommercialMemoryRecord, str, str, int], bool | MemoryReviewProof]
ProviderGuard = Callable[[Session, Principal, MemoryScope, str, str, CommercialMemoryRecord | None, str | None], bool]
@dataclass(frozen=True)
class MemOSAbsenceProof:
    """An independently authorized inspection of the graph and vector stores for this operation."""
    memory_id: UUID
    binding_key: str
    operation_key: str
    remote_ids: tuple[str, ...]
    graph_evidence_ref: str
    vector_evidence_ref: str
    graph_absent: bool = False
    vector_absent: bool = False
    control_evidence_ref: str = ""
    control_id: str = ""
    control_intact: bool = False

    def checks(self):
        refs = {self.graph_evidence_ref.strip(), self.vector_evidence_ref.strip(), self.control_evidence_ref.strip()}
        return {"graph": bool(self.graph_absent and self.graph_evidence_ref.strip()),
                "vector": bool(self.vector_absent and self.vector_evidence_ref.strip()),
                "control": bool(self.control_intact and self.control_id.strip() and self.control_id not in self.remote_ids
                                and self.control_evidence_ref.strip() and len(refs)==3)}

    def covers(self, receipt: CommercialMemoryReceipt) -> bool:
        return (
            self.memory_id == receipt.memory_id and self.binding_key == receipt.binding_key
            and self.operation_key == receipt.operation_key and set(self.remote_ids) == set(receipt.remote_ids or [])
            and all(self.checks().values())
        )


ReconciliationGuard = Callable[[Session, Principal, MemoryScope, CommercialMemoryReceipt, str, Sequence[str] | None, bool], bool | MemOSAbsenceProof]


def receipt_status(receipt: CommercialMemoryReceipt) -> str:
    if receipt.provider == "memos":
        if receipt.status in {"deleted", "deleted_verified"}:
            # Old writes did not persist whether absence or an upstream ACK produced this state.
            return "delete_unknown"
        if receipt.status == "deleted_control_verified":
            return "deleted"
    return receipt.status


class MemoryBoundaryError(ValueError):
    """Stable, non-sensitive error code suitable for an API conflict response."""


class MemoryTransport(Protocol):
    def __call__(self, method: str, path: str, payload: dict[str, Any]) -> dict[str, Any]: ...


class MemoryProvider(Protocol):
    name: str
    binding_key: str

    def validate_scope(self, scope: MemoryScope) -> None: ...
    def add(self, record: CommercialMemoryRecord, scope: MemoryScope, operation_key: str) -> list[str]: ...
    def search_ids(self, scope: MemoryScope, query: str, limit: int) -> list[str]: ...
    def delete(self, scope: MemoryScope, remote_ids: Sequence[str], operation_key: str) -> bool: ...


def _remote_ids(values: Any) -> list[str]:
    if not isinstance(values, (list, tuple)) or not values or len(values) > 100:
        raise MemoryBoundaryError("invalid_provider_receipt")
    if any(not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", v) for v in values):
        raise MemoryBoundaryError("invalid_provider_receipt")
    return list(dict.fromkeys(values))


def _fingerprint(value: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _digest(record: CommercialMemoryRecord) -> str:
    return _fingerprint({
        "space_id": str(record.space_id), "project_id": str(record.project_id) if record.project_id else None,
        "owner_user_id": str(record.owner_user_id), "audience": record.audience,
        "destination": record.destination, "kind": record.kind, "content": record.content,
        "source_refs": record.source_refs, "revision": record.revision,
        "expires_at": utc(record.expires_at).isoformat() if record.expires_at else None,
    })


class CommercialMemoryService:
    def __init__(self, *, source_guard: SourceGuard | None = None, review_guard: ReviewGuard | None = None,
                 providers: Mapping[str, MemoryProvider] | None = None, provider_guard: ProviderGuard | None = None,
                 reconciliation_guard: ReconciliationGuard | None = None):
        self.source_guard = source_guard
        self.review_guard = review_guard
        self.providers = dict(providers or {})
        self.provider_guard = provider_guard
        self.reconciliation_guard = reconciliation_guard

    @staticmethod
    def _authorize(db: Session, scope: MemoryScope, principal: Principal, role: str = "viewer") -> None:
        if scope.actor_id != principal.user_id:
            raise HTTPException(403, "Memory scope actor does not match authenticated principal.")
        require_role(db, scope.space_id, principal, role)

    def _sources_allowed(self, db: Session, scope: MemoryScope, principal: Principal, record: CommercialMemoryRecord) -> bool:
        try:
            refs = [MemorySourceRef.model_validate(ref) for ref in record.source_refs]
            return bool(refs and self.source_guard and self.source_guard(db, principal, scope, refs))
        except Exception:
            # Unavailable source/ACL services must not turn an old approval into access.
            return False

    def _provider_allowed(self, db: Session, scope: MemoryScope, principal: Principal, provider: str,
                          operation: str, record: CommercialMemoryRecord | None = None, query: str | None = None,
                          stamps: dict | None = None) -> bool:
        try:
            # Reject late results after a stop/resume cycle even if the new permit is open.
            enabled, stamp = connector_decision(db, scope.space_id, provider, operation,
                project_id=scope.project_id, binding_key=self.providers[provider].binding_key)
            if stamps is not None and stamps.setdefault(provider, stamp) != stamp:
                return False
            return bool(enabled and self.provider_guard
                        and self.provider_guard(db, principal, scope, provider, operation, record, query))
        except Exception:
            return False

    @staticmethod
    def _record(db: Session, scope: MemoryScope, memory_id: UUID) -> CommercialMemoryRecord:
        row = db.scalar(select(CommercialMemoryRecord).where(
            CommercialMemoryRecord.id == memory_id, CommercialMemoryRecord.space_id == scope.space_id,
            CommercialMemoryRecord.project_id == scope.project_id,
        ).execution_options(populate_existing=True))
        if row is None or (row.audience == "personal" and row.owner_user_id != scope.actor_id):
            raise HTTPException(404, "Memory record not found.")
        return row

    def _approved(self, db: Session, scope: MemoryScope, principal: Principal, record: CommercialMemoryRecord) -> bool:
        return (record.status == "approved" and record.revoked_at is None
                and bool(record.approved_digest) and record.approved_digest == record.content_digest == _digest(record)
                and (record.expires_at is None or utc(record.expires_at) > datetime.now(UTC))
                and self._sources_allowed(db, scope, principal, record)
                and self._review_current(db, principal, record))

    def _review_current(self, db: Session, principal: Principal, record: CommercialMemoryRecord) -> bool:
        if self.review_guard is None:
            return True
        try:
            proof = self.review_guard(db, principal, record, record.review_ref or "", record.content_digest, record.revision)
            if isinstance(proof, MemoryReviewProof):
                return (proof.reviewer_user_id == record.reviewer_user_id and proof.review_ref == record.review_ref
                        and proof.content_digest == record.content_digest and proof.revision == record.revision)
            return proof is True
        except Exception:
            return False

    def propose(self, db: Session, *, scope: MemoryScope, principal: Principal,
                request: MemoryCandidateCreate) -> CommercialMemoryRecord:
        self._authorize(db, scope, principal, "reviewer")
        if any(r.resource_type == "review" and r.resource_id.startswith("demand:") for r in request.source_refs):
            if (request.audience != "project" or request.destination != "local"
                    or not skill_fields(request.kind, request.content)):
                raise MemoryBoundaryError("local_reviewed_method_only")
        if skill_fields(request.kind, request.content) == {}:
            raise MemoryBoundaryError("incomplete_role_skill")
        record = CommercialMemoryRecord(
            id=uuid4(), space_id=scope.space_id, project_id=scope.project_id, owner_user_id=principal.user_id,
            idempotency_key=request.idempotency_key, audience=request.audience, destination=request.destination,
            kind=request.kind, content=request.content, source_refs=[r.model_dump(mode="json") for r in request.source_refs],
            revision=1, status="candidate", expires_at=utc(request.expires_at) if request.expires_at else None,
        )
        record.content_digest = _digest(record)
        if request.expires_at is not None and request.expires_at <= datetime.now(UTC):
            raise MemoryBoundaryError("memory_already_expired")
        if not self._sources_allowed(db, scope, principal, record):
            raise HTTPException(403, "Memory source access or revision validation failed.")
        existing_query = select(CommercialMemoryRecord).where(
            CommercialMemoryRecord.space_id == scope.space_id, CommercialMemoryRecord.owner_user_id == principal.user_id,
            CommercialMemoryRecord.idempotency_key == request.idempotency_key,
        )
        existing = db.scalar(existing_query)
        if existing is not None:
            if existing.content_digest != record.content_digest:
                raise MemoryBoundaryError("idempotency_conflict")
            return existing
        db.add(record)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.scalar(existing_query)
            if existing is None or existing.content_digest != record.content_digest:
                raise MemoryBoundaryError("idempotency_conflict") from None
            return existing
        return record

    def approve(self, db: Session, *, scope: MemoryScope, principal: Principal, memory_id: UUID,
                expected_digest: str, expected_revision: int, review_ref: str) -> CommercialMemoryRecord:
        self._authorize(db, scope, principal, "reviewer")
        record = self._record(db, scope, memory_id)
        if not review_ref.strip() or len(review_ref) > 120:
            raise MemoryBoundaryError("review_reference_required")
        if (record.content_digest != expected_digest or _digest(record) != expected_digest
                or record.revision != expected_revision):
            raise MemoryBoundaryError("stale_memory_review")
        if record.status not in {"candidate", "approved"} or (record.expires_at and utc(record.expires_at) <= datetime.now(UTC)):
            raise MemoryBoundaryError("memory_not_approvable")
        if not self._sources_allowed(db, scope, principal, record):
            raise HTTPException(403, "Memory source access or revision validation failed.")
        if promise_conflict(record):
            raise MemoryBoundaryError("skill_instruction_conflicts_with_stop_condition")
        reviewer_user_id = principal.user_id
        if self.review_guard is not None:
            proof = self.review_guard(db, principal, record, review_ref, expected_digest, expected_revision)
            if not proof:
                raise HTTPException(403, "Bound memory review failed.")
            if isinstance(proof, MemoryReviewProof):
                if (proof.review_ref, proof.content_digest, proof.revision) != (review_ref, expected_digest, expected_revision):
                    raise HTTPException(403, "Bound memory review failed.")
                reviewer_user_id = proof.reviewer_user_id
        if record.status == "approved":
            if record.approved_digest != expected_digest:
                raise MemoryBoundaryError("stale_memory_review")
            return record
        changed = db.execute(update(CommercialMemoryRecord).where(
            CommercialMemoryRecord.id == record.id, CommercialMemoryRecord.status == "candidate",
            CommercialMemoryRecord.content_digest == expected_digest, CommercialMemoryRecord.revision == expected_revision,
        ).values(status="approved", reviewer_user_id=reviewer_user_id, review_ref=review_ref,
                 approved_digest=expected_digest, approved_at=datetime.now(UTC))).rowcount
        db.commit()
        if changed != 1:
            raise MemoryBoundaryError("memory_review_conflict")
        return self._record(db, scope, memory_id)

    def recall(self, db: Session, *, scope: MemoryScope, principal: Principal, query: str,
               limit: int = 8, use_providers: bool = False, destinations: set[str] | None = None,
               audiences: set[str] | None = None, task_stage: str | None = None,
               supplement_local: bool = False, clarify_answer: str | None = None,
               method_mode: str = "baseline", method_choice: dict | None = None) -> MemoryRecallResult:
        self._authorize(db, scope, principal)
        if not query.strip() or len(query) > 2000 or not 1 <= limit <= 50:
            raise MemoryBoundaryError("invalid_recall_query")
        destinations = {"local", "memmy", "memos"} if destinations is None else destinations
        audiences = {"personal", "project"} if audiences is None else audiences
        if not destinations <= {"local", "memmy", "memos"} or not audiences <= {"personal", "project"}:
            raise MemoryBoundaryError("invalid_recall_partition")
        guided = method_mode != "baseline"
        if method_mode not in {"baseline", "task", "hybrid"} or (
            guided and (use_providers or supplement_local or clarify_answer)
        ) or (method_mode == "hybrid" and not scope.project_id):
            raise HTTPException(422, "岗位匹配只使用本地已审方法，向量复核限当前项目且须单独请求。")
        if method_choice is not None and method_mode != "task":
            raise HTTPException(422, "条件追问仅支持本地任务检索。")
        if guided:
            # Narrow, never expand, the caller's authorised partition.
            destinations = destinations & {"local"}
            audiences = audiences & {"project"}
        guide = source_guide(query)
        branch, lexical_query = plan_experience(query)
        selected, focus = None, None
        if method_mode == "task":
            options, selected, focus = followup.resolve(scope, principal, query, branch, method_choice, task_stage)
            if options:
                return MemoryRecallResult(
                    method_mode=method_mode, method_options=options, source_guide=guide, items=[],
                    choice="clarify", route="clarify", reason="method_scope", clarify_key="method",
                    guidance="请先选择要核对的步骤。这里只提供核验方法，实际结论仍须回到项目原件。")
        if selected:
            # The original query still governs stops, conflicts and ranking.
            # The second turn narrows the reviewed methods to one safe purpose.
            branch, lexical_query = None, query
        elif not branch and (hold := hold_for_review(query)):
            branch = ("clarify", "evidence", hold)
        if branch:
            choice, key, guidance = branch
            if key == "object" and clarify_answer:
                key, choice = clarify_answer, "source_required"
                guidance = ("先查本包提交形式、补遗与盖章要求。" if key == "submission"
                            else "先查已签范围、尚未验收的条件与复验记录。")
            return MemoryRecallResult(method_mode=method_mode, source_guide=guide, items=[], choice=choice, route=key,
                                      reason="concrete_fact" if choice=="source_required" and key=="evidence" else "different_decisions",
                                      clarify_key=key if choice=="clarify" else None, guidance=guidance)
        if guided and not methods.profile(query):
            return MemoryRecallResult(method_mode=method_mode, source_guide=guide, items=[], choice="clarify",
                                      route="clarify", reason="task_unclear", clarify_key="work",
                                      guidance="请同时写出业务对象和要做的动作，例如核对哪个标包的授权范围。")
        scan = ApprovalScan() if use_providers or supplement_local else ApprovalScan.local(lexical_query, task_stage)
        if guided:
            # A method may share a task but no literal words with the request.
            scan.word = None
        allowed = list(approved_records(self, db, scope, principal, destinations, audiences, scan=scan))
        provider_ranks: dict[UUID, int] = {}
        provider_status: dict[str, str] = {}
        stamps = {}
        if use_providers and allowed:
            original = {r.id: r.content_digest for r in allowed}
            receipts = []
            for start in range(0, len(allowed), 200):
                receipts.extend(db.scalars(select(CommercialMemoryReceipt).where(
                    CommercialMemoryReceipt.memory_id.in_([r.id for r in allowed[start:start + 200]]),
                    CommercialMemoryReceipt.status.in_(["written", "stored_processing_required"]),
                )))
            for name, provider in self.providers.items():
                known = {remote_id: receipt.memory_id for receipt in receipts
                         if receipt.provider == name and receipt.binding_key == provider.binding_key
                         for remote_id in receipt.remote_ids}
                if not known:
                    continue
                if not self._provider_allowed(db, scope, principal, name, "search", query=query, stamps=stamps):
                    provider_status[name] = "external_query_not_authorized"
                    continue
                try:
                    provider.validate_scope(scope)
                    with health.call(provider,"search"):
                        remote_ids = provider.search_ids(scope, query, min(limit * 3, 50))
                    for rank, remote_id in enumerate(remote_ids):
                        if remote_id in known:
                            record_id = known[remote_id]
                            provider_ranks[record_id] = min(provider_ranks.get(record_id, rank), rank)
                    provider_status[name] = "ranked_registered_ids_only"
                except Exception:
                    provider_status[name] = "unavailable_local_fallback"
            # A connector or its license can be withdrawn while a remote search is in flight.
            for provider_name,status in list(provider_status.items()):
                if status == "ranked_registered_ids_only" and not self._provider_allowed(
                        db, scope, principal, provider_name, "search", query=query, stamps=stamps):
                    for row in allowed:
                        if row.destination == provider_name:
                            provider_ranks.pop(row.id, None)
                    provider_status[provider_name] = "external_query_not_authorized"
            # Network latency can outlive revocation. Re-authorize and recheck sources afterwards.
            self._authorize(db, scope, principal)
            db.expire_all()
            allowed = list(approved_records(self, db, scope, principal, destinations, audiences, original))
        health.rechecked(allowed,provider_ranks,provider_status)
        role = {"sales": "销售", "sa": "售前", "presales": "售前", "delivery": "交付", "service": "服务"}.get(principal.persona)
        eligible, overlap, choice = rank_experience(lexical_query, allowed, provider_ranks, role=role, stage=task_stage)
        blocked = {r.id for r in eligible if search.blocked(query,r)}
        eligible = [r for r in eligible if r.id not in blocked]
        reasons = {}
        if guided and choice != "source_required":
            # Keep existing ambiguity/stop checks even when a second channel is available.
            if eligible and (question := search.clarify_between(query, eligible)):
                return MemoryRecallResult(method_mode=method_mode, source_guide=guide, items=[], choice="clarify",
                                          route="clarify", reason="similar_methods", guidance=question, clarify_key="condition")
            if not blocked or eligible:
                candidates = (r for r in allowed if r.id not in blocked and not search.blocked(query, r)
                              and not promise_conflict(r))
                eligible, reasons = methods.recommend(query, candidates, eligible, focus=focus, role=role)
                choice = "matched" if eligible else "no_match"
        if blocked and not eligible:
            return MemoryRecallResult(method_mode=method_mode, source_guide=guide, items=[], provider_status=provider_status, choice="clarify", route="handover", reason="stop_condition",
                                      guidance="已触发暂停条件。先补齐授权、输入或证明，再交本项目负责人核实。")
        if question := search.clarify_between(query,eligible):
            return MemoryRecallResult(method_mode=method_mode, source_guide=guide, items=[], provider_status=provider_status, choice="clarify", route="clarify", reason="similar_methods",
                                      guidance=question, clarify_key="condition")
        semantic_status, marker = None, None
        if method_mode == "hybrid" and eligible:
            # One optional offline BGE vote inside the corroborated pool only.
            # Broader/unknown hits are never imported. Keep native order on failure.
            topic = reasons[eligible[0].id].topic
            pool = [row for row in eligible[:3] if reasons[row.id].topic == topic]
            hit, semantic_status, marker = search.supplement(scope, query, pool)
            if semantic_status == "matched":
                if hit not in {r.id for r in pool}:
                    semantic_status, marker = "condition_mismatch", None
                else:
                    eligible = methods.combine(eligible, hit)
        if supplement_local and not eligible and allowed:
            original = {r.id:r.content_digest for r in allowed}
            match, semantic_status, marker = search.supplement(scope,query,allowed)
            if match is not None:
                db.expire_all()
                self._authorize(db,scope,principal)
                eligible = [r for r in approved_records(self, db, scope, principal, destinations, audiences, original)
                            if r.id==match and not search.blocked(query,r)]
                if eligible:
                    choice = "matched"
                    overlap.setdefault(match,0.0)
                else:
                    semantic_status = "source_changed"
                    marker = None
        if guided and eligible:
            pins = {row.id: (row.content_digest, row.revision) for row in eligible[:limit]}
            db.expire_all()
            self._authorize(db, scope, principal)
            checked = {r.id: r for r in approved_records(
                self, db, scope, principal, destinations, audiences,
                {uid: pin[0] for uid, pin in pins.items()}
            ) if r.id in pins and (r.content_digest, r.revision) == pins[r.id]}
            # A changed candidate may alter the winning method or the ambiguity
            # decision. Withhold this result rather than silently substituting.
            if len(checked) != len(pins):
                return MemoryRecallResult(method_mode=method_mode, items=[], choice="no_match",
                                          reason="source_changed", route="no_match",
                                          guidance="方法或权限已变化，请刷新后重新核对。")
            eligible = [checked[uid] for uid in pins]
        elif eligible and scan.requires_recheck:
            eligible = scan.revalidate(self, db, scope, principal, destinations, audiences, eligible[:limit])
            if not eligible:
                choice = "no_match"
                if semantic_status == "matched":
                    semantic_status, marker = "source_changed", None
        first = eligible[0] if eligible else None
        route = ("local_bge" if semantic_status=="matched" else "local") if first else choice
        return MemoryRecallResult(method_mode=method_mode, method_selected=selected, source_guide=guide,
           route=route, reason="verified_method" if first else "insufficient_evidence",
           source_ref=first.source_refs[0] if first and first.source_refs else None,
           card_revision=first.revision if first else None,
           semantic_status=semantic_status, index_watermark=marker, items=[MemoryRecallItem(
            method_evidence=asdict(reasons[r.id]) if r.id in reasons else None,
            id=r.id, content=r.content, content_digest=r.content_digest, revision=r.revision, kind=r.kind,
            display_ttl_ms=ttl_ms(r.expires_at), skill_fields=skill_fields(r.kind, r.content) or None,
            audience=r.audience, source_refs=r.source_refs,
            retrieval_mode="provider_ranked" if r.id in provider_ranks else "local_lexical", lexical_overlap=overlap.get(r.id, 0.0),
        ) for r in eligible[:limit]], provider_status=provider_status, choice=choice, guidance=GUIDANCE[choice])

    def publish(self, db: Session, *, scope: MemoryScope, principal: Principal, memory_id: UUID) -> CommercialMemoryReceipt:
        from app.services.commercial_pilot import lock_space, scheduling_stopped
        self._authorize(db, scope, principal, "reviewer")
        record = self._record(db, scope, memory_id)
        if not self._approved(db, scope, principal, record):
            raise MemoryBoundaryError("memory_not_approved_or_source_revoked")
        provider = self.providers.get(record.destination)
        if provider is None or provider.name != record.destination:
            raise MemoryBoundaryError("memory_provider_not_enabled")
        provider.validate_scope(scope)
        if not self._provider_allowed(db, scope, principal, record.destination, "add", record=record):
            raise HTTPException(403, "Memory disclosure to this provider audience is not authorized.")
        receipt = db.scalar(select(CommercialMemoryReceipt).where(CommercialMemoryReceipt.memory_id == memory_id))
        if receipt is None:
            lock_space(db, scope.space_id)
            if scheduling_stopped(db, scope.space_id):
                raise MemoryBoundaryError("workspace_scheduling_stopped")
            receipt = CommercialMemoryReceipt(id=uuid4(), memory_id=memory_id, provider=record.destination,
                binding_key=provider.binding_key, operation_key=f"antifomo:memory:{memory_id}:r{record.revision}", status="pending", remote_ids=[])
            db.add(receipt)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                receipt = db.scalar(select(CommercialMemoryReceipt).where(CommercialMemoryReceipt.memory_id == memory_id))
                if receipt is None:
                    raise MemoryBoundaryError("memory_receipt_conflict") from None
        if receipt.binding_key != provider.binding_key or receipt.provider != record.destination:
            raise MemoryBoundaryError("memory_provider_binding_changed")
        if receipt.status in {"written", "stored_processing_required"}:
            return receipt
        lock_space(db, scope.space_id)
        if scheduling_stopped(db, scope.space_id):
            raise MemoryBoundaryError("workspace_scheduling_stopped")
        claimed = db.execute(update(CommercialMemoryReceipt).where(
            CommercialMemoryReceipt.id == receipt.id, CommercialMemoryReceipt.status == "pending",
        ).values(status="dispatching")).rowcount
        db.commit()
        if claimed != 1:
            raise MemoryBoundaryError("memory_reconciliation_required")
        stamps = {}
        try:
            if scheduling_stopped(db, scope.space_id):
                raise MemoryBoundaryError("workspace_scheduling_stopped")
            self._authorize(db, scope, principal, "reviewer")
            record = self._record(db, scope, memory_id)
            if (not self._approved(db, scope, principal, record)
                    or not self._provider_allowed(db, scope, principal, record.destination, "add", record=record, stamps=stamps)):
                raise MemoryBoundaryError("memory_authorization_changed")
        except Exception:
            receipt.status = "cancelled"
            receipt.last_error_code = "authorization_changed_before_dispatch"
            db.commit()
            raise
        try:
            with health.call(provider,"write"):
                remote_ids = _remote_ids(provider.add(record, scope, receipt.operation_key))
        except Exception:
            # Even a parse failure may follow a completed write. Never retry blindly.
            db.execute(update(CommercialMemoryReceipt).where(CommercialMemoryReceipt.id==receipt.id,
                CommercialMemoryReceipt.status=="dispatching").values(status="unknown",last_error_code="provider_write_outcome_unknown"))
            db.commit()
            db.refresh(receipt)
            return receipt
        lock_space(db, scope.space_id)
        # Serialize finalization with revoke. A read followed by a receipt write alone
        # can lose deletion work when revocation lands between those statements.
        db.execute(update(CommercialMemoryRecord).where(CommercialMemoryRecord.id == memory_id)
                   .values(revision=CommercialMemoryRecord.revision))
        db.refresh(record)
        db.refresh(receipt)
        if receipt.status != "dispatching":
            health.late_write()
            db.rollback()
            return receipt
        receipt.remote_ids = list(dict.fromkeys([*receipt.remote_ids, *remote_ids]))
        if not self._provider_allowed(db, scope, principal, record.destination, "add", record=record, stamps=stamps):
            receipt.status = "unknown"
            receipt.last_error_code = "permission_changed_during_write"
            health.late_write()
            db.commit()
            return receipt
        # An in-flight write may complete after the source or its independent approval expired.
        # Keep the returned ids only for cleanup. Never make that result searchable.
        if record.status != "revoked" and not self._approved(db, scope, principal, record):
            receipt.status = "delete_pending"
            receipt.last_error_code = "source_changed_during_write"
            health.late_write()
            db.commit()
            return receipt
        receipt.status = ("delete_pending" if record.status == "revoked" else
                          "stored_processing_required" if getattr(provider, "storage_requires_processing", False) else "written")
        receipt.last_error_code = None
        db.commit()
        return receipt

    def revoke(self, db: Session, *, scope: MemoryScope, principal: Principal, memory_id: UUID, reason: str) -> CommercialMemoryRecord:
        self._authorize(db, scope, principal, "reviewer")
        record = self._record(db, scope, memory_id)
        if not reason.strip() or len(reason) > 200:
            raise MemoryBoundaryError("revocation_reason_required")
        record.status, record.revoked_at, record.revocation_reason = "revoked", datetime.now(UTC), reason
        receipt = db.scalar(select(CommercialMemoryReceipt).where(CommercialMemoryReceipt.memory_id == memory_id)
                            .execution_options(populate_existing=True))
        if receipt is not None:
            if receipt.status in {"written", "stored_processing_required"}:
                receipt.status = "delete_pending"
            elif receipt.status == "pending":
                receipt.status = "cancelled"
            # unknown/dispatching needs reconciliation before targeted deletion is possible.
        db.commit()
        return record

    def reconcile(self, db: Session, *, scope: MemoryScope, principal: Principal, memory_id: UUID,
                  reconciliation_ref: str, remote_ids: Sequence[str] | None = None,
                  confirmed_absent: bool = False) -> CommercialMemoryReceipt:
        self._authorize(db, scope, principal, "editor")
        record = self._record(db, scope, memory_id)
        receipt = db.scalar(select(CommercialMemoryReceipt).where(CommercialMemoryReceipt.memory_id == memory_id))
        if receipt is None or receipt_status(receipt) not in {"dispatching", "unknown", "deleting", "delete_unknown"}:
            raise MemoryBoundaryError("memory_receipt_not_reconcilable")
        if not reconciliation_ref.strip() or len(reconciliation_ref) > 120 or bool(remote_ids) == confirmed_absent:
            raise MemoryBoundaryError("reconciliation_evidence_required")
        if receipt.provider == "memos" and receipt_status(receipt) in {"deleting", "delete_unknown"} and not confirmed_absent:
            # Existing objects still need investigation. Never re-arm the original remote deletion.
            raise MemoryBoundaryError("memos_cross_store_absence_required")
        previous_status = receipt.status
        validated_ids = _remote_ids(remote_ids) if remote_ids else None
        try:
            proof = self.reconciliation_guard and self.reconciliation_guard(
                db, principal, scope, receipt, reconciliation_ref, validated_ids, confirmed_absent)
            verified = (isinstance(proof, MemOSAbsenceProof) and proof.covers(receipt)
                        if receipt.provider == "memos" and confirmed_absent else bool(proof))
        except Exception:
            verified = False
        if not verified:
            # A free-form editor-supplied ID is not proof of ownership in the remote cube.
            raise HTTPException(403, "Provider reconciliation evidence or ownership was not verified.")
        changes = {"reconciliation_ref": reconciliation_ref, "reconciler_user_id": principal.user_id, "last_error_code": None}
        if confirmed_absent:
            changes["status"] = ("cancelled" if record.status != "revoked" or (receipt.provider == "memos" and not receipt.remote_ids) else
                                 "deleted_control_verified" if receipt.provider == "memos" else "deleted")
        else:
            changes.update(remote_ids=validated_ids, status=(
                "delete_pending" if record.status == "revoked" else
                "stored_processing_required" if receipt.provider == "memmy" else "written"))
        claimed = db.execute(update(CommercialMemoryReceipt).where(
            CommercialMemoryReceipt.id == receipt.id, CommercialMemoryReceipt.status == previous_status
        ).values(**changes)).rowcount
        if claimed != 1:
            db.rollback()
            raise MemoryBoundaryError("memory_receipt_changed_during_reconciliation")
        db.commit()
        db.refresh(receipt)
        return receipt

    def delete_projection(self, db: Session, *, scope: MemoryScope, principal: Principal, memory_id: UUID) -> CommercialMemoryReceipt:
        self._authorize(db, scope, principal, "reviewer")
        record = self._record(db, scope, memory_id)
        receipt = db.scalar(select(CommercialMemoryReceipt).where(CommercialMemoryReceipt.memory_id == memory_id))
        if record.status != "revoked" or receipt is None:
            raise MemoryBoundaryError("memory_not_revoked")
        provider = self.providers.get(receipt.provider)
        if provider is None or provider.binding_key != receipt.binding_key:
            raise MemoryBoundaryError("memory_provider_not_enabled")
        provider.validate_scope(scope)
        status = receipt_status(receipt)
        if status == "deleted":
            return receipt
        if status != "delete_pending":
            raise MemoryBoundaryError("memory_reconciliation_required")
        def permitted():
            return connector_decision(db, scope.space_id, receipt.provider, "delete",
                                      project_id=scope.project_id, binding_key=receipt.binding_key)
        enabled, stamp = permitted()
        if not enabled:
            raise MemoryBoundaryError("connector_delete_not_authorized")
        ids = _remote_ids(receipt.remote_ids)
        claimed = db.execute(update(CommercialMemoryReceipt).where(
            CommercialMemoryReceipt.id == receipt.id, CommercialMemoryReceipt.status == "delete_pending",
        ).values(status="deleting")).rowcount
        db.commit()
        if claimed != 1:
            raise MemoryBoundaryError("memory_reconciliation_required")
        try:
            self._authorize(db, scope, principal, "reviewer")
            if permitted() != (True, stamp):
                raise MemoryBoundaryError("connector_delete_not_authorized")
        except Exception:
            receipt.status = "delete_pending"
            receipt.last_error_code = "authorization_changed_before_delete"
            db.commit()
            raise
        try:
            confirmed = provider.delete(scope, ids, receipt.operation_key + ":delete") is True
        except Exception:
            confirmed = False
        from app.services.commercial_pilot import lock_space
        lock_space(db, scope.space_id)
        if permitted() != (True, stamp):
            status,reason="delete_unknown","permission_changed_during_delete"
        elif confirmed and receipt.provider == "memos":
            status, reason = "delete_unknown", "memos_delete_ack_cross_store_unverified"
        elif confirmed:
            status, reason = "deleted", None
        else:
            status, reason = "delete_unknown", "provider_delete_outcome_unknown"
        # Independent reconciliation can finish while a provider takes time to return.
        db.execute(update(CommercialMemoryReceipt).where(
            CommercialMemoryReceipt.id == receipt.id, CommercialMemoryReceipt.status == "deleting"
        ).values(status=status, last_error_code=reason))
        db.commit()
        db.refresh(receipt)
        return receipt

    def feedback(self, db: Session, *, scope: MemoryScope, principal: Principal, memory_id: UUID,
                 outcome: str, task_ref: str) -> CommercialMemoryFeedback:
        self._authorize(db, scope, principal)
        record = self._record(db, scope, memory_id)
        if not self._approved(db, scope, principal, record):
            raise MemoryBoundaryError("memory_not_approved_or_source_revoked")
        if outcome not in {"useful", "irrelevant", "outdated", "contradicted"} or not task_ref.strip() or len(task_ref) > 120:
            raise MemoryBoundaryError("invalid_memory_feedback")
        task_ref = task_ref.strip()
        # The PK serializes simultaneous retries without migrating or deleting legacy rows.
        key = uuid5(memory_id, f"{principal.user_id}:{task_ref}")
        existing = select(CommercialMemoryFeedback).where(
            CommercialMemoryFeedback.memory_id == memory_id,
            CommercialMemoryFeedback.actor_user_id == principal.user_id,
            CommercialMemoryFeedback.task_ref == task_ref,
        ).order_by(CommercialMemoryFeedback.created_at, CommercialMemoryFeedback.id).limit(1)
        def checked(row):
            if row.outcome != outcome:
                raise MemoryBoundaryError("memory_feedback_conflict")
            return row
        prior = db.scalar(existing)
        if prior is not None:
            return checked(prior)
        feedback = CommercialMemoryFeedback(id=key, memory_id=memory_id, actor_user_id=principal.user_id,
                                            outcome=outcome, task_ref=task_ref)
        db.add(feedback)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            prior = db.scalar(existing)
            if prior is None:
                raise
            return checked(prior)
        # Feedback is a separate event, not an automatic edit or provider training signal.
        return feedback


@dataclass(frozen=True)
class MemmyProvider:
    """Pinned local Memory API. Explicitly scoped connector; never scans the desktop DB."""
    transport: MemoryTransport
    binding_key: str
    space_id: UUID
    owner_user_id: UUID
    project_id: UUID | None = None
    name: str = "memmy"
    processing_authorized: bool = False
    storage_requires_processing: bool = True

    def validate_scope(self, scope: MemoryScope) -> None:
        if (scope.space_id, scope.project_id, scope.actor_id) != (self.space_id, self.project_id, self.owner_user_id):
            raise MemoryBoundaryError("provider_scope_mismatch")

    def _envelope(self, scope: MemoryScope, operation_key: str) -> dict[str, Any]:
        self.validate_scope(scope)
        return {"requestId": operation_key, "adapterId": "antifomo", "namespace": {
            "source": "antifomo", "profileId": self.binding_key, "userId": str(scope.actor_id),
            "tenantId": str(scope.tenant_id), "projectId": str(scope.project_id or scope.space_id),
            "workspaceId": str(scope.space_id),
        }}

    def _scope_tag(self, scope: MemoryScope) -> str:
        # Memmy can recall personal L1 records across projects on the same runtime.
        # Keep the upstream candidate pool within this approved binding.
        return "antifomo_scope:" + _fingerprint(self._envelope(scope, "")["namespace"])

    def add(self, record: CommercialMemoryRecord, scope: MemoryScope, operation_key: str) -> list[str]:
        if not self.processing_authorized:
            raise MemoryBoundaryError("provider_processing_not_authorized")
        response = self.transport("POST", "/api/v1/memory/add", {
            **self._envelope(scope, operation_key), "content": record.content, "layer": "L1",
            "source": "antifomo-approved-experience", "deferProcessing": False,
            "tags": [self._scope_tag(scope), f"antifomo_record:{record.id}", f"digest:{record.content_digest}"],
        })
        if response.get("status") not in {"activated", "resolving"}:
            raise MemoryBoundaryError("invalid_provider_receipt")
        return _remote_ids([response.get("id")])

    def search_ids(self, scope: MemoryScope, query: str, limit: int) -> list[str]:
        response = self.transport("POST", "/api/v1/memory/search", {
            **self._envelope(scope, f"antifomo:recall:{uuid4()}"), "query": query,
            "limit": limit, "tags": [self._scope_tag(scope)], "verbose": True, "includeInjectedContext": False,
        })
        debug = response.get("debug")
        ids = debug.get("sourceMemoryIds") if isinstance(debug, dict) else None
        if ids == []:
            return []
        return _remote_ids(ids)

    def delete(self, scope: MemoryScope, remote_ids: Sequence[str], operation_key: str) -> bool:
        ids = _remote_ids(remote_ids)
        for remote_id in ids:
            result = self.transport("DELETE", f"/api/v1/memory/{quote(remote_id, safe='')}",
                self._envelope(scope, f"{operation_key}:{remote_id}"))
            if result.get("ok") is not True or result.get("id") != remote_id:
                return False
        return True


@dataclass(frozen=True)
class MemOSCoreProvider:
    """Self-hosted /product API only. Cloud CLI uses a different contract."""
    transport: MemoryTransport
    binding_key: str
    space_id: UUID
    cube_id: str
    remote_user_id: str
    project_id: UUID | None = None
    name: str = "memos"
    add_mode: str | None = None
    search_mode: str | None = None

    def validate_scope(self, scope: MemoryScope) -> None:
        if (scope.space_id, scope.project_id) != (self.space_id, self.project_id) or not self.cube_id or not self.remote_user_id:
            raise MemoryBoundaryError("provider_scope_mismatch")

    def add(self, record: CommercialMemoryRecord, scope: MemoryScope, operation_key: str) -> list[str]:
        self.validate_scope(scope)
        response = self.transport("POST", "/product/add", {
            **({"mode": self.add_mode} if self.add_mode else {}),
            "user_id": self.remote_user_id, "writable_cube_ids": [self.cube_id], "async_mode": "sync",
            "messages": [{"role": "user", "content": record.content}], "chat_history": [],
            "custom_tags": ["antifomo-approved-experience"],
            "info": {"antifomo_record_id": str(record.id), "antifomo_digest": record.content_digest,
                     "antifomo_operation_key": operation_key},
        })
        data = response.get("data")
        if response.get("code") != 200 or not isinstance(data, list) or not data:
            raise MemoryBoundaryError("invalid_provider_receipt")
        if any(not isinstance(item, dict) or item.get("cube_id") != self.cube_id for item in data):
            raise MemoryBoundaryError("invalid_provider_receipt")
        return _remote_ids([item.get("memory_id") for item in data])

    def search_ids(self, scope: MemoryScope, query: str, limit: int) -> list[str]:
        self.validate_scope(scope)
        response = self.transport("POST", "/product/search", {
            **({"mode": self.search_mode} if self.search_mode else {}),
            "user_id": self.remote_user_id, "readable_cube_ids": [self.cube_id], "query": query, "top_k": limit,
        })
        data = response.get("data")
        if response.get("code") != 200 or not isinstance(data, dict) or not isinstance(data.get("text_mem"), list):
            raise MemoryBoundaryError("invalid_provider_response")
        # Only known structural containers; never parse Markdown or arbitrary provider text.
        ids: list[str] = []
        health.response_metadata(data,wrong_cube=bool(data["text_mem"]) and not any(
            isinstance(g,dict) and g.get("cube_id")==self.cube_id for g in data["text_mem"]))
        for group in data["text_mem"]:
            if not isinstance(group, dict) or group.get("cube_id") != self.cube_id:
                continue
            for item in group.get("memories", []):
                if isinstance(item, dict):
                    value = item.get("id", item.get("memory_id"))
                    if isinstance(value, str):
                        ids.append(value)
        return _remote_ids(ids) if ids else []

    def delete(self, scope: MemoryScope, remote_ids: Sequence[str], operation_key: str) -> bool:
        self.validate_scope(scope)
        ids = _remote_ids(remote_ids)
        # No user_id/session/filter quick-delete: IDs must come from this ledger receipt.
        result = self.transport("POST", "/product/delete_memory", {"memory_ids": ids, "writable_cube_ids": [self.cube_id]})
        return result.get("code") == 200 and isinstance(result.get("data"), dict) and result["data"].get("status") == "success"
