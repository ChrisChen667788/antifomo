"""In-process native team identities, fresh schema, generated partner-free records."""

# ruff: noqa: F401, F811
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.db.session import get_db
from fastapi import FastAPI
from fastapi.testclient import TestClient
from review_delta import compare_clause, router
from test_commercial_r7_radar import capture, ok, ref, source
from test_commercial_r7_radar import project as new_project
from test_commercial_v3_deals import future, office, room, team, work
from test_commercial_wave_sales import project

from app import main


@pytest.fixture
def client(team):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = main.app.dependency_overrides[get_db]
    with TestClient(app) as c:

        def post(req, base, payload, actor="admin", status=200):
            auth = (
                {
                    "Authorization": req(actor, "GET", "/api/me").request.headers[
                        "authorization"
                    ]
                }
                if actor
                else {}
            )
            response = c.post(base + "/review-lab/delta", headers=auth, json=payload)
            assert response.status_code == status, response.text[:160]
            if status == 200:
                assert not response.json()["write_allowed"]
                assert not response.json()["external_delivery"]
                assert "no-store" in response.headers["cache-control"]
            return response.json()

        yield post


def test_agenda_scope_and_original(work, client):
    w = work
    req = w.room["w"]["request"]
    base = w.room["w"]["path"]
    mid = w.matter()
    g = w.grant(mid, w.person("technical"))
    task = w.task(g)["tasks"][-1]
    cmd = {"action": "meeting", "role": "sales"}
    client(req, base, cmd, None, 401)
    out = client(req, base, cmd)
    assert len(out["agenda"]) == 1 and "预算" in out["agenda"][0]["question"]
    before = out["revision"]
    w.submit("move", items=[{"item": task["id"], "due": future(2)}])
    w.submit("minutes", items=[w.detail(task, "unknown", "Payment")])
    first = client(req, base, {**cmd, "before": before})
    assert first["changes"][0]["scope_changed"] == ["due"]
    assert first["agenda"][0]["answer"]["quote"] == "Payment"
    w.submit("minutes", items=[w.detail(task)])
    compared = client(req, base, {**cmd, "before": first["revision"]})
    delta = compared["changes"][0]
    assert not compared["agenda"] and delta["before"]["answer"]["quote"] == "Payment"
    assert delta["after"]["answer"]["quote"] == "verification" and delta["wording"]
    assert not delta["formal_commitment"]
    client(req, base, {**cmd, "expected": before}, status=409)
    client(req, base, {**cmd, "before": compared["revision"] + 1}, status=409)


def test_scope_does_not_restore_retracted_quote(work, client):
    w = work
    task = w.task(w.grant(w.matter(), w.person("technical")))["tasks"][-1]
    item = w.submit("minutes", items=[w.detail(task)])["receipts"][0]
    before = w.room["read"]()["revision"]
    w.submit("retract", receipt=item["id"])
    req = w.room["w"]["request"]
    base = w.room["w"]["path"]
    result = client(req, base, {"action": "meeting", "role": "sales", "before": before})
    assert result["agenda"] and "verification" not in str(result)
    client(req, base, {"action": "meeting", "role": "sales"}, "editor", 403)


