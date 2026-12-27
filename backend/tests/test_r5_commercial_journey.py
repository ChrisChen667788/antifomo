"""R5 acceptance through the team HTTP interface, backed by a migrated scratch database."""

import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.db.session import configure_sqlite_connection, get_db
from app.main import app
from app.models.entities import KnowledgeEntry
from app.services.commercial_identity import bootstrap_identity
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session


@pytest.fixture
def team(tmp_path, monkeypatch):
    yield from migrated_team(f"sqlite:///{tmp_path / 'r5.sqlite'}", monkeypatch)


def migrated_team(database_url, monkeypatch):
    """Use a fresh database supplied by the fixture; no existing schema or actor is reused."""
    if (
        database_url.startswith("sqlite:////")
        and os.environ.get("AF_TEST_CLONE_SCHEMA") == "1"
    ):
        import sqlite3

        from sqlalchemy.engine import make_url

        target = Path(make_url(database_url).database)
        if target.exists():
            raise ValueError("Only fresh databases may clone the empty test schema")
        if not hasattr(migrated_team, "_template"):
            # One process-local, empty Alembic schema. Never share accounts or application rows.
            from tempfile import TemporaryDirectory

            with TemporaryDirectory() as folder:
                source = Path(folder) / "template.sqlite"
                _upgrade("sqlite:///" + str(source))
                with sqlite3.connect(source) as database:
                    database.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                database.close()
                migrated_team._template = source.read_bytes()
        with target.open("xb") as new:
            new.write(migrated_team._template)
    else:
        _upgrade(database_url)
    yield from _team_rows(database_url, monkeypatch)


def _upgrade(database_url):
    backend = Path(__file__).resolve().parents[1]
    migration = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend,
        env=dict(os.environ, DATABASE_URL=database_url, COMMERCIAL_TEAM_MODE="true"),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert migration.returncode == 0, migration.stderr


def _team_rows(database_url, monkeypatch):
    sqlite = database_url.startswith("sqlite:")
    engine = create_engine(database_url, connect_args={"check_same_thread": False} if sqlite else {})
    if sqlite:
        event.listen(engine, "connect", configure_sqlite_connection)
    monkeypatch.setattr(get_settings(), "commercial_team_mode", True)
    password = secrets.token_urlsafe(24)
    with Session(engine) as db:
        admin, space = bootstrap_identity(
            db, username="r5.admin", password=password, name="项目管理员", space_name="合成项目"
        )
        space_id = space.id
        editor, _ = bootstrap_identity(
            db,
            username="r5.editor",
            password=password,
            name="方案负责人",
            space_id=space_id,
            role="editor",
            persona="sa",
        )
        external, _ = bootstrap_identity(
            db, username="r5.external", password=password, name="其他空间", space_name="其他空间"
        )
        retained = KnowledgeEntry(
            user_id=editor.id, title="首次拜访问法", content="先确认现场业务发起人。", is_focus_reference=True
        )
        db.add(retained)
        db.commit()
        ids = {"space": str(space_id), "editor": str(editor.id), "admin": str(admin.id), "focus": str(retained.id)}

    def session():
        with Session(engine) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    try:
        with TestClient(app) as client:
            auth = {}
            for actor in ("admin", "editor", "external"):
                response = client.post(
                    "/api/commercial/auth/login", json={"username": f"r5.{actor}", "password": password}
                )
                assert response.status_code == 200
                auth[actor] = {"Authorization": "Bearer " + response.json()["access_token"]}

            def request(actor, method, path, body=None):
                return client.request(method, path, headers=auth[actor], json=body)

            yield request, ids
    finally:
        engine.dispose()


def test_212_member_authorizes_admin_imports_member_reads_after_login(team):
    request, ids = team
    root = "/api/commercial/migrations"
    item = {"source_kind": "focus_reference", "source_id": ids["focus"]}
    target = {"space_id": ids["space"], "purpose": "team_enablement"}
    selection = {**target, "items": [item]}
    private_title = "首次拜访问法"
    before = request("admin", "POST", root + "/preview", selection)
    assert before.is_success and private_title not in before.text
    grant = request("editor", "POST", root + "/grants", {**target, **item})
    assert grant.is_success, grant.text
    preview = request("admin", "POST", root + "/preview", selection)
    assert preview.is_success and preview.json()["items"][0]["status"] == "ready", preview.text
    apply = {
        **selection,
        "snapshot_digest": preview.json()["snapshot_digest"],
        "idempotency_key": "r5-journey-focus",
    }
    first = request("admin", "POST", root + "/apply", apply)
    assert first.is_success, first.text
    repeated = request("admin", "POST", root + "/apply", apply)
    assert repeated.is_success and repeated.json()["id"] == first.json()["id"]
    detail = root + "/items/" + first.json()["items"][0]["id"]
    readback = request("editor", "GET", detail)
    assert readback.is_success and private_title in readback.text
    other = request("external", "GET", detail)
    assert other.status_code in (403, 404) and private_title not in other.text
    withdrawn = request("admin", "POST", root + "/batches/" + first.json()["id"] + "/withdraw")
    assert withdrawn.is_success, withdrawn.text
    hidden = request("editor", "GET", detail)
    assert hidden.status_code in (403, 404, 410) and private_title not in hidden.text


