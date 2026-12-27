"""Deterministic, network-free replay of the Shenzhen eleventh-item pattern."""
from uuid import UUID

from app.services import commercial_track_subscriptions as tracks
from app.services.commercial_identity import Principal
from test_commercial_r7_radar import capture, ok, today
from test_r5_commercial_journey import team as team
from test_r12_radar import db_factory, due

BASE = "https://tender.example/"
ENTRY = BASE + "column"


def fixture(team, monkeypatch, count=11, max_items=5, failures=()):
    req, ids = team
    root = "/api/commercial/spaces/" + ids["space"]
    src = ok(req("admin", "POST", "/api/intelligence/sources", {
        "space_id": ids["space"], "name": "深圳合成栏目", "kind": "procurement",
        "parser_key": "rss", "approved_domains": ["tender.example"], "entry_url": ENTRY,
        "authorization_ref": "隔离回放", "idempotency_key": "source", "max_items": max_items,
        "status": "active",
    }))
    tid = ok(req("admin", "POST", root + "/tracks", {
        "name": "软件实施", "terms": ["知识库"], "source_ids": [src["id"]], "idempotency_key": "track",
    }))["id"]
    urls = [BASE + f"notice/{i + 1}" for i in range(count)]
    requests = []

    def transport(url, config, remaining):
        requests.append(url)
        if url in failures:
            return {"error": "source_timeout", "bytes": 0}
        if url == ENTRY:
            body = "<rss><channel>" + "".join(
                f"<item><link>{u}</link></item>" for u in urls
            ) + "</channel></rss>"
        else:
            text = "普通餐饮" if url == urls[0] else "知识库软件实施"
            body = f"<html><title>深圳采购意向</title><article>采购标的：{text}及服务，开展持续技术支撑、集成实施和服务验收。</article></html>"
        return {"url": url, "body": body, "bytes": len(body.encode()), "status": 200}

    monkeypatch.setattr(tracks.intel, "http_read", transport)
    manifest = dict(
        source_id=src["id"], start=today().isoformat(), end=today().isoformat(),
        manifest_ref="隔离冻结目录", expected_urls=urls[:], expected_revision=0,
        idempotency_key="manifest", categories=["intention"] * count,
    )
    return src, root + "/coverage-periods", tid, urls, requests, manifest


def run(team, tid, key):
    _, ids = team
    factory = db_factory()
    with factory() as db:
        job = tracks.enqueue(db, Principal(UUID(ids["admin"])), UUID(ids["space"]), UUID(tid), key)
        run_id = job.id
    tracks.execute(factory, run_id)
    return str(run_id)


def test_manifest_tracks_eleventh_item_after_105_newer_notices(team, monkeypatch):
    req, _ = team
    src, path, tid, urls, calls, cmd = fixture(team, monkeypatch)
    ok(req("editor", "POST", path, cmd))
    run(team, tid, "first")
    first = ok(req("editor", "GET", path))["items"][0]
    assert len(first["pending"]["details"]) == 6
    due(src, db_factory())
    task = run(team, tid, "second")
    with db_factory()() as db:
        source = db.get(tracks.intel.SourceRegistration, UUID(src["id"]))
        for index in range(105):
            tracks.intel._record(db, source, {
                "url": BASE + f"late/{index}", "title": "后到公告", "body": f"另一条消息 {index}"
            }, "隔离回放")
        db.commit()
    result = ok(req("editor", "GET", path))["items"][0]
    assert (result["expected"], result["covered_on_time"], result["missing"]) == (11, 10, 1)
    assert result["categories"]["intention"] == dict(expected=11, covered=10, manual=0, expired=0)
    pending = result["rows"][-1]
    assert pending["stage"] == "queued" and pending["url"] == urls[-1]
    assert pending["run_id"] == task and pending["first_queued_at"] == first["rows"][-1]["first_queued_at"]
    assert len(result["pending"]["details"]) == 1 and result["pending"]["lists"] == []
    assert calls == [ENTRY, *urls[:-1]]


def test_manifest_distinguishes_failed_unread_unmatched_manual_and_duplicate(team, monkeypatch):
    req, _ = team
    src, path, tid, urls, _, cmd = fixture(team, monkeypatch, 4, failures={BASE + "notice/2"})
    cmd["categories"] = ["policy", "invitation", "intention", "invitation"]
    del urls[2:]
    capture(req, {**src, "config": {"entry_url": BASE}}, "采购公告", "notice/4", "采购标的：合成内容，尚未复核。\n投标截止时间：2020年01月03日 09:00")
    run(team, tid, "failure")
    result = ok(req("editor", "POST", path, cmd))
    assert result["stage_counts"] == {"unmatched": 1, "failed": 1, "not_queued": 1, "unverified": 1}
    assert result["rows"][1]["error_code"] == "source_timeout"
    assert result["rows"][1]["match_state"] == "not_read"
    assert result["categories"]["invitation"]["expired"] == 1
    assert result["manual_count"] == 1 and result["rows"][3]["manual"]
    duplicate = {**cmd, "expected_revision": 1, "idempotency_key": "repeat",
                 "expected_urls": [*cmd["expected_urls"][:-1], urls[0] + "#same"]}
    assert req("editor", "POST", path, duplicate).status_code == 422
    assert ok(req("editor", "GET", path))["items"][0]["expected"] == 4


def test_incomplete_manifest_denominator_unknown_and_column_narrowed(team, monkeypatch):
    req, _ = team
    src, path, _, _, calls, cmd = fixture(team, monkeypatch, 1)
    result = ok(req("editor", "POST", path, {**cmd, "manifest_complete": False}))
    assert result["coverage_ratio"] is None and result["rows"][0]["stage"] == "unknown"
    ok(req("admin", "PATCH", "/api/intelligence/sources/" + src["id"], {
        **src["config"], "expected_revision": src["revision"], "path_prefixes": ["/column"],
    }))
    assert ok(req("editor", "GET", path))["items"] == [] and calls == []