def test_lost_grouping(project, team, client):
    act, ids, opp, signal = project
    req, _ = team
    base = "/api/commercial/opportunities/" + opp["id"]
    cmd = {"action": "losses"}
    assert not client(req, base, cmd)["groups"]
    client(req, base, cmd, "editor", 403)
    client(req, base, {**cmd, "additional_projects": [opp["id"]]}, status=422)
    span = signal["spans"][-1]
    args = {"currency": "EUR", "cents": 12001, "note": "内部预估依据"}
    assert act("editor", "forecast", **args).is_success
    done = ok(
        req(
            "editor",
            "POST",
            base + "/stage",
            {
                "expected_revision": opp["revision"],
                "stage": "lost",
                "reason": "预算取消",
                "exit_evidence": [
                    {
                        "signal_id": signal["id"],
                        "revision_id": signal["revision_id"],
                        "span_id": span["id"],
                        "quote": span["text"],
                    }
                ],
                "idempotency_key": "forecast-closure",
            },
        )
    )
    args.update(project_revision=done["revision"], note="不按这条自由备注归因", cents=0)
    assert act("editor", "outcome", 1, **args).is_success
    report = client(req, base, cmd)
    assert report["groups"][0]["reason"] == "预算取消"
    assert report["groups"][0]["variance_cents"] == -12001
    assert "内部预估" not in str(report) and "自由备注" not in str(report)
    others = []
    for index, (currency, reason) in enumerate(
        [("EUR", "预算取消"), ("CNY", "预算取消"), ("CNY", "项目延期")]
    ):
        key = uuid4().hex
        signal2 = ok(
            req(
                "admin",
                "POST",
                f"/api/intelligence/sources/{signal['source_id']}/imports",
                {
                    "title": "采购试验" + str(index),
                    "url": "https://rfp.example/" + key,
                    "body": "合成采购线索" + key,
                    "authorization_ref": "owned-sample",
                    "idempotency_key": key,
                },
            )
        )["signals"][0]
        other = ok(
            req(
                "editor",
                "POST",
                "/api/commercial/opportunities",
                {
                    "space_id": ids["space"],
                    "account_id": opp["account_id"],
                    "title": "另一个项目",
                    "signal_id": signal2["id"],
                    "owner_id": ids["editor"],
                    "reason": "新商机",
                    "next_action": "核对记录",
                    "idempotency_key": key,
                },
            )
        )
        path = "/api/commercial/opportunities/" + other["id"]
        url = path + "/review-lab/followup"
        details = {"topic": "demo", "currency": currency, "note": "复盘备注"}
        ok(
            req(
                "editor",
                "POST",
                url,
                {
                    **details,
                    "action": "forecast",
                    "expected": 0,
                    "project_revision": other["revision"],
                    "cents": 1,
                    "idempotency_key": uuid4().hex,
                },
            )
        )
        span = signal2["spans"][-1]
        done = ok(
            req(
                "editor",
                "POST",
                path + "/stage",
                {
                    "expected_revision": other["revision"],
                    "stage": "lost",
                    "reason": reason,
                    "exit_evidence": [
                        {
                            "signal_id": signal2["id"],
                            "revision_id": signal2["revision_id"],
                            "span_id": span["id"],
                            "quote": span["text"],
                        }
                    ],
                    "idempotency_key": uuid4().hex,
                },
            )
        )
        ok(
            req(
                "editor",
                "POST",
                url,
                {
                    **details,
                    "action": "outcome",
                    "expected": 1,
                    "project_revision": done["revision"],
                    "cents": 0,
                    "idempotency_key": uuid4().hex,
                },
            )
        )
        others.append(other["id"])
    result = client(req, base, {**cmd, "additional_projects": others})
    assert result["selected"] == 4 and not result["uncounted"]
    assert {
        (r["currency"], r["reason"]): r["variance_cents"] for r in result["groups"]
    } == {("EUR", "预算取消"): -12002, ("CNY", "预算取消"): -1, ("CNY", "项目延期"): -1}


