"""Bind memory to shared review authority and explicit workspace/server policy."""
from __future__ import annotations
from datetime import datetime, UTC

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.commercial_memory_entities import CommercialMemoryRecord
from app.models.commercial_workspace import CommercialDraft, CommercialReviewBinding, OrganizationProfile
from app.models.decision_studio_entities import KnowledgeReviewThread
from app.schemas.commercial_memory import MemoryScope, MemorySourceRef
from app.schemas.commercial_workspace import DraftCreate, ReviewCreate
from app.services import commercial_workspace
from app.services.commercial_identity import utc, Principal, require_role
from app.services.commercial_memory import CommercialMemoryService, MemoryReviewProof, ReconciliationGuard, SourceGuard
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

    def review_guard(self, db, principal, record, review_ref, expected_digest, expected_revision):
        try:
            review_id = UUID(review_ref)
        except (ValueError, TypeError):
            return False
        binding = db.scalar(select(CommercialReviewBinding).where(CommercialReviewBinding.review_id == review_id)
                            .execution_options(populate_existing=True))
        thread = db.scalar(select(KnowledgeReviewThread).where(KnowledgeReviewThread.id == review_id)
                           .execution_options(populate_existing=True))
        if not binding or not thread or binding.purpose != "experience_promotion":
            return False
        draft = db.scalar(select(CommercialDraft).where(CommercialDraft.id == binding.draft_id)
                          .execution_options(populate_existing=True))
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

        require_role(db, space_id, principal)
        opportunity = db.get(CommercialOpportunity, opportunity_id, populate_existing=True)
        if opportunity is None or opportunity.space_id != space_id:
            raise HTTPException(404, "Opportunity not found in memory scope.")
        if mode not in {"none", "memmy", "memos", "both"}:
            raise HTTPException(422, "Unknown memory experiment mode.")
        selected = [] if mode == "none" else ["memmy", "memos"] if mode == "both" else [mode]
        items, statuses = [], {}
        mapping = dict(self.opportunity_projects)
        for name in selected:
            project_id = None if name == "memmy" else mapping.get(opportunity_id)
            scope = MemoryScope(space_id=space_id, project_id=project_id, actor_id=principal.user_id)
            service = self.service(scope)
            service.providers = {key: value for key, value in service.providers.items() if key == name}
            result = service.recall(db, scope=scope, principal=principal, query=query, limit=8, use_providers=True,
                destinations={"local", name}, audiences={"personal" if name == "memmy" else "project"})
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
            "project_id": str(record.project_id) if record.project_id else None,
            "owner_user_id": str(record.owner_user_id), "audience": record.audience, "destination": record.destination,
            "kind": record.kind, "content": record.content, "source_refs": record.source_refs,
            "content_digest": record.content_digest, "revision": record.revision, "status": record.status,
            "reviewer_user_id": str(record.reviewer_user_id) if record.reviewer_user_id else None,
            "review_ref": record.review_ref, "expires_at": record.expires_at, "created_at": record.created_at,
            "evidence_class": "reviewed_experience_not_authoritative_fact"}


def visible_material(db, service, scope, principal, row):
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
    rows = db.scalars(select(CommercialMemoryRecord).where(
        CommercialMemoryRecord.space_id == scope.space_id, CommercialMemoryRecord.project_id == scope.project_id,
        CommercialMemoryRecord.revoked_at.is_(None), CommercialMemoryRecord.status != "revoked",
        or_(CommercialMemoryRecord.audience == "project", CommercialMemoryRecord.owner_user_id == principal.user_id),
    ).order_by(CommercialMemoryRecord.created_at.desc(), CommercialMemoryRecord.id)
       .execution_options(populate_existing=True, yield_per=64))
    result = []
    visible_count = 0
    try:
        for row in rows:
            if visible_material(db, service, scope, principal, row):
                if visible_count >= offset:
                    result.append(memory_record_out(row))
                    if len(result) == limit:
                        break
                visible_count += 1
    finally:
        rows.close()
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
                                    source_guard: SourceGuard) -> None:
    """Call before the shared review decision is written, not only on promotion."""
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
    if not service._sources_allowed(db, scope, principal, record):
        raise HTTPException(403, "Reviewer cannot read the memory's current source revision.")
