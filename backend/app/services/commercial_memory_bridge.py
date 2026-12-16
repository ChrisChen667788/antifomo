"""Bind memory to shared review authority and explicit workspace/server policy."""
from __future__ import annotations
from datetime import datetime, UTC

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Bundle, Session

from app.models.commercial_memory_entities import CommercialMemoryRecord
from app.models.commercial_workspace import CommercialDraft, CommercialReviewBinding, OrganizationProfile
from app.models.decision_studio_entities import KnowledgeReviewThread
from app.schemas.commercial_memory import MemoryScope, MemorySourceRef
from app.schemas.commercial_workspace import DraftCreate, ReviewCreate
from app.services import commercial_workspace
from app.services.commercial_identity import utc, Principal, require_role
from app.services.commercial_memory import CommercialMemoryService, MemoryReviewProof, ReconciliationGuard, SourceGuard
from app.services.commercial_memory_access import checked_batches
from app.services.commercial_skill_view import needs_second_reader, skill_fields, ttl_ms, promise_conflict
from app.services.commercial_memory_transport import MemoryBindingSettings, provider_from_settings

SubjectSourceGuard = Callable[[Session, UUID, UUID | None, UUID, Sequence[MemorySourceRef]], bool]


def review_manifest(record: CommercialMemoryRecord) -> dict:
    # Shared drafts are space readable. Never put private content/source text here.
    return {"type": "approved_experience_manifest_v1", "memory_id": str(record.id),
            "memory_revision": record.revision, "memory_digest": record.content_digest,
            "audience": record.audience, "destination": record.destination}


