from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.api.commercial_auth import router as auth_router
from app.api.task_envelopes import router as task_router
from app.api.workbuddy import router as workbuddy_router
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db
from app.models.commercial_identity import CommercialCredential, CommercialSession
from app.models.decision_studio_entities import KnowledgeSpaceMembership
from app.models.task_envelope_entities import TaskEnvelope
from app.services.commercial_identity import (
    CommercialTeamModeMiddleware, Principal, bootstrap_identity, current_principal,
    hash_password, require_role, token_digest, verify_password,
)

PASSWORD = "example-test-password-with-entropy-7!"


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr(get_settings(), "commercial_team_mode", True)
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        alice, a_space = bootstrap_identity(db, username="alice", password=PASSWORD, name="Alice", persona="sales", space_name="A")
        bob, b_space = bootstrap_identity(db, username="bob", password=PASSWORD, name="Bob", persona="sa", space_name="B")
        ids = {"alice": alice.id, "bob": bob.id, "A": a_space.id, "B": b_space.id}
    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(task_router)
    app.include_router(workbuddy_router)
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000"], allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type"])
    app.add_middleware(CommercialTeamModeMiddleware, allowed_routes=(("GET", r"/api/commercial/test/[0-9a-f-]{36}"),))

    def override_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_db

    @app.get("/api/commercial/test/{space_id}")
    def test_scope(space_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
        from uuid import UUID
        space = require_role(db, UUID(space_id), p)
        return {"space_id": str(space.id), "user_id": str(p.user_id)}

    @app.post("/api/tasks")
    def legacy():
        pytest.fail("Unmigrated handler must never run")

    with TestClient(app) as client:
        yield client, engine, ids
    engine.dispose()


def login(client, username):
    r = client.post("/api/commercial/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()["access_token"]


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def proposal(space_id, **extra):
    return {"request_id": "request-1", "mode": "plan", "capability_key": "commercial.research", "context_digest": "a" * 64, "plan_digest": "b" * 64, "content_digest": "c" * 64, "effects_digest": "d" * 64, "budget": {"max_tokens": 1000}, "required_scopes": ["task:read"], "idempotency_key": "same-client-key", "request_payload": {"space_id": str(space_id), "actor_id": "forged", "user_id": "forged"}, **extra}


def test_passwords_are_salted_and_never_stored_in_plaintext():
    one, two = hash_password(PASSWORD), hash_password(PASSWORD)
    assert one != two and PASSWORD not in one
    assert verify_password(PASSWORD, one)
    assert not verify_password("incorrect", one)
    with pytest.raises(ValueError):
        hash_password("short")


def test_new_auth_requires_identity_even_when_legacy_mode(setup, monkeypatch):
    client, _, ids = setup
    monkeypatch.setattr(get_settings(), "commercial_team_mode", False)
    assert client.get("/api/me", headers={"x-anti-fomo-actor-id": str(ids["alice"])}).status_code == 401
    assert client.get("/api/commercial/spaces").status_code == 401


def test_fake_actor_header_cannot_impersonate_or_cross_spaces(setup):
    client, _, ids = setup
    assert client.get("/api/me", headers={"x-anti-fomo-actor-id": str(ids["alice"])}).status_code == 401
    token = login(client, "bob")
    h = {**headers(token), "x-anti-fomo-actor-id": str(ids["alice"])}
    assert client.get("/api/me", headers=h).json()["user_id"] == str(ids["bob"])
    assert client.get(f'/api/commercial/test/{ids["A"]}', headers=h).status_code == 403
    assert client.get(f'/api/commercial/test/{ids["B"]}', headers=h).status_code == 200
    assert client.get(f'/api/commercial/test/{uuid4()}', headers=h).status_code == 403


def test_membership_revocation_and_role_change_apply_to_existing_token(setup):
    client, _, ids = setup
    alice, bob = login(client, "alice"), login(client, "bob")
    member_url = f'/api/commercial/spaces/{ids["A"]}/members/{ids["bob"]}'
    assert client.put(member_url, headers=headers(alice), json={"role": "viewer"}).status_code == 200
    assert client.get(f'/api/commercial/test/{ids["A"]}', headers=headers(bob)).status_code == 200
    assert client.post("/api/task-envelopes", headers=headers(bob), json=proposal(ids["A"])).status_code == 403
    assert client.put(member_url, headers=headers(alice), json={"role": "editor"}).status_code == 200
    task = client.post("/api/task-envelopes", headers=headers(bob), json=proposal(ids["A"]))
    assert task.status_code == 201, task.text
    assert client.delete(member_url, headers=headers(alice)).status_code == 204
    assert client.get(f'/api/commercial/test/{ids["A"]}', headers=headers(bob)).status_code == 403
    assert client.get('/api/task-envelopes/' + task.json()["envelope"]["task_id"], headers=headers(bob)).status_code == 403


def test_expired_revoked_and_password_rotated_tokens_cannot_replay(setup):
    client, engine, ids = setup
    token = login(client, "alice")
    with Session(engine) as db:
        stored = db.scalar(select(CommercialSession).where(CommercialSession.token_hash == token_digest(token)))
        assert stored and stored.token_hash != token and len(stored.token_hash) == 64
        stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert client.get("/api/me", headers=headers(token)).status_code == 401
    token2 = login(client, "alice")
    assert client.post("/api/commercial/auth/logout", headers=headers(token2)).status_code == 204
    assert client.get("/api/me", headers=headers(token2)).status_code == 401
    token3 = login(client, "alice")
    with Session(engine) as db:
        bootstrap_identity(db, username="alice", password=PASSWORD, name="Alice", persona="sales", space_id=ids["A"], reset_password=True)
    assert client.get("/api/me", headers=headers(token3)).status_code == 401


def test_disabled_user_and_repeated_bad_passwords_are_rejected(setup):
    client, engine, _ = setup
    token = login(client, "alice")
    with Session(engine) as db:
        db.execute(update(CommercialCredential).where(CommercialCredential.username == "alice").values(is_active=False))
        db.commit()
    assert client.get("/api/me", headers=headers(token)).status_code == 401
    for _ in range(5):
        assert client.post("/api/commercial/auth/login", json={"username": "bob", "password": "wrong"}).status_code == 401
    assert client.post("/api/commercial/auth/login", json={"username": "bob", "password": PASSWORD}).status_code == 401


def test_team_envelope_actor_scope_and_idempotency_are_server_owned(setup):
    client, engine, ids = setup
    alice, bob = login(client, "alice"), login(client, "bob")
    payload = proposal(ids["A"])
    created = client.post("/api/task-envelopes", headers=headers(alice), json=payload)
    assert created.status_code == 201, created.text
    result = created.json()["envelope"]
    assert result["user_id"] == str(ids["alice"])
    assert result["receipts"][0]["actor"] == str(ids["alice"])
    with Session(engine) as db:
        from uuid import UUID
        row = db.get(TaskEnvelope, UUID(result["task_id"]))
        assert row.request_payload["request_payload"]["actor_id"] == str(ids["alice"])
        assert row.request_payload["request_payload"]["user_id"] == str(ids["alice"])
    assert client.post("/api/task-envelopes", headers=headers(alice), json=payload).json()["outcome"] == "existing"
    assert client.get('/api/task-envelopes/' + result["task_id"], headers=headers(bob)).status_code == 404
    assert client.post("/api/task-envelopes", headers=headers(bob), json=proposal(ids["B"])).status_code == 201
    assert client.post("/api/task-envelopes", headers=headers(bob), json=payload).status_code == 403
    assert client.post("/api/task-envelopes", headers=headers(alice), json=proposal(ids["A"], required_scopes=["shell:execute"])).status_code == 403
    assert client.post("/api/task-envelopes", headers=headers(alice), json=proposal(ids["A"], mode="agent")).status_code == 403
    approval = {"approval_ref": "a-1", "expected_context_digest": "a" * 64, "plan_digest": "b" * 64, "content_digest": "c" * 64, "effects_digest": "d" * 64, "scope": ["task:read"], "budget": {"max_tokens": 1000}, "approver": "FORGED", "expires_at": (datetime.now(UTC)+timedelta(hours=1)).isoformat(), "revocation_epoch": 0}
    approved = client.post(f'/api/task-envelopes/{result["task_id"]}/approve', headers=headers(alice), json=approval)
    assert approved.status_code == 200, approved.text
    assert approved.json()["current_approval"]["approver"] == str(ids["alice"])
    assert approved.json()["execution_available"] is False


@pytest.mark.parametrize("path", ["/api/tasks", "/api/focus-sessions", "/api/workbuddy/webhook", "/api/decision-studio/overview", "/api/commercial/future-unsafe", "/openapi.json"])
def test_team_denylist_is_actually_explicit_allowlist(setup, path):
    client, _, _ = setup
    assert client.post(path, json={}).status_code == 403


def test_unsigned_stale_and_replayed_old_webhook_never_execute_in_team_mode(setup, monkeypatch):
    client, _, _ = setup
    monkeypatch.setattr(get_settings(), "workbuddy_webhook_secret", None)
    body = {"event_type": "ping", "request_id": "same-request"}
    assert client.post("/api/workbuddy/webhook", json=body).status_code == 403
    h = {"x-workbuddy-timestamp": "1", "x-workbuddy-signature": "irrelevant"}
    for _ in range(2):
        assert client.post("/api/workbuddy/webhook", json=body, headers=h).status_code == 403


def test_members_cannot_elevate_themselves_or_delete_owner(setup):
    client, _, ids = setup
    alice, bob = login(client, "alice"), login(client, "bob")
    own_url = f'/api/commercial/spaces/{ids["A"]}/members/{ids["alice"]}'
    assert client.delete(own_url, headers=headers(alice)).status_code == 409
    assert client.put(own_url, headers=headers(bob), json={"role": "editor"}).status_code == 403
    assert client.put(f'/api/commercial/spaces/{ids["A"]}/members/{ids["bob"]}', headers=headers(alice), json={"role": "owner"}).status_code == 422


def test_team_cors_preflight_only_for_migrated_target(setup):
    client, _, _ = setup
    h = {"origin": "http://localhost:3000", "access-control-request-method": "POST", "access-control-request-headers": "content-type"}
    ok = client.options("/api/commercial/auth/login", headers=h)
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert client.options("/api/tasks", headers=h).status_code == 403
    assert client.options("/api/commercial/auth/login", headers={**h, "origin": "http://untrusted.example"}).status_code == 400
    assert client.post("/api/task-envelopes", json={}).status_code == 401


def test_member_names_follow_directory_and_space_visibility(setup):
    client, _, ids = setup
    owner, guest = headers(login(client, "alice")), headers(login(client, "bob"))
    url = f'/api/commercial/spaces/{ids["A"]}/members'
    target = url + "/" + str(ids["bob"])
    first = client.get(url, headers=owner)
    assert "no-store" in first.headers["cache-control"]
    assert "Bob" not in first.text
    for role in ("viewer", "reviewer", "editor", "viewer"):
        assert client.put(target, headers=owner, json={"role": role}).is_success
        assert client.get(url, headers=guest).status_code == 403
        data = client.get(url, headers=owner).json()["members"]
        row = next(m for m in data if m["user_id"] == str(ids["bob"]))
        assert row.get("name") == ("Bob" if role != "viewer" else None)
    assert client.delete(target, headers=owner).is_success
    assert str(ids["bob"]) not in client.get(url, headers=owner).text
