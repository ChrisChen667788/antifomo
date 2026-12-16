from uuid import uuid4
from datetime import UTC, datetime, timedelta
from test_commercial_r7_radar import capture, ok, project, ref, restrict, source
from test_r5_commercial_journey import team  # noqa: F401


def material(team):
    req, ids = team
    buyer = source(team, "procurement")
    original = capture(req, buyer, "售前演练", "test", "演练采购，需核实并发和部署许可。")
    oid = project(team, original)["id"]
    src = source(team, "policy")
    root = "/api/commercial/opportunities/" + oid
    issue = ok(
        req(
            "editor",
            "POST",
            root + "/sales-development/objections",
            dict(objection="能否达标", unresolved="请提供同口径报告", idempotency_key="A"),
        )
    )
    next_month = (datetime.now(UTC) + timedelta(days=30)).isoformat()
    body = dict(
        origin_kind="competitor_objection",
        origin_id=issue["id"],
        origin_rev=1,
        question="并发能否达标？",
        input="样本甲",
        expected="同口径实测",
        counterexample="输入缺失",
        decide_by=next_month,
        expected_revision=0,
        idempotency_key="test",
    )
    rows = []
    for side, value in [("ours", "90"), ("competitor", "110")]:
        text = f"V3 环境甲 样本甲 100 并发 响应 P95 {value}ms"
        report = capture(req, src, side + "实测", side, text)
        rows.append(
            dict(
                side=side,
                version="V3",
                environment="环境甲",
                sample="样本甲",
                load="100 并发",
                metric="响应",
                statistic="p95",
                unit="ms",
                value=value,
                proof="measurement",
                audience="customer",
                expires_at=next_month,
                evidence=ref(report, text),
            )
        )
    return root, body, rows, src


def test_comparable_proofs_and_blocked_drafts(team):
    req, ids = team
    root, body, rows, src = material(team)
    path = root + "/sales-development/verifications"
    cmd = dict(body, rows=rows)
    accepted = ok(req("editor", "POST", path, cmd))
    assert accepted["state"] == "draft" and accepted["preview"] and not accepted["signed"]
    assert len(accepted["data"]["rows"]) == 2
    for i, change in enumerate(
        [
            {"statistic": "mean"},
            {"counter": rows[1]["evidence"]},
            {"proof": "promotion"},
            {"audience": "internal"},
            {"value": "10"},
            {"sample": "样本乙"},
        ]
    ):
        cmd = dict(
            cmd,
            expected_revision=i + 1,
            idempotency_key=str(uuid4()),
            rows=[dict(rows[0], **change), rows[1]],
        )
        result = ok(req("editor", "POST", path, cmd))
        assert result["state"] == "verify" and result["blockers"] and not result["preview"]
        assert result["id"] == accepted["id"]
    assert req("external", "GET", path).status_code == 403
    restrict(req, src)
    hidden = ok(req("editor", "GET", path))["items"]
    assert hidden[0]["state"] == "stale" and "V3" not in str(hidden)


def test_meeting_without_competitor_six_answers_and_expiry(team):
    req, ids = team
    root, body, rows, src = material(team)
    meeting = ok(
        req(
            "admin",
            "POST",
            root + "/meetings",
            dict(
                role="sales",
                customer_facts="需离线",
                unconfirmed="环境是否支持",
                owner_id=ids["editor"],
                next_action="复现",
                idempotency_key="visit",
            ),
        )
    )
    url = root + "/sales-development/verifications"
    cmd = dict(body, origin_kind="meeting", origin_id=meeting["id"])
    item = ok(req("editor", "POST", url, cmd))
    assert item == ok(req("editor", "POST", url, cmd))
    assert len(ok(req("editor", "GET", url))["items"]) == 1
    for i, state in enumerate(["supported", "configured", "custom", "planned", "pending", "unsupported"]):
        answer = dict(
            status=state,
            version="V3",
            environment="环境甲",
            alternative="先验证",
            audience="customer",
            expires_at=body["decide_by"],
            evidence=rows[0]["evidence"],
        )
        current = dict(cmd, answer=answer, expected_revision=i + 1, idempotency_key=str(uuid4()))
        result = ok(req("editor", "POST", url, current))
        assert result["id"] == item["id"] and result["current_support"] == (state == "supported")
        assert bool(result["preview"]) == (state in ("supported", "unsupported"))
        assert result == ok(req("editor", "GET", url))["items"][0]
    expired = dict(answer, expires_at="2001-01-01T00:00:00Z")
    assert (
        req(
            "editor", "POST", url, dict(cmd, expected_revision=7, idempotency_key="late", answer=expired)
        ).status_code
        == 409
    )
    restrict(req, src)
    assert "先验证" not in str(ok(req("editor", "GET", url)))
