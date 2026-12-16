"""2.25 field verification, contract versions and evidence-led sales routing through authenticated HTTP."""

import base64
from datetime import UTC, datetime

from app.services.commercial_service_clocks import clocks
from test_commercial_service_cases import post, service_basis
from test_r5_commercial_journey import team


def source_ref(call, space, name, body):
    config = call(
        "admin",
        "POST",
        "/api/intelligence/sources",
        {
            "space_id": space,
            "idempotency_key": name,
            "name": name,
            "entry_url": "https://service.example",
            "approved_domains": ["service.example"],
            "authorization_ref": "local-synthetic",
            "kind": "company",
            "status": "active",
        },
        code=201,
    )
    result = call(
        "admin",
        "POST",
        f"/api/intelligence/sources/{config['id']}/imports",
        {
            "url": "https://service.example/" + name,
            "title": name,
            "body": body,
            "authorization_ref": "local-synthetic",
            "idempotency_key": name,
        },
    )["signals"][0]
    span = result["spans"][0]
    return config, {
        "signal_id": result["id"],
        "revision_id": result["revision_id"],
        "span_id": span["id"],
        "quote": span["text"],
    }


def withdraw(call, cfg):
    return call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + cfg["id"],
        {**cfg["config"], "expected_revision": cfg["revision"], "access_revoked": True},
    )


def test_calendar_contract_version_and_keyset_page(service_basis):
    call, ids, path, inp, _ = service_basis
    contracts = path.replace("/service-cases", "/service-contracts")
    terms = {
        "contract_ref": "SR-25/4",
        "pause_rule": "contract",
        "sla_minutes": 360,
        "calendar": "custom",
        "opens": "10:00",
        "closes": "16:00",
        "weekdays": [0, 1, 2, 3, 4],
        "holidays": ["2026-11-13"],
        "work_dates": ["2026-11-14"],
        "expected_revision": 0,
        "idempotency_key": "contract",
    }
    call("admin", "POST", contracts, {**terms, "work_dates": terms["holidays"]}, 422)
    v1 = call("editor", "POST", contracts, terms)
    v2 = call(
        "editor",
        "POST",
        contracts,
        {
            **terms,
            "sla_minutes": 480,
            "expected_revision": 1,
            "pause_while_waiting": False,
            "idempotency_key": "amend",
        },
    )
    one = call("editor", "POST", path, {**inp, "contract": {"id": v1["id"], "revision": 1}})
    two = call(
        "editor",
        "POST",
        path,
        {**inp, "contract": {"id": v2["id"], "revision": 2}, "idempotency_key": "second"},
    )
    assert [c["data"]["sla_minutes"] for c in (one, two)] == [360, 480]
    events = [
        {"action": a, "state": s, "at": t}
        for a, s, t in [
            ("open", "open", "2026-11-13T10:00:00+08:00"),
            ("wait", "waiting", "2026-11-14T11:00:00+08:00"),
            ("resume", "open", "2026-11-14T13:00:00+08:00"),
        ]
    ]
    result = [
        clocks({**c["data"], "events": events}, datetime.fromisoformat("2026-11-14T16:00:00+08:00"))
        for c in (one, two)
    ]
    assert [(v["work_minutes"], v["waiting_minutes"], v["remaining_minutes"]) for v in result] == [
        (240, 120, 120),
        (240, 120, 120),
    ]
    assert call("editor", "GET", path + "/" + one["id"])["data"]["contract_terms"]["sla_minutes"] == 360
    queue = f"/api/commercial/spaces/{ids['space']}/service-cases"
    first = call("editor", "GET", queue + "?view=mine&limit=1")
    second = call("editor", "GET", queue + "?view=mine&limit=1&cursor=" + first["next_cursor"])
    assert {r["items"][0]["id"] for r in (first, second)} == {two["id"], one["id"]} and second[
        "next_cursor"
    ] is None
    assert call("editor", "GET", queue + "?view=closed&limit=1")["items"] == []
    call("editor", "GET", queue + "?limit=1&cursor=bad", code=422)
    call("external", "GET", contracts, code=403)


