from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.db.session import get_db
from app.main import app
from app.models.commercial_intelligence import SourceRegistration
from app.services import commercial_track_subscriptions as tracks
from app.services.commercial_identity import Principal
from sqlalchemy.orm import sessionmaker
from test_r5_commercial_journey import team as team  # noqa: PLC0414 -- shared isolated fixture


def ok(response):
    assert response.is_success, response.text
    return response.json()


def assert_utc_wire(stamp):
    assert datetime.fromisoformat(stamp).utcoffset() == timedelta(0), stamp


def test_real_queue_source_cursor_index_and_frozen_revisions(team, monkeypatch):
    request, ids = team
    sid = ids["space"]
    path = f"/api/commercial/spaces/{sid}/tracks"
    entry = "https://notice.example.org/list"
    details = [f"https://notice.example.org/n{i}" for i in range(3)]
    source = ok(
        request(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                "space_id": sid,
                "name": "测试采购栏目",
                "kind": "procurement",
                "entry_url": entry,
                "approved_domains": ["notice.example.org"],
                "parser_key": "rss",
                "max_items": 1,
                "authorization_ref": "isolated test",
                "status": "active",
                "idempotency_key": "source",
            },
        )
    )
    fetched = []

    def transport(url, cfg, remaining, **kwargs):
        fetched.append(url)
        if url == entry:
            body = (
                "<rss><channel>"
                + "".join("<item><link>" + u + "</link></item>" for u in details)
                + "</channel></rss>"
            )
        else:
            body = "<html><title>工业软件采购公告</title><article>采购人：示例单位。采购标的为工业知识库服务软件平台与实施服务。项目编号：TEST01。</article></html>"
        return {"url": url, "body": body, "bytes": len(body.encode()), "status": 200}

    monkeypatch.setattr(tracks.intel, "http_read", transport)
    monkeypatch.setattr(
        tracks.discovery,
        "discover",
        lambda **kw: {
            "hits": [{"url": "https://news.example.org/x", "title": "知识库采购公告", "snippet": "采购公告"}],
            "queries": [{"domain": "news.example.org", "query": "知识库", "count": 1, "status": "ok"}],
            "skipped_domains": ["other.example.org"],
        },
    )
    config = {
        "name": "工业软件",
        "terms": ["知识库"],
        "index_domains": ["news.example.org", "other.example.org"],
        "source_ids": [source["id"]],
        "max_queries": 1,
        "idempotency_key": "subscription",
    }
    track = ok(request("editor", "POST", path, config))
    assert ok(request("editor", "POST", path, config))["id"] == track["id"]
    assert request("external", "GET", path).status_code in {403, 404}
    assert request("editor", "POST", path, {**config, "name": "different"}).status_code == 409
    item_path = path + "/" + track["id"]
    run_path = item_path + "/runs"
    run = ok(request("editor", "POST", run_path, {"idempotency_key": "run-a"}))
    result = ok(request("admin", "GET", run_path))["items"][0]
    assert result["status"] == "succeeded", result
    assert result["sources"][0]["status"] == "succeeded", result
    assert result["sources"][0]["cursor"]["pending"] == [[details[1], "detail"], [details[2], "detail"]]
    assert result["skipped_domains"] == ["other.example.org"]
    assert result["coverage_counts"]["budget_skipped_domains"] == 1
    assert result["coverage_counts"]["budget_limited_sources"] == 1
    assert result["coverage_counts"]["failed_sources"] == 0
    assert {c["evidence"]["level"] for c in result["candidates"]} == {"source", "snippet"}, result
    assert all(bool(c["signal_id"]) == (c["evidence"]["level"] == "source") for c in result["candidates"])
    assert fetched == [entry, details[0]]
    assert ok(request("editor", "POST", run_path, {"idempotency_key": "run-a"}))["id"] == run["id"]
    assert fetched == [entry, details[0]]
    next_run = ok(request("editor", "POST", run_path, {"idempotency_key": "run-b"}))
    limited = ok(request("editor", "GET", run_path))["items"][0]
    assert limited["id"] == next_run["id"] and limited["sources"][0]["error_code"] == "source_rate_limited"
    assert limited["sources"][0]["cached_documents"] == 1
    for stamp in (
        track["created_at"],
        ok(request("editor", "GET", path))["items"][0]["created_at"],
        result["created_at"],
        result["updated_at"],
        result["completed_at"],
        result["sources"][0]["observed_at"],
        limited["sources"][0]["cached_at"],
    ):
        assert_utc_wire(stamp)
    source_times = ok(request("editor", "GET", item_path + "/health"))
    assert_utc_wire(source_times["latest_run_at"])
    assert_utc_wire(source_times["sources"][0]["last_success_at"])
    assert_utc_wire(source_times["sources"][0]["next_due_at"])
    assert any(c["signal_id"] for c in limited["candidates"])
    gen = app.dependency_overrides[get_db]()
    db = next(gen)
    factory = sessionmaker(bind=db.get_bind())
    gen.close()
    with factory() as db:
        db.get(SourceRegistration, UUID(source["id"])).next_due_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
    ok(request("editor", "POST", run_path, {"idempotency_key": "run-c"}))
    assert fetched[-1] == details[1] and fetched.count(entry) == 1
    saved = ok(
        request(
            "editor",
            "PUT",
            item_path,
            {
                **config,
                "terms": ["数字化"],
                "schedule_enabled": True,
                "expected_revision": 1,
                "idempotency_key": "edit",
            },
        )
    )
    assert saved["revision"] == 2
    assert result["frozen_config"] == track["data"]
    assert result["frozen_config"]["source_ids"] == [source["id"]]
    assert all(r["frozen_config"] == track["data"] for r in ok(request("editor", "GET", run_path))["items"])
    assert ok(request("editor", "POST", run_path, {"idempotency_key": "run-a"}))["track_revision"] == 1
    actor = Principal(UUID(ids["editor"]))
    for _ in range(2):
        tracks.tick(factory, actor, UUID(sid), clock=datetime(2026, 10, 28, 0, 1, tzinfo=UTC))
    assert len(ok(request("editor", "GET", run_path))["items"]) == 4
    paused = {**config, "enabled": False, "idempotency_key": "pause", "expected_revision": 2}
    ok(request("editor", "PUT", item_path, paused))
    assert request("editor", "POST", run_path, {"idempotency_key": "paused"}).status_code == 409
    assert request("external", "GET", run_path).status_code in {403, 404}
    with factory() as db:
        db.get(SourceRegistration, UUID(source["id"])).access_revoked = True
        db.commit()
    assert all(
        not r["candidates"]
        and r["coverage"] == "restricted"
        and r["frozen_config"] is None
        and r["frozen_config_status"] == "restricted"
        and source["id"] not in str(r)
        for r in ok(request("editor", "GET", run_path))["items"]
    )


