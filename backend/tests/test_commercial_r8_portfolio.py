import io
import json
from datetime import datetime
from zipfile import ZipFile
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.api import commercial_r8_portfolio
from test_r5_commercial_journey import sample_opportunity, team  # noqa: F401


def ok(response):
    assert response.is_success, response.text
    return response.json()


def portfolio_archive(req, ids):
    path = f"/api/commercial/spaces/{ids['space']}/pilot/archive"
    response = req("admin", "GET", path)
    assert response.is_success, response.text[:100]
    with ZipFile(io.BytesIO(response.content)) as bundle:
        manifest = json.loads(bundle.read("manifest.json"))
        result = {}
        for item in manifest["objects"]:
            if item["kind"].startswith("portfolio_"):
                assert set(item["views"]) == {ids["admin"]}
                result[item["id"]] = json.loads(
                    bundle.read("blobs/" + item["views"][ids["admin"]])
                )
        return result


def second_signal(req, signal):
    imported = ok(
        req(
            "admin",
            "POST",
            f"/api/intelligence/sources/{signal['source_id']}/imports",
            dict(
                title="另一公告",
                url="https://rfp.example/another",
                body="新项目采购信息独立信号。",
                authorization_ref="owned-sample",
                idempotency_key="second",
            ),
        )
    )
    return imported["signals"][0]["id"]


def test_pipeline_uses_one_business_date_for_display_and_due_status_across_midnight(team, monkeypatch):
    req, ids = team
    _, deal = sample_opportunity(team)
    ok(req("admin", "PATCH", "/api/commercial/opportunities/" + deal["id"], {
        "expected_revision": deal["revision"],
        "deadline": "2031-01-01T15:00:00+08:00",
    }))
    shanghai = ZoneInfo("Asia/Shanghai")
    readings = iter([
        datetime(2031, 1, 1, 23, 59, 59, tzinfo=shanghai),
        datetime(2031, 1, 2, 0, 0, tzinfo=shanghai),
    ])

    class Clock:
        @staticmethod
        def now(zone):
            assert zone == shanghai
            return next(readings)

    monkeypatch.setattr(commercial_r8_portfolio, "datetime", Clock)
    path = f"/api/commercial/spaces/{ids['space']}/portfolio/pipeline"
    for expected in [("2031-01-01", "scheduled"), ("2031-01-02", "overdue")]:
        view = ok(req("admin", "GET", path))
        assert (view["business_day"], view["items"][0]["followup"]) == expected


def test_narrowed_url_hides_deal_demand_and_historical_checkpoint_but_keeps_permitted_column(team):
    req, ids = team
    hidden_signal, hidden = sample_opportunity(team)
    portfolio = f"/api/commercial/spaces/{ids['space']}/portfolio"
    projects = "/api/commercial/opportunities"
    source_id = hidden_signal["source_id"]
    source = next(s for s in ok(req("admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"]))
                  if s["id"] == source_id)
    allowed_signal = ok(req("admin", "POST", f"/api/intelligence/sources/{source_id}/imports", dict(
        title="获准栏目采购", url="https://rfp.example/new/public",
        body="合成项目采购需求。", authorization_ref="owned-sample", idempotency_key="allowed-signal",
    )))["signals"][0]
    account = ok(req("editor", "POST", "/api/commercial/accounts", dict(
        space_id=ids["space"], name="另一工厂", signal_ids=[allowed_signal["id"]], idempotency_key="allowed-account",
    )))
    allowed = ok(req("editor", "POST", projects, dict(
        space_id=ids["space"], account_id=account["id"], signal_id=allowed_signal["id"],
        title="获准商机", owner_id=ids["editor"], next_action="汇总材料", reason="公开采购",
        idempotency_key="allowed-deal",
    )))
    for deal, question in [(hidden, "已撤栏目需求"), (allowed, "保留栏目需求")]:
        ok(req("editor", "POST", projects + "/" + deal["id"] + "/citations", dict(
            field="约束", disposition="missing", reason=question,
            owner_id=ids["editor"], idempotency_key="gap",
        )))
    hidden_demand = next(row for row in ok(req("admin", "GET", portfolio + "/demands"))["items"]
                         if row["question"] == "已撤栏目需求")
    decision = ok(req("admin", "POST", portfolio + "/demands/" + hidden_demand["key"], dict(
        expected_revision=0, basis=hidden_demand["basis"], choice="defer", reason="受限的决策备注",
        review_on="2031-01-20", idempotency_key="private-decision",
    )))
    snapshot = ok(req("admin", "POST", portfolio + "/checkpoints", {"idempotency_key": "before-change"}))
    original = portfolio_archive(req, ids)
    assert decision["id"] in original
    assert set(original[snapshot["id"]]["data"]["states"]) == {hidden["id"], allowed["id"]}

    ok(req("admin", "PATCH", "/api/intelligence/sources/" + source_id, {
        **source["config"], "entry_url": "https://rfp.example/new/", "path_prefixes": ["/new/"],
        "expected_revision": source["revision"],
    }))
    for prefix, restricted, retained in [
        ("/api/intelligence/signals/", hidden_signal["id"], allowed_signal["id"]),
        (projects + "/", hidden["id"], allowed["id"]),
    ]:
        assert req("admin", "GET", prefix + restricted).status_code == 403
        assert req("admin", "GET", prefix + retained).status_code == 200
    for path in [portfolio + "/demands", "/api/commercial/product-gaps?space_id=" + ids["space"]]:
        rows = ok(req("admin", "GET", path))["items"]
        assert [row["question"] for row in rows] == ["保留栏目需求"]
        assert hidden["id"] not in str(rows)
    live = ok(req("admin", "GET", portfolio + "/pipeline"))
    assert [row["opportunity_id"] for row in live["items"]] == [allowed["id"]]
    comparison = ok(req("admin", "GET", portfolio + "/checkpoints/" + snapshot["id"]))
    assert comparison["counts"] == dict(matched=1, unchanged=1, added=0, changed=0)
    current = portfolio_archive(req, ids)
    assert decision["id"] not in current
    assert set(current[snapshot["id"]]["data"]["states"]) == {allowed["id"]}
    assert not any(text in str(current) for text in [hidden["id"], "已撤栏目需求", "受限的决策备注"])


