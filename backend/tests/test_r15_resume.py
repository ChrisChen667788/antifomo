"""Two lots and an interrupted, metered subscription. All data and origins are synthetic."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import func, select

from app.models.commercial_intelligence import IntelligenceSignalRevision
from app.models.commercial_runtime import CommercialRun
from app.services import commercial_runtime as runtime
from app.services import commercial_track_subscriptions as tracks
from app.services.commercial_identity import Principal
from test_commercial_r7_radar import capture, ok, restrict, source
from test_r5_commercial_journey import team as team
from test_r12_radar import db_factory, due
from test_r15_manifest import BASE, ENTRY, fixture, run


def decide(req, path, rev, action, key, lot=None, expected=0):
    notice = (lot or {}).get("revision_id")
    command = {
        "intent_revision": rev, "notice_revision": notice, "lot_id": (lot or {}).get("lot_id"),
        "decision": action, "idempotency_key": key, "expected_revision": expected,
    }
    return req("editor", "POST", path, command)


def test_two_lots_ordered_timeline_withdrawal_conflict_and_recheck(team):
    req, ids = team
    path = "/api/commercial/spaces/" + ids["space"] + "/radar-operations/intent-links"
    src = source(team, "procurement")
    common = "采购人：合成工厂\n项目编号：SYN-138\n"
    intent = capture(req, src, "采购意向", "intent", common + "采购预算：100万元")
    rev = intent["revision_id"]
    ok(decide(req, path, rev, "track", "track-1"))
    first = capture(req, src, "采购公告", "a", common + "包号：A")
    capture(req, src, "采购公告", "b", common + "包号：B")
    capture(req, src, "采购公告", "conflict", common.replace("138", "139") + "包号：C")

    def current():
        return ok(req("editor", "GET", path))["items"][0]

    a, b, c = current()["links"]
    assert c["differences"]["project_number"] == "conflict" and not c["can_confirm"]
    assert decide(req, path, rev, "confirm", "conflict", c["notice"]).status_code == 409
    for entry in [a, b]:
        result = ok(decide(req, path, rev, "confirm", entry["notice"]["lot_id"], entry["notice"]))
        assert result["data"]["actor_id"] == ids["editor"] and "budget" not in result["data"]
    capture(req, src, "更正公告", "fix", common + "包号：A")
    capture(req, src, "终止公告", "stop", common + "包号：A")
    a, b, c = current()["links"]
    assert [e["kind"] for e in a["timeline"]] == ["invitation", "correction", "termination"]
    assert a["terminated"] and not b["terminated"] and len(b["timeline"]) == 1
    assert c["decision"] == "pending" and "100万元" not in str(current())
    assert "budget" not in str(current())
    ok(decide(req, path, rev, "withdraw", "withdraw-b", b["notice"], expected=1))
    assert current()["links"][1]["decision"] == "withdraw"
    capture(req, src, "采购公告", "a", common + "包号：A\n实施要求更新", "next")
    latest = next(link for link in current()["links"] if link["notice"]["signal_id"] == first["id"])
    assert latest["decision"] == "pending"
    assert decide(req, path, rev, "confirm", "stale", a["notice"], expected=1).status_code == 409
    restrict(req, src)
    assert ok(req("editor", "GET", path))["items"] == []
    assert req("external", "GET", path).status_code == 403


def test_interrupted_after_child_and_before_receipt_recovers_without_second_read(team, monkeypatch):
    req, ids = team
    failures = {BASE + "notice/2"}
    src, path, tid, urls, calls, _ = fixture(team, monkeypatch, 4, max_items=4, failures=failures)
    root = path.removesuffix("/coverage-periods")
    report = root + "/coverage/tracks/" + tid + "/report"
    launch = root + "/tracks/" + tid + "/runs"
    factory, sid, actor = db_factory(), UUID(ids["space"]), Principal(UUID(ids["admin"]))
    with factory() as db:
        job = tracks.enqueue(db, actor, sid, UUID(tid), "interrupted")
        job_id = job.id
        payload = job.input_payload
    lease = runtime.claim_run(factory, run_id=job_id, worker_id="before-crash", lease_seconds=180)
    ctx = SimpleNamespace(factory=factory, lease=lease, check_active=lambda: None)
    receipt, _, _ = tracks._scan_source(ctx, payload, actor, sid, src["id"])
    assert receipt["status"] == "partial" and receipt["documents"] == 3
    assert receipt["cursor"]["pending"] == [[urls[1], "detail"]]
    assert calls == [ENTRY, *urls]
    with factory() as db:
        job = db.get(CommercialRun, job_id)
        assert not (job.output_payload or {}).get(tracks.STAGE)
        job.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    tracks.execute(factory, job_id)
    with factory() as db:
        recovered = db.get(CommercialRun, job_id)
        assert recovered.status == "succeeded"
        assert recovered.output_payload[tracks.STAGE]["sources"][0]["child_run_id"] == receipt["child_run_id"]
        assert db.scalar(select(func.count()).select_from(IntelligenceSignalRevision)) == 3
    assert calls == [ENTRY, *urls]

    def preview():
        return ok(req("admin", "GET", report))["resume"]

    def submit(data):
        return req("admin", "POST", launch, {
            "idempotency_key": "confirmed",
            "resume": {"source_ids": [src["id"]], "token": data["token"]},
        })

    held = preview()
    row = held["items"][0]
    assert row["reason"] == "backoff" and row["retry_count"] == row["remaining"] == 1
    assert submit(held).status_code == 409 and calls == [ENTRY, *urls]
    failures.clear()
    due(src, factory)
    after = datetime.now(UTC) + timedelta(days=1)
    monkeypatch.setattr(tracks.intel, "now", lambda: after)
    ready = preview()
    assert not ready["items"][0]["reason"] and submit(held).status_code == 409
    accepted = ok(submit(ready))
    assert ok(submit(ready))["id"] == accepted["id"]
    assert calls.count(urls[1]) == 2 and set(calls) == {ENTRY, *urls}
    assert not preview()["items"]
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(IntelligenceSignalRevision)) == 4
        assert db.scalar(select(func.count()).select_from(CommercialRun).where(
            CommercialRun.workflow_key == "intelligence.source"
        )) == 2


def test_pause_preserves_backlog_rejects_old_preview_and_hides_removed_paths(team, monkeypatch):
    req, _ = team
    src, path, tid, urls, calls, _ = fixture(team, monkeypatch, count=4, max_items=2)
    root = path.removesuffix("/coverage-periods")
    report = root + "/coverage/tracks/" + tid + "/report"
    launch = root + "/tracks/" + tid + "/runs"
    run(team, tid, "first")
    due(src, db_factory())
    preview = ok(req("admin", "GET", report))["resume"]
    assert preview["items"][0]["remaining"] == 2
    current = ok(req("admin", "PATCH", "/api/intelligence/sources/" + src["id"], {
        **src["config"], "expected_revision": src["revision"], "status": "paused",
    }))
    cmd = {"idempotency_key": "stale", "resume": {"token": preview["token"], "source_ids": [src["id"]]}}
    assert req("admin", "POST", launch, cmd).status_code == 409
    paused = ok(req("admin", "GET", report))["resume"]["items"][0]
    assert paused["remaining"] == 2 and paused["reason"] == "paused"
    ok(req("admin", "PATCH", "/api/intelligence/sources/" + src["id"], {
        **current["config"], "expected_revision": current["revision"], "path_prefixes": ["/column"],
    }))
    restricted = ok(req("admin", "GET", report))["resume"]["items"][0]
    assert restricted["removed"] == 2 and restricted["remaining"] == 0
    assert "notice/" not in str(restricted)
    assert calls == [ENTRY, *urls[:2]]


def test_same_url_reverts_to_earlier_text_and_ignores_replayed_html(team, monkeypatch):
    src, _, _, urls, _, _ = fixture(team, monkeypatch, count=1)
    with db_factory()() as db:
        source_row = db.get(tracks.intel.SourceRegistration, UUID(src["id"]))
        seen = []
        for index, body in enumerate(["要求甲", "要求甲", "要求乙", "要求甲", "要求甲"]):
            sig, rev, changed = tracks.intel._record(db, source_row, {
                "url": urls[0], "title": "采购公告", "body": body,
                "raw": f"<article>{body}</article><!--{index}-->",
            }, "隔离回放", track=True)
            seen.append((sig.version, changed))
            assert sig.current_revision_id == rev.id
        assert seen == [(1, True), (1, False), (2, True), (3, True), (3, False)]
