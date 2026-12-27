"""R19 private procurement workflow. Only synthetic purchases and in-process HTTP."""

from datetime import datetime, timedelta

from app.services import commercial_track_followup as queue
from test_commercial_r7_radar import capture, ok, restrict, source
from test_r5_commercial_journey import team as team  # noqa: PLC0414 -- shared fixture

NOW = datetime(2028, 4, 2, 10, tzinfo=queue.BEIJING)


def seed(team):
    req, ids = team
    src = source(team, "procurement")
    now = datetime.now(queue.BEIJING)
    for i, (name, stage, num, lot, delta, note) in enumerate(
        [
            ("热线知识库升级", "采购意向", "A-101", "01", 0, "预计采购月份：下月"),
            ("热线知识库升级", "采购公告", "A-101", "01", 48, ""),
            ("热线知识库升级", "更正公告", "A-101", "1", 34, ""),
            ("热线知识库升级", "采购公告", "A-101", "02", 60, ""),
            ("热线知识库升级", "中标公告", "A-101", "02", 0, ""),
            ("政务服务智能质检", "招标公告", "U-309", "1", 72, "采购需求详见附件"),
            ("公共数据治理", "招标公告", "S-126", "1", 75, ""),
            ("智能导办平台", "采购意向", "", "3", 0, ""),
            ("智能导办平台", "采购公告", "F-101", "3", 108, ""),
        ]
    ):
        lines = [
            "采购人：合成服务中心",
            f"发布时间：{now - timedelta(days=20 - i):%Y-%m-%d %H:%M}",
        ]
        if num:
            lines.append("项目编号：" + num)
        if lot:
            lines.append("包号：" + lot)
        lines.append("采购标的：" + name + "服务")
        if delta:
            lines.append(f"投标截止时间：{now + timedelta(hours=delta):%Y-%m-%d %H:%M}")
        if note:
            lines.append(note)
        capture(req, src, name + stage, f"notice-{i}", "\n".join(lines))
    return src, f"/api/commercial/spaces/{ids['space']}/tracks/followup"


def signal(
    stage="招标公告", number="P1", lot="1", suffix="a", date=1, due="2028-04-04 14:30"
):
    lines = [f"包号：{lot}"] if lot else []
    if due:
        lines.append("投标截止时间：" + due)
    return {
        "id": suffix,
        "title": "智能客服中心升级" + stage,
        "kind": "procurement",
        "notice_kind": "unknown",
        "buyer": {"name": "服务中心"},
        "project": {"number": number, "package_number": lot},
        "facts": {},
        "revision_id": suffix + "v",
        "attachments": [],
        "published_at": f"2028-03-{date:02d}",
        "spans": [{"id": str(i), "text": l} for i, l in enumerate(lines)],
    }


def build(*signals):
    return queue.build(signals, {}, NOW)


def test_22241_require_authorized_current_revision():
    s = signal()
    s["attachments"] = [{"url": "private"}]
    assert build(s)[0]["gap"]
    files = {
        "attachments_authorized": True,
        "items": [{"url": "private", "version": 1, "revision_id": "old"}],
    }
    assert "同版" in queue.attachment_findings(s, "1", files)[0]["state"]


def test_22242_extract_only_matching_lot():
    s = signal()
    s["attachments"] = [{"url": "private"}]
    doc = {
        "url": "private",
        "version": 1,
        "revision_id": s["revision_id"],
        "id": "file",
        "sha256": "sha",
        "parse_status": "parsed",
        "table_rows": [
            {
                "lot": "01",
                "table": "Sheet",
                "row": 4,
                "quote": "采购标的：知识库软件实施",
            },
            {
                "lot": "02",
                "table": "Sheet",
                "row": 6,
                "quote": "采购标的：投标客户端软件安装部署",
            },
        ],
    }
    files = {"attachments_authorized": True, "items": [doc]}
    evidence = queue.attachment_findings(s, "1", files)[0]
    assert (
        evidence["term"] == "知识库"
        and "4" in evidence["locator"]
        and "url" not in evidence
    )
    assert "term" not in queue.attachment_findings(s, "2", files)[0]
    assert "term" not in queue.attachment_findings(s, "3", files)[0]


