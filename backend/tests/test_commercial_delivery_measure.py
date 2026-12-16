import json
import os
from base64 import b64encode
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from r15_bid_fixture import finalize, offers
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session
from test_commercial_r7_radar import capture, ok, ref
from test_commercial_r8_revenue import roles  # noqa: F401
from test_commercial_service_cases import service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401

from app.models.commercial_business import CommercialOpportunity


def test_stable_scope_mapping_and_observation_guards(team, tmp_path):  # noqa: F811
    a, b = offers(team, 1)
    req, ids = team
    signed = {k: finalize(w) for k, w in [("A", a), ("B", b)]}
    oid = a["deal"]["id"]
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    with Session(engine) as db:
        db.execute(
            update(CommercialOpportunity)
            .where(CommercialOpportunity.id == UUID(oid))
            .values(stage="proposal")
        )
        db.commit()
    engine.dispose()
    url = "/api/commercial/opportunities/" + oid
    award = capture(
        req, a["src"], "中标结果公告", "award", a["header"] + "中标结果：审计项目获选。"
    )
    ok(
        req(
            "editor",
            "POST",
            url + "/stage",
            {
                "expected_revision": a["deal"]["revision"],
                "stage": "won",
                "exit_evidence": [ref(award, "获选")],
                "reason": "模拟中标",
                "idempotency_key": "win",
            },
        )
    )
    url += "/delivery-projects"
    d = ok(
        req(
            "editor",
            "POST",
            url,
            {
                "title": "演练",
                "delivery_owner_id": ids["editor"],
                "idempotency_key": "lead",
            },
        )
    )
    base = url + "/" + d["id"]
    candidates = ok(req("editor", "GET", base + "/signed-commitments"))["items"]
    assert len(candidates) == 2 and len({r["criterion"] for r in candidates}) == 1

    def send(path, body, who="editor", expected=200):
        nonlocal d
        response = req(
            who,
            "POST",
            base + path,
            dict(expected_revision=d["revision"], idempotency_key=str(uuid4()), **body),
        )
        assert response.status_code == expected, (
            path,
            response.status_code,
            response.content[:220],
        )
        if expected == 200:
            d = response.json()
            return d["data"]

    metric = {
        "metric": "时延",
        "unit": "ms",
        "threshold": 100,
        "statistic": "peak",
        "comparison": "at_most",
        "baseline": "同批原值 120 ms",
        "environment": "测试机甲",
        "sample": "十项样本第一版",
    }
    for c in sorted(candidates, key=lambda r: r["package_key"]):
        assert c["sha256"] == signed[c["package_key"]]["sha256"]
        body = {
            "source": c["source"],
            "owner_id": ids["editor"],
            "measurement": metric,
            "acceptance_criteria": "峰值不超过100ms",
            "expected_sha256": c["sha256"],
        }
        send("/signed-commitments", {**body, "expected_sha256": "e" * 64}, expected=409)
        send("/signed-commitments", body)
        send("/signed-commitments", body, expected=409)
    assert len(d["data"]["items"]) == 2
    demo = dict(body, source={**body["source"], "criterion_id": str(uuid4())})
    send("/signed-commitments", demo, expected=409)
    src = a["src"]
    ok(
        req(
            "admin",
            "PATCH",
            "/api/intelligence/sources/" + src["id"],
            dict(
                **{**src["config"], "readable_scope": "body_and_attachments"},
                expected_revision=src["revision"],
            ),
        )
    )

    def attachment(text):
        return ok(
            req(
                "admin",
                "POST",
                "/api/intelligence/signals/" + a["notice"]["id"] + "/attachments",
                {
                    "revision_id": a["notice"]["revision_id"],
                    "url": src["config"]["entry_url"] + str(uuid4()) + ".txt",
                    "filename": "confirm.txt",
                    "expected_version": 0,
                    "content_base64": b64encode(text.encode()).decode(),
                },
            )
        )["id"]

    data = capture(
        req, a["kb"], "授权实测", "run", "第一轮响应峰值 95 ms，时钟经过核对。"
    )
    observation = {
        "environment": "测试机甲",
        "statistic": "peak",
        "sample": metric["sample"],
        "observed_value": 95,
        "evidence": ref(data, "95 ms"),
    }
    for item in d["data"]["items"]:
        iid = item["id"]
        send(
            "/handoffs/" + iid + "/review",
            {"decision": "accept", "reason": "核实签发依据"},
        )
        route = "/acceptance/" + iid
        for patch, outcome in [
            ({"evidence": None}, "proof_required"),
            ({"environment": "测试机乙"}, "rebaseline"),
            ({"statistic": "mean"}, "incomparable"),
            ({}, "pass"),
        ]:
            observed = send(route + "/measurements", {**observation, **patch})
            check = next(i for i in observed["items"] if i["id"] == iid)["site_checks"][
                -1
            ]
            assert check["outcome"] == outcome and check["delta"] == (
                -5 if not patch else None
            )
        quote = "代表张工确认" + item["title"] + "验收通过。"
        receipt = {
            "attachment_id": attachment(quote),
            "channel": "signed_document",
            "signer_name": "张工",
            "quote": quote,
            "confirmed_at": datetime.now(UTC).isoformat(),
        }
        send(route + "/receipts", receipt)
        rid = d["data"]["acceptance"][iid]["receipts"][-1]["id"]
        send(
            route + "/receipts/" + rid + "/review",
            {"decision": "approve", "reason": "核对原件"},
            "admin",
        )
    first, second = d["data"]["items"]
    assert first["status"] == second["status"] == "signed"
    send(
        "/changes",
        {
            "item_id": first["id"],
            "field": "deliverable",
            "new_value": "新增授权查询接口",
            "impact": "接口需复验",
            "effort_days": 2,
            "additional_cost": 3000,
            "delay_days": 1,
            "dependencies": "专线就绪",
            "acceptance_impact": "仅首项复验",
        },
        "admin",
    )
    change = d["data"]["changes"][-1]
    path = "/changes/" + change["id"]
    send(path + "/review", {"decision": "approve", "reason": "内部估算已复核"})
    assert d["data"]["items"] == [first, second]
    q = (
        "代表张工确认变更标包 A "
        + first["title"]
        + "，新增授权查询接口，新增费用 3000 元，延期 1 天。"
    )
    confirm = {
        "item_revision": first["revision"],
        "signer_name": "张工",
        "attachment_id": attachment(q),
        "quote": q,
        "confirmed_at": datetime.now(UTC).isoformat(),
    }
    send(path + "/confirm", {**confirm, "item_revision": 1}, expected=409)
    send(path + "/confirm", {**confirm, "quote": "客户口头同意"}, expected=422)
    for wrong in (
        q.replace("标包 A", "标包 AA"),
        q.replace("3000 元", "13000 元"),
        q.replace("1 天", "10 天"),
    ):
        send(
            path + "/confirm",
            {**confirm, "quote": wrong, "attachment_id": attachment(wrong)},
            expected=422,
        )
    actual = send(path + "/confirm", confirm)
    assert actual["items"][0]["status"] == "accepted" and actual["items"][1] == second
    assert actual["acceptance"][first["id"]]["active_confirmation"] is None
    assert actual["acceptance"][second["id"]]["active_confirmation"]
    assert actual["changes"][-1]["status"] == "effective"
    if out := os.environ.get("AF_DELIVERY_RECEIPT"):
        Path(out).write_text(
            json.dumps(
                {
                    "promises": 2,
                    "demo": 0,
                    "signed_items": [first, second],
                    "reopened": [first["id"]],
                    "effective": actual["changes"][-1],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )


def test_reuse_frozen_decision_without_approving_a_second_time(roles):  # noqa: F811
    call, ids, path, item, _ = roles
    scope = {k: item[k] for k in ("item_id", "delivery_id", "purpose")}
    scope["revision"] = item["delivery_revision"]
    endpoint = path.replace("service-cases", "delivery-control/scope-change")
    change = call(
        "editor",
        "POST",
        endpoint,
        {
            "scope": scope,
            "field": "deliverable",
            "proposed": "沙箱导入",
            "impact": "延长一天",
            "expected_revision": 0,
            "idempotency_key": "scope",
        },
    )
    call(
        "delivery",
        "POST",
        endpoint + "/" + change["id"],
        {
            "action": "approve",
            "boundary": "仅沙箱",
            "expected_revision": 1,
            "idempotency_key": "approve",
        },
    )
    target = path.replace(
        "service-cases", "delivery-projects/" + scope["delivery_id"] + "/changes"
    )
    body = {
        "scope_record_id": change["id"],
        "item_id": item["item_id"],
        "field": "deliverable",
        "new_value": "沙箱导入",
        "impact": "延长一天",
        "delay_days": 1,
        "expected_revision": scope["revision"],
        "idempotency_key": "link",
    }
    call("admin", "POST", target, {**body, "new_value": "生产导入"}, 409)
    result = call("admin", "POST", target, body)["data"]
    saved = result["changes"][-1]
    assert saved["status"] == "approved" and saved["reviewer_id"] == ids["delivery"]
    assert saved["scope_revision"] == 2 and saved["requester_id"] == ids["editor"]
    assert result["items"][0]["deliverable"] == "测试接口"