def test_navigation_filter_template_failure_backoff_and_recovery(team, monkeypatch):
    request, ids = team
    sid = ids["space"]
    path = f"/api/commercial/spaces/{sid}/tracks"
    entry = "https://notice.example.org/deep"
    source = ok(
        request(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                "space_id": sid,
                "name": "登记详情",
                "kind": "industry",
                "entry_url": entry,
                "approved_domains": ["notice.example.org"],
                "authorization_ref": "local mock",
                "status": "active",
                "interval_minutes": 5,
                "idempotency_key": "src",
            },
        )
    )
    track = ok(
        request(
            "editor",
            "POST",
            path,
            {"name": "软件", "terms": ["知识库"], "source_ids": [source["id"]], "idempotency_key": "track"},
        )
    )
    run_path = path + "/" + track["id"] + "/runs"
    urls = []
    response = {"error": "source_transport_unavailable", "status": None}

    def transport(url, config, remaining):
        urls.append(url)
        return response

    monkeypatch.setattr(tracks.intel, "http_read", transport)
    ok(request("editor", "POST", run_path, {"idempotency_key": "failure"}))
    limited = ok(request("editor", "GET", run_path))["items"][0]
    assert limited["coverage"] == "partial"
    assert limited["coverage_counts"]["failed_sources"] == 1
    failed = limited["sources"][0]
    assert failed["review"][0]["url"] == entry and failed["error_code"] == "source_transport_unavailable"
    source_health = ok(request("editor", "GET", "/api/intelligence/sources/" + source["id"] + "/health"))
    due = datetime.fromisoformat(source_health["next_due_at"]).replace(tzinfo=UTC)
    assert due >= datetime.now(UTC) + timedelta(minutes=9)
    gen = app.dependency_overrides[get_db]()
    factory = sessionmaker(bind=next(gen).get_bind())
    gen.close()
    with factory() as db:
        db.get(SourceRegistration, UUID(source["id"])).next_due_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
    html = "<html><title>电力设备采购公告</title><article><nav>知识库</nav><script>知识库</script><p>采购清洁能源发电实验设备和配套服务器共计四百台，包含两年期维护服务。</p></article></html>"
    response.clear()
    response.update(url=entry, body=html, bytes=len(html.encode()), status=200)
    actor = Principal(UUID(ids["editor"]))
    with factory() as db:
        job = tracks.enqueue(db, actor, UUID(sid), UUID(track["id"]), "interrupted-before-start")
        job_id = job.id
    tracks.tick(factory, actor, UUID(sid), enqueue_due=False)
    final = ok(request("editor", "GET", run_path))["items"][0]
    assert final["id"] == str(job_id) and final["sources"][0]["documents"] == 1
    assert final["coverage"] == "covered" and final["candidates"] == []
    assert urls == [entry, entry]
    health = ok(request("editor", "GET", path + "/" + track["id"] + "/health"))
    assert health["last_success_at"] and health["window_runs"] == 2 and health["failure_count"] == 1