def test_22251_match_normalized_lot_across_stages():
    rows = build(signal("采购意向", lot="一", suffix="i"), signal(lot="01", date=2))
    assert len(rows) == 1 and [t["stage"] for t in rows[0]["timeline"]] == [
        "意向",
        "采购",
    ]


def test_22252_never_infer_same_procurement_from_title_only():
    hint = signal("采购意向", number=None, suffix="i")
    items = build(signal(), hint)
    assert len(items) == 2 and items[0]["suggestions"][0]["match"] == "similar"
    hint["buyer"] = {"name": "别的单位"}
    assert not build(signal(), hint)[0]["suggestions"]


def test_22261_correct_deadline_and_missing_publication():
    new = signal("更正公告", suffix="b", date=2, due="2028-04-05 15:30")
    row = build(signal(), new)[0]
    assert row["queue"] == "变更待核" and row["deadline"] == "2028-04-05T15:30:00+08:00"
    assert row["timeline"][0]["deadline"] != row["timeline"][1]["deadline"]
    new["published_at"] = None
    assert build(signal(), new)[0]["deadline"] is None


def test_22262_stop_only_the_affected_lot():
    for phase in ("终止公告", "中标公告"):
        items = build(signal(), signal(lot="2", suffix="b"), signal(phase, suffix="c"))
        assert items[0]["queue"] == "停办核对" and not items[0]["can_finish"]
        assert items[1]["queue"] == "待核读"
        row = build(signal(), signal(phase, suffix="d", lot=None))[0]
        assert row["queue"] == "关联待核" and not row["can_finish"]


def test_22271_clock_and_roles():
    row = build(signal(due="2028-04-04 09:00"))[0]
    assert "售前" in row["next_step"] and row["queue"] == "两日内截止"
    assert not build(signal(due="2028-04-04"))[0]["can_finish"]
    assert build(signal(due="2028-04-02 10:00"))[0]["queue"] == "停办核对"


def test_22272_original_pointer_only():
    row = build(signal())[0]["timeline"][0]
    assert row["span_id"] == "1" and row["revision_id"] == "av"
    assert "spans" not in row and row["signal_id"] == "a"


def command(row, action, k):
    return {
        "ref": row["ref"],
        "basis": row["basis"],
        "expected_revision": row["revision"],
        "action": action,
        "idempotency_key": k,
    }


def test_22281_followup_claim_and_complete(team):
    req, _ = team
    _, path = seed(team)
    res = req("admin", "GET", path)
    assert "no-store" in res.headers["cache-control"]
    items = ok(res)["items"]
    row = next(r for r in items if r["number"] == "A-101" and r["lot"] == "1")
    assert row["queue"] == "变更待核", row
    post = path + "/decision"
    claim = command(row, "claim", "one")
    assert ok(req("admin", "POST", post, claim)) == ok(
        req("admin", "POST", post, claim)
    )
    assert req(
        "editor", "POST", post, {**claim, "idempotency_key": "conflict"}
    ).status_code in (403, 409)
    row = next(
        r for r in ok(req("admin", "GET", path))["items"] if r["ref"] == row["ref"]
    )
    assert row["ownership"] == "mine" and row["due"] < row["deadline"]
    assert (
        ok(req("admin", "POST", post, command(row, "verify", "two")))["status"]
        == "verified"
    )


def test_22282_stale_and_revoked(team):
    req, _ = team
    src = source(team, "procurement")
    path = f"/api/commercial/spaces/{team[1]['space']}/tracks/followup"
    body = "采购人：合成服务中心\n项目编号：R-001\n包号：01\n投标截止时间：2099-12-31 09:00"
    capture(req, src, "数字化采购公告", "a", body)
    first = ok(req("admin", "GET", path))["items"][0]
    ok(req("admin", "POST", path + "/decision", command(first, "claim", "one")))
    capture(req, src, "数字化采购公告", "a", body.replace("09:00", "13:00"), key="new")
    changed = ok(req("admin", "GET", path))["items"][0]
    assert changed["status"] == "stale" and changed["basis"] != first["basis"]
    assert (
        req(
            "admin", "POST", path + "/decision", command(first, "verify", "two")
        ).status_code
        == 409
    )
    restrict(req, src)
    assert not ok(req("editor", "GET", path))["items"]