def test_price_and_technical_changes_are_source_bound(team, client):
    req, ids = team
    src = source(team, "procurement")
    header = "采购人：示例单位\n统一社会信用代码：91310000000000020X\n项目编号：2026-DELTA\n包号：A\n"
    text = "技术要求：必须提供权限审计报告，最高限价12000元。"
    cutoff = (datetime.now(UTC) + timedelta(days=10)).strftime("%Y年%m月%d日")
    notice = capture(
        req,
        src,
        "采购招标公告",
        "base",
        header + text + f"\n投标截止时间：{cutoff}10:00（北京时间）",
    )
    opp = new_project(team, notice)
    base = "/api/commercial/opportunities/" + opp["id"]
    packet = ok(
        req(
            "admin",
            "POST",
            base + "/bids",
            {"package_key": "A", "title": "审计服务", "idempotency_key": "pkg"},
        )
    )
    bid = packet["id"]

    def add(path, actor="admin", **body):
        nonlocal packet
        packet = ok(
            req(
                actor,
                "POST",
                base + "/bids/" + bid + path,
                {
                    **body,
                    "expected_revision": packet["revision"],
                    "idempotency_key": str(uuid4()),
                },
            )
        )

    add(
        "/requirements",
        label="核验报告",
        category="hard_gate",
        quote=text,
        evidence=ref(notice, text),
        owner_id=ids["editor"],
        reviewer_id=ids["admin"],
    )
    row = packet["data"]["rows"][0]["id"]
    proof = capture(
        req,
        source(team, "policy"),
        "隔离测评",
        "policy",
        "隔离测评：已实测审计和回放。",
    )
    add(
        "/requirements/" + row,
        "editor",
        action="submit",
        response="已提供报告",
        proof_evidence=ref(proof, "已实测"),
    )
    add("/requirements/" + row, action="approve")
    add("/decision", decision="freeze", purpose="bid_response", reason="原矩阵已复核")
    url = base + "/response-book/" + bid

    def read():
        return ok(req("admin", "GET", url))

    def send(action, **data):
        v = read()
        return ok(
            req(
                "editor",
                "POST",
                url,
                {
                    "action": action,
                    "expected_revision": v["revision"],
                    "bid_revision": v["bid_revision"],
                    "idempotency_key": str(uuid4()),
                    **data,
                },
            )
        )

    criterion = send(
        "split",
        row_id=row,
        source_key=read()["rows"][0]["source_keys"][0],
        quote=text,
        check="核实报告和限价",
        obligation="required",
    )["criteria"][0]
    question = send("ask", target=criterion["id"], question="能否调整报告和上限")[
        "questions"
    ][0]
    cmd = {"action": "clarifications", "bid_id": bid, "lot": "A"}
    before = client(req, base, cmd)
    assert before["items"][0]["status"] == "needs_review"
    wording = "改为必须提供电子审计报告，最高限价11000.25元。"
    answer = capture(
        req, src, "独立答疑公告", "this-lot", header + "采购人答复：" + wording
    )
    send("reply", target=question["id"], evidence=ref(answer, wording), quote=wording)
    after = client(req, base, cmd)["items"][0]
    assert after["row_id"] == row
    assert after["delta_cents"] == -99975 and after["wording"]
    assert after["before"]["quote"] == text and after["after"]["quote"] == wording
    client(req, base, {**cmd, "expected": before["revision"]}, status=409)
    client(req, base, {**cmd, "lot": "B"}, status=403)
    client(req, base, {**cmd, "quote": "forged"}, status=422)


def test_ambiguous_amounts_are_not_summed():
    for a, b in [("USD 120", "100元"), ("100元及20元", "120元"), ("原件", "仅电子件")]:
        assert compare_clause(a, b)["delta_cents"] is None
    assert compare_clause("原限价 5万元", "调整至49000元")["delta_cents"] == -100000


@pytest.mark.parametrize(
    "raw",
    [
        "100至200元",
        "1,200元",
        "USD 100元",
        "-100元",
        "USD 5万元",
        "USD 12.345",
        "人民币 10及20元",
    ],
)
def test_uncertain_numeric_context(raw):
    assert compare_clause(raw, "100元")["old_amount"] is None


def test_manager_can_review_roles_separately_and_revoked_assignee_loses_access(
    work, client
):
    w = work
    account = w.room["w"]
    req = account["request"]
    path = account["path"]
    grant = w.grant(w.matter(), w.person("technical"))
    w.task(grant)
    item = w.submit(
        "task",
        authority=grant,
        assignee=account["ids"]["editor"],
        role="sa",
        depends=[],
        gate="all",
        due=future(1),
        customer_task="Verify pilot",
    )["tasks"][-1]
    cmd = {"action": "meeting", "role": "sa"}
    sales = client(req, path, {**cmd, "role": "sales"}, "manager")
    agenda = client(req, path, cmd, "editor")
    assert len(sales["agenda"]) == len(agenda["agenda"]) == 1
    assert "Verify pilot" not in str(sales)
    assert "技术边界" in agenda["agenda"][0]["question"]
    assert agenda["agenda"][0]["task"] == item["id"]
    w.submit("minutes", actor="editor", items=[w.detail(item)])
    checked = client(req, path, cmd, "manager")
    assert not checked["agenda"]
    account["grant"]("editor", "sa", "deny")
    client(req, path, cmd, "editor", 403)
    result = client(req, path, {**cmd, "before": checked["revision"]}, "manager")
    assert "verification" not in str(result)
    assert result["agenda"][0]["state"] == "recheck"
