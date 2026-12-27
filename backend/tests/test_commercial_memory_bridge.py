from __future__ import annotations

import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models  # noqa: F401
from app.api.commercial_memory import router as memory_router
from app.api.commercial_workspace import router as workspace_router
from app.db.base import Base
from app.db.session import get_db
from app.models.commercial_identity import CommercialCredential
from app.models.commercial_workspace import CommercialDraft, OrganizationProfile
from app.models.decision_studio_entities import KnowledgeSpace, KnowledgeSpaceMembership
from app.models.entities import User
from app.schemas.commercial_memory import MemoryCandidateCreate, MemoryScope, MemorySourceRef
from app.schemas.commercial_workspace import DraftCreate, DraftUpdate, ReviewDecision
from app.services import commercial_workspace
from app.services.commercial_identity import Principal, current_principal
from app.services.commercial_memory_bridge import CommercialMemoryRuntime, assert_manifest_reviewer_access, submit_memory_review
from app.services.commercial_memory_transport import MemoryBindingSettings, MemoryHTTPTransport, MemoryTransportError


@pytest.fixture
def ctx(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'memory-bridge.sqlite'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    owner, reviewer, space = uuid4(), uuid4(), uuid4()
    with Session(engine) as db:
        db.add_all([User(id=owner, name="synthetic owner"), User(id=reviewer, name="synthetic reviewer")])
        db.flush()
        db.add_all([CommercialCredential(user_id=owner, username="memory-owner", password_hash="not-used", is_active=True),
                    CommercialCredential(user_id=reviewer, username="memory-reviewer", password_hash="not-used", is_active=True)])
        db.add(KnowledgeSpace(id=space, owner_user_id=owner, name="synthetic", status="active"))
        db.flush()
        db.add(KnowledgeSpaceMembership(space_id=space, member_id=str(reviewer), role="reviewer"))
        db.add(OrganizationProfile(space_id=space, revision=1, payload={"memory_policy": {
            "memmy_enabled": True, "memos_enabled": True, "team_promotion_enabled": True}}))
        db.commit()
    access = {"reader": True, "reviewer": True}
    runtime = CommercialMemoryRuntime(source_guard=lambda *args: access["reader"],
        source_subject_allowed=lambda *args: access["reviewer"])
    scope, principal = MemoryScope(space_id=space, actor_id=owner), Principal(owner)
    yield engine, runtime, scope, principal, Principal(reviewer), access
    engine.dispose()


def candidate(key="bridge-candidate", **kwargs):
    return MemoryCandidateCreate(idempotency_key=key, content="SYNTHETIC PRIVATE EXPERIENCE: confirm source permission",
        source_refs=(MemorySourceRef(resource_type="evidence", resource_id="synthetic-revision", revision=1, content_digest="a" * 64),), **kwargs)


def accept_review(db, review, principal, source_guard=None):
    return commercial_workspace.decide_review(db, principal, UUID(review["id"]), ReviewDecision(
        expected_revision=review["draft_revision"], expected_digest=review["content_digest"], decision="approved", reason="synthetic reviewed"),
        memory_source_guard=source_guard or (lambda *args: True))


def test_manifest_never_exposes_private_body_and_actual_reviewer_is_preserved(ctx):
    engine, runtime, scope, owner, reviewer, access = ctx
    with Session(engine) as db:
        service = runtime.service(scope)
        record = service.propose(db, scope=scope, principal=owner, request=candidate(audience="project"))
        review = submit_memory_review(db, service, scope, owner, record.id)
        draft = db.get(CommercialDraft, UUID(review["draft_id"]))
        assert record.content not in json.dumps(draft.content)
        assert "source_refs" not in draft.content and "synthetic-revision" not in json.dumps(draft.content)
        accept_review(db, review, reviewer)
        access["reviewer"] = False
        with pytest.raises(HTTPException):
            service.approve(db, scope=scope, principal=owner, memory_id=record.id, expected_digest=record.content_digest,
                expected_revision=1, review_ref=review["id"])
        access["reviewer"] = True
        service.approve(db, scope=scope, principal=owner, memory_id=record.id, expected_digest=record.content_digest,
            expected_revision=1, review_ref=review["id"])
        assert record.reviewer_user_id == reviewer.user_id and record.reviewer_user_id != owner.user_id
        assert service.recall(db, scope=scope, principal=owner, query="source").items
        commercial_workspace.update_draft(db, owner, draft.id, DraftUpdate(expected_revision=1, content={"modified": True}))
        assert service.recall(db, scope=scope, principal=owner, query="source").items == []


def test_personal_review_cannot_be_signed_by_another_space_reviewer(ctx):
    engine, runtime, scope, owner, reviewer, _ = ctx
    with Session(engine) as db:
        service = runtime.service(scope)
        record = service.propose(db, scope=scope, principal=owner, request=candidate())
        review = submit_memory_review(db, service, scope, owner, record.id)
        with pytest.raises(HTTPException):
            accept_review(db, review, reviewer)
        with pytest.raises(HTTPException):
            service.approve(db, scope=scope, principal=owner, memory_id=record.id, expected_digest=record.content_digest,
                expected_revision=1, review_ref=review["id"])


def test_sales_reviewer_can_submit_own_manifest_without_general_draft_write(ctx):
    engine, runtime, scope, _, reviewer, _ = ctx
    reviewer_scope = scope.model_copy(update={"actor_id": reviewer.user_id})
    with Session(engine) as db:
        service = runtime.service(reviewer_scope)
        record = service.propose(db, scope=reviewer_scope, principal=reviewer, request=candidate("reviewer-personal"))
        with pytest.raises(HTTPException):
            commercial_workspace.create_draft(db, reviewer, DraftCreate(space_id=scope.space_id, title="generic",
                content={"arbitrary": "write"}, idempotency_key="not-allowed"))
        review = submit_memory_review(db, service, reviewer_scope, reviewer, record.id)
        accept_review(db, review, reviewer, runtime.source_guard)
        service.approve(db, scope=reviewer_scope, principal=reviewer, memory_id=record.id,
            expected_digest=record.content_digest, expected_revision=1, review_ref=review["id"])
        assert record.reviewer_user_id == reviewer.user_id and record.status == "approved"
        with pytest.raises(HTTPException):
            commercial_workspace.create_draft(db, reviewer, DraftCreate(space_id=scope.space_id, title="forged",
                kind="experience", content={"type": "approved_experience_manifest_v1", "memory_id": str(uuid4())},
                idempotency_key="forged-internal"), memory_manifest=True, memory_source_guard=runtime.source_guard)
        with pytest.raises(ValidationError):
            DraftCreate(space_id=scope.space_id, title="request cannot set internal flag", content={},
                idempotency_key="extra-field", memory_manifest=True)


@pytest.fixture
def fake_http():
    state = {"calls": [], "mode": "normal"}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["calls"].append((self.command, self.path, body, self.headers.get("Authorization")))
            if state["mode"] == "redirect":
                self.send_response(302)
                self.send_header("Location", "/unexpected-target")
                self.end_headers()
                return
            if state["mode"] == "large":
                result = {"body": "x" * 4096}
            elif self.path == "/product/add":
                result = {"code": 200, "data": [{"memory_id": "synthetic-core-id", "cube_id": "isolated-cube"}]}
            elif self.path == "/product/search":
                result = {"code": 200, "data": {"text_mem": [{"cube_id": "isolated-cube", "memories": [{"id": "synthetic-core-id"}]}]}}
            elif self.path == "/product/delete_memory":
                result = {"code": 200, "data": {"status": "success"}}
            elif self.path.endswith("/add"):
                result = {"id": "synthetic-remote-id", "status": "resolving"}
            elif self.path.endswith("/search"):
                result = {"injectedContext": "UNTRUSTED PROVIDER TEXT", "debug": {"sourceMemoryIds": ["synthetic-remote-id", "unregistered"]}}
            else:
                result = {"ok": True, "id": "synthetic-remote-id"}
            encoded = json.dumps(result).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        do_DELETE = do_POST

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", state
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def settings(scope, base_url, **kwargs):
    values = dict(provider="memmy", binding_key="synthetic-loopback", space_id=scope.space_id,
        owner_user_id=scope.actor_id, enabled=True, base_url=base_url, token=SecretStr("synthetic-server-token"),
        query_export_enabled=True, record_export_enabled=True, processing_authorized=True,
        approved_source_refs=candidate().source_refs)
    values.update(kwargs)
    return MemoryBindingSettings(**values)


def test_real_http_transport_redirect_size_scope_and_secret_boundaries(ctx, fake_http):
    _, _, scope, _, _, _ = ctx
    url, state = fake_http
    config = settings(scope, url)
    assert "synthetic-server-token" not in repr(config)
    transport = MemoryHTTPTransport(config)
    assert transport("POST", "/api/v1/memory/add", {"content": "synthetic"})["id"] == "synthetic-remote-id"
    assert state["calls"][0][3] == "Bearer synthetic-server-token"
    state["mode"] = "redirect"
    with pytest.raises(MemoryTransportError, match="redirect"):
        transport("POST", "/api/v1/memory/add", {"content": "synthetic"})
    assert len(state["calls"]) == 2  # No redirect request and no retry.
    state["mode"] = "large"
    with pytest.raises(MemoryTransportError, match="too_large"):
        MemoryHTTPTransport(settings(scope, url, max_response_bytes=256))("POST", "/api/v1/memory/search", {"query": "synthetic"})
    with pytest.raises(MemoryTransportError, match="path_not_allowed"):
        transport("POST", "/product/add", {})
    with pytest.raises(ValidationError):
        settings(scope, "https://external.example.invalid")
    with pytest.raises(ValidationError):
        settings(scope, url + "?token=not-allowed")
    with pytest.raises(MemoryTransportError, match="disabled"):
        MemoryHTTPTransport(settings(scope, url, enabled=False))


def test_api_explicit_authorized_http_path_and_default_no_external_calls(ctx, fake_http):
    engine, runtime, scope, owner, _, access = ctx
    url, state = fake_http
    app = FastAPI()
    app.include_router(memory_router)
    app.include_router(workspace_router)
    app.state.commercial_memory_runtime = replace(runtime, bindings=(settings(scope, url),))
    def db_dep():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db] = db_dep
    app.dependency_overrides[current_principal] = lambda: owner
    prefix = f"/api/commercial/spaces/{scope.space_id}/memories"
    with TestClient(app) as client:
        data = candidate(destination="memmy").model_dump(mode="json")
        assert client.post(prefix + "/candidates", json={**data, "actor_id": str(uuid4())}).status_code == 422
        response = client.post(prefix + "/candidates", json=data)
        assert response.status_code == 201, response.text
        record = response.json()
        record_url = prefix + "/" + record["id"]
        assert state["calls"] == []
        review = client.post(record_url + "/review").json()
        assert client.post(f"/api/reviews/{review['id']}/decision", json={"expected_revision": review["draft_revision"],
            "expected_digest": review["content_digest"], "decision": "approved", "reason": "synthetic consent"}).status_code == 200
        assert client.post(record_url + "/approve", json={"review_id": review["id"],
            "expected_digest": record["content_digest"], "expected_revision": 1}).status_code == 200
        app.state.commercial_memory_runtime = replace(runtime, bindings=(settings(scope, url, processing_authorized=False),))
        assert client.post(record_url + "/publish").status_code == 403
        assert state["calls"] == []
        app.state.commercial_memory_runtime = replace(runtime, bindings=(settings(scope, url),))
        published = client.post(record_url + "/publish")
        assert published.status_code == 200, published.text
        assert published.json()["status"] == "stored_processing_required"
        assert client.post(record_url + "/publish").status_code == 200 and len(state["calls"]) == 1
        assert state["calls"][0][2]["deferProcessing"] is False
        local = client.post(prefix + "/recall", json={"query": "source"}).json()
        assert local["items"][0]["retrieval_mode"] == "local_lexical" and len(state["calls"]) == 1
        app.state.commercial_memory_runtime = replace(runtime, bindings=(settings(scope, url, processing_authorized=False),))
        denied_query = client.post(prefix + "/recall", json={"query": "source", "use_providers": True}).json()
        assert denied_query["provider_status"]["memmy"] == "external_query_not_authorized" and len(state["calls"]) == 1
        app.state.commercial_memory_runtime = replace(runtime, bindings=(settings(scope, url),))
        remote = client.post(prefix + "/recall", json={"query": "source", "use_providers": True}).json()
        assert remote["items"][0]["content"] == record["content"]
        assert remote["items"][0]["retrieval_mode"] == "provider_ranked"
        assert len(remote["items"]) == 1 and len(state["calls"]) == 2
        access["reader"] = False
        assert client.post(prefix + "/recall", json={"query": "source", "use_providers": True}).json()["items"] == []
        assert client.post(record_url + "/revoke", json={"reason": "synthetic withdrawal"}).status_code == 200
        assert client.post(record_url + "/delete-projection").json()["status"] == "deleted"
        assert len(state["calls"]) == 3
        assert state["calls"][-1][0:2] == ("DELETE", "/api/v1/memory/synthetic-remote-id")


