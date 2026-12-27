"""Actual track -> parsed notice -> file versions, with isolated HTTP response bodies."""

import base64
import io
import subprocess
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from app.db.session import get_db
from app.main import app
from app.models.commercial_intelligence import SourceRegistration
from app.services import commercial_track_attachment_io as wire
from app.services import commercial_track_subscriptions as tracks
from test_r5_commercial_journey import team as team  # noqa: PLC0414 -- shared isolated fixture
from test_r10_subscription_worker import ok


@pytest.mark.parametrize("scope", ["body_only", "body_and_attachments"])
def test_track_run_enforces_link_scope_budget_file_versions_and_replay(
    team, monkeypatch, scope
):
    req, ids = team
    entry = "https://notice.example.org/list"
    links = [
        "/lots.csv",
        "https://other.example.org/away.csv",
        "/conditions.txt",
        "/later.pdf",
    ]
    html = (
        "<html><title>知识库服务采购公告</title><article>采购标的为知识库软件实施与运维服务，按两个包分别采购。"
        + "".join(f'<a href="{u}">附件</a>' for u in links)
        + "</article></html>"
    )
    monkeypatch.setattr(
        tracks.intel,
        "http_read",
        lambda url, cfg, remaining: {
            "url": url,
            "body": html,
            "bytes": len(html.encode()),
            "status": 200,
        },
    )
    csv = "包号,采购标的\n01,软件\n02,硬件".encode()
    requests = []

    def read(url, config, limit, deadline):
        assert deadline > time.monotonic()
        assert url in {
            "https://notice.example.org/lots.csv",
            "https://notice.example.org/conditions.txt",
        }
        requests.append((url, limit))
        data = csv if url.endswith(".csv") else "服务期限：三个月".encode()
        return {"content": base64.b64encode(data).decode(), "used": len(data) + 12}

    monkeypatch.setattr(wire, "timed_download", read)
    src = ok(
        req(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                "space_id": ids["space"],
                "name": "报表测试",
                "entry_url": entry,
                "kind": "procurement",
                "approved_domains": ["notice.example.org", "other.example.org"],
                "authorization_ref": "隔离材料",
                "max_bytes": 1024,
                "status": "active",
                "readable_scope": scope,
                "idempotency_key": "src",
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
                "name": "知识库订阅",
                "terms": ["知识库"],
                "source_ids": [src["id"]],
                "idempotency_key": "sub",
            },
        )
    )
    runs = path + "/" + track["id"] + "/runs"
    ok(req("editor", "POST", runs, {"idempotency_key": "go"}))
    result = ok(req("admin", "GET", runs))["items"][0]
    assert result["status"] == "succeeded", result
    signal = ok(
        req("editor", "GET", "/api/intelligence/signals?space_id=" + ids["space"])
    )[0]
    listing = f"/api/intelligence/signals/{signal['id']}/attachments"
    receipt = result["sources"][0]
    if scope == "body_only":
        assert requests == [] and receipt["status"] == "succeeded"
        return
    assert receipt["status"] == "partial" and receipt["attachment_count"] == 2, receipt
    assert (
        receipt["coverage_reason"] == "attachment_review"
        and result["coverage_counts"]["failed_sources"] == 0
    )
    assert [pair[1] for pair in requests] == [
        1024 - len(html.encode()),
        1024 - len(html.encode()) - len(csv) - 12,
    ]
    assert (
        receipt["bytes"]
        == len(html.encode()) + receipt["attachment_network_bytes"]
        <= 1024
    )
    assert {(r["url"], r["error_code"]) for r in receipt["review"]} == {
        (links[1], "attachment_outside_notice_origin"),
        ("https://notice.example.org/later.pdf", "attachment_count_budget"),
    }
    saved = ok(req("admin", "GET", listing))["items"]
    assert len(saved) == 2 and all(
        item["version"] == 1 and item["revision_id"] == signal["revision_id"]
        for item in saved
    )
    sheet = next(item for item in saved if item["filename"] == "lots.csv")
    assert sheet["table_rows"][1]["lot"] == "02"
    assert req("external", "GET", listing).status_code in {403, 404}
    ok(req("editor", "POST", runs, {"idempotency_key": "go"}))
    # A new scheduled batch with an unchanged notice reuses the stored file version.
    session = app.dependency_overrides[get_db]()
    db = next(session)
    db.get(SourceRegistration, UUID(src["id"])).next_due_at = datetime.now(
        UTC
    ) - timedelta(hours=1)
    db.commit()
    session.close()
    ok(req("editor", "POST", runs, {"idempotency_key": "fresh"}))
    assert len(requests) == 2 and len(ok(req("admin", "GET", listing))["items"]) == 2


