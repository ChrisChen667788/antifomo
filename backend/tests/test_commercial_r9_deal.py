"""Authenticated cross-role workflows against a freshly migrated commercial space."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from test_commercial_r7_radar import (
    archived_views,
    capture,
    exit_space,
    ok,
    project,
    ref,
    restrict,
    source,
)
from test_r5_commercial_journey import team


def setup_case(team):
    req, ids = team
    src = source(team, "procurement")
    signal = capture(
        req,
        src,
        "平台采购",
        "package",
        "采购人：示范事业部\n项目编号：Z-01\n包号：02\n采购办负责采购，技术方案最高 60 分，演示最高 40 分，时延实测 85 ms",
    )
    opp = project(team, signal)
    root = "/api/commercial/opportunities/" + opp["id"]
    return req, ids, root, signal, src


def command(action, key=None, rev=0, **data):
    return dict(
        action=action,
        idempotency_key=key or str(uuid4()),
        expected_revision=rev,
        **data,
    )


def test_250_coverage_and_owner_followup(team):
    req, ids, root, signal, src = setup_case(team)
    path = root + "/deal-review/stakeholders"
    c = command(
        "stakeholder",
        name="客户采购办",
        role="procurement",
        certainty="confirmed",
        basis="采购办已披露",
        evidence=ref(signal, "采购办负责"),
    )
    assert req("editor", "POST", path, {**c, "evidence": None}).status_code == 422
    record = ok(req("editor", "POST", path, c))
    assert ok(req("editor", "POST", path, c))["id"] == record["id"]
    assert req("editor", "POST", path, {**c, "name": "同键冲突"}).status_code == 409
    h = command(
        "stakeholder",
        name="业务中心",
        role="user",
        certainty="hypothesis",
        basis="下一次访谈需确认",
    )
    ok(req("editor", "POST", path, h))
    summary = ok(req("admin", "GET", path))["coverage"]
    assert summary == {
        "decision": "missing",
        "user": "hypothesis",
        "procurement": "confirmed",
        "technical": "missing",
    }
    f = command(
        "followup",
        role="user",
        owner_id=ids["admin"],
        next_step="拜访业务主管",
        due_at=(datetime.now(UTC) + timedelta(days=7)).isoformat(),
    )
    assert (
        req("editor", "POST", path, {**f, "owner_id": str(uuid4())}).status_code == 422
    )
    assert req("editor", "POST", path, {**f, "role": "procurement"}).status_code == 409
    with ThreadPoolExecutor(max_workers=2) as pool:
        done = list(pool.map(lambda _: ok(req("editor", "POST", path, f)), range(2)))
    assert done[0]["id"] == done[1]["id"]
    tasks = ok(req("admin", "GET", root + "/assignments"))["items"]
    assert sum(x["id"] == done[0]["data"]["assignment_id"] for x in tasks) == 1
    assert req("external", "GET", path).status_code == 403
    exit_space(team)
    assert req("admin", "POST", path, h).status_code == 409


def test_251_cited_package_matrix_and_bounds(team):
    req, ids, root, signal, src = setup_case(team)
    path = root + "/deal-review/scoring"

    def bid(key):
        return ok(
            req(
                "admin",
                "POST",
                root + "/bids",
                {
                    "package_key": key,
                    "title": "包" + key,
                    "idempotency_key": "lot" + key,
                },
            )
        )["id"]

    right, wrong = bid("02"), bid("01")
    c = command(
        "rule",
        bid_id=right,
        label="技术方案",
        points=60,
        evidence=ref(signal, "最高 60"),
    )
    assert req("editor", "POST", path, {**c, "bid_id": wrong}).status_code == 422
    assert (
        req(
            "editor",
            "POST",
            path,
            {**c, "evidence": {**c["evidence"], "quote": "虚构"}},
        ).status_code
        == 422
    )
    out = ok(req("editor", "POST", path, c))
    assert ok(req("editor", "POST", path, c))["id"] == out["id"]
    edit = path + "/" + out["id"]
    assert (
        req(
            "editor",
            "POST",
            edit,
            {
                **c,
                "expected_revision": 1,
                "label": "再加 60 分",
                "idempotency_key": "too-high",
            },
        ).status_code
        == 422
    )
    ok(
        req(
            "admin",
            "POST",
            edit,
            {
                **c,
                "expected_revision": 1,
                "label": "演示",
                "points": 40,
                "idempotency_key": "demo",
            },
        )
    )
    row = out["data"]["rows"][0]
    cmd = command(
        "response", rev=2, row_id=row["id"], response="提供实测报告", estimate=50.25
    )
    for change in ({"row_id": str(uuid4())}, {"estimate": 60.01}, {"estimate": -0.01}):
        assert req("editor", "POST", edit, {**cmd, **change}).status_code == 422
    assert (
        req("editor", "POST", edit, {**cmd, "expected_revision": 1}).status_code == 409
    )
    out = ok(req("admin", "POST", edit, cmd))["data"]
    assert (
        out["forecast"] == 50.25 and out["gap"] == 49.75 and out["missing"] == ["演示"]
    )
    assert ok(req("editor", "GET", path))["items"][0]["data"] == out
    assert any(ids["editor"] in v for v in archived_views(team, "r9_scoring"))
    # New notice revision invalidates estimates; re-cite one row at a time.
    revised = capture(
        req,
        src,
        "平台采购",
        "package",
        "包号：02\n技术方案 55 分，演示 45 分",
        "revised",
    )
    assert not ok(req("editor", "GET", path))["items"][0]["fresh"]
    assert (
        req(
            "editor",
            "POST",
            edit,
            {**cmd, "expected_revision": 3, "idempotency_key": "stale"},
        ).status_code
        == 409
    )
    amend = {
        **c,
        "expected_revision": 3,
        "idempotency_key": "amend",
        "row_id": row["id"],
        "points": 55,
        "evidence": ref(revised, "55 分"),
    }
    corrected = ok(req("editor", "POST", edit, amend))
    assert corrected["data"]["forecast"] == 0 and not corrected["fresh"]
    second_row = next(r for r in corrected["data"]["rows"] if r["id"] != row["id"])
    renewed = ok(
        req(
            "editor",
            "POST",
            edit,
            {
                **amend,
                "row_id": second_row["id"],
                "label": "演示",
                "points": 45,
                "expected_revision": 4,
                "idempotency_key": "amend2",
            },
        )
    )
    assert renewed["fresh"] and len(renewed["data"]["missing"]) == 2
    restrict(req, src)
    assert req("editor", "GET", path).status_code in (403, 404)
    assert all(ids["editor"] not in v for v in archived_views(team, "r9_scoring"))


def test_252_gate_uses_reviewed_measurements_and_independent_signature(team):
    req, ids, root, signal, src = setup_case(team)
    gate = root + "/deal-review/readiness"
    meas = {
        "metric": "时延",
        "threshold": 100,
        "comparison": "at_most",
        "unit": "ms",
        "observed": 85,
        "evidence": ref(signal, "85 ms"),
    }
    plan = {
        "title": "本地接口验证",
        "sample": "十条",
        "environment": "隔离环境",
        "data_scale": "十条",
        "interfaces": "检索",
        "compute": "CPU",
        "network": "内网",
        "acceptance": "耗时",
        "rollback": "恢复基线",
        "owner_id": ids["editor"],
        "scope": "internal",
        "routes": [
            {"route": r, "decision": "deferred", "reason": "同样本"}
            for r in ("ai", "data", "process")
        ],
        "measurements": [
            meas,
            {**meas, "metric": "灾备时延", "observed": None, "evidence": None},
        ],
        "idempotency_key": "p",
    }
    saved = ok(req("editor", "POST", root + "/pocs", plan))
    base = {"poc_id": saved["id"], "poc_revision": 2, "threshold": 80}
    weights = [
        {"metric_index": 0, "weight": 85, "required": True},
        {"metric_index": 1, "weight": 15, "required": True},
    ]
    c = command("assess", **base, weights=weights)
    assert req("editor", "POST", gate, {**c, "poc_revision": 1}).status_code == 403
    ok(
        req(
            "admin",
            "POST",
            root + "/pocs/" + saved["id"] + "/review",
            {
                "expected_revision": 1,
                "idempotency_key": "approve",
                "reason": "独立核对",
            },
        )
    )
    assert req("editor", "POST", gate, {**c, "weights": weights[:1]}).status_code == 422
    failed = ok(req("editor", "POST", gate, c))
    assert (
        failed["data"]["score"] == 85
        and failed["data"]["recommendation"] == "remediate"
    )
    path = gate + "/" + failed["id"]
    accept = command("sign", rev=1, decision="go", reason="同意继续")
    assert req("editor", "POST", path, accept).status_code == 403
    assert req("admin", "POST", path, accept).status_code == 422
    ok(
        req(
            "admin",
            "POST",
            path,
            {**accept, "decision": "remediate", "reason": "补充灾备实测"},
        )
    )
    passed = ok(
        req(
            "editor",
            "POST",
            gate,
            {
                **c,
                "weights": [weights[0], {**weights[1], "required": False}],
                "idempotency_key": "second",
            },
        )
    )
    assert passed["data"]["recommendation"] == "go"
    signed = ok(req("admin", "POST", gate + "/" + passed["id"], accept))
    assert signed["data"]["signer_id"] == ids["admin"]
    assert ok(req("admin", "POST", gate + "/" + passed["id"], accept))["revision"] == 2
    waiting = ok(req("editor", "POST", gate, {**c, "idempotency_key": "waiting"}))
    capture(req, src, "平台采购", "package", "包号：02\n更新测量资料", "changed")
    assert not any(row["fresh"] for row in ok(req("admin", "GET", gate))["items"])
    assert (
        req(
            "admin",
            "POST",
            gate + "/" + waiting["id"],
            {**accept, "decision": "remediate"},
        ).status_code
        == 409
    )


def test_251_score_clause_identity_historical_totals_and_technical_percent(team):
    from uuid import UUID
    from sqlalchemy import select
    from app.main import app
    from app.db.session import get_db
    from app.models.commercial_work_record import WorkRecord, WorkRecordRevision

    req, ids, root, _, src = setup_case(team)
    path = root + "/deal-review/scoring"
    bid = ok(
        req(
            "admin",
            "POST",
            root + "/bids",
            {"package_key": "02", "title": "第二包", "idempotency_key": "score"},
        )
    )["id"]
    notice = capture(
        req,
        src,
        "评分细则",
        "package",
        "包号：02\n技术方案60分，服务方案40分，接口可用性99%，原因说明10分钟，交付权重25%，指标测试30分或50分",
        "full-score",
    )
    full = ref(notice, "技术方案60分")
    options = next(
        b for b in ok(req("editor", "GET", path))["packages"] if b["id"] == bid
    )["sources"]
    assert {r["quote"] for r in options} == {
        "技术方案60分",
        "服务方案40分",
        "交付权重25%",
    }
    c = command("rule", bid_id=bid, label="技术方案", points=60, evidence=full)
    for name, points in (
        ("服务方案", 60),
        ("接口可用性", 99),
        ("原因说明", 10),
        ("指标测试", 30),
        ("权重", 25),
    ):
        assert (
            req(
                "editor", "POST", path, {**c, "label": name, "points": points}
            ).status_code
            == 422
        )
    one = ok(req("editor", "POST", path, c))
    edit = path + "/" + one["id"]
    assert one["data"]["rows"][0]["evidence"]["quote"] == "技术方案60分"
    assert (
        req(
            "editor",
            "POST",
            edit,
            {**c, "expected_revision": 1, "label": "技术", "idempotency_key": "alias"},
        ).status_code
        == 409
    )
    both = ok(
        req(
            "admin",
            "POST",
            edit,
            {
                **c,
                "expected_revision": 1,
                "label": "服务方案",
                "points": 40,
                "idempotency_key": "second",
            },
        )
    )
    assert (
        both["data"]["maximum"] == 100
        and both["data"]["rows"][1]["evidence"]["quote"] == "服务方案40分"
    )
    # Seed a revision in the prior format, leaving the append-only history intact.
    session = app.dependency_overrides[get_db]()
    db = next(session)
    try:
        version = db.scalar(
            select(WorkRecordRevision).where(
                WorkRecordRevision.record_id == UUID(one["id"]),
                WorkRecordRevision.revision == 2,
            )
        )
        legacy = dict(version.data["rows"][0])
        legacy.pop("clause_key")
        legacy.update(estimate=59, response="历史估分")
        historical = {
            **version.data,
            "rows": [legacy, version.data["rows"][1]],
            "forecast": 59,
            "gap": 41,
        }
        db.add(
            WorkRecordRevision(
                record_id=version.record_id,
                revision=3,
                actor_id=version.actor_id,
                request_key="legacy-import",
                request_digest="0" * 64,
                data=historical,
            )
        )
        db.get(WorkRecord, version.record_id).revision = 3
        db.commit()
    finally:
        session.close()
    reviewed = ok(req("editor", "GET", path))["items"][0]
    assert (
        reviewed["data"]["maximum"] == 40
        and reviewed["data"]["forecast"] == 0
        and reviewed["data"]["unverified"] == ["技术方案"]
    )
    assert (
        req(
            "editor",
            "POST",
            edit,
            command(
                "response", rev=3, row_id=legacy["id"], estimate=55, response="估分"
            ),
        ).status_code
        == 409
    )
    renewed = ok(
        req(
            "editor",
            "POST",
            edit,
            {
                **c,
                "expected_revision": 3,
                "idempotency_key": "reconfirm",
                "row_id": legacy["id"],
            },
        )
    )
    assert (
        renewed["data"]["maximum"] == 100
        and renewed["data"]["unverified"] == []
        and renewed["data"]["forecast"] == 0
    )