def test_closed_review_to_sales_inbox_and_durable_duplicates(service_basis):
    call, ids, path, inp, _ = service_basis
    cfg, ref = source_ref(call, ids["space"], "phase-two", "核准的生产车间续约需求，请交销售核查预算。")
    row = call("editor", "POST", path, inp)
    dup = call("editor", "POST", path, {**inp, "idempotency_key": "other-case"})
    detail = path + "/" + row["id"]
    for action in ("resolve", "verify"):
        row = post(call, "editor", detail + "/events", row, {"action": action, "note": "现场复核"})
    row = post(
        call,
        "editor",
        detail + "/reviews",
        row,
        {
            "action": "submit",
            "cause": "版本差异",
            "measure": "统一配置",
            "verification": "已复测",
            "remaining": "续约范围",
            "conditions": "同厂区",
            "scope": "team",
            "reviewer_id": ids["admin"],
            "evidence": ref,
        },
    )
    rid = row["data"]["reviews"][0]["id"]
    row = post(
        call,
        "admin",
        detail + "/reviews",
        row,
        {"action": "approve", "reason": "已核回访原件", "review_id": rid},
    )
    candidate = {
        "action": "suggest",
        "kind": "renewal",
        "department": "生产车间",
        "owner_id": ids["admin"],
        "value": "服务延续",
        "counterevidence": "经费未定",
        "next_step": "销售核实经费",
    }
    row = post(call, "editor", detail + "/expansions", row, {**candidate, "review_id": rid})
    c = row["data"]["expansions"][0]
    assert c["evidence"] == ref and c["review_id"] == rid
    queue = f"/api/commercial/spaces/{ids['space']}/service-cases?view=sales&limit=25"
    assert [i["id"] for i in call("admin", "GET", queue)["items"]] == [row["id"]]
    assert call("editor", "GET", queue)["items"] == []
    duplicate = {
        **candidate,
        "evidence": ref,
        "expected_revision": dup["revision"],
        "idempotency_key": "repeat",
    }
    retry_path = path + "/" + dup["id"] + "/expansions"
    for _ in range(2):
        assert (
            call("editor", "POST", retry_path, duplicate, 409)["detail"]["code"]
            == "duplicate_service_candidate"
        )
    board = f"/api/commercial/spaces/{ids['space']}/quality"
    assert call("admin", "GET", board)["service"]["duplicate_candidates"] == 1
    row = post(
        call,
        "admin",
        detail + "/expansions",
        row,
        {"action": "return", "candidate_id": c["id"], "decision_reason": "先核预算"},
    )
    assert (
        call("editor", "POST", retry_path, duplicate, 409)["detail"]["code"]
        == "duplicate_service_candidate"
    )
    row = post(call, "editor", detail + "/expansions", row, {**candidate, "review_id": rid})
    c = row["data"]["expansions"][-1]
    row = post(
        call,
        "admin",
        detail + "/expansions",
        row,
        {"action": "accept", "candidate_id": c["id"], "decision_reason": "由我跟进"},
    )
    assert call("admin", "GET", queue)["items"] == []
    metrics = call("admin", "GET", board)["service"]
    assert metrics["handoff_denominator"] == 1 and metrics["handoff_p95_seconds"] >= 0
    withdraw(call, cfg)
    hidden = call("admin", "GET", detail)["data"]
    assert hidden["expansions"] == hidden["reviews"] == []
    metrics = call("admin", "GET", board)["service"]
    assert metrics["duplicate_candidates"] == metrics["handoff_denominator"] == 0