def test_robots_and_unknown_length_file_share_a_strict_body_budget():
    class Response(io.BytesIO):
        def __init__(self, value, known):
            super().__init__(value)
            self.headers = {"Content-Length": str(len(value))} if known else {}

    responses = iter([Response(b"robots", True), Response(b"abcdefghi", False)])
    meter = wire.MeteredOpener(SimpleNamespace(open=lambda *args: next(responses)), 10)
    with meter.open() as robots:
        assert robots.read(100) == b"robots"
    with meter.open() as file, pytest.raises(wire.ReadLimit):
        file.read(100)
    assert meter.remaining == 0


def test_timeout_kills_isolated_reader_and_reserves_its_remaining_allowance(
    monkeypatch,
):
    called = []

    def timeout(command, **kwargs):
        called.append(kwargs["timeout"])
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(wire.subprocess, "run", timeout)
    assert wire.timed_download(
        "https://fixture.example/test", {}, 400, time.monotonic() - 1
    ) == {"error": "attachment_time_budget", "used": 0}
    assert not called
    assert wire.timed_download(
        "https://fixture.example/test", {}, 400, time.monotonic() + 2
    ) == {"error": "attachment_time_budget", "used": 400}
    assert 0 < called[0] <= 2


def test_track_page_counts_robots_and_does_not_probe_beyond_the_combined_cap(
    monkeypatch,
):
    from email.message import Message

    from app.services import commercial_intelligence as intel

    raw_page = b"<html><title>Test</title><article>official project</article></html>"
    robots = b"User-agent: *\nAllow: /\n"

    class Response(io.BytesIO):
        def __init__(self, url, body):
            super().__init__(body)
            self.url = url
            self.status = 200
            self.headers = Message()
            self.headers["Content-Type"] = (
                "text/plain"
                if url.endswith("robots.txt")
                else "text/html; charset=utf-8"
            )

        def geturl(self):
            return self.url

    entry = "https://fixture.example/n"
    monkeypatch.setattr(intel, "column_url", lambda url, *a, **k: url)
    monkeypatch.setattr(intel, "checked_url", lambda url, *a, **k: url)
    monkeypatch.setattr(
        intel.request,
        "build_opener",
        lambda *a: SimpleNamespace(
            open=lambda req, **k: Response(
                req.full_url,
                robots if req.full_url.endswith("robots.txt") else raw_page,
            )
        ),
    )
    cfg = {
        "parser_key": "gov_policy",
        "approved_domains": ["fixture.example"],
        "_track_body_budget": True,
    }
    ok_page = intel.http_read(entry, cfg, len(robots) + len(raw_page) + 1)
    assert ok_page["bytes"] == len(robots) + len(raw_page)
    limited = intel.http_read(entry, cfg, len(robots) + 8)
    assert (
        limited["error"] == "source_byte_budget_exceeded"
        and limited["bytes"] == len(robots) + 8
    )


def test_subprocess_receiver_rejects_non_public_origin_without_a_network_read():
    # No resolver or socket call is needed for a disallowed URL scheme.
    result = wire.timed_download(
        "file:///synthetic.csv",
        {"max_bytes": 32, "approved_domains": ["fixture.example"]},
        32,
        time.monotonic() + 12,
    )
    assert result.get("error") and result["used"] == 0
