"""Versioned radar filters, lot corrections, brief claims and independent review through team-mode HTTP."""

from uuid import uuid4
from test_r5_commercial_journey import team
from test_commercial_r7_radar import (
    archived_views,
    source,
    capture,
    project,
    restrict,
    ok,
)

IDENTITY = (
    "采购人：华东公共服务中心\n统一社会信用代码：91310000000000020X\n项目编号：YJ-630\n"
)
BODY = IDENTITY + "包号：02\n资格要求：上海地区供应商须提交数字化平台方案"


def test_237_search_and_user_views(team):
    req, ids = team
    src = source(team, "procurement")
    signal = capture(req, src, "数字化采购公告", "first", BODY)
    capture(req, src, "办公采购公告", "extra", BODY.replace("上海地区", "广州地区"))
    base = f"/api/commercial/spaces/{ids['space']}/signal-search"
    params = "?buyer=华东&industry=数字化&region=上海&kind=procurement"
    result = ok(req("editor", "GET", base + params))
    assert result["total"] == 1 and result["items"][0]["id"] == signal["id"]
    assert ok(req("editor", "GET", base + params + "&offset=2"))["items"] == []
    data = dict(
        expected_revision=0,
        idempotency_key="personal-search",
        name="上海数字化",
        filters={"region": "上海", "industry": "数字化"},
    )
    saved = ok(req("editor", "POST", base + "-views", data))
    assert ok(req("editor", "POST", base + "-views", data))["id"] == saved["id"]
    assert ok(req("admin", "GET", base + "-views"))["items"] == []
    assert (
        ok(req("editor", "GET", base + "-views"))["items"][0]["data"]["filters"][
            "region"
        ]
        == "上海"
    )
    assert (
        req(
            "editor",
            "POST",
            base + "-views",
            {**data, "idempotency_key": "wrong-revision"},
        ).status_code
        == 409
    )
    restrict(req, src)
    assert ok(req("editor", "GET", base + params))["total"] == 0
    assert req("external", "GET", base).status_code == 403
    assert archived_views(team, "r8_signal_view") == []
    ok(req("admin", "POST", base + "-views", {**data, "name": "负责人个人检索"}))
    assert [set(v) for v in archived_views(team, "r8_signal_view")] == [{ids["admin"]}]


def setup_project(t):
    req, ids = t
    src = source(t, "procurement")
    notice = capture(req, src, "02 包采购公告", "notice", BODY)
    opp = project(t, notice)
    root = "/api/commercial/opportunities/" + opp["id"]
    for lot in ("01", "02"):
        ok(
            req(
                "admin",
                "POST",
                root + "/bids",
                dict(package_key=lot, title="包" + lot, idempotency_key=lot),
            )
        )
    # A second authorized source can later be withdrawn without revoking access to the project.
    correction_source = ok(
        req(
            "admin",
            "POST",
            "/api/intelligence/sources",
            dict(
                space_id=ids["space"],
                name="更正专栏",
                entry_url="https://change.example/",
                approved_domains=["change.example"],
                kind="procurement",
                authorization_ref="fixture",
                status="active",
                idempotency_key="corrections",
            ),
        )
    )
    return correction_source, root


def test_238_scoped_correction_and_resolution(team):
    req, _ = team
    src, root = setup_project(team)
    body = IDENTITY + "包号：02\n第02包技术要求：需提供利旧接口联调计划"
    change = capture(req, src, "采购更正公告", "fix", body)
    capture(req, src, "另案更正公告", "foreign", body.replace("YJ-630", "YJ-631"))
    path = root + "/change-impacts"
    rows = ok(req("editor", "GET", path))["items"]
    assert [(r["package"], r["kind"], r["signal_id"]) for r in rows] == [
        ("02", "technical", change["id"])
    ]
    row = rows[0]
    data = dict(
        impact_key=row["impact_key"],
        bid_revision=row["bid_revision"],
        expected_revision=0,
        disposition="adjusted",
        next_step="联系交付核接口",
        idempotency_key="action",
    )
    saved = ok(req("editor", "POST", path, data))
    assert ok(req("editor", "POST", path, data))["id"] == saved["id"]
    assert ok(req("admin", "GET", path))["items"][0]["action"]["data"]["role"] == "sa"
    assert (
        req("admin", "POST", path, {**data, "idempotency_key": "new"}).status_code
        == 409
    )
    assert req("external", "GET", path).status_code == 403
    assert any(team[1]["editor"] in v for v in archived_views(team, "r8_impact_action"))
    capture(req, src, "采购更正公告", "fix", body + "第二次修正", "fix-2")
    assert req("editor", "POST", path, data).status_code == 409
    assert all(r["action"] is None for r in ok(req("editor", "GET", path))["items"])
    assert archived_views(team, "r8_impact_action") == []
    restrict(req, src)
    assert not ok(req("editor", "GET", path))["items"]


def test_239_claims_review_export_and_withdrawal(team):
    req, _ = team
    src, root = setup_project(team)
    signal = capture(
        req,
        src,
        "采购更正公告",
        "extra",
        IDENTITY + "包号：02\n第02包技术要求：检查边缘端适配",
    )
    path = root + "/research-brief"
    option = next(
        s for s in ok(req("admin", "GET", path))["sources"] if "边缘端" in s["quote"]
    )
    pin = {k: option[k] for k in ("signal_id", "revision_id", "span_id")}
    claims = [
        dict(statement="需核对边缘端适配", **pin),
        dict(statement="国产芯片范围尚待客户确认"),
    ]
    draft = dict(
        title="边缘端商机判断",
        claims=claims,
        expected_revision=0,
        idempotency_key="draft",
    )
    assert (
        req(
            "admin",
            "POST",
            path,
            {
                **draft,
                "claims": [
                    dict(statement="范围错误", **{**pin, "span_id": str(uuid4())})
                ],
            },
        ).status_code
        == 409
    )
    assert ok(req("admin", "POST", path, draft))["revision"] == 1
    assert ok(req("admin", "POST", path, draft))["revision"] == 1
    verdict = dict(
        decision="approved",
        reason="已核对更正段",
        expected_revision=1,
        idempotency_key="review",
    )
    assert req("admin", "GET", path + "/export").status_code == 409
    assert req("admin", "POST", path + "/review", verdict).status_code == 403
    assert ok(req("editor", "POST", path + "/review", verdict))["revision"] == 2
    assert ok(req("editor", "POST", path + "/review", verdict))["revision"] == 2
    result = req("admin", "GET", path + "/export")
    assert (
        result.status_code == 200
        and signal["url"] in result.text
        and "第 1 版第" in result.text
    )
    assert "待核实　国产芯片范围" in result.text and "更正段" in result.text
    assert len(archived_views(team, "r8_project_brief")) == 2
    restrict(req, src)
    hidden = req("editor", "GET", path)
    assert hidden.json()["sources_changed"] and "边缘端" not in hidden.text
    views = archived_views(team, "r8_project_brief")
    assert len(views) == 2 and all(team[1]["editor"] not in v for v in views)
    assert req("editor", "GET", path + "/export").status_code == 409
    assert req("external", "GET", path + "/export").status_code == 403