def test_cross_run_notice_from_another_source_downgrades_only_visible_matching_lot(team, monkeypatch):
    from test_commercial_r7_radar import capture, restrict, source
    from test_commercial_r8_radar import IDENTITY

    request, ids = team
    path = f"/api/commercial/spaces/{ids['space']}/tracks"
    origin = source(team, "procurement")
    target = ok(
        request(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                "space_id": ids["space"],
                "name": "更正及终止",
                "kind": "procurement",
                "status": "active",
                "entry_url": "https://correction.example/",
                "approved_domains": ["correction.example"],
                "authorization_ref": "local test",
                "idempotency_key": "change-source",
            },
        )
    )
    other = capture(request, target, "第1包终止公告", "unrelated", IDENTITY + "包号：01\n本标包终止采购")
    track = ok(
        request(
            "editor",
            "POST",
            path,
            {"name": "知识库", "terms": ["知识库"], "source_ids": [origin["id"]], "idempotency_key": "track"},
        )
    )
    title = "企业知识库应用软件采购公告"
    body = IDENTITY + "包号：02\n采购标的：企业知识库应用软件，不含硬件设备\n投标截止时间：2099年8月15日 10:00"
    html = (
        "<html><title>"
        + title
        + "</title><article><h1>"
        + title
        + "</h1>"
        + "".join("<p>" + line + "</p>" for line in body.splitlines())
        + "</article></html>"
    )
    monkeypatch.setattr(
        tracks.intel,
        "http_read",
        lambda url, cfg, remaining: {"url": url, "body": html, "bytes": len(html.encode()), "status": 200},
    )
    run_path = path + "/" + track["id"] + "/runs"
    ok(request("editor", "POST", run_path, {"idempotency_key": "scan"}))
    first = ok(request("editor", "GET", run_path))["items"][0]["candidates"][0]
    assert first["disposition"] == first["run_disposition"] == "priority_review", first
    stop = capture(request, target, "第2包终止公告", "stop", IDENTITY + "包号：02\n本标包终止采购")
    current = ok(request("editor", "GET", run_path))["items"][0]["candidates"][0]
    assert current["disposition"] == "review_change" and current["run_disposition"] == "priority_review", (
        current
    )
    assert [c["signal_id"] for c in current["related_changes"]] == [stop["id"]]
    assert other["id"] not in str(current)
    ok(request("editor", "POST", run_path, {"idempotency_key": "cache-next"}))
    next_result = ok(request("editor", "GET", run_path))["items"][0]["candidates"][0]
    assert next_result["disposition"] == next_result["run_disposition"] == "review_change", next_result
    restrict(request, target)
    closed = ok(request("editor", "GET", run_path))["items"]
    assert all("related_changes" not in c for r in closed for c in r["candidates"])
    assert stop["id"] not in str(closed)


