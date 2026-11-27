"""Enroll a pre-team report owner offline, then exercise the owner's actual team API permissions."""

import secrets
import sys
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db import session as database
from app.main import app
from app.models.commercial_identity import CommercialCredential
from app.models.decision_studio_entities import KnowledgeSpaceMembership
from app.models.entities import KnowledgeEntry, User
from app.models.research_entities import ResearchReportVersion, ResearchTrackingTopic
from app.services import commercial_identity as identity
from test_commercial_migrations import migrate


@pytest.fixture
def upgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'upgrade.sqlite'}"
    migrate(url, "20261003_0041")
    engine = create_engine(url, connect_args={"check_same_thread": False})
    event.listen(engine, "connect", database.configure_sqlite_connection)
    owner_id = uuid4()
    other_id = uuid4()
    report_id = uuid4()
    title = "旧版售前访谈记录"
    with Session(engine) as db:
        db.add_all([User(id=owner_id, name="原报告作者"), User(id=other_id, name="同名判断样本")])
        db.flush()
        entry = KnowledgeEntry(user_id=owner_id, title=title, content="请客户确认验收责任人。")
        topic = ResearchTrackingTopic(user_id=owner_id, name="升级材料", keyword="合成")
        db.add_all([entry, topic])
        db.flush()
        db.add(ResearchReportVersion(
            id=report_id, topic_id=topic.id, knowledge_entry_id=entry.id, report_title=title,
            report_payload={"confirmed": "仅客户现场确认"}, action_cards_payload=[],
        ))
        db.commit()
    migrate(url, "head")
    password = secrets.token_urlsafe(24)
    with Session(engine) as db:
        _, space = identity.bootstrap_identity(
            db, username="upgrade.admin", name="空间负责人", password=password, space_name="升级验收"
        )
        space_id = space.id
        db.add(KnowledgeSpaceMembership(space_id=space_id, member_id=str(owner_id), role="editor"))
        db.commit()
    monkeypatch.setattr(get_settings(), "commercial_team_mode", True)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))

    def get_db():
        with Session(engine) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, database.get_db, get_db)
    try:
        yield engine, space_id, owner_id, other_id, report_id, title, password
    finally:
        engine.dispose()


@pytest.mark.parametrize("flags", [
    ["--existing-user-id", "invalid"],
    ["--existing-user-id", str(uuid4()), "--reset-password"],
    [],
])
def test_invalid_offline_arguments_fail_before_credentials_or_database(flags, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["bootstrap", "--space-name", "test", "--username", "operator", *flags])
    monkeypatch.setattr(identity.getpass, "getpass", lambda _: pytest.fail("invalid CLI reached password prompt"))
    with pytest.raises(SystemExit) as result:
        identity.main()
    assert result.value.code == 2


def test_conflicts_cannot_claim_or_rebind_a_legacy_identity(upgrade):
    engine, space_id, owner_id, other_id, _, _, password = upgrade
    values = {"username": "upgrade.owner", "password": password, "space_id": space_id}
    with Session(engine) as db:
        for overrides in (
            {"existing_user_id": uuid4()},
            {"existing_user_id": "malformed"},
            {"existing_user_id": owner_id, "reset_password": True},
            {"existing_user_id": owner_id, "username": "UPGRADE.ADMIN"},
            {"existing_user_id": owner_id, "space_id": uuid4()},
        ):
            with pytest.raises(ValueError):
                identity.bootstrap_identity(db, **(values | overrides))
        assert db.get(CommercialCredential, owner_id) is None
        user, _ = identity.bootstrap_identity(db, **values, existing_user_id=owner_id, name="不得覆盖")
        assert user.id == owner_id and user.name == "原报告作者"
        original = db.get(CommercialCredential, owner_id)
        original_hash = original.password_hash
        for overrides in (
            {"existing_user_id": owner_id},
            {"existing_user_id": owner_id, "username": "upgrade.alias"},
            {"existing_user_id": other_id},
        ):
            with pytest.raises(ValueError):
                identity.bootstrap_identity(db, **(values | overrides))
        assert original.password_hash == original_hash
        assert db.get(CommercialCredential, other_id) is None
        original.is_active = False
        db.commit()
        with pytest.raises(ValueError):
            identity.bootstrap_identity(db, **(values | {"username": "upgrade.alias"}), existing_user_id=owner_id)
        assert not db.get(CommercialCredential, owner_id).is_active
        assert db.scalar(select(func.count()).select_from(CommercialCredential)) == 2
        assert db.scalar(select(func.count()).select_from(User)) == 3


def test_offline_enrolled_owner_can_grant_and_team_can_copy_old_report(upgrade, monkeypatch):
    engine, space_id, owner_id, _, report_id, title, password = upgrade
    monkeypatch.setattr(sys, "argv", [
        "bootstrap", "--existing-user-id", str(owner_id), "--username", "upgrade.owner",
        "--space-id", str(space_id), "--role", "reviewer",
    ])
    monkeypatch.setattr(identity.getpass, "getpass", lambda _: password)
    identity.main()
    with Session(engine) as db:
        membership = db.scalar(select(KnowledgeSpaceMembership).where(
            KnowledgeSpaceMembership.space_id == space_id,
            KnowledgeSpaceMembership.member_id == str(owner_id),
        ))
        assert membership.role == "editor"
        assert db.get(User, owner_id).name == "原报告作者"

    root = "/api/commercial/migrations"
    target = {"space_id": str(space_id), "purpose": "team_enablement"}
    item = {"source_kind": "report", "source_id": str(report_id)}
    selection = {**target, "items": [item]}
    with TestClient(app) as client:
        def login(username):
            response = client.post("/api/commercial/auth/login", json={"username": username, "password": password})
            assert response.is_success, response.text
            return {"Authorization": "Bearer " + response.json()["access_token"]}

        admin, owner = login("upgrade.admin"), login("upgrade.owner")
        before = client.post(root + "/preview", headers=admin, json=selection)
        assert before.is_success and before.json()["items"][0]["status"] == "permission_required"
        assert title not in before.text
        assert client.post(root + "/grants", headers=admin, json={**target, **item}).status_code == 403
        candidates = client.get(root + "/candidates", headers=owner, params={"space_id": str(space_id)})
        assert candidates.is_success and candidates.json()["items"][0]["owner_id"] == str(owner_id)
        assert candidates.json()["items"][0]["title"] == title
        grant = client.post(root + "/grants", headers=owner, json={**target, **item})
        assert grant.is_success, grant.text
        preview = client.post(root + "/preview", headers=admin, json=selection)
        assert preview.is_success and preview.json()["items"][0]["status"] == "ready", preview.text
        copied = client.post(root + "/apply", headers=admin, json={
            **selection, "snapshot_digest": preview.json()["snapshot_digest"], "idempotency_key": "old-owner-report",
        })
        assert copied.is_success, copied.text
        item_id = copied.json()["items"][0]["id"]
        detail = client.get(root + "/items/" + item_id, headers=owner)
        assert detail.is_success and detail.json()["owner_id"] == str(owner_id)
        snapshot = detail.json()["snapshot"]
        assert snapshot["title"] == title and snapshot["report_payload"] == {"confirmed": "仅客户现场确认"}
        assert snapshot["content"] == "请客户确认验收责任人。"

    with Session(engine) as db:
        original = db.get(ResearchReportVersion, report_id)
        assert original.report_payload == snapshot["report_payload"]
        assert db.get(ResearchTrackingTopic, original.topic_id).user_id == owner_id
        assert db.get(KnowledgeEntry, original.knowledge_entry_id).user_id == owner_id