@dataclass(frozen=True)
class CommercialMemoryRuntime:
    source_guard: SourceGuard | None = None
    source_subject_allowed: SubjectSourceGuard | None = None
    bindings: tuple[MemoryBindingSettings, ...] = ()
    reconciliation_guard: ReconciliationGuard | None = None
    # Explicit server mapping only. An opportunity ID is not implicitly a project ACL.
    opportunity_projects: tuple[tuple[UUID, UUID], ...] = ()
    inspection: Callable | None = None

    def review_guard(self, db, principal, record, review_ref, expected_digest, expected_revision):
        try:
            review_id = UUID(review_ref)
        except (ValueError, TypeError):
            return False
        data = self.review_rows(db, [review_id]).get(review_id)
        return self.check_review(db, principal, record, review_ref, expected_digest, expected_revision, data)

    @staticmethod
    def review_rows(db: Session, ids: Sequence[UUID]) -> dict:
        """One fresh lookup for both single-card promotion and bounded recall batches."""
        if not ids:
            return {}
        # Scalar bundles bypass the session identity map and avoid loading shared
        # review comments or unrelated draft fields into a recall request.
        binding, thread, draft = CommercialReviewBinding, KnowledgeReviewThread, CommercialDraft
        rows = db.execute(
            select(
                Bundle("binding", binding.review_id, binding.draft_revision, binding.content_digest,
                       binding.decided_at),
                Bundle("thread", thread.space_id, thread.target_type, thread.target_id, thread.status,
                       thread.decision, thread.reviewer_id),
                Bundle("draft", draft.id, draft.space_id, draft.kind, draft.content, draft.revision,
                       draft.content_digest),
            )
            .select_from(binding)
            .join(KnowledgeReviewThread, KnowledgeReviewThread.id == CommercialReviewBinding.review_id)
            .join(CommercialDraft, CommercialDraft.id == CommercialReviewBinding.draft_id)
            .where(CommercialReviewBinding.review_id.in_(ids),
                   CommercialReviewBinding.purpose == "experience_promotion")
            .execution_options(populate_existing=True)
        )
        return {binding.review_id: (binding, thread, draft) for binding, thread, draft in rows}

    def check_review(self, db, principal, record, review_ref, expected_digest, expected_revision, data):
        if data is None:
            return False
        binding, thread, draft = data
        manifest = review_manifest(record)
        if (not draft or draft.space_id != record.space_id or thread.space_id != record.space_id
                or thread.target_type != "commercial_draft" or thread.target_id != str(draft.id)
                or thread.status != "closed" or thread.decision != "approved" or binding.decided_at is None
                or draft.kind != "experience" or draft.content != manifest
                or draft.revision != binding.draft_revision or draft.content_digest != binding.content_digest
                or binding.content_digest != commercial_workspace.digest(manifest)
                or expected_digest != record.content_digest or expected_revision != record.revision):
            return False
        try:
            reviewer_id = UUID(thread.reviewer_id)
        except (ValueError, TypeError):
            return False
        if needs_second_reader(record) and reviewer_id == record.owner_user_id:
            return False
        if record.audience == "personal" and reviewer_id != record.owner_user_id:
            return False
        # Existing approval retains its actual reviewer; ongoing source access is
        # checked for the current reader by the memory service on every recall.
        already_bound = (record.status == "approved" and record.review_ref == review_ref
                         and record.reviewer_user_id == reviewer_id and record.approved_digest == expected_digest)
        if not already_bound:
            refs = [MemorySourceRef.model_validate(ref) for ref in record.source_refs]
            if self.source_subject_allowed is not None:
                if not self.source_subject_allowed(db, record.space_id, record.project_id, reviewer_id, refs):
                    return False
            elif reviewer_id == principal.user_id and self.source_guard is not None:
                scope = MemoryScope(space_id=record.space_id, project_id=record.project_id, actor_id=principal.user_id)
                if not self.source_guard(db, principal, scope, refs):
                    return False
            else:
                return False
        return MemoryReviewProof(reviewer_user_id=reviewer_id, review_ref=review_ref,
                                 content_digest=expected_digest, revision=expected_revision)

    def service(self, scope: MemoryScope) -> CommercialMemoryService:
        selected: dict[str, MemoryBindingSettings] = {}
        for setting in self.bindings:
            if (not setting.enabled or setting.space_id != scope.space_id or setting.project_id != scope.project_id
                    or (setting.provider == "memmy" and setting.owner_user_id != scope.actor_id)):
                continue
            if setting.provider in selected:
                raise HTTPException(503, "Ambiguous memory provider binding.")
            selected[setting.provider] = setting

        def provider_guard(db, principal, request_scope, provider, operation, record, query):
            require_role(db, request_scope.space_id, principal)
            setting = selected.get(provider)
            if setting is None:
                return False
            profile = db.scalar(select(OrganizationProfile).where(OrganizationProfile.space_id == request_scope.space_id)
                                .execution_options(populate_existing=True))
            policy = profile.payload.get("memory_policy", {}) if profile else {}
            if policy.get(f"{provider}_enabled") is not True:
                return False
            if operation == "search":
                return setting.query_export_enabled and setting.processing_authorized and bool(query)
            if operation != "add" or record is None or not setting.record_export_enabled or not setting.processing_authorized:
                return False
            if provider == "memos" and policy.get("team_promotion_enabled") is not True:
                return False
            granted = {ref.model_dump_json() for ref in setting.approved_source_refs}
            return bool(record.source_refs) and all(MemorySourceRef.model_validate(ref).model_dump_json() in granted for ref in record.source_refs)

        return CommercialMemoryService(source_guard=self.source_guard, review_guard=self.review_guard,
            providers={name: provider_from_settings(setting) for name, setting in selected.items()},
            provider_guard=provider_guard, reconciliation_guard=self.reconciliation_guard)

    def assessment_memory_recall(self, db: Session, principal: Principal, space_id: UUID,
                                 opportunity_id: UUID, query: str, mode: str) -> dict:
        from app.models.commercial_business import CommercialOpportunity
        from app.services.commercial_connector_health import observe

        require_role(db, space_id, principal)
        opportunity = db.get(CommercialOpportunity, opportunity_id, populate_existing=True)
        if opportunity is None or opportunity.space_id != space_id:
            raise HTTPException(404, "Opportunity not found in memory scope.")
        if mode not in {"none", "local", "memmy", "memos", "both"}:
            raise HTTPException(422, "Unknown memory experiment mode.")
        # Native experience is scoped to this opportunity and its live source guard.
        # Never construct a connector or use a remote binding to decide local access.
        if mode == "local":
            local_scope = MemoryScope(space_id=space_id, project_id=opportunity_id, actor_id=principal.user_id)
            local = CommercialMemoryService(source_guard=self.source_guard, review_guard=self.review_guard)
            with observe(db, local_scope, local=True, in_transaction=True):
                result = local.recall(db, scope=local_scope, principal=principal, query=query,
                                  audiences={"project"}, task_stage=opportunity.stage)
            return {**result.model_dump(mode="json"), "mode": mode, "status": "local_only",
                    "items": [item.model_dump(mode="json") | {"memory_layer": "project"} for item in result.items],
                    "requested_providers": [], "content_persisted": False,
                    "use": "actor_visible_context_and_questions_only_never_fills_unknown_facts"}
        selected = [] if mode == "none" else ["memmy", "memos"] if mode == "both" else [mode]
        items, statuses = [], {}
        mapping = dict(self.opportunity_projects)
        for name in selected:
            project_id = None if name == "memmy" else mapping.get(opportunity_id)
            # Here project IDs are opportunity IDs. A stale mapping must never send
            # this customer's question into a different project's connector.
            if name == "memos" and project_id is not None and project_id != opportunity_id:
                from app.services.commercial_intelligence import source_guard
                if self.source_guard is source_guard:
                    project_id = None
            scope = MemoryScope(space_id=space_id, project_id=project_id, actor_id=principal.user_id)
            # Without an explicit project binding an external request must not fall through
            # to a tenant-wide provider. Legacy local workspace cards remain local.
            if name == "memos" and project_id is None:
                from app.services.commercial_intelligence import source_guard
                if self.source_guard is source_guard:
                    scope = MemoryScope(space_id=space_id, project_id=opportunity_id, actor_id=principal.user_id)
                service = CommercialMemoryService(source_guard=self.source_guard, review_guard=self.review_guard)
            else:
                service = self.service(scope)
                service.providers = {key: value for key, value in service.providers.items() if key == name}
            with observe(db, scope, in_transaction=True):
                result = service.recall(db, scope=scope, principal=principal, query=query, limit=8, use_providers=True,
                    destinations={"local", name}, audiences={"personal" if name == "memmy" else "project"},
                    task_stage=opportunity.stage)
            items.extend(item.model_dump(mode="json") | {"memory_layer": "personal" if name == "memmy" else "project"}
                         for item in result.items)
            statuses[name] = result.provider_status.get(name, "local_only_no_registered_projection"
                if name in service.providers else "local_only_provider_unavailable")
        used = any(value == "ranked_registered_ids_only" for value in statuses.values())
        return {"mode": mode, "status": "disabled" if mode == "none" else "provider_checked" if used else "local_only",
                "items": items, "provider_status": statuses, "requested_providers": selected,
                "content_persisted": False, "evidence_class": "reviewed_experience_not_authoritative_fact",
                "use": "actor_visible_context_and_questions_only_never_fills_unknown_facts"}