def test_field_result_uses_approved_metric_and_loses_confirmation_when_evidence_withdrawn(service_basis):
    call, ids, path, inp, signal = service_basis
    oid = path.removesuffix("/service-cases")
    cfg, measurement = source_ref(call, ids["space"], "poc-review", "预发布指标为 18 ms。")
    _, field = source_ref(call, ids["space"], "onsite", "工厂节点同负载实测为 16 ms。")
    proposal = {
        "idempotency_key": "poc",
        "title": "延迟验收",
        "sample": "样本A",
        "environment": "预发布",
        "data_scale": "100",
        "interfaces": "检索",
        "compute": "CPU",
        "network": "厂内",
        "acceptance": "P95",
        "rollback": "旧版",
        "owner_id": ids["editor"],
        "scope": "internal",
        "routes": [
            {"route": r, "decision": "deferred", "reason": "待验证"} for r in ("process", "data", "ai")
        ],
        "measurements": [
            {
                "metric": "P95",
                "threshold": 20,
                "unit": "ms",
                "observed": 18,
                "comparison": "at_most",
                "evidence": measurement,
            }
        ],
    }
    poc = call("editor", "POST", oid + "/pocs", proposal)
    approved = call(
        "admin",
        "POST",
        oid + "/pocs/" + poc["id"] + "/review",
        {"expected_revision": 1, "reason": "检查原件", "idempotency_key": "review"},
    )
    project_path = oid + "/delivery-projects/" + inp["delivery_id"]
    acceptance = project_path + "/acceptance/" + inp["item_id"]
    metric = {
        "poc_id": poc["id"],
        "revision": approved["revision"],
        "metric_index": 0,
        "observed_value": 16,
        "comparison": "at_most",
    }
    cmd = {
        "environment": "工厂节点A",
        "outcome": "pass",
        "evidence": field,
        "expected_revision": inp["delivery_revision"],
        "idempotency_key": "onsite",
    }
    call(
        "editor",
        "POST",
        acceptance + "/tests",
        {**cmd, "poc_metric": {**metric, "observed_value": 18}},
        422,
    )
    call(
        "editor",
        "POST",
        acceptance + "/tests",
        {**cmd, "poc_metric": {**metric, "comparison": "at_least"}},
        422,
    )
    call("editor", "POST", acceptance + "/tests", {**cmd, "outcome": "fail", "poc_metric": metric}, 422)
    row = call("editor", "POST", acceptance + "/tests", {**cmd, "poc_metric": metric})
    saved = row["data"]["acceptance"][inp["item_id"]]["tests"][-1]
    assert (
        saved["poc_metric"]["target"] == 20
        and saved["observed"] == "16 ms"
        and saved["environment"] == "工厂节点A"
    )
    src = next(
        s
        for s in call("admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"])
        if s["id"] == signal["source_id"]
    )
    call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + src["id"],
        {**src["config"], "readable_scope": "body_and_attachments", "expected_revision": src["revision"]},
    )
    quote = "客户代表许工确认工单接口现场实测验收通过。"
    att = call(
        "admin",
        "POST",
        f"/api/intelligence/signals/{signal['id']}/attachments",
        {
            "revision_id": signal["revision_id"],
            "filename": "confirm.txt",
            "url": "https://rfp.example/confirm.txt",
            "expected_version": 0,
            "reader_ids": [ids["editor"]],
            "content_base64": base64.b64encode(quote.encode()).decode(),
        },
    )
    row = post(
        call,
        "editor",
        acceptance + "/receipts",
        row,
        {
            "signer_name": "许工",
            "channel": "signed_document",
            "attachment_id": att["id"],
            "quote": quote,
            "confirmed_at": datetime.now(UTC).isoformat(),
        },
    )
    receipt = row["data"]["acceptance"][inp["item_id"]]["receipts"][0]
    review = acceptance + "/receipts/" + receipt["id"] + "/review"
    post(call, "editor", review, row, {"decision": "approve", "reason": "自行确认"}, 403)
    row = post(call, "admin", review, row, {"decision": "approve", "reason": "独立核对原件"})
    assert row["data"]["items"][0]["status"] == "signed"
    withdraw(call, cfg)
    row = call("admin", "GET", oid + "/delivery-projects")["items"][0]
    rec = row["data"]["acceptance"][inp["item_id"]]
    assert rec["tests"] == rec["receipts"] == [] and rec["active_confirmation"] is None
    assert row["data"]["items"][0]["status"] == "accepted"