def test_scope_disclosure_requires_profile_and_exact_source_grants(ctx, fake_http):
    engine, runtime, scope, owner, _, _ = ctx
    url, state = fake_http
    runtime = replace(runtime, bindings=(settings(scope, url, approved_source_refs=()),))
    with Session(engine) as db:
        service = runtime.service(scope)
        record = service.propose(db, scope=scope, principal=owner, request=candidate(destination="memmy"))
        review = submit_memory_review(db, service, scope, owner, record.id)
        accept_review(db, review, owner)
        service.approve(db, scope=scope, principal=owner, memory_id=record.id, expected_digest=record.content_digest,
            expected_revision=1, review_ref=review["id"])
        with pytest.raises(HTTPException):
            service.publish(db, scope=scope, principal=owner, memory_id=record.id)
        assert state["calls"] == []
        profile = db.get(OrganizationProfile, scope.space_id)
        profile.payload = {"memory_policy": {"memmy_enabled": False}}
        db.commit()
        service = replace(runtime, bindings=(settings(scope, url),)).service(scope)
        with pytest.raises(HTTPException):
            service.publish(db, scope=scope, principal=owner, memory_id=record.id)
        assert state["calls"] == []


def test_memos_core_real_http_projection_search_and_exact_delete(ctx, fake_http):
    engine, runtime, scope, owner, _, _ = ctx
    url, state = fake_http
    config = settings(scope, url, provider="memos", owner_user_id=None, binding_key="core-test",
        cube_id="isolated-cube", remote_user_id="configured-service-subject")
    service = replace(runtime, bindings=(config,)).service(scope)
    with Session(engine) as db:
        record = service.propose(db, scope=scope, principal=owner, request=candidate(destination="memos", audience="project"))
        review = submit_memory_review(db, service, scope, owner, record.id)
        accept_review(db, review, owner)
        service.approve(db, scope=scope, principal=owner, memory_id=record.id, expected_digest=record.content_digest,
            expected_revision=1, review_ref=review["id"])
        receipt = service.publish(db, scope=scope, principal=owner, memory_id=record.id)
        assert receipt.status == "written"
        result = service.recall(db, scope=scope, principal=owner, query="source", use_providers=True)
        assert result.items[0].retrieval_mode == "provider_ranked"
        service.revoke(db, scope=scope, principal=owner, memory_id=record.id, reason="synthetic cleanup")
        assert service.delete_projection(db, scope=scope, principal=owner, memory_id=record.id).status == "delete_unknown"
        assert [call[1] for call in state["calls"]] == ["/product/add", "/product/search", "/product/delete_memory"]
        assert set(state["calls"][-1][2]) == {"memory_ids", "writable_cube_ids"}
        assert state["calls"][0][2]["user_id"] == "configured-service-subject"