def memory_record_out(record: CommercialMemoryRecord) -> dict:
    return {"id": str(record.id), "space_id": str(record.space_id),
            "display_ttl_ms": ttl_ms(record.expires_at),
            "review_hold": "promise_conflict" if promise_conflict(record) else None,
            "skill_fields": skill_fields(record.kind, record.content) or None,
            "project_id": str(record.project_id) if record.project_id else None,
            "owner_user_id": str(record.owner_user_id), "audience": record.audience, "destination": record.destination,
            "kind": record.kind, "content": record.content, "source_refs": record.source_refs,
            "content_digest": record.content_digest, "revision": record.revision, "status": record.status,
            "reviewer_user_id": str(record.reviewer_user_id) if record.reviewer_user_id else None,
            "review_ref": record.review_ref, "expires_at": record.expires_at, "created_at": record.created_at,
            "evidence_class": "reviewed_experience_not_authoritative_fact"}


def visible_material(db, service, scope, principal, row):
    if row.status == "approved":
        return service._approved(db, scope, principal, row)
    return (row.revoked_at is None and row.status != "revoked"
            and (row.expires_at is None or utc(row.expires_at) > datetime.now(UTC))
            and service._sources_allowed(db, scope, principal, row))


def visible_record(db: Session, service: CommercialMemoryService, scope: MemoryScope, principal: Principal, memory_id: UUID):
    service._authorize(db, scope, principal)
    record = service._record(db, scope, memory_id)
    if not visible_material(db, service, scope, principal, record):
        raise HTTPException(404, "Memory record not found or its source is no longer accessible.")
    return record


def visible_records(db: Session, service: CommercialMemoryService, scope: MemoryScope, principal: Principal,
                    offset: int = 0, limit: int = 200) -> list[dict]:
    service._authorize(db, scope, principal)
    card = CommercialMemoryRecord
    stmt = select(card).where(
        card.space_id == scope.space_id, card.project_id == scope.project_id,
        card.revoked_at.is_(None), card.status != "revoked",
        or_(card.audience == "project", card.owner_user_id == principal.user_id),
    ).order_by(card.created_at.desc(), card.id).execution_options(populate_existing=True, yield_per=64)
    selected = {}
    visible_count = pages = 0
    with db.scalars(stmt) as rows:
        for check, batch in checked_batches(service, db, scope, principal, rows, reviews=True):
            pages += 1
            for row in batch:
                if visible_material(db, check, scope, principal, row):
                    if visible_count >= offset:
                        selected[row.id] = row
                        if len(selected) == limit:
                            break
                    visible_count += 1
            if len(selected) == limit:
                break
    if pages < 2 or not selected:
        return [memory_record_out(item) for item in selected.values()]

    # Freeze the original page identity before populate_existing refreshes ORM rows.
    # Include the pagination sentinel but never scan the whole project a second time.
    service._authorize(db, scope, principal)
    original = {key: row.content_digest for key, row in selected.items()}
    versions = {key: (row.revision, row.status) for key, row in selected.items()}
    result = []
    with db.scalars(stmt.where(card.id.in_(original.keys()))) as rows:
        for check, batch in checked_batches(
            service, db, scope, principal, rows, reviews=True, original=original
        ):
            for row in batch:
                if (row.revision, row.status) == versions[row.id] and visible_material(db, check, scope, principal, row):
                    result.append(memory_record_out(row))
    service._authorize(db, scope, principal)
    return result


