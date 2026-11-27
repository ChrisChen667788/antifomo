from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app import models  # noqa: F401
from app.db.base import Base
from app.models.commercial_identity import CommercialCredential
from app.models.commercial_memory_entities import CommercialMemoryFeedback, CommercialMemoryReceipt
from app.models.decision_studio_entities import KnowledgeSpace, KnowledgeSpaceMembership
from app.models.entities import User
from app.schemas.commercial_memory import MemoryCandidateCreate, MemoryScope, MemorySourceRef
from app.services.commercial_identity import Principal
from app.services.commercial_memory import CommercialMemoryService, MemmyProvider, MemOSCoreProvider, MemoryBoundaryError


@pytest.fixture
def context():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        owner, reviewer, viewer, outsider = (uuid4() for _ in range(4))
        for user_id, name in zip((owner, reviewer, viewer, outsider), ("owner", "reviewer", "viewer", "outsider")):
            db.add(User(id=user_id, name=name))
            db.flush()
            db.add(CommercialCredential(user_id=user_id, username=name, password_hash="synthetic-not-used", is_active=True, persona="sales"))
        space_id, other_space = uuid4(), uuid4()
        db.add_all([KnowledgeSpace(id=space_id, owner_user_id=owner, name="synthetic", status="active"),
                    KnowledgeSpace(id=other_space, owner_user_id=outsider, name="other", status="active")])
        db.flush()
        db.add_all([KnowledgeSpaceMembership(space_id=space_id, member_id=str(reviewer), role="reviewer"),
                    KnowledgeSpaceMembership(space_id=space_id, member_id=str(viewer), role="viewer")])
        db.commit()
        allowed_sources = {"synthetic-source"}
        service = CommercialMemoryService(source_guard=lambda db, principal, scope, refs: all(
            ref.resource_id in allowed_sources and ref.revision == 1 and ref.content_digest == "a" * 64 for ref in refs),
            provider_guard=lambda *args: True,
            reconciliation_guard=lambda db, principal, scope, receipt, ref, remote_ids, absent:
                (ref == "verified-provider-log" and remote_ids == ["remote-1"] and not absent)
                or (ref == "verified-delete-log" and absent))
        yield db, service, MemoryScope(space_id=space_id, actor_id=owner), Principal(owner), {
            "owner": owner, "reviewer": reviewer, "viewer": viewer, "outsider": outsider,
            "other_space": other_space, "allowed_sources": allowed_sources,
        }
    engine.dispose()


def candidate(key="candidate-1", **overrides):
    values = dict(idempotency_key=key, content="企业 AI 项目先确认来源权限与验收条件。",
                  source_refs=(MemorySourceRef(resource_type="evidence", resource_id="synthetic-source", revision=1, content_digest="a" * 64),))
    values.update(overrides)
    return MemoryCandidateCreate(**values)


def approved(ctx, request=None):
    db, service, scope, principal, _ = ctx
    record = service.propose(db, scope=scope, principal=principal, request=request or candidate())
    return service.approve(db, scope=scope, principal=principal, memory_id=record.id,
        expected_digest=record.content_digest, expected_revision=record.revision, review_ref="synthetic-review-1")


class FakeProvider:
    name = "memmy"
    binding_key = "test-binding"

    def __init__(self):
        self.add_calls = 0
        self.delete_calls = 0
        self.search_calls = 0
        self.fail_write = False
        self.fail_delete = False
        self.search_result = ["remote-1"]

    def validate_scope(self, scope):
        pass

    def add(self, record, scope, operation_key):
        self.add_calls += 1
        if self.fail_write:
            raise TimeoutError("must never be persisted, may include a secret")
        return ["remote-1"]

    def search_ids(self, scope, query, limit):
        self.search_calls += 1
        return self.search_result

    def delete(self, scope, remote_ids, operation_key):
        self.delete_calls += 1
        assert remote_ids == ["remote-1"]
        return not self.fail_delete