def test_demand_counts_distinct_customers_pins_decisions_and_rechecks_basis(team):
    req, ids = team
    signal, opp = sample_opportunity(team)
    root = f"/api/commercial/spaces/{ids['space']}/portfolio"
    projects = "/api/commercial/opportunities"
    project = ok(
        req(
            "admin",
            "POST",
            projects,
            dict(
                space_id=ids["space"],
                account_id=opp["account_id"],
                signal_id=second_signal(req, signal),
                title="另一个包",
                owner_id=ids["editor"],
                next_action="核实需求",
                reason="已有线索",
                idempotency_key="deal-b",
            ),
        )
    )
    gap = dict(
        field="部署范围",
        disposition="missing",
        reason="离线部署",
        owner_id=ids["editor"],
        idempotency_key="gap",
    )
    first = ok(req("editor", "POST", projects + "/" + opp["id"] + "/citations", gap))
    ok(req("editor", "POST", projects + "/" + project["id"] + "/citations", gap))
    row = ok(req("admin", "GET", root + "/demands"))["items"][0]
    assert (row["accounts"], row["projects"], row["occurrences"]) == (1, 2, 2)
    choice = dict(
        expected_revision=0,
        basis=row["basis"],
        choice="investigate",
        reason="需审核容灾条件",
        review_on="2031-03-02",
        idempotency_key="prioritize",
    )
    path = root + "/demands/" + row["key"]
    assert req("editor", "POST", path, choice).status_code == 403
    assert req("external", "GET", root + "/demands").status_code == 403
    saved = ok(req("admin", "POST", path, choice))
    assert ok(req("admin", "POST", path, choice)) == saved
    assert (
        req("admin", "POST", path, {**choice, "idempotency_key": "another"}).status_code
        == 409
    )
    selected = ok(req("admin", "GET", root + "/demands"))["items"][0]
    assert portfolio_archive(req, ids)[saved["id"]]["data"]["choice"] == "investigate"
    assert (
        selected["decision"]["current"]
        and selected["decision"]["reason"] == choice["reason"]
    )
    revision_url = (
        projects + "/" + opp["id"] + "/citations/" + first["id"] + "/revisions"
    )
    ok(
        req(
            "editor",
            "POST",
            revision_url,
            {
                **gap,
                "expected_revision": 1,
                "field": "离线范围",
                "idempotency_key": "edit",
            },
        )
    )
    assert not ok(req("admin", "GET", root + "/demands"))["items"][0]["decision"][
        "current"
    ]
    assert (
        req("admin", "POST", path, {**choice, "expected_revision": 1}).status_code
        == 409
    )
    ok(
        req(
            "editor",
            "POST",
            revision_url,
            {
                **gap,
                "expected_revision": 2,
                "disposition": "not_applicable",
                "idempotency_key": "withdraw",
            },
        )
    )
    remaining = ok(req("admin", "GET", root + "/demands"))["items"][0]
    assert remaining["projects"] == 1 and remaining["decision"] is None
    assert saved["id"] not in portfolio_archive(req, ids)


def test_checkpoint_cohort_replay_new_changed_and_scope(team):
    req, ids = team
    signal, opp = sample_opportunity(team)
    root = f"/api/commercial/spaces/{ids['space']}/portfolio"
    rows = ok(req("admin", "GET", root + "/pipeline"))
    assert (
        rows["counts"]["undated"] == 1
        and rows["items"][0]["opportunity_id"] == opp["id"]
    )
    cmd = {"idempotency_key": "checkpoint"}
    assert req("editor", "POST", root + "/checkpoints", cmd).status_code == 403
    saved = ok(req("admin", "POST", root + "/checkpoints", cmd))
    snapshot = root + "/checkpoints/" + saved["id"]
    assert (
        portfolio_archive(req, ids)[saved["id"]]["data"]["states"][opp["id"]][
            "followup"
        ]
        == "undated"
    )
    assert req("external", "GET", snapshot).status_code == 403
    assert req("admin", "GET", root + "/checkpoints/" + str(uuid4())).status_code == 404
    assert ok(req("admin", "GET", snapshot))["counts"]["unchanged"] == 1
    ok(
        req(
            "admin",
            "PATCH",
            "/api/commercial/opportunities/" + opp["id"],
            dict(
                expected_revision=opp["revision"], deadline="2001-01-01T09:00:00+08:00"
            ),
        )
    )
    ok(
        req(
            "admin",
            "POST",
            "/api/commercial/opportunities",
            dict(
                space_id=ids["space"],
                account_id=opp["account_id"],
                signal_id=second_signal(req, signal),
                title="新增项目",
                owner_id=ids["editor"],
                next_action="验证",
                reason="公开材料",
                idempotency_key="add",
            ),
        )
    )
    assert ok(req("admin", "POST", root + "/checkpoints", cmd)) == saved
    diff = ok(req("admin", "GET", snapshot))
    assert diff["counts"] == dict(matched=1, changed=1, added=1, unchanged=0)
    changed = next(i for i in diff["items"] if i["change"] == "changed")
    assert (changed["before"]["followup"], changed["followup"]) == (
        "undated",
        "overdue",
    )
