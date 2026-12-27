"""Run campaigns through real HTTP routes, source parsing and persisted worker jobs."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

from app.db.session import get_db
from app.main import app
from app.models.commercial_intelligence import SourceRegistration
from app.services import commercial_r12_radar as radar
from app.services import commercial_track_subscriptions as tracks
from app.services.commercial_identity import Principal
from sqlalchemy.orm import sessionmaker
from test_commercial_r7_radar import ok, restrict
from test_r5_commercial_journey import team as team  # noqa: PLC0414
from test_r11_coverage import create


def db_factory():
    generator = app.dependency_overrides[get_db]()
    try:
        return sessionmaker(bind=next(generator).get_bind())
    finally:
        generator.close()


def due(src, factory):
    with factory() as db:
        db.get(SourceRegistration, UUID(src["id"])).next_due_at = datetime.now(
            UTC
        ) - timedelta(seconds=3)
        db.commit()


def cycle(req, root, tid, **changes):
    path = root + "/radar-cycles"
    cmd = {
        "track_id": tid,
        "duration_hours": 1,
        "max_rounds": 4,
        "sample_size": 4,
        "idempotency_key": "create-cycle",
    } | changes
    row = ok(req("admin", "POST", path, cmd))
    assert ok(req("admin", "POST", path, cmd))["id"] == row["id"]
    return path + "/" + row["id"]


def read(req, path, actor="admin"):
    return ok(req(actor, "GET", path))


def write(req, path, kind, key, actor="admin", **attrs):
    cmd = {
        "expected_revision": read(req, path, actor)["revision"],
        "idempotency_key": key,
    }
    if kind == "advance":
        return req(actor, "POST", path + "/advance", cmd)
    return req(actor, "POST", path + "/actions", {**cmd, "action": kind, **attrs})


def test_resumable_real_rounds_with_independent_stratified_review(team, monkeypatch):
    req, ids = team
    root = "/api/commercial/spaces/" + ids["space"]
    entry = "https://tender.example/column"
    src = ok(
        req(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                "space_id": ids["space"],
                "name": "预算公告",
                "kind": "procurement",
                "parser_key": "rss",
                "approved_domains": ["tender.example"],
                "entry_url": entry,
                "authorization_ref": "隔离回归",
                "idempotency_key": "source",
                "max_items": 2,
                "status": "active",
            },
        )
    )
    tid = ok(
        req(
            "admin",
            "POST",
            root + "/tracks",
            {
                "name": "知识库项目",
                "terms": ["知识库"],
                "source_ids": [src["id"]],
                "idempotency_key": "track",
            },
        )
    )["id"]
    urls = [
        "https://tender.example/" + suffix for suffix in ("one", "two", "three", "four")
    ]
    requested = []

    def transport(url, cfg, remaining):
        requested.append(url)
        if url == entry:
            body = (
                "<rss><channel>"
                + "".join("<item><link>" + u + "</link></item>" for u in urls)
                + "</channel></rss>"
            )
        else:
            text = (
                "知识库软件采购与系统集成实施"
                if url in (urls[0], urls[2])
                else "园区普通食堂餐饮服务"
            )
            body = (
                "<html><title>深圳采购公告</title><article>采购标的："
                + text
                + "。向企业提供持续专业服务及服务验收。</article></html>"
            )
        return {"url": url, "body": body, "bytes": len(body.encode()), "status": 200}

    monkeypatch.setattr(tracks.intel, "http_read", transport)
    path = cycle(req, root, tid)
    cmd = {"expected_revision": 1, "idempotency_key": "round-one"}
    ok(req("admin", "POST", path + "/advance", cmd))
    ok(req("admin", "POST", path + "/advance", cmd))
    row = read(req, path)
    assert len(row["rounds"]) == 1
    first = row["rounds"][0]
    assert (
        first["pending_detail"] == 2
        and first["new_count"] == 1
        and first["hits"][0]["url"] == urls[0]
    )
    before = row["revision"]
    assert ok(write(req, path, "advance", "too-early"))["revision"] == before
    ok(write(req, path, "pause", "pause"))
    assert write(req, path, "advance", "paused").status_code == 409
    assert ok(write(req, path, "resume", "resume"))["status"] == "active"
    factory = db_factory()
    due(src, factory)
    jobs = radar.tick(factory, Principal(UUID(ids["admin"])), UUID(ids["space"]))
    assert len(jobs["processed"]) == 1
    row = read(req, path)
    assert (
        row["status"] == "completed"
        and row["reason"] == "drained"
        and len(row["rounds"]) == 2
    )
    assert requested == [entry, *urls] and row["rounds"][1]["pending_detail"] == 0
    assert (
        radar.tick(factory, Principal(UUID(ids["admin"])), UUID(ids["space"]))[
            "processed"
        ]
        == []
    )
    draw = ok(write(req, path, "sample", "draw"))
    assert draw["sample"]["eligible"] == 4 and all(
        "matched" not in r for r in draw["sample"]["items"]
    )
    assert draw["quality"]["precision"]["ratio"] is None
    for item in draw["sample"]["items"]:
        attrs = {"sample_key": item["key"], "verdict": "relevant"}
        ok(write(req, path, "vote", item["key"], **attrs))
        assert (
            write(req, path, "vote", "repeat-" + item["key"], **attrs).status_code
            == 409
        )
        other = read(req, path, "editor")
        case = next(r for r in other["sample"]["items"] if r["key"] == item["key"])
        assert (
            case["mine"] is None and "matched" not in case and case["status"] == "open"
        )
        opinion = {urls[2]: "irrelevant", urls[3]: "uncertain"}.get(
            item["url"], "relevant"
        )
        ok(
            write(
                req,
                path,
                "vote",
                item["key"],
                actor="editor",
                **{**attrs, "verdict": opinion},
            )
        )
    quality = read(req, path)["quality"]
    assert quality["open"] == 0 and quality["disagreement"] == quality["uncertain"] == 1
    assert (
        quality["precision"]
        == quality["missed_relevant"]
        == {"numerator": 1, "denominator": 1, "ratio": 1}
    )
    assert req("external", "GET", path).status_code == 403
    restrict(req, src)
    revoked = read(req, path, "editor")
    assert (
        revoked["status"] == "restricted"
        and src["id"] not in str(revoked)
        and urls[0] not in str(revoked)
    )
    assert (
        write(req, path, "vote", "denied", actor="editor", **attrs).status_code == 409
    )


def test_drift_deadline_and_worker_reservation_recovery(team, monkeypatch):
    req, _src, root, tid = create(team)
    path = cycle(req, root, tid)
    cfg = read(req, root + "/tracks")["items"][0]["data"]
    ok(
        req(
            "admin",
            "PUT",
            root + "/tracks/" + tid,
            {
                **cfg,
                "name": "修订后",
                "expected_revision": 1,
                "idempotency_key": "edit",
            },
        )
    )
    assert ok(write(req, path, "advance", "rev-drift"))["reason"] == "track_changed"
    assert not read(req, root + "/tracks/" + tid + "/runs")["items"]
    path = cycle(req, root, tid, idempotency_key="new-cycle")
    actual = radar.now()
    monkeypatch.setattr(radar, "now", lambda: actual + timedelta(hours=2))
    assert ok(write(req, path, "advance", "timed-out"))["reason"] == "deadline"
    assert req("external", "GET", root + "/radar-cycles").status_code == 403


def test_stalled_failed_and_repeated_hit_classification():
    source = "s"
    hit = {
        "signal_id": "a",
        "source_id": source,
        "revision_id": "v",
        "title": "原文",
        "url": "https://x.example/1",
        "package_id": "1",
    }
    state = {"source_revisions": {source: 1}, "pending": 1, "rounds": []}

    def append(status, cursor, hits=None):
        receipt = {
            "source_id": source,
            "status": status,
            "cursor": {"pending": cursor} if cursor else None,
        }
        job = SimpleNamespace(
            id="r",
            status="succeeded",
            output_payload={
                tracks.STAGE: {
                    "sources": [receipt],
                    "candidates": hits or [],
                    "review_pool": [
                        {
                            "source_id": h["source_id"],
                            "signal_id": h["signal_id"],
                            "revision_id": h["revision_id"],
                        }
                        for h in (hits or [])
                    ],
                }
            },
        )
        row = radar._run_summary(state, job)
        state["rounds"].append(row)
        return row

    queue = [["https://x.example/2", "detail"], ["https://x.example/index2", "listing"]]
    assert append("succeeded", queue, [hit])["new_count"] == 1
    second = append("succeeded", queue, [hit])
    assert (
        second["repeat_count"] == 1
        and second["pending_detail"] == second["pending_list"] == second["stalls"] == 1
    )
    assert append("succeeded", queue, [hit])["stalls"] == 2
    assert append("failed", [])["failure_streak"] == 1
    assert append("skipped", [])["failure_streak"] == 1
    assert append("failed", [])["failure_streak"] == 2
    assert not append("skipped", [])["clear"]


def test_recover_preallocated_round_without_touching_live_lease_or_losing_terminal_receipt(
    team, monkeypatch
):
    from app.services import commercial_runtime as runtime

    req, _src, root, tid = create(team)
    _, ids = team
    path = cycle(req, root, tid)
    sid = UUID(ids["space"])
    actor = Principal(UUID(ids["admin"]))
    cid = UUID(path.rsplit("/", 1)[-1])
    factory = db_factory()
    reads = []

    def transport(url, cfg, remaining):
        reads.append(url)
        body = "<html><title>采购公告</title><article>采购标的：知识库软件系统及实施服务，供应商需通过项目验收。</article></html>"
        return {"url": url, "body": body, "bytes": len(body.encode()), "status": 200}

    monkeypatch.setattr(tracks.intel, "http_read", transport)
    with factory() as db:
        job_id = radar.advance(
            db,
            actor,
            sid,
            cid,
            radar.AdvanceCommand(expected_revision=1, idempotency_key="reservation"),
        )
    lease = runtime.claim_run(
        factory, run_id=job_id, worker_id="independent-worker", lease_seconds=180
    )
    assert lease is not None
    assert (
        radar.tick(factory, actor, sid)["processed"] == []
        and read(req, path)["revision"] == 2
    )
    with factory() as db:
        # Simulate a worker exiting before it invokes the origin. Let the standard
        # subscription worker acquire the expired lease from the transaction log.
        from app.models.commercial_runtime import CommercialRun

        db.get(CommercialRun, job_id).lease_expires_at = radar.now() - timedelta(
            seconds=1
        )
        db.commit()
    assert tracks.tick(factory, actor, sid, enqueue_due=False)["processed"] == [
        str(job_id)
    ]
    assert len(reads) == 1 and read(req, path)["pending"] == 1
    later = radar.now() + timedelta(hours=2)
    monkeypatch.setattr(radar, "now", lambda: later)
    assert radar.tick(factory, actor, sid)["processed"] == [str(job_id)]
    settled = read(req, path)
    assert settled["status"] == "stopped" and settled["reason"] == "deadline"
    assert len(settled["rounds"]) == 1 and settled["rounds"][0]["job_id"] == str(job_id)
    assert settled["rounds"][0]["new_count"] == 1 and len(reads) == 1


def test_consecutive_origin_failures_stop_cycle_without_fabricating_empty_coverage(
    team, monkeypatch
):
    req, src, root, tid = create(team)
    path = cycle(req, root, tid)

    def unavailable(url, cfg, remaining):
        return {"error": "http_503", "status": 503}

    monkeypatch.setattr(tracks.intel, "http_read", unavailable)
    ok(write(req, path, "advance", "first"))
    first = read(req, path)
    assert len(first["rounds"]) == 1 and first["rounds"][0]["failure_streak"] == 1
    assert first["rounds"][0]["known_sources"] == 0 and first["status"] == "active"
    due(src, db_factory())
    ok(write(req, path, "advance", "again"))
    ended = read(req, path)
    assert ended["status"] == "stopped" and ended["reason"] == "failures"
    assert (
        ended["rounds"][-1]["failure_streak"] == 2
        and write(req, path, "sample", "no-evidence").status_code == 409
    )