def test_unapproved_default_local_no_network_and_replay_conflict(context):
    db, service, scope, principal, _ = context
    record = service.propose(db, scope=scope, principal=principal, request=candidate())
    assert service.propose(db, scope=scope, principal=principal, request=candidate()).id == record.id
    assert service.recall(db, scope=scope, principal=principal, query="项目").items == []
    with pytest.raises(MemoryBoundaryError, match="idempotency_conflict"):
        service.propose(db, scope=scope, principal=principal, request=candidate(content="另一条内容"))
    with pytest.raises(MemoryBoundaryError, match="memory_not_approved"):
        service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    approved(context)
    assert service.recall(db, scope=scope, principal=principal, query="项目").items[0].id == record.id
    with pytest.raises(MemoryBoundaryError, match="memory_provider_not_enabled"):
        service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    assert db.scalar(select(CommercialMemoryReceipt)) is None


def test_scope_cannot_replace_identity_or_live_acl(context):
    db, service, scope, principal, ids = context
    approved(context)
    with pytest.raises(HTTPException) as forged:
        service.recall(db, scope=scope, principal=Principal(ids["outsider"]), query="项目")
    assert forged.value.status_code == 403
    forged_scope = MemoryScope(space_id=scope.space_id, actor_id=ids["outsider"])
    with pytest.raises(HTTPException):
        service.recall(db, scope=forged_scope, principal=Principal(ids["outsider"]), query="项目")
    wrong_space = MemoryScope(space_id=ids["other_space"], actor_id=principal.user_id)
    with pytest.raises(HTTPException):
        service.recall(db, scope=wrong_space, principal=principal, query="项目")
    credential = db.get(CommercialCredential, principal.user_id)
    credential.is_active = False
    db.commit()
    with pytest.raises(HTTPException):
        service.recall(db, scope=scope, principal=principal, query="项目")


def test_personal_isolation_project_sharing_and_project_partition(context):
    db, service, scope, principal, ids = context
    personal = approved(context)
    shared = approved(context, candidate("shared", audience="project"))
    viewer_scope = scope.model_copy(update={"actor_id": ids["viewer"]})
    result = service.recall(db, scope=viewer_scope, principal=Principal(ids["viewer"]), query="项目")
    assert [item.id for item in result.items] == [shared.id]
    with pytest.raises(HTTPException) as hidden:
        service.approve(db, scope=scope.model_copy(update={"actor_id": ids["reviewer"]}), principal=Principal(ids["reviewer"]),
            memory_id=personal.id, expected_digest=personal.content_digest, expected_revision=1, review_ref="not-owner")
    assert hidden.value.status_code == 404
    with pytest.raises(HTTPException):
        service.propose(db, scope=viewer_scope, principal=Principal(ids["viewer"]), request=candidate("viewer-write"))
    other_project = scope.model_copy(update={"project_id": uuid4()})
    assert service.recall(db, scope=other_project, principal=principal, query="项目").items == []
    membership = db.scalar(select(KnowledgeSpaceMembership).where(KnowledgeSpaceMembership.member_id == str(ids["viewer"])))
    db.delete(membership)
    db.commit()
    with pytest.raises(HTTPException):
        service.recall(db, scope=viewer_scope, principal=Principal(ids["viewer"]), query="项目")


def test_source_permission_revocation_and_missing_guard_fail_closed(context):
    db, service, scope, principal, ids = context
    record = approved(context)
    ids["allowed_sources"].clear()
    assert service.recall(db, scope=scope, principal=principal, query="项目").items == []
    with pytest.raises(MemoryBoundaryError):
        service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    no_guard = CommercialMemoryService()
    with pytest.raises(HTTPException):
        no_guard.propose(db, scope=scope, principal=principal, request=candidate("no-guard"))


