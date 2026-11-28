from uuid import uuid4

from test_r5_commercial_journey import team as commercial_team_fixture

from test_commercial_r7_radar import archived_views, capture, ok, restrict, source
from test_commercial_r8_radar import BODY, IDENTITY, setup_project

team = commercial_team_fixture


def test_247_baseline_diff_replay_scope_and_revocation(team):
    req, ids = team
    src = source(team, "procurement")
    def published(title, slug):
        return ok(req("editor", "POST", f"/api/intelligence/sources/{src['id']}/imports", {
            "title": title, "url": src["config"]["entry_url"] + slug, "body": BODY,
            "published_at": "2026-11-16T09:00:00+08:00",
            "authorization_ref": "isolated fixture", "idempotency_key": slug,
        }))["signals"][0]

    first = published("上海采购", "initial")
    base = f"/api/commercial/spaces/{ids['space']}/signal-search-views"
    data = dict(
        expected_revision=0,
        idempotency_key="view",
        name="上海项目",
        filters={"region": "上海"},
    )
    view = ok(req("editor", "POST", base, data))
    path = base + "/" + view["id"] + "/changes"
    initial = ok(req("editor", "GET", path))
    assert not initial["initialized"] and initial["matched"] == 1

    def mark(state, key, action):
        return dict(
            expected_revision=state["revision"],
            view_revision=state["view_revision"],
            snapshot=state["snapshot"],
            idempotency_key=key,
            action=action,
        )

    cmd = mark(initial, "baseline", "baseline")
    saved = ok(req("editor", "POST", path, cmd))
    assert saved["initialized"] and saved["items"] == []
    assert ok(req("editor", "POST", path, cmd))["revision"] == 1
    second = published("新上海采购", "next")
    changed = ok(req("editor", "GET", path))
    # Independent notice URLs may have identical body text and publication times.
    # The grouped search stays compact, while the monitor tracks every matching origin.
    grouped = ok(req("editor", "GET", f"/api/commercial/spaces/{ids['space']}/signal-search?region=上海"))
    assert grouped["total"] == 1
    assert changed["matched"] == 2
    assert [(h["id"], h["change"]) for h in changed["items"]] == [(second["id"], "new")]
    capture(req, src, "上海采购", "initial", BODY + "更正版", "rev2")
    assert (
        req(
            "editor", "POST", path, mark(changed, "outdated", "acknowledge")
        ).status_code
        == 409
    )
    both = ok(req("editor", "GET", path))
    assert {h["id"]: h["change"] for h in both["items"]} == {
        first["id"]: "revised",
        second["id"]: "new",
    }
    ack = mark(both, "ack", "acknowledge")
    assert not ok(req("editor", "POST", path, ack))["items"]
    assert req("admin", "GET", path).status_code == 404
    assert req("external", "GET", path).status_code == 403
    restrict(req, src)
    assert ok(req("editor", "POST", path, ack))["matched"] == 0
    assert archived_views(team, "r9_view_seen") == []
    ok(
        req(
            "editor",
            "POST",
            base,
            {
                **data,
                "expected_revision": 1,
                "idempotency_key": "update",
                "filters": {"region": "广州"},
            },
        )
    )
    assert not ok(req("editor", "GET", path))["initialized"]
    assert req("editor", "POST", path, ack).status_code == 409