def sample_opportunity(team):
    request, ids = team
    host = "https://rfp.example"
    source = request(
        "admin",
        "POST",
        "/api/intelligence/sources",
        {
            "space_id": ids["space"],
            "idempotency_key": "rfp-source",
            "name": "隔离采购样本",
            "entry_url": host,
            "approved_domains": ["rfp.example"],
            "authorization_ref": "owned-sample",
            "kind": "company",
            "status": "active",
        },
    )
    assert source.is_success, source.text
    imported = request(
        "admin",
        "POST",
        f"/api/intelligence/sources/{source.json()['id']}/imports",
        {
            "url": host + "/package-a",
            "title": "设备知识库更新采购公告",
            "body": "采购人：合成工厂\n项目编号：RFP-1\n现有知识平台需核查权限。",
            "authorization_ref": "owned-sample",
            "idempotency_key": "notice",
        },
    )
    assert imported.is_success, imported.text
    signal = imported.json()["signals"][0]
    account = request(
        "editor",
        "POST",
        "/api/commercial/accounts",
        {"space_id": ids["space"], "name": "合成工厂", "signal_ids": [signal["id"]], "idempotency_key": "buyer"},
    )
    assert account.is_success, account.text
    opportunity = request(
        "editor",
        "POST",
        "/api/commercial/opportunities",
        {
            "space_id": ids["space"],
            "account_id": account.json()["id"],
            "signal_id": signal["id"],
            "title": "知识服务",
            "owner_id": ids["editor"],
            "next_action": "与业务负责人核实",
            "reason": "项目已公开",
            "idempotency_key": "deal",
        },
    )
    assert opportunity.is_success, opportunity.text
    return signal, opportunity.json()


def test_213_assignment_filters_cas_and_link_replay(team):
    request, ids = team
    signal, opportunity = sample_opportunity(team)
    root = "/api/commercial/signal-inbox"
    action = root + "/" + signal["id"] + "/triage"
    queue = root + "?space_id=" + ids["space"]
    assert request("editor", "GET", queue).json()["items"][0]["revision"] == 0
    data = {
        "expected_revision": 0,
        "idempotency_key": "assign",
        "status": "assigned",
        "owner_id": ids["editor"],
        "reason": "核实范围",
        "due_at": "2026-01-01T10:00:00+08:00",
    }
    result = request("admin", "POST", action, data)
    assert result.is_success, result.text
    # Assignment response, persisted row and idempotent replay must agree on the instant.
    assert result.json()["due_at"] in {"2026-01-01T02:00:00+00:00", "2026-01-01T02:00:00Z"}
    assert request("editor", "GET", queue).json()["items"][0]["due_at"] == result.json()["due_at"]
    assert request("admin", "POST", action, data).json() == result.json()
    assert request("editor", "GET", queue + "&view=mine").json()["items"][0]["owner_id"] == ids["editor"]
    assert request("admin", "GET", queue + "&view=mine").json()["items"] == []
    assert request("editor", "GET", queue + "&view=due").json()["items"][0]["status"] == "assigned"
    assert request("admin", "POST", action, {**data, "idempotency_key": "stale"}).status_code == 409
    link = {
        "status": "linked",
        "reason": "同一采购包",
        "expected_revision": 1,
        "opportunity_id": opportunity["id"],
        "idempotency_key": "link",
    }
    for _ in range(2):
        result = request("editor", "POST", action, link)
        assert result.is_success and result.json()["revision"] == 2, result.text
    repeated_click = {**link, "idempotency_key": "link-after-refresh", "expected_revision": 2}
    assert request("editor", "POST", action, repeated_click).json()["revision"] == 2
    assert request("external", "GET", queue).status_code == 403
    assert request("external", "POST", action, link).status_code == 403