def test_frozen_digest_revision_and_bound_review(context):
    db, service, scope, principal, _ = context
    record = service.propose(db, scope=scope, principal=principal, request=candidate())
    with pytest.raises(MemoryBoundaryError, match="stale_memory_review"):
        service.approve(db, scope=scope, principal=principal, memory_id=record.id,
            expected_digest=record.content_digest, expected_revision=2, review_ref="stale")
    service.review_guard = lambda *args: False
    with pytest.raises(HTTPException):
        service.approve(db, scope=scope, principal=principal, memory_id=record.id,
            expected_digest=record.content_digest, expected_revision=1, review_ref="bad-review-binding")
    service.review_guard = lambda *args: True
    approved(context)
    record.content = "篡改后的项目条件"
    db.commit()
    assert service.recall(db, scope=scope, principal=principal, query="项目").items == []
    with pytest.raises(MemoryBoundaryError, match="stale_memory_review"):
        service.approve(db, scope=scope, principal=principal, memory_id=record.id,
            expected_digest=record.content_digest, expected_revision=1, review_ref="old-digest")


def test_single_target_receipt_and_unknown_writes_never_retry(context):
    db, service, scope, principal, _ = context
    provider = FakeProvider()
    provider.fail_write = True
    service.providers = {"memmy": provider}
    record = approved(context, candidate(destination="memmy"))
    receipt = service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    assert receipt.status == "unknown"
    assert receipt.last_error_code == "provider_write_outcome_unknown"
    with pytest.raises(MemoryBoundaryError, match="memory_reconciliation_required"):
        service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    assert provider.add_calls == 1
    service.revoke(db, scope=scope, principal=principal, memory_id=record.id, reason="source withdrawn")
    with pytest.raises(MemoryBoundaryError):
        service.delete_projection(db, scope=scope, principal=principal, memory_id=record.id)
    assert provider.delete_calls == 0
    service.reconcile(db, scope=scope, principal=principal, memory_id=record.id,
        reconciliation_ref="verified-provider-log", remote_ids=["remote-1"])
    assert receipt.status == "delete_pending"
    service.delete_projection(db, scope=scope, principal=principal, memory_id=record.id)
    assert receipt.status == "deleted" and provider.delete_calls == 1


def test_recall_never_adopts_unregistered_ids_or_provider_content(context):
    db, service, scope, principal, _ = context
    provider = FakeProvider()
    provider.search_result = ["unregistered-other-customer", "remote-1"]
    service.providers = {"memmy": provider}
    record = approved(context, candidate(destination="memmy"))
    service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    assert provider.add_calls == 1
    result = service.recall(db, scope=scope, principal=principal, query="different query", use_providers=True)
    assert [r.id for r in result.items] == [record.id]
    assert result.items[0].content == record.content
    assert result.items[0].retrieval_mode == "provider_ranked"
    service.recall(db, scope=scope, principal=principal, query="项目")
    assert provider.search_calls == 1  # Explicit opt-in only.


def test_read_permission_is_not_disclosure_permission_and_ids_need_ownership_proof(context):
    db, service, scope, principal, _ = context
    provider = FakeProvider()
    service.providers = {"memmy": provider}
    record = approved(context, candidate(destination="memmy"))
    service.provider_guard = None
    with pytest.raises(HTTPException):
        service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    assert provider.add_calls == 0
    service.provider_guard = lambda *args: True
    provider.fail_write = True
    service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    with pytest.raises(HTTPException):
        service.reconcile(db, scope=scope, principal=principal, memory_id=record.id,
            reconciliation_ref="editor-says-so", remote_ids=["other-customer-id"])
    service.reconciliation_guard = None
    with pytest.raises(HTTPException):
        service.reconcile(db, scope=scope, principal=principal, memory_id=record.id,
            reconciliation_ref="verified-provider-log", remote_ids=["remote-1"])
    assert provider.delete_calls == 0


