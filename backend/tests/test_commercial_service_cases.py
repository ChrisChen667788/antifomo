from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session

from app.main import app
from app.models.commercial_business import CommercialOpportunity
from app.services.commercial_service_clocks import clocks
from test_r5_commercial_journey import sample_opportunity, team


@pytest.fixture
def service_basis(team, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        return seed_service_basis(team, engine)
    finally:
        engine.dispose()


def seed_service_basis(team, engine):
    request, ids = team
    source, opp = sample_opportunity(team)
    with Session(engine) as db:
        db.execute(
            update(CommercialOpportunity)
            .where(CommercialOpportunity.id == UUID(opp["id"]))
            .values(stage="proposal")
        )
        db.commit()
    root = "/api/commercial/opportunities/" + opp["id"]

    def call(actor, method, path, data=None, code=200):
        response = request(actor, method, path, data)
        assert response.status_code == code, (path, response.text)
        return response.json()

    span = source["spans"][0]
    ref = {
        "signal_id": source["id"],
        "revision_id": source["revision_id"],
        "span_id": span["id"],
        "quote": span["text"],
    }
    call(
        "editor",
        "POST",
        root + "/stage",
        {
            "expected_revision": 1,
            "stage": "won",
            "reason": "隔离测试的赢单合同",
            "exit_evidence": [ref],
            "idempotency_key": "win",
        },
    )
    path = root + "/delivery-projects"
    project = call(
        "admin",
        "POST",
        path,
        {
            "delivery_owner_id": ids["admin"],
            "title": "合成交付",
            "idempotency_key": "setup",
        },
    )
    entry = call(
        "admin",
        "POST",
        "/api/commercial/knowledge-entries",
        {
            "space_id": ids["space"],
            "usage_scope": "space",
            "title": "实施清单",
            "body": "验证工单接口",
            "scenario": "接收",
            "product_version": "1",
            "owner_id": ids["admin"],
            "sources": [ref],
            "expires_at": (datetime.now(UTC) + timedelta(days=8)).isoformat(),
            "idempotency_key": "create",
            "expected_revision": 0,
        },
    )
    version = call(
        "editor",
        "POST",
        f"/api/commercial/knowledge-entries/{entry['id']}/review",
        {
            "space_id": ids["space"],
            "decision": "approve",
            "reason": "查过原文",
            "expected_revision": 1,
            "idempotency_key": "approve",
        },
    )
    path += "/" + project["id"]
    project = call(
        "editor",
        "POST",
        path + "/handoffs",
        {
            "title": "工单接口",
            "deliverable": "测试接口",
            "owner_id": ids["admin"],
            "prerequisites": "测试账号",
            "exclusions": "生产数据",
            "acceptance_criteria": "连续三条回执",
            "source": {"entry_id": entry["id"], "entry_revision": version["revision"]},
            "audience": "internal",
            "expected_revision": project["revision"],
            "idempotency_key": "item",
        },
    )
    item = project["data"]["items"][0]
    project = call(
        "admin",
        "POST",
        path + "/handoffs/" + item["id"] + "/review",
        {
            "decision": "accept",
            "reason": "已确认",
            "expected_revision": project["revision"],
            "idempotency_key": "accept",
        },
    )
    project = call(
        "admin",
        "POST",
        path + "/freeze",
        {
            "purpose": "service",
            "reason": "转服务值班",
            "expected_revision": project["revision"],
            "idempotency_key": "freeze",
        },
    )
    inp = {
        "title": "队列迟迟未返回",
        "impact": "部分测试请求等待",
        "owner_id": ids["editor"],
        "delivery_id": project["id"],
        "delivery_revision": project["revision"],
        "purpose": "service",
        "item_id": item["id"],
        "idempotency_key": "open",
    }
    return call, ids, root + "/service-cases", inp, source


def post(call, actor, path, row, body, code=200):
    return call(
        actor,
        "POST",
        path,
        {"expected_revision": row["revision"], "idempotency_key": str(uuid4()), **body},
        code,
    )


def test_case_lifecycle_scope_handover_and_sla(service_basis):
    call, ids, path, inp, _ = service_basis
    assignees = call(
        "editor", "GET", "/api/commercial/spaces/" + ids["space"] + "/assignees"
    )
    assert {a["user_id"]: a["persona"] for a in assignees} == {
        ids["admin"]: "sales",
        ids["editor"]: "sa",
    }
    call("admin", "POST", path, {**inp, "delivery_revision": 1}, 409)
    call("admin", "POST", path, {**inp, "sla_minutes": 60}, 422)
    row = call("editor", "POST", path, inp)
    assert call("editor", "POST", path, inp)["id"] == row["id"]
    assert (
        row["baseline"]["acceptance"] == "连续三条回执"
        and row["clocks"]["overdue"] is None
    )
    detail = path + "/" + row["id"]
    call("external", "GET", detail, code=403)
    call(
        "external",
        "GET",
        "/api/commercial/spaces/" + ids["space"] + "/service-cases",
        code=403,
    )
    first_body = {
        "expected_revision": 1,
        "idempotency_key": "respond",
        "action": "respond",
        "note": "首响",
    }
    row = call("editor", "POST", detail + "/events", first_body)
    assert call("editor", "POST", detail + "/events", first_body)["revision"] == 2
    call("editor", "POST", detail + "/events", {**first_body, "note": "不同"}, 409)
    call(
        "editor",
        "POST",
        detail + "/events",
        {**first_body, "idempotency_key": "stale"},
        409,
    )
    post(
        call,
        "editor",
        detail + "/events",
        row,
        {"action": "verify", "note": "尚未修复"},
        409,
    )
    for action in [
        "wait",
        "resume",
        "resolve",
        "verify",
        "reopen",
        "resolve",
        "verify",
    ]:
        row = post(
            call,
            "editor",
            detail + "/events",
            row,
            {"action": action, "note": "本次实测记录 " + action},
        )
    assert row["clocks"]["reopen_count"] == 1
    assert sum(e["action"] == "verify" for e in row["data"]["events"]) == 2
    assert (
        call(
            "admin", "GET", "/api/commercial/spaces/" + ids["space"] + "/service-cases"
        )["items"][0]["id"]
        == row["id"]
    )
    assert call("editor", "GET", detail)["data"]["state"] == "closed"


def test_review_needs_approval_and_expansion_needs_sales(service_basis):
    call, ids, path, inp, source = service_basis
    row = call("editor", "POST", path, inp)
    detail = path + "/" + row["id"]
    for action in ["resolve", "verify"]:
        row = post(
            call,
            "editor",
            detail + "/events",
            row,
            {"action": action, "note": "回归验证"},
        )
    fields = {
        "cause": "索引解析",
        "measure": "重建索引",
        "verification": "3 条测试通过",
        "remaining": "观察两天",
        "conditions": "相同索引版本",
        "reviewer_id": ids["admin"],
    }
    row = post(
        call,
        "editor",
        detail + "/reviews",
        row,
        {"action": "draft", **fields, "scope": "private"},
    )
    rid = row["data"]["reviews"][0]["id"]
    assert call("admin", "GET", detail)["data"]["reviews"] == []
    post(
        call,
        "editor",
        detail + "/reviews",
        row,
        {"action": "submit", **fields, "scope": "private", "review_id": rid},
        422,
    )
    post(
        call,
        "editor",
        detail + "/reviews",
        row,
        {"action": "submit", **fields, "scope": "team", "review_id": rid},
        409,
    )
    row = post(
        call,
        "editor",
        detail + "/reviews",
        row,
        {"action": "submit", **fields, "scope": "team", "cause": "团队授权的索引诊断"},
    )
    rid = row["data"]["reviews"][-1]["id"]
    for action in ("reopen", "resolve", "verify"):
        row = post(
            call,
            "editor",
            detail + "/events",
            row,
            {"action": action, "note": "复发重新验证"},
        )
    post(
        call,
        "admin",
        detail + "/reviews",
        row,
        {"action": "approve", "reason": "旧验证已发生变化", "review_id": rid},
        409,
    )
    row = post(
        call,
        "admin",
        detail + "/reviews",
        row,
        {"action": "return", "reason": "请对照复发后验证", "review_id": rid},
    )
    row = post(
        call,
        "editor",
        detail + "/reviews",
        row,
        {
            "action": "submit",
            **fields,
            "scope": "team",
            "review_id": rid,
            "verification": "已核实复发后验证",
        },
    )

    post(
        call,
        "editor",
        detail + "/reviews",
        row,
        {"action": "approve", "reason": "自己确认", "review_id": rid},
        403,
    )
    row = post(
        call,
        "admin",
        detail + "/reviews",
        row,
        {"action": "approve", "reason": "核对复盘和交付版本", "review_id": rid},
    )
    assert row["data"]["reviews"][0]["status"] == "approved"
    second = call(
        "admin",
        "POST",
        f"/api/intelligence/sources/{source['source_id']}/imports",
        {
            "url": "https://rfp.example/additional-dept",
            "title": "数据治理中心二期采购",
            "body": "数据治理中心计划引入新的流程审核。",
            "authorization_ref": "owned-sample",
            "idempotency_key": "need",
        },
    )["signals"][0]
    span = second["spans"][0]
    candidate = {
        "action": "suggest",
        "evidence": {
            "signal_id": second["id"],
            "revision_id": second["revision_id"],
            "span_id": span["id"],
            "quote": span["text"],
        },
        "owner_id": ids["admin"],
        "department": "数据中心",
        "value": "审计记录可回放",
        "counterevidence": "无采购预算证明",
        "next_step": "核实预算",
        "kind": "expansion",
    }
    row = post(call, "editor", detail + "/expansions", row, candidate)
    cid = row["data"]["expansions"][0]["id"]
    assert row["data"]["expansions"][0]["contract_end"] is None
    post(call, "editor", detail + "/expansions", row, candidate, 409)
    decision = {
        "action": "accept",
        "decision_reason": "销售同意跟进",
        "candidate_id": cid,
        "idempotency_key": "convert",
    }
    post(call, "editor", detail + "/expansions", row, decision, 403)
    converted = post(call, "admin", detail + "/expansions", row, decision)
    assert (
        post(call, "admin", detail + "/expansions", row, decision)["revision"]
        == converted["revision"]
    )
    target = converted["data"]["expansions"][0]["opportunity_id"]
    assert target != row["opportunity_id"]
    assert (
        call("admin", "GET", "/api/commercial/opportunities/" + target)["signal_id"]
        == second["id"]
    )


def test_contract_clocks_waiting_closed_and_weekends():
    events = [
        ("open", "open", "2026-11-13T09:00:00+08:00"),
        ("respond", "open", "2026-11-13T09:30:00+08:00"),
        ("wait", "waiting", "2026-11-13T17:00:00+08:00"),
        ("resolve", "verifying", "2026-11-16T10:00:00+08:00"),
        ("verify", "closed", "2026-11-16T11:00:00+08:00"),
        ("reopen", "open", "2026-11-17T11:00:00+08:00"),
    ]
    data = {
        "events": [dict(action=a, state=s, at=t) for a, s, t in events],
        "calendar": "weekday_9_18",
        "pause_while_waiting": True,
        "sla_minutes": 600,
    }
    result = clocks(data, datetime.fromisoformat("2026-11-17T11:30:00+08:00"))
    assert result["verification_minutes"] == 60
    assert (
        result["work_minutes"],
        result["waiting_minutes"],
        result["first_response_minutes"],
        result["remaining_minutes"],
    ) == (570, 120, 30, 30)
    assert clocks(
        {**data, "pause_while_waiting": False},
        datetime.fromisoformat("2026-11-17T11:30:00+08:00"),
    )["overdue"]


def test_crm_read_only_conflict_and_unknown_reconciliation(service_basis, monkeypatch):
    call, ids, path, inp, _ = service_basis
    row = call("editor", "POST", path, inp)
    detail = path + "/" + row["id"]
    crm = detail + "/crm"
    fields = {
        "external_id": "CRM-1",
        "remote_status": "open",
        "remote_impact": inp["impact"],
        "external_revision": "1",
    }
    row = post(call, "editor", crm, row, fields)
    assert row["data"]["crm"]["synced"] is False
    post(call, "editor", crm, row, {"action": "propose", "note": "拟写回"}, 409)
    row = post(
        call, "editor", detail + "/events", row, {"action": "wait", "note": "等待确认"}
    )
    row = post(
        call,
        "editor",
        crm,
        row,
        {**fields, "remote_status": "closed", "external_revision": "2"},
    )
    assert row["data"]["crm"]["conflict"] is True and row["data"]["state"] == "waiting"

    class Adapter:
        system="fixture"
        environment="loopback"
        conditional_update=True
        request_lookup=True
        writes = 0
        enabled = True

        def allows(self, sid, field):
            return self.enabled and sid == ids["space"] and field == "case_status"

        def write(self, **kwargs):
            self.writes += 1
            self.sent=kwargs
            raise TimeoutError()

        def lookup(self, **kwargs):
            return {
                "request_id": kwargs["request_id"],
                "status": "applied",
                "receipt_id": "synthetic-ledger-1", **self.sent,
            }

    adapter = Adapter()
    monkeypatch.setattr(app.state, "service_crm_adapter", adapter, raising=False)
    post(call, "editor", crm, row, {"action": "propose", "note": "双方冲突中"}, 409)
    row = post(
        call,
        "editor",
        crm,
        row,
        {**fields, "remote_status": "waiting", "external_revision": "3"},
    )
    row = post(call, "editor", crm, row, {"action": "propose", "note": "差异已处理"})
    post(call, "editor", crm, row, {"action": "approve", "note": "自己批准"}, 403)
    row = post(call, "admin", crm, row, {"action": "approve", "note": "主管同意"})
    cmd = {"action": "send", "note": "执行", "idempotency_key": "send-once"}
    initial = row
    row = post(call, "admin", crm, row, cmd)
    assert row["data"]["crm"]["intent"]["status"] == "unknown" and adapter.writes == 1
    post(call, "admin", crm, initial, cmd)
    assert adapter.writes == 1
    adapter.enabled = False
    post(call, "admin", crm, row, {"action": "reconcile", "note": "已撤销"}, 409)
    adapter.enabled = True

    pending = {}
    for name in ("propose", "approve", "send"):
        item = call("editor", "POST", path, {**inp, "idempotency_key": "exit-" + name})
        target = path + "/" + item["id"] + "/crm"
        item = post(
            call, "editor", target, item, {**fields, "external_id": "other-" + name}
        )
        if name in ("approve", "send"):
            item = post(
                call, "editor", target, item, {"action": "propose", "note": "拟写回"}
            )
        if name == "send":
            item = post(
                call, "admin", target, item, {"action": "approve", "note": "同意"}
            )
        pending[name] = (item, target)
    exit_receipt = call(
        "admin",
        "POST",
        "/api/commercial/spaces/" + ids["space"] + "/pilot/exit",
        {
            "reason": "试点退出",
            "reconciliation_owner_id": ids["admin"],
            "idempotency_key": "isolated-exit",
        },
    )
    assert [
        i for i in exit_receipt["data"]["unresolved"] if i["kind"] == "crm_write"
    ] == [
        {
            "kind": "crm_write",
            "id": row["id"],
            "request_id": row["data"]["crm"]["intent"]["request_id"],
        }
    ]
    for action, (item, target) in pending.items():
        actor = "editor" if action == "propose" else "admin"
        err = post(
            call, actor, target, item, {"action": action, "note": "已退出空间"}, 409
        )
        assert err["detail"] == "workspace_scheduling_stopped"
    item, target = pending["send"]
    cancelled = post(
        call, "admin", target, item, {"action": "cancel", "note": "撤回未送达项"}
    )
    assert (
        cancelled["data"]["crm"]["intent"]["status"] == "cancelled"
        and adapter.writes == 1
    )
    row = post(
        call, "admin", crm, row, {"action": "reconcile", "note": "独立查询外部记录"}
    )
    assert (
        row["data"]["crm"]["synced"]
        and row["data"]["crm"]["intent"]["receipt_id"] == "synthetic-ledger-1"
        and row["data"]["crm"]["intent"]["settled_via"] == "lookup"
    )


def test_revoked_basis_disappears_from_service_queue_and_rejects_open_editor(
    service_basis,
):
    call, ids, path, inp, source = service_basis
    row = call("editor", "POST", path, inp)
    info = call("admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"])[0]
    call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + source["source_id"],
        {
            **info["config"],
            "expected_revision": info["revision"],
            "access_revoked": True,
        },
    )
    queue = call(
        "editor", "GET", "/api/commercial/spaces/" + ids["space"] + "/service-cases"
    )
    assert queue["items"] == []
    denied = call("editor", "GET", path + "/" + row["id"], code=403)
    assert inp["title"] not in str(denied)
    post(
        call,
        "editor",
        path + "/" + row["id"] + "/events",
        row,
        {"action": "note", "note": "未提交草稿"},
        403,
    )
