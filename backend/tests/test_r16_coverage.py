"""2.160.1: timestamped synthetic replay, deliberately unrelated to historical bodies."""
from test_commercial_r7_radar import capture, ok, source, today
from test_r5_commercial_journey import team as team
from test_r15_manifest import fixture, run, BASE
from test_r15_resume import decide
from app.services import commercial_track_subscriptions as tracks


def test_known_eleven_url_new_baseline_and_both_gaps(team, monkeypatch):
    req, _ = team
    _, path, tid, urls, calls, cmd = fixture(team, monkeypatch, failures={BASE + "notice/4"})
    cmd["manifest_ref"] = "R16-SYN-20261216-01"
    run(team, tid, "first")
    current = ok(req("editor", "POST", path, cmd))
    audit = current["audit"]
    assert sum(audit["counts"].values()) == current["expected"] == 11
    assert audit["counts"]["duplicate"] == current["covered_on_time"] - 2
    assert audit["counts"]["missed"] == 1
    assert audit["counts"]["pending"] > 0
    assert audit["last_read_at"] and not audit["frozen_reason"]
    assert current["rows"][2]["duplicate_of"] == urls[1]
    assert current["rows"][3]["error_code"] == "source_timeout"
    assert all(u.startswith(BASE) for u in calls)


def test_first_read_sla_and_latest_termination_separate_from_other_lot(team):
    req, ids = team
    src = source(team, "procurement")
    path = "/api/commercial/spaces/" + ids["space"]
    links = path + "/radar-operations/intent-links"
    base = "采购人：合成企业\n项目编号：SYN-160\n"
    intent = capture(req, src, "采购意向", "intent", base + "采购预算：100万元")
    ok(decide(req, links, intent["revision_id"], "track", "track-it"))
    for lot in ("A", "B"):
        capture(req, src, "采购公告", lot, base + "包号：" + lot)
    for item in ok(req("editor", "GET", links))["items"][0]["links"]:
        ok(decide(req, links, intent["revision_id"], "confirm", "ok-" + item["notice"]["lot_id"], item["notice"]))
    capture(req, src, "更正公告", "correction", base + "包号：A")
    capture(req, src, "延期开标通知", "extension", base + "包号：A")
    capture(req, src, "终止公告", "end", base + "包号：A")
    links_by_lot = {item["notice"]["lot_id"]: item for item in ok(req("editor", "GET", links))["items"][0]["links"]}
    assert [e["event"] for e in links_by_lot["A"]["timeline"]] == ["invitation", "correction", "extension", "termination"]
    assert not links_by_lot["B"]["terminated"]
    capture(req, src, "终止公告", "A", base + "包号：A", key="supersede")
    result = ok(req("editor", "POST", path + "/coverage-periods", {
        "source_id": src["id"], "start": today().isoformat(), "end": today().isoformat(),
        "expected_urls": [src["config"]["entry_url"] + lot for lot in ("A", "B")],
        "manifest_ref": "R16-SYN-20261216-02", "expected_revision": 0, "idempotency_key": "clock",
    }))
    first, second = result["rows"]
    assert result["covered_on_time"] == 2
    assert first["current_revision_id"] != first["revision_id"]
    assert first["audit_bucket"] == "expired" and second["audit_bucket"] == "read"


def test_denied_access_cannot_resume_after_manual_capture(team, monkeypatch):
    req, _ = team
    src, path, tid, urls, calls, cmd = fixture(team, monkeypatch, 2)
    original = tracks.intel.http_read
    monkeypatch.setattr(tracks.intel, "http_read", lambda u, *a: {"error":"http_403", "bytes":0} if u == urls[1] else original(u, *a))
    run(team, tid, "denied")
    result = ok(req("editor", "POST", path, cmd))
    assert result["audit"]["frozen_reason"] == "http_403"
    assert result["audit"]["manual_allowed"]
    capture(req, {**src, "config": {"entry_url":BASE}}, "采购公告", "notice/2", "采购人：补充核验单位")
    updated = ok(req("editor", "GET", path))["items"][0]
    assert updated["audit"]["frozen_reason"] == "http_403" and updated["manual_count"] == 1
    blocked = req("admin", "POST", "/api/intelligence/sources/"+src["id"]+"/fetch", {"idempotency_key":"blocked-test"})
    assert blocked.status_code == 409 and "source_access_blocked" in blocked.text
    ok(req("admin", "PATCH", "/api/intelligence/sources/"+src["id"],
           {**src["config"],"expected_revision":src["revision"],"authorization_ref":"重新确认的合成授权"}))
    fresh = ok(req("editor", "GET", path))["items"][0]
    assert fresh["audit"]["frozen_reason"] == "source_changed" and not fresh["audit"]["manual_allowed"]
