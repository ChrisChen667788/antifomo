"""Local HTTP and synthetic public-reader tests. Never hit an official site here."""

import json
import socket
from hashlib import sha256
from urllib.request import Request

import pytest
import source_recheck as recheck


@pytest.fixture
def native(monkeypatch):
    for name, val in {
        "DATABASE_URL": "sqlite://",
        "WECHAT_AGENT_AUTO_START": "false",
        "WECHAT_URL_SEARCH_ENABLED": "false",
        "RESEARCH_JOB_WORKER_ENABLED": "false",
        "PENDING_ITEM_RECOVERY_ENABLED": "false",
        "LLM_PROVIDER": "mock",
        "LANGSMITH_TRACING": "false",
        "LANGCHAIN_TRACING_V2": "false",
    }.items():
        monkeypatch.setenv(name, val)
    return recheck.services()[0]


def test_real_http_fixture_is_loopback_only_and_manual(native, monkeypatch):
    contacts = []
    original = socket.socket.connect

    def local(sock, address):
        assert address[0] == "127.0.0.1"
        contacts.append(address)
        return original(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local)
    monkeypatch.setenv("http_proxy", "http://proxy.invalid")
    result = recheck.rehearsal()
    assert len(set(contacts)) == 1 and len(contacts) == result["local_requests"] == 14
    assert result["synthetic"] and result["mode"] == "loopback_http"
    assert not result["redirects_followed"] and not result["replacement_approved"]
    assert result["attachments"] == ["not_fetched"]
    checks = {x["fixture_path"]: x for x in result["checks"]}
    assert len(checks) == 12
    assert checks["/current"]["state"] == "same" and not checks["/current"]["review"]
    assert checks["/moved"]["state"] == "same" and checks["/moved"]["review"]
    assert checks["/different"]["state"] == "changed"
    assert checks["/unreadable"]["state"] == "unreadable"
    for status in (301, 302, 303, 307, 308):
        row = checks[f"/move-{status}"]
        assert (
            row["status"] == status and row["redirect_host"] == "other-column.invalid"
        )
    assert checks["/within"]["redirect_host"] == "same_origin"
    assert checks["/missing"]["status"] == 404 and checks["/gone"]["status"] == 410
    for path, row in checks.items():
        assert row["requests"] == 1 and not row["replacement_approved"]
        if path != "/current":
            assert row["review"]
        if row["status"] >= 300:
            assert row["state"] == "unavailable"
    assert recheck.BODY not in str(result) and "www.ccgp.gov.cn" not in str(result)


def test_no_second_request_or_redirect_attempt_is_allowed():
    allowed = "http://127.0.0.1:3456/test"
    guard = recheck.ExactRequest(allowed)
    with pytest.raises(RuntimeError):
        guard.https_request(Request("https://redirect.invalid/path"))
    assert guard.http_request(Request(allowed)).full_url == allowed
    with pytest.raises(RuntimeError):
        guard.http_request(Request(allowed))


def test_cross_domain_is_rejected_before_network():
    def unexpected(*args, **kw):
        pytest.fail("reader must not run")

    row = recheck.rows()[0]
    for target in [
        row["url"],
        "https://other-column.invalid/x",
        row["url"] + "?redirect=x",
        "http://127.0.0.1:1/",
    ]:
        with pytest.raises(ValueError):
            recheck.relocated(row, target, unexpected, unexpected, {})


def test_official_pair_uses_one_snapshot_and_no_third_request(native, monkeypatch):
    data = recheck.rows()
    texts = [recheck.BODY, recheck.BODY.replace("两份", "三份")]
    for item, text in zip(data, texts, strict=True):
        item["sha256"] = sha256(text.encode()).hexdigest()

    def read(url, config, remaining, *, robots_cache):
        pos = len(calls)
        assert url == data[pos]["url"] and config["approved_domains"] == [
            "www.ccgp.gov.cn"
        ]
        assert remaining == 262144
        calls.append(id(robots_cache))
        return {"status": 200, "body": recheck.page(texts[pos]).decode()}

    calls = []
    delay = []
    monkeypatch.setattr(native, "http_read", read)
    monkeypatch.setattr(recheck, "rows", lambda: data)
    monkeypatch.setattr(recheck.time, "sleep", delay.append)
    output = recheck.public()
    assert len(calls) == 2 and len(set(calls)) == 1 and delay == [2]
    assert all(r["state"] == "same" for r in output["receipts"])
    assert output["negative_control_passed"] and not output["real_move_observed"]
    assert output["different_notice_negative_control"]["state"] == "changed"
    assert recheck.BODY not in json.dumps(output, ensure_ascii=False)


@pytest.mark.parametrize("status", [301, 403, 404, 410, 429, 503, None])
def test_live_path_stops_on_any_unavailability(native, status, monkeypatch):
    calls = []

    def unavailable(url, *args, **kwargs):
        calls.append(url)
        return {"status": status, "error": "source_transport_unavailable"}

    monkeypatch.setattr(native, "http_read", unavailable)
    result = recheck.public()
    assert calls == [recheck.rows()[0]["url"]]
    assert result["stopped"] == "source_unavailable"
    assert result["receipts"][0]["review"] and not result["negative_control_passed"]
    assert not result["replacement_approved"]