def test_22291_missing_link_stays_unresolved(team):
    req, _ = team
    _, path = seed(team)
    row = next(
        r for r in ok(req("admin", "GET", path))["items"] if r["number"] == "U-309"
    )
    assert row["gap"] and row["queue"] == "附件待补"
    ok(req("admin", "POST", path + "/decision", command(row, "claim", "one")))
    assert (
        req(
            "admin",
            "POST",
            path + "/decision",
            {**command(row, "verify", "two"), "expected_revision": 1},
        ).status_code
        == 409
    )


def test_22292_deadline_and_duplicate_claim_state():
    from types import SimpleNamespace

    actor = SimpleNamespace(user_id="x")
    row = build(signal())[0]
    prior = {
        "data": {
            "owner": "x",
            "status": "claimed",
            "basis": row["basis"],
            "due": NOW.isoformat(),
        }
    }
    assert queue._state(row, prior, actor, NOW)["overdue"]


def test_22292_keep_concrete_software_deliverables_in_the_first_read():
    title = "园区能源托管服务招标公告"
    assert queue.scope_warning(title, ["投标人进入电子交易平台"])
    assert not queue.scope_warning(title, ["采购内容：监测软件开发"])
    assert not queue.scope_warning(title, [], ["软件"])
    assert queue.scope_warning("存储设备采购", ["业务系统数据迁移"])
    assert not queue.scope_warning("存储设备采购", ["另购存储管理平台软件"])
    assert not queue.scope_warning("应用软件及存储设备采购", [])


def seed_attachment(team, patch):
    import base64

    from app.services import commercial_track_attachment_io as wire
    from app.services import commercial_track_subscriptions as tracks

    req, ids = team
    html = (
        "<html><title>知识库软件采购公告</title><article><p>采购人：演示数据中心</p>"
        "<p>项目编号：S-231</p><p>包号：01</p><p>投标截止时间：2099-11-12 09:00</p>"
        "<p>采购需求详见附件</p><a href='/items.csv'>附件</a></article></html>"
    )
    content = "包号,采购标的\n01,知识库软件实施与服务\n02,服务器".encode()
    patch.setattr(
        tracks.intel,
        "http_read",
        lambda u, c, n: {
            "url": u,
            "body": html,
            "bytes": len(html.encode()),
            "status": 200,
        },
    )
    patch.setattr(
        wire,
        "timed_download",
        lambda u, c, n, d: {
            "content": base64.b64encode(content).decode(),
            "used": len(content) + 12,
        },
    )
    src = ok(
        req(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                "space_id": ids["space"],
                "name": "合成表格",
                "entry_url": "https://notice.example.org/list",
                "kind": "procurement",
                "approved_domains": ["notice.example.org"],
                "authorization_ref": "隔离材料",
                "max_bytes": 2048,
                "status": "active",
                "readable_scope": "body_and_attachments",
                "idempotency_key": "table",
            },
        )
    )
    path = f"/api/commercial/spaces/{ids['space']}/tracks"
    track = ok(
        req(
            "editor",
            "POST",
            path,
            {
                "name": "软件交付",
                "terms": ["知识库"],
                "source_ids": [src["id"]],
                "idempotency_key": "table",
            },
        )
    )
    runs = path + "/" + track["id"] + "/runs"
    ok(req("editor", "POST", runs, {"idempotency_key": "run"}))
    assert ok(req("admin", "GET", runs))["items"][0]["status"] == "succeeded"
    return path + "/followup"


def test_22242_authorized_collection_through_actual_queue(team, monkeypatch):
    path = seed_attachment(team, monkeypatch)
    item = ok(team[0]("admin", "GET", path))["items"][0]
    assert item["terms"] == ["知识库"] and not item["gap"], item
    file = item["timeline"][0]["files"][0]
    assert "2 行" in file["locator"] and "reader_ids" not in file and "url" not in file


def test_submission_windows_cover_gaps_and_are_independent_of_reading_state():
    for when, expected in (
        ("04-02 10:00", "stopped"),
        ("04-02 10:01", "h4"),
        ("04-02 14:00", "h4"),
        ("04-02 14:01", "h24"),
        ("04-03 10:00", "h24"),
        ("04-03 10:01", "h48"),
        ("04-04 10:00", "h48"),
        ("04-04 10:01", "later"),
        ("04-03", "unknown"),
    ):
        item = signal(due="2028-" + when)
        item["attachments"] = [{"url": "private"}]
        row = build(item)[0]
        assert row["submission"]["window"] == expected
        if expected != "stopped":
            assert row["queue"] == "附件待补"
        assert not row["can_finish"]
    assert build(signal("采购意向", due=None))[0]["submission"] == {"window": "watch"}