def test_248_package_totals_task_and_revocation(team):
    req, ids = team
    src, root = setup_project(team)
    capture(
        req,
        src,
        "采购更正公告",
        "fix",
        IDENTITY + "包号：02\n第02包技术要求：需提供接口联调计划",
    )
    path = root + "/change-impacts"

    def groups(actor="editor"):
        return {
            g["package"]: g
            for g in ok(req(actor, "GET", path + "/packages"))["packages"]
        }

    lots = groups()
    assert lots["01"]["open"] == 0 and lots["02"]["open"] == 1
    row = lots["02"]["items"][0]
    cmd = dict(
        impact_key=row["impact_key"],
        bid_id=lots["02"]["bid_id"],
        bid_revision=row["bid_revision"],
        owner_id=ids["editor"],
        title="落实本包联调排期",
        due_on="2030-01-01",
        expected_revision=0,
        idempotency_key="assign",
    )
    assert (
        req(
            "editor", "POST", path + "/assign", {**cmd, "bid_id": lots["01"]["bid_id"]}
        ).status_code
        == 409
    )
    assert (
        req(
            "editor", "POST", path + "/assign", {**cmd, "owner_id": str(uuid4())}
        ).status_code
        == 422
    )
    assert req("external", "GET", path + "/packages").status_code == 403
    task = ok(req("editor", "POST", path + "/assign", cmd))["data"]["assignment_id"]
    assert (
        ok(req("editor", "POST", path + "/assign", cmd))["data"]["assignment_id"]
        == task
    )
    assert (
        req(
            "editor", "POST", path + "/assign", {**cmd, "idempotency_key": "double"}
        ).status_code
        == 409
    )
    assert groups()["02"]["items"][0]["assignment"]["owner_id"] == ids["editor"]
    action = dict(
        impact_key=row["impact_key"],
        bid_revision=row["bid_revision"],
        expected_revision=0,
        disposition="pending",
        next_step="待核接口清单",
        idempotency_key="pending",
    )
    ok(req("editor", "POST", path, action))
    assert groups()["02"]["pending"] == 1
    ok(
        req(
            "editor",
            "POST",
            path,
            {
                **action,
                "expected_revision": 1,
                "disposition": "adjusted",
                "idempotency_key": "done",
            },
        )
    )
    assert groups()["02"]["done"] == 1
    assert (
        req(
            "editor",
            "POST",
            path + "/assign",
            {**cmd, "expected_revision": 1, "idempotency_key": "double2"},
        ).status_code
        == 409
    )
    assert any(
        t["id"] == task
        for t in ok(req("editor", "GET", root + "/assignments"))["items"]
    )
    task_path = f"/api/commercial/assignments/{task}"
    edit = dict(action="edit", expected_revision=1, idempotency_key="task-edit")
    assert (
        req("editor", "PATCH", task_path, {**edit, "due_at": None}).status_code == 422
    )
    restrict(req, src)
    assert (
        req(
            "admin", "PATCH", task_path, {**edit, "owner_id": ids["editor"]}
        ).status_code
        == 403
    )
    assert req("editor", "POST", path + "/assign", cmd).status_code == 409
    assert groups()["02"]["items"] == []
    assert all(
        t["id"] != task
        for t in ok(req("editor", "GET", root + "/assignments"))["items"]
    )
    assert all(
        ids["editor"] not in v for v in archived_views(team, "r9_impact_assignment")
    )


def test_249_amend_review_compare_and_source_withdrawal(team):
    req, ids = team
    src, root = setup_project(team)
    capture(
        req,
        src,
        "云平台采购更正",
        "scope",
        IDENTITY + "包号：02\n第02包技术要求：需提供接口验收清单",
    )
    path = root + "/research-brief"
    pins = ok(req("admin", "GET", path))["sources"]

    def pin(s):
        return {k: s[k] for k in ("signal_id", "revision_id", "span_id")}

    original = pin(next(s for s in pins if s["title"] == "02 包采购公告"))
    extra = pin(next(s for s in pins if "接口验收" in s["quote"]))
    data = dict(
        expected_revision=0,
        idempotency_key="draft",
        title="项目判断",
        claims=[
            dict(statement="数字化采购", **original),
            dict(statement="需要接口验收"),
        ],
    )
    assert ok(req("admin", "POST", path, data))["revision"] == 1
    cmd = dict(claim_index=1, expected_revision=1, idempotency_key="amend", **extra)
    assert req("admin", "POST", path + "/supplement", cmd).status_code == 409
    review = dict(
        expected_revision=1,
        idempotency_key="review",
        decision="approved",
        reason="核对原文",
    )
    ok(req("editor", "POST", path + "/review", review))
    cmd["expected_revision"] = 2
    assert (
        req(
            "admin", "POST", path + "/supplement", {**cmd, "claim_index": 0}
        ).status_code
        == 409
    )
    assert (
        req(
            "admin", "POST", path + "/supplement", {**cmd, "span_id": str(uuid4())}
        ).status_code
        == 409
    )
    amended = ok(req("admin", "POST", path + "/supplement", cmd))
    assert amended["revision"] == 3 and amended["brief"]["data"]["status"] == "draft"
    assert ok(req("admin", "POST", path + "/supplement", cmd))["revision"] == 3
    assert req("admin", "GET", path + "/export").status_code == 409
    comp = path + "/compare?from_revision=2&to_revision=3"
    delta = ok(req("admin", "GET", comp))["items"]
    assert len(delta) == 1 and delta[0]["change"] == "supplemented"
    assert delta[0]["before"]["source"] is None and delta[0]["after"]["source"][
        "url"
    ].startswith("https://change.example/")
    assert delta[0]["after"]["source"]["fetched_at"]
    assert delta[0]["after"]["source"]["published_at"] is None
    claims = amended["brief"]["data"]["claims"]
    edited = [{**claims[1], "statement": "联调需产出验收清单"}, claims[0]]
    ok(
        req(
            "admin",
            "POST",
            path,
            {
                **data,
                "expected_revision": 3,
                "idempotency_key": "edited",
                "claims": edited,
            },
        )
    )
    moved = ok(req("admin", "GET", path + "/compare?from_revision=3&to_revision=4"))[
        "items"
    ]
    assert (
        moved[0]["before"]["statement"] == "需要接口验收"
        and moved[0]["after"]["position"] == 1
    )
    assert (
        req("admin", "GET", path + "/compare?from_revision=2&to_revision=2").status_code
        == 422
    )
    assert req("external", "GET", comp).status_code == 403
    restrict(req, src)
    assert req("editor", "GET", comp).status_code == 409
    assert "接口验收" not in req("editor", "GET", comp).text