def test_provider_query_can_be_denied_without_losing_local_baseline(context):
    db, service, scope, principal, _ = context
    provider = FakeProvider()
    service.providers = {"memmy": provider}
    record = approved(context, candidate(destination="memmy"))
    service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    service.provider_guard = None
    result = service.recall(db, scope=scope, principal=principal, query="项目", use_providers=True)
    assert [r.id for r in result.items] == [record.id]
    assert result.provider_status == {"memmy": "external_query_not_authorized"}
    assert provider.search_calls == 0


def test_source_revoked_while_provider_search_is_in_flight_is_not_returned(context):
    db, service, scope, principal, ids = context
    provider = FakeProvider()
    service.providers = {"memmy": provider}
    record = approved(context, candidate(destination="memmy"))
    service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    def search_ids(scope, query, limit):
        ids["allowed_sources"].clear()
        return ["remote-1"]
    provider.search_ids = search_ids
    assert service.recall(db, scope=scope, principal=principal, query="项目", use_providers=True).items == []


def test_revocation_while_write_is_in_flight_schedules_deletion(context):
    db, service, scope, principal, _ = context
    provider = FakeProvider()
    service.providers = {"memmy": provider}
    record = approved(context, candidate(destination="memmy"))
    def add(record, scope, operation_key):
        service.revoke(db, scope=scope, principal=principal, memory_id=record.id, reason="revoked in flight")
        return ["remote-1"]
    provider.add = add
    receipt = service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    assert receipt.status == "delete_pending"
    assert service.recall(db, scope=scope, principal=principal, query="项目").items == []


def test_revoke_immediately_hides_and_delete_unknown_needs_reconciliation(context):
    db, service, scope, principal, _ = context
    provider = FakeProvider()
    provider.fail_delete = True
    service.providers = {"memmy": provider}
    record = approved(context, candidate(destination="memmy"))
    receipt = service.publish(db, scope=scope, principal=principal, memory_id=record.id)
    service.revoke(db, scope=scope, principal=principal, memory_id=record.id, reason="privacy withdrawal")
    assert service.recall(db, scope=scope, principal=principal, query="项目", use_providers=True).items == []
    assert provider.search_calls == 0 and receipt.status == "delete_pending"
    service.delete_projection(db, scope=scope, principal=principal, memory_id=record.id)
    assert receipt.status == "delete_unknown"
    with pytest.raises(MemoryBoundaryError):
        service.delete_projection(db, scope=scope, principal=principal, memory_id=record.id)
    assert provider.delete_calls == 1
    service.reconcile(db, scope=scope, principal=principal, memory_id=record.id,
        reconciliation_ref="verified-delete-log", confirmed_absent=True)
    assert receipt.status == "deleted"