def test_submission_compares_only_consecutive_corrections_in_the_right_lot():
    first = signal("更正公告", suffix="b", date=2, due="2028-04-05 10:30")
    last = signal("更正公告", suffix="c", date=3, due="2028-04-02 13:30")
    rows = build(signal(), first, last, signal(lot="2", suffix="d"))
    assert rows[0]["queue"] == "变更待核"
    assert rows[0]["submission"] == {
        "window": "h4",
        "revision_id": "cv",
        "previous": "2028-04-05T10:30:00+08:00",
        "shift_minutes": -4140,
    }
    assert rows[1]["submission"] == {"window": "later", "revision_id": "dv"}
    first["spans"] = first["spans"][:1]
    timing = build(signal(), first, last)[0]["submission"]
    assert timing["comparison_missing"] and "previous" not in timing
    assert "shift_minutes" not in timing


def test_submission_withdraws_old_clock_on_ambiguous_superseded_and_stopped_lots():
    for amendment in (
        signal("更正公告", date=1, suffix="b"),
        signal("更正公告", date=2, suffix="b", due=None),
        signal("更正公告", date=2, suffix="b", lot=None),
    ):
        row = build(signal(due="2028-04-02 11:00"), amendment)[0]
        assert row["submission"] == {"window": "unknown"} and not row["deadline"]
    stop = signal("终止公告", date=3, suffix="c")
    assert build(signal(), stop)[0]["submission"] == {"window": "stopped"}


def test_submission_http_clock_source_and_visibility(team):
    req, _ = team
    src, path = seed(team)
    response = req("editor", "GET", path)
    assert "no-store" in response.headers["cache-control"]
    data = ok(response)
    assert datetime.fromisoformat(data["as_of"]).utcoffset() == timedelta(hours=8)
    corrected = next(r for r in data["items"] if r["queue"] == "变更待核")
    assert corrected["submission"]["window"] == "h48"
    assert corrected["submission"]["shift_minutes"] == -14 * 60
    version = corrected["submission"]["revision_id"]
    assert version == corrected["timeline"][-1]["revision_id"]
    restrict(req, src)
    after = ok(req("editor", "GET", path))
    assert version not in str(after) and not after["items"]


def test_shift_separates_beijing_calendar_day_from_reading_deadline():
    def row(due):
        return dict(
            build(signal(due=due))[0],
            ownership="none",
            status="open",
            due=(NOW + timedelta(minutes=30)).isoformat(),
        )

    today = row("2028-04-02 23:59")
    tomorrow = row("2028-04-03 00:00")
    assert queue._shift(today, NOW, truncated=False) == "claim"
    assert queue._shift(tomorrow, NOW, truncated=False) == "later"
    assert queue._shift({**today, "ownership": "other", "status": "claimed"}, NOW, truncated=False) == "follow"
    assert queue._shift({**today, "status": "stale"}, NOW, truncated=False) == "recheck"
    assert queue._shift(today, NOW, truncated=True) == "recheck"
    assert queue._shift(row("2028-04-02 10:00"), NOW, truncated=True) == "stopped"


def test_shift_unreviewed_correction_with_attachment_gap_requires_time_check():
    correction = signal("更正公告", suffix="b", date=2, due="2028-04-02 18:00")
    correction["attachments"] = [{"url": "private"}]
    row = build(signal(), correction)[0]
    assert row["queue"] == "附件待补" and row["submission"]["window"] == "h24"
    row.update(status="open", ownership="none")
    assert queue._shift(row, NOW, truncated=False) == "recheck"
    assert queue._shift(build(signal(due="2028-04-02"))[0], NOW, truncated=False) == "recheck"


def test_shift_http_uses_same_authorised_snapshot(team):
    req, _ = team
    _, path = seed(team)
    data = ok(req("editor", "GET", path))
    assert {r["shift"] for r in data["items"]} == {"stopped", "recheck", "later"}
    assert all(
        r["shift"] == "recheck" for r in data["items"] if r["queue"] == "变更待核"
    )