def test_historical_sqlite_receipt_utc_readback():
    old = {"cached_at": "2026-11-30T16:15:23.123456", "captured": 0}
    assert tracks._source_receipt(old)["cached_at"] == "2026-11-30T16:15:23.123456+00:00"
    assert old["cached_at"] == "2026-11-30T16:15:23.123456"


def test_sales_default_space_role_reads_tracks_and_cannot_write_or_schedule(team):
    import secrets

    from app.services.commercial_identity import bootstrap_identity
    from fastapi.testclient import TestClient

    request, ids = team
    sid = UUID(ids["space"])
    path = f"/api/commercial/spaces/{sid}/tracks"
    cmd = {
        "name": "公开政策",
        "terms": ["政策"],
        "index_domains": ["example.org"],
        "idempotency_key": "sales-read",
    }
    track = ok(request("editor", "POST", path, cmd))
    gen = app.dependency_overrides[get_db]()
    db = next(gen)
    password = secrets.token_urlsafe(24)
    account, _ = bootstrap_identity(
        db, username="r10.sales", password=password, name="销售新人", persona="sales", space_id=sid
    )
    actor = Principal(account.id)
    factory = sessionmaker(bind=db.get_bind())
    gen.close()
    with TestClient(app) as client:
        token = ok(
            client.post("/api/commercial/auth/login", json={"username": "r10.sales", "password": password})
        )["access_token"]
        headers = {"Authorization": "Bearer " + token}
        assert client.get(path, headers=headers).is_success
        runs = path + "/" + track["id"] + "/runs"
        assert client.get(runs, headers=headers).is_success
        assert client.post(runs, headers=headers, json={"idempotency_key": "sales"}).status_code == 403
        assert client.post(path, headers=headers, json=cmd).status_code == 403
        assert (
            client.put(
                path + "/" + track["id"], headers=headers, json={**cmd, "expected_revision": 1}
            ).status_code
            == 403
        )
    import pytest
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as denied:
        tracks.tick(factory, actor, sid)
    assert denied.value.status_code == 403


def test_legacy_run_reads_its_revision_and_does_not_substitute_current_filters(team):
    request, ids = team
    sid = UUID(ids["space"])
    root = f"/api/commercial/spaces/{sid}/tracks"
    fields = {
        "name": "旧版赛道",
        "terms": ["早期词"],
        "regions": ["华北"],
        "exclude_terms": ["硬件"],
        "stages": ["invitation"],
        "max_queries": 2,
        "index_domains": ["news.example.org"],
        "idempotency_key": "v1",
    }
    track = ok(request("admin", "POST", root, fields))
    path = root + "/" + track["id"]
    ok(
        request(
            "admin",
            "PUT",
            path,
            {
                **fields,
                "expected_revision": 1,
                "idempotency_key": "v2",
                "name": "改名",
                "terms": ["后期词"],
                "max_queries": 6,
            },
        )
    )
    gen = app.dependency_overrides[get_db]()
    db = next(gen)
    actor = Principal(UUID(ids["editor"]))
    historical = []
    try:
        for version in (1, 99):
            # The pre-snapshot contract persisted the revision ID and the original source grants.
            payload = tracks.CommercialRunCreate(
                space_id=sid,
                workflow_key=tracks.FLOW,
                stages=[{"key": tracks.STAGE, "version": "1"}],
                input_payload={
                    "track_id": track["id"],
                    "track_revision": version,
                    "source_revisions": {},
                    "scheduled_slot": None,
                },
                idempotency_key=f"old-{version}",
            )
            job = tracks.runtime.create_run(db, principal=actor, request=payload)
            historical.append(str(job.id))
    finally:
        gen.close()
    by_id = {item["id"]: item for item in ok(request("editor", "GET", path + "/runs"))["items"]}
    snapshot = by_id[historical[0]]
    assert snapshot["frozen_config_status"] == "available" and snapshot["frozen_config"] == track["data"]
    gap = by_id[historical[1]]
    assert gap["frozen_config"] is None and gap["frozen_config_status"] == "unavailable"
    assert "后期词" not in str(by_id)