def test_central_decision_guard_checks_private_memory_before_closing_review(ctx):
    engine, runtime, scope, owner, reviewer, access = ctx
    with Session(engine) as db:
        service = runtime.service(scope)
        record = service.propose(db, scope=scope, principal=owner, request=candidate())
        review = submit_memory_review(db, service, scope, owner, record.id)
        draft = db.get(CommercialDraft, UUID(review["draft_id"]))
        with pytest.raises(HTTPException):
            assert_manifest_reviewer_access(db, reviewer, draft, runtime.source_guard)
        assert_manifest_reviewer_access(db, owner, draft, runtime.source_guard)
        access["reader"] = False
        with pytest.raises(HTTPException):
            assert_manifest_reviewer_access(db, owner, draft, runtime.source_guard)


def test_actual_intelligence_source_guard_invalidates_memory_on_revision_change(ctx):
    from app.services import commercial_intelligence as intel
    from app.schemas.commercial_intelligence import SourceCreate, ManualImport

    engine, _, scope, owner, reviewer, _ = ctx
    runtime = CommercialMemoryRuntime(source_guard=intel.source_guard, source_subject_allowed=intel.source_subject_allowed)
    with Session(engine) as db:
        src = intel.create_source(db, owner, SourceCreate(space_id=scope.space_id, idempotency_key="memory-source",
            name="Synthetic authorized source", entry_url="https://fixture.example/start", kind="policy",
            approved_domains=["fixture.example"], authorization_ref="synthetic-fixture-license", status="active", audience="owner"))
        src_id = UUID(src["id"])
        body = "合成政策：企业数字化转型申报。发布日期：2026-10-30。申报条件：仅合成测试。"
        signal = intel.manual_import(db, owner, src_id, ManualImport(idempotency_key="memory-doc-v1",
            url="https://fixture.example/memory-policy", title="合成政策", body=body, authorization_ref="synthetic fixture"))["signals"][0]
        request = MemoryCandidateCreate(idempotency_key="real-guard-memory", content="政策项目先核对申报条件与原文日期。",
            source_refs=(MemorySourceRef(resource_type="evidence", resource_id=signal["revision_id"],
                revision=signal["version"], content_digest=signal["content_sha256"]),))
        service = runtime.service(scope)
        record = service.propose(db, scope=scope, principal=owner, request=request)
        review = submit_memory_review(db, service, scope, owner, record.id)
        accept_review(db, review, owner, intel.source_guard)
        service.approve(db, scope=scope, principal=owner, memory_id=record.id, expected_digest=record.content_digest,
            expected_revision=1, review_ref=review["id"])
        assert service.recall(db, scope=scope, principal=owner, query="申报条件").items
        assert not intel.source_subject_allowed(db, scope.space_id, None, reviewer.user_id, request.source_refs)
        intel.manual_import(db, owner, src_id, ManualImport(idempotency_key="memory-doc-v2", url="https://fixture.example/memory-policy",
            title="合成政策", body=body + "更正：条件已变更。", authorization_ref="synthetic fixture"))
        assert service.recall(db, scope=scope, principal=owner, query="申报条件").items == []