def test_214_visit_readback_review_and_bid_hard_gate(team):
    request, ids = team
    _signal, opportunity = sample_opportunity(team)
    path = "/api/commercial/opportunities/" + opportunity["id"]
    sales = request("admin", "GET", path + "/meeting-guide?role=sales").json()
    sa = request("editor", "GET", path + "/meeting-guide?role=sa").json()
    assert len(sa["questions"]) == len(sales["questions"]) == 3 and sa["questions"] != sales["questions"]
    payload = {
        "idempotency_key": "meeting-1",
        "role": "sales",
        "customer_facts": "客户确认了发起部门",
        "next_action": "核实接口",
        "owner_id": ids["editor"],
    }
    visit = request("admin", "POST", path + "/meetings", payload)
    assert visit.is_success, visit.text
    original = visit.json()
    assert original["data"]["assignment_id"]
    assert request("admin", "POST", path + "/meetings", payload).json()["id"] == original["id"]
    reread = request("editor", "GET", path + "/meetings").json()["items"]
    assert len(reread) == 1 and reread[0]["data"]["customer_facts"] == payload["customer_facts"]
    note = {
        "expected_revision": 1,
        "idempotency_key": "note",
        "field": "next_contact",
        "comment": "下一次带上验收人",
    }
    comment = request("editor", "POST", path + "/meetings/" + original["id"] + "/comments", note)
    assert comment.is_success and comment.json()["revision"] == 2
    decision = {
        "expected_revision": 0,
        "idempotency_key": "decide",
        "qualification": "failed",
        "choice": "continue",
        "buyer_role": "信息部门",
        "reason": "人员资质缺失",
        "gaps": "资质待核实",
    }
    assert request("admin", "POST", path + "/bid-decision", decision).status_code == 422
    decision["choice"] = "defer"
    assert request("admin", "POST", path + "/bid-decision", decision).is_success
    summary = request("editor", "GET", path + "/bid-decision").json()
    assert [r["offset_days"] for r in summary["schedule"]] == [5, 10, 15]
    assert summary["current"]["data"]["choice"] == "defer"
    assert request("external", "GET", path + "/meetings").status_code == 403


def test_215_project_gap_owner_review_and_scope(team):
    request, ids = team
    _, opportunity = sample_opportunity(team)
    path = "/api/commercial/opportunities/" + opportunity["id"] + "/citations"
    gap = {
        "idempotency_key": "missing-interface",
        "field": "接口要求",
        "disposition": "missing",
        "reason": "缺少内网部署说明",
        "owner_id": ids["editor"],
    }
    created = request("editor", "POST", path, gap)
    assert created.is_success, created.text
    assert request("editor", "POST", path, gap).json()["id"] == created.json()["id"]
    assert request("editor", "POST", path, {**gap, "disposition": "adopted"}).status_code == 422
    review = {
        "expected_revision": 1,
        "idempotency_key": "group-offline",
        "group": "内网部署",
        "follow_up": "请方案负责人验证离线交付路径",
        "owner_id": ids["editor"],
    }
    reviewed = request("admin", "POST", path + "/" + created.json()["id"] + "/review", review)
    assert reviewed.is_success, reviewed.text
    assert (
        request("editor", "GET", "/api/commercial/product-gaps?space_id=" + ids["space"]).json()["items"][0][
            "question"
        ]
        == "内网部署"
    )
    assert request("external", "GET", path).status_code == 403


def test_215_revoked_answer_removed_from_project_readback(team):
    request, ids = team
    signal, opp = sample_opportunity(team)
    text = signal["spans"][0]
    source = {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "span_id": text["id"],
        "quote": text["text"],
    }
    root = "/api/commercial/knowledge-entries"
    answer = {
        "space_id": ids["space"],
        "expected_revision": 0,
        "idempotency_key": "knowledge.01",
        "title": "检索接口",
        "body": "可在授权内网验证。",
        "scenario": "内网测试",
        "product_version": "2026.1",
        "usage_scope": "project",
        "opportunity_id": opp["id"],
        "expires_at": "2099-12-01T00:00:00Z",
        "sources": [source],
    }
    created = request("editor", "POST", root, answer)
    assert created.is_success, created.text
    entry = created.json()["id"]
    approval = {
        "space_id": ids["space"],
        "opportunity_id": opp["id"],
        "expected_revision": 1,
        "idempotency_key": "approve",
        "decision": "approve",
        "reason": "已按测试条件复核",
    }
    reviewed = request("admin", "POST", f"{root}/{entry}/review", approval)
    assert reviewed.is_success, reviewed.text
    path = f"/api/commercial/opportunities/{opp['id']}/citations"
    adopt = {
        "idempotency_key": "citation",
        "field": "接口响应",
        "reason": "已具备适用环境",
        "disposition": "adopted",
        "entry_id": entry,
        "entry_revision": 2,
        "owner_id": ids["editor"],
    }
    saved = request("editor", "POST", path, adopt)
    assert saved.is_success and saved.json()["source"]["revision"] == 2, saved.text
    cancelled = request(
        "admin",
        "POST",
        f"{root}/{entry}/review",
        {**approval, "expected_revision": 2, "decision": "revoke", "idempotency_key": "withdraw"},
    )
    assert cancelled.is_success, cancelled.text
    assert request("editor", "GET", path).json()["items"] == []