def submit_memory_review(db: Session, service: CommercialMemoryService, scope: MemoryScope, principal: Principal, memory_id: UUID) -> dict:
    record = visible_record(db, service, scope, principal, memory_id)
    if record.status not in {"candidate", "approved"}:
        raise HTTPException(409, "Revoked memory cannot be submitted for review.")
    # Only this validated manifest may use the internal reviewer path. Ordinary
    # draft/review creation retains the shared workspace's editor requirement.
    draft = commercial_workspace.create_draft(db, principal, DraftCreate(space_id=scope.space_id,
        title=f"经验审阅 {str(record.id)[:8]}", kind="experience", content=review_manifest(record),
        idempotency_key=f"memory-review:{record.id}:r{record.revision}"),
        memory_manifest=True, memory_source_guard=service.source_guard)
    return commercial_workspace.create_review(db, principal, ReviewCreate(draft_id=UUID(draft["id"]),
        expected_revision=draft["revision"], purpose="experience_promotion"),
        memory_manifest=True, memory_source_guard=service.source_guard)


def assert_manifest_reviewer_access(db: Session, principal: Principal, draft: CommercialDraft,
                                    source_guard: SourceGuard | None) -> CommercialMemoryRecord | None:
    """Validate the actual record on preview, decision and submission, never just its manifest."""
    from app.services.commercial_memory import _digest

    if draft.kind != "experience" or draft.content.get("type") != "approved_experience_manifest_v1":
        return
    try:
        memory_id = UUID(draft.content["memory_id"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(409, "Invalid memory review manifest.") from None
    record = db.get(CommercialMemoryRecord, memory_id, populate_existing=True)
    if record is None or record.space_id != draft.space_id or record.status == "revoked" or review_manifest(record) != draft.content:
        raise HTTPException(409, "Memory review manifest is stale.")
    scope = MemoryScope(space_id=record.space_id, project_id=record.project_id, actor_id=principal.user_id)
    service = CommercialMemoryService(source_guard=source_guard)
    service._authorize(db, scope, principal, "reviewer")
    service._record(db, scope, memory_id)
    if (not record.content.strip() or _digest(record) != record.content_digest or record.revoked_at is not None
            or (record.expires_at is not None and utc(record.expires_at) <= datetime.now(UTC))):
        raise HTTPException(409, {"code": "stale_memory_review"})
    if not service._sources_allowed(db, scope, principal, record):
        raise HTTPException(403, "Reviewer cannot read the memory's current source revision.")
    return record


def review_experience(db: Session, principal: Principal, review_id: UUID, source_guard: SourceGuard | None) -> dict:
    """Resolve one review without publishing any experience text into space-wide draft lists."""
    from app.models.commercial_intelligence import IntelligenceSignal, IntelligenceSignalRevision

    binding = db.get(CommercialReviewBinding, review_id)
    if binding is None or binding.purpose != "experience_promotion":
        raise HTTPException(404, "Experience review not found.")
    draft = commercial_workspace.draft_for_actor(db, principal, binding.draft_id, "reviewer")
    thread = db.get(KnowledgeReviewThread, review_id)
    if (not thread or thread.space_id != draft.space_id or thread.target_type != "commercial_draft"
            or thread.target_id != str(draft.id) or draft.revision != binding.draft_revision
            or draft.content_digest != binding.content_digest
            or commercial_workspace.digest(draft.content) != binding.content_digest):
        raise HTTPException(409, {"code": "stale_memory_review"})
    record = assert_manifest_reviewer_access(db, principal, draft, source_guard)
    if record is None:
        raise HTTPException(404, "Experience review not found.")

    # Resolve only the exact editions authorized above, independent of recent-signal pagination.
    sources = []
    for ref in record.source_refs:
        if ref["resource_type"] != "evidence":
            raise HTTPException(409, {"code": "stale_memory_review"})
        revision = db.scalar(select(IntelligenceSignalRevision).join(
            IntelligenceSignal, IntelligenceSignal.id == IntelligenceSignalRevision.signal_id
        ).where(
            IntelligenceSignal.space_id == record.space_id,
            IntelligenceSignal.current_revision_id == IntelligenceSignalRevision.revision_id,
            IntelligenceSignalRevision.revision_id == UUID(ref["resource_id"]),
            IntelligenceSignalRevision.version == ref["revision"],
        ))
        if not revision:
            raise HTTPException(409, {"code": "stale_memory_review"})
        sources.append({**ref, "title": revision.payload["title"], "url": revision.payload["url"]})
    return {"review_id": str(review_id), "draft_digest": binding.content_digest,
            "can_accept": not (needs_second_reader(record) and record.owner_user_id == principal.user_id),
            "record": memory_record_out(record), "sources": sources}