def test_assessment_callback_separates_personal_project_arms_and_never_widens_project_scope(ctx, monkeypatch):
    from app.models.commercial_business import CommercialAccount, CommercialOpportunity

    engine, runtime, scope, owner, _, _ = ctx
    with Session(engine) as db:
        account = CommercialAccount(space_id=scope.space_id, name="Synthetic buyer", owner_id=owner.user_id,
            idempotency_key="memory-account", request_digest="a" * 64)
        db.add(account)
        db.flush()
        opportunity = CommercialOpportunity(space_id=scope.space_id, account_id=account.id, signal_id=uuid4(),
            title="Synthetic opportunity", owner_id=owner.user_id, next_action="verify source", idempotency_key="memory-opportunity", request_digest="b" * 64)
        db.add(opportunity)
        db.commit()
        service = runtime.service(scope)
        records = {}
        for audience in ("personal", "project"):
            record = service.propose(db, scope=scope, principal=owner, request=candidate(audience, audience=audience))
            review = submit_memory_review(db, service, scope, owner, record.id)
            accept_review(db, review, owner)
            service.approve(db, scope=scope, principal=owner, memory_id=record.id, expected_digest=record.content_digest,
                expected_revision=1, review_ref=review["id"])
            records[audience] = str(record.id)
        for mode, expected in (("none", []), ("memmy", [records["personal"]]), ("memos", [records["project"]]),
                               ("both", [records["personal"], records["project"]])):
            result = runtime.assessment_memory_recall(db, owner, scope.space_id, opportunity.id, "source", mode)
            assert [item["id"] for item in result["items"]] == expected
            assert result["content_persisted"] is False
            assert result["status"] == ("disabled" if mode == "none" else "local_only")
            assert "facts" not in result
        explicit_project = replace(runtime, opportunity_projects=((opportunity.id, uuid4()),))
        assert explicit_project.assessment_memory_recall(db, owner, scope.space_id, opportunity.id, "source", "memos")["items"] == []
        with pytest.raises(HTTPException):
            runtime.assessment_memory_recall(db, owner, scope.space_id, uuid4(), "source", "both")
        from app.services.commercial_intelligence import source_guard
        native = replace(explicit_project, source_guard=source_guard)
        with monkeypatch.context() as guarded:
            guarded.setattr(type(native), "service", lambda *_: pytest.fail("wrong project connector"))
            result = native.assessment_memory_recall(db, owner, scope.space_id, opportunity.id, "source", "memos")
            assert result["status"] == "local_only" and result["items"] == []