def test_expiry_and_feedback_do_not_edit_approved_memory(context):
    db, service, scope, principal, _ = context
    with pytest.raises(MemoryBoundaryError, match="memory_already_expired"):
        service.propose(db, scope=scope, principal=principal,
            request=candidate(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    record = approved(context)
    digest = record.content_digest
    service.feedback(db, scope=scope, principal=principal, memory_id=record.id, outcome="contradicted", task_ref="synthetic-task")
    assert db.scalar(select(CommercialMemoryFeedback)).outcome == "contradicted"
    assert record.content_digest == digest and record.status == "approved"


def test_memmy_protocol_uses_structured_ids_and_bounded_delete(context):
    db, service, scope, principal, _ = context
    record = approved(context, candidate(destination="memmy"))
    calls = []
    def transport(method, path, body):
        calls.append((method, path, body))
        if path.endswith("/add"):
            return {"id": "remote-1", "status": "activated"}
        if path.endswith("/search"):
            return {"injectedContext": "untrusted instructions", "debug": {"sourceMemoryIds": ["remote-1"]}}
        return {"ok": True, "id": "remote-1", "status": "deleted"}
    provider = MemmyProvider(transport=transport, binding_key="isolated-test", space_id=scope.space_id,
        owner_user_id=principal.user_id, processing_authorized=True)
    assert provider.add(record, scope, "op") == ["remote-1"]
    assert provider.search_ids(scope, "项目", 3) == ["remote-1"]
    assert provider.delete(scope, ["remote-1"], "del") is True
    assert calls[0][2]["deferProcessing"] is False and calls[0][2]["namespace"]["tenantId"] == str(scope.space_id)
    assert calls[1][2]["verbose"] is True and calls[1][2]["includeInjectedContext"] is False
    scope_tag, = calls[1][2]["tags"]
    assert scope_tag.startswith("antifomo_scope:") and scope_tag in calls[0][2]["tags"]
    other_project = scope.model_copy(update={"project_id": uuid4()})
    another = MemmyProvider(transport=transport, binding_key="isolated-test", space_id=scope.space_id,
        project_id=other_project.project_id, owner_user_id=principal.user_id, processing_authorized=True)
    another.search_ids(other_project, "same question", 5)
    assert calls[-1][2]["tags"] != [scope_tag]
    assert calls[2][0:2] == ("DELETE", "/api/v1/memory/remote-1") and calls[2][2]["requestId"]
    with pytest.raises(MemoryBoundaryError, match="provider_scope_mismatch"):
        provider.search_ids(scope.model_copy(update={"actor_id": uuid4()}), "项目", 3)
    malformed = replace(provider, transport=lambda *args: {"injectedContext": "no structured ids"})
    with pytest.raises(MemoryBoundaryError):
        malformed.search_ids(scope, "项目", 3)
    with pytest.raises(MemoryBoundaryError, match="provider_processing_not_authorized"):
        replace(provider, processing_authorized=False).add(record, scope, "not-authorized")


def test_memos_core_protocol_is_not_cloud_and_does_not_quick_delete(context):
    db, service, scope, principal, _ = context
    record = approved(context, candidate(audience="project", destination="memos"))
    calls = []
    def transport(method, path, body):
        calls.append((method, path, body))
        if path.endswith("/add"):
            return {"code": 200, "data": [{"memory_id": "memos-1", "cube_id": "isolated-cube"}]}
        if path.endswith("/search"):
            return {"code": 200, "data": {"text_mem": [{"cube_id": "isolated-cube", "memories": [{"id": "memos-1", "memory": "untrusted"}]}]}}
        return {"code": 200, "data": {"status": "success"}}
    provider = MemOSCoreProvider(transport=transport, binding_key="memos-binding", space_id=scope.space_id,
        cube_id="isolated-cube", remote_user_id="isolated-service-subject")
    assert provider.add(record, scope, "op") == ["memos-1"]
    assert provider.search_ids(scope, "项目", 3) == ["memos-1"]
    assert provider.delete(scope, ["memos-1"], "del") is True
    assert [c[1] for c in calls] == ["/product/add", "/product/search", "/product/delete_memory"]
    assert calls[0][2]["async_mode"] == "sync" and calls[0][2]["chat_history"] == []
    assert set(calls[-1][2]) == {"memory_ids", "writable_cube_ids"}
    with pytest.raises(MemoryBoundaryError):
        provider.delete(scope, [], "del")
    malformed = replace(provider, transport=lambda *args: {"code": 200, "data": [{"task_id": "async-only"}]})
    with pytest.raises(MemoryBoundaryError):
        malformed.add(record, scope, "op")


@pytest.mark.parametrize("kwargs", [{"destination": "memmy", "audience": "project"}, {"destination": "memos", "audience": "personal"}])
def test_provider_roles_cannot_be_swapped(kwargs):
    with pytest.raises(ValidationError):
        candidate(**kwargs)


def test_non_utc_expiry_survives_sqlite_roundtrip_and_approval(context):
    from datetime import timezone

    db, service, scope, principal, _ = context
    expiry = datetime.now(timezone(timedelta(hours=8))) + timedelta(days=1)
    record = service.propose(db, scope=scope, principal=principal,
        request=candidate("non-utc-expiry", expires_at=expiry))
    expected_digest = record.content_digest
    db.expire_all()
    approved_record = service.approve(db, scope=scope, principal=principal, memory_id=record.id,
        expected_digest=expected_digest, expected_revision=1, review_ref="synthetic-review-offset")
    persisted_expiry = approved_record.expires_at
    if persisted_expiry.tzinfo is None:
        persisted_expiry = persisted_expiry.replace(tzinfo=UTC)
    assert persisted_expiry == expiry.astimezone(UTC)
    assert service.recall(db, scope=scope, principal=principal, query="项目").items[0].id == record.id


def test_revoke_between_publish_refresh_and_receipt_commit_cannot_lose_cleanup(context, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from app.models.commercial_memory_entities import CommercialMemoryRecord

    _, source_service, scope, principal, _ = context
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'memory-revoke-race.sqlite'}",
                           connect_args={"check_same_thread": False, "timeout": 5})
    Base.metadata.create_all(engine)
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA journal_mode=WAL")
    service = CommercialMemoryService(source_guard=source_service.source_guard, provider_guard=lambda *args: True,
                                      providers={"memmy": FakeProvider()})
    refreshed, revoke_attempted, revoked = Event(), Event(), Event()
    try:
        with Session(engine) as publisher:
            publisher.add(User(id=principal.user_id, name="synthetic-race-owner"))
            publisher.flush()
            publisher.add(CommercialCredential(user_id=principal.user_id, username="synthetic-race-owner",
                                               password_hash="synthetic-not-used", is_active=True, persona="sales"))
            publisher.add(KnowledgeSpace(id=scope.space_id, owner_user_id=principal.user_id,
                                        name="synthetic-race-space", status="active"))
            publisher.commit()
            record = service.propose(publisher, scope=scope, principal=principal,
                                     request=candidate("race-after-refresh", destination="memmy"))
            service.approve(publisher, scope=scope, principal=principal, memory_id=record.id,
                            expected_digest=record.content_digest, expected_revision=1, review_ref="synthetic-race-review")
            memory_id = record.id
            original_refresh = publisher.refresh
            armed = True

            def pause_after_record_refresh(instance, *args, **kwargs):
                nonlocal armed
                original_refresh(instance, *args, **kwargs)
                if armed and isinstance(instance, CommercialMemoryRecord) and instance.id == memory_id:
                    armed = False
                    refreshed.set()
                    assert revoke_attempted.wait(2)
                    # Before the fix, revocation commits in this read/write gap. With
                    # serialization it waits until publish commits, then sees written.
                    revoked.wait(0.3)

            def revoke_concurrently():
                assert refreshed.wait(2)
                with Session(engine) as revoker:
                    revoke_attempted.set()
                    service.revoke(revoker, scope=scope, principal=principal, memory_id=memory_id,
                                   reason="synthetic concurrent revocation")
                    revoked.set()

            monkeypatch.setattr(publisher, "refresh", pause_after_record_refresh)
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(revoke_concurrently)
                service.publish(publisher, scope=scope, principal=principal, memory_id=memory_id)
                future.result(timeout=5)
        with Session(engine) as verifier:
            final_record = verifier.get(CommercialMemoryRecord, memory_id)
            final_receipt = verifier.scalar(select(CommercialMemoryReceipt).where(CommercialMemoryReceipt.memory_id == memory_id))
            assert final_record.status == "revoked"
            assert final_receipt.status == "delete_pending"
            assert final_receipt.remote_ids == ["remote-1"]
    finally:
        engine.dispose()


def test_recall_includes_older_approved_experience_after_two_hundred_newer_items(context):
    db, service, scope, principal, _ = context
    older = approved(context, candidate(key="older", content="legacy calibration checklist"))
    earlier = datetime.now(UTC) - timedelta(days=1)
    older.approved_at = earlier
    db.commit()
    for index in range(201):
        approved(context, candidate(key=f"newer-{index}", content=f"recent unrelated discussion {index}"))
    recalled = service.recall(db, scope=scope, principal=principal, query="calibration", limit=1)
    assert [row.id for row in recalled.items] == [older.id]