def test_217_policy_window_follow_up_and_applicant_counterexample(team):
    request, ids = team
    _, deal = sample_opportunity(team)
    host = "https://policy.example"
    source = request(
        "admin",
        "POST",
        "/api/intelligence/sources",
        {
            "space_id": ids["space"],
            "idempotency_key": "policy-fixture",
            "name": "政策演练",
            "entry_url": host,
            "approved_domains": ["policy.example"],
            "authorization_ref": "owned",
            "kind": "policy",
            "status": "active",
        },
    ).json()
    body = (
        "地域：仅本地\n主体：依法登记企业\n行业：制造业\n申报时间：2026-01-01 至 2026-01-31\n材料：须提交验收文件"
    )
    notice = request(
        "admin",
        "POST",
        f"/api/intelligence/sources/{source['id']}/imports",
        {
            "idempotency_key": "policy-1",
            "title": "设备改造支持",
            "url": host + "/policy",
            "body": body,
            "authorization_ref": "owned",
        },
    ).json()["signals"][0]
    dimensions = ["region", "subject", "industry", "window", "materials"]
    criteria = [
        dict(dimension=d, state="met", span_id=s["id"], quote=s["text"], reason="已核对项目情况")
        for d, s in zip(dimensions, notice["spans"])
    ]
    criteria[-1] = dict(dimension="materials", state="unknown", owner_id=ids["editor"], reason="客户尚未提供材料")
    p = dict(
        idempotency_key="policy-check",
        signal_id=notice["id"],
        revision_id=notice["revision_id"],
        subject="企业",
        region="本地",
        industry="制造业",
        as_of="2026-01-20",
        criteria=criteria,
        window_start="2026-01-01",
        window_end="2026-01-31",
    )
    path = f"/api/commercial/opportunities/{deal['id']}/policy-checks"
    assert request("editor", "POST", path, {**p, "as_of": "2026-02-01"}).status_code == 422
    result = request("editor", "POST", path, p)
    assert result.is_success, result.text
    assert result.json()["data"]["outcome"] == "needs_verification"
    assert result.json()["data"]["criteria"][-1]["assignment_id"]
    criteria[1]["state"] = "failed"
    other = request("editor", "POST", path, {**p, "idempotency_key": "other-applicant", "subject": "事业单位"})
    assert other.json()["data"]["outcome"] == "not_applicable"
    assert len(request("admin", "GET", path).json()["items"]) == 2
    assert request("external", "GET", path).status_code == 403


def test_218_measured_value_must_match_pinned_test_record(team):
    request, ids = team
    signal, opportunity = sample_opportunity(team)
    path = f"/api/commercial/opportunities/{opportunity['id']}/pocs"
    claim = {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "span_id": signal["spans"][0]["id"],
        "quote": signal["spans"][0]["text"],
    }
    metric = {"metric": "响应时长", "unit": "ms", "threshold": 100, "observed": 89.5, "evidence": claim}
    poc = {
        "idempotency_key": "poc",
        "title": "实测关联验证",
        "sample": "样本A",
        "environment": "内网单机",
        "data_scale": "十条样本",
        "interfaces": "本地接口",
        "compute": "单机CPU",
        "network": "内网",
        "acceptance": "测量95分位耗时",
        "rollback": "退回原有查询界面",
        "owner_id": ids["editor"],
        "scope": "internal",
        "routes": [
            {"route": route, "decision": "deferred", "reason": "尚待样本验证"}
            for route in ("process", "data", "ai")
        ],
        "measurements": [metric],
    }
    assert request("editor", "POST", path, poc).status_code == 422
    metric.update(observed=None, evidence=None)
    result = request("editor", "POST", path, poc)
    assert result.is_success and result.json()["data"]["measurements"][0]["observed"] is None, result.text
