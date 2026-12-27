"""Always isolate the HTTP exercise to a fresh Alembic SQLite test workspace."""

import json
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
import sales_bridge as bridge


@pytest.fixture
def native(tmp_path, monkeypatch):
    for key, value in {
        "DATABASE_URL": "sqlite:///:memory:",
        "WECHAT_AGENT_AUTO_START": "false",
        "WECHAT_URL_SEARCH_ENABLED": "false",
        "RESEARCH_JOB_WORKER_ENABLED": "false",
        "PENDING_ITEM_RECOVERY_ENABLED": "false",
        "COMMERCIAL_TEAM_MODE": "false",
        "LLM_PROVIDER": "mock",
        "STRATEGY_LLM_PROVIDER": "mock",
        "LANGCHAIN_TRACING_V2": "false",
        "LANGSMITH_TRACING": "false",
        "AF_TEST_CLONE_SCHEMA": "1",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "backend/tests")
    )
    from test_r5_commercial_journey import migrated_team

    yield from migrated_team(f"sqlite:///{tmp_path / 'sales.sqlite'}", monkeypatch)


@pytest.fixture(params=["asgi", "loopback"])
def owner_reader(native, request):
    """Run identical business assertions across in-process and socket transports."""
    call, _ = native
    if request.param == "asgi":
        yield lambda path: call("admin", "GET", path)
        return
    import socket
    import threading
    import time

    import uvicorn
    from app.main import app

    # Reuse the ephemeral team's lifecycle and dependency overrides only.
    # The already-running TestClient owns startup/shutdown in this test.
    config = uvicorn.Config(
        app,
        lifespan="off",
        ws="none",
        access_log=False,
        log_config=None,
        proxy_headers=False,
        log_level="error",
        timeout_graceful_shutdown=3,
    )
    server = uvicorn.Server(config)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(8)
        port = listener.getsockname()[1]
        worker = threading.Thread(
            target=server.run, kwargs={"sockets": [listener]}, daemon=True
        )
        worker.start()
        try:
            limit = time.monotonic() + 10
            while not server.started and worker.is_alive() and time.monotonic() < limit:
                time.sleep(0.01)
            assert server.started
            owner = call("admin", "GET", "/api/me")
            owner.raise_for_status()
            yield bridge.local_reader(
                port, owner.request.headers["Authorization"].removeprefix("Bearer ")
            )
        finally:
            server.should_exit = True
            worker.join(timeout=6)
            assert not worker.is_alive()


def test_native_owner_joins_ledger_and_forecast(native, monkeypatch, owner_reader):
    from test_r15_frozen_pipeline import api, fixture, ok

    req, ids = native
    _, source, _, add, snapshot, fact, _ = fixture(native)
    now = datetime.now(api.ZONE)

    class Clock:
        delta = 4

        @classmethod
        def now(cls, zone):
            return now - timedelta(days=cls.delta)

    monkeypatch.setattr(api, "datetime", Clock)
    deal = add("合成演练", "预计签约额 80 CNY。")
    opening = ok(
        snapshot(
            "start",
            fact(
                deal,
                "forecast",
                "预计签约额",
                currency="CNY",
                value="80",
                confidence="likely",
            ),
        )
    )["id"]
    Clock.delta = 0
    ok(
        req(
            "admin",
            "POST",
            f"/api/intelligence/sources/{source}/imports",
            {
                "title": "合成演练",
                "url": "https://rfp.example/new/合成演练",
                "body": "未中标。",
                "authorization_ref": "owned-sample",
                "idempotency_key": "revise",
            },
        )
    )
    closing = ok(snapshot("closed", fact(deal, "declined", "未中标")))["id"]
    calls = []

    def get(path):
        calls.append(path)
        return owner_reader(path)

    common = {"actor": ids["admin"], "space": ids["space"]}
    prepared = bridge.inspect(get, **common, prepare=True)
    assert len(prepared["checkpoints"]) == 2 and not any(
        path.endswith("archive") for path in calls
    )
    ledger = prepared["ledger"]
    contact = {
        "customer_id": deal["account_id"],
        "opportunity_id": deal["id"],
        "topic_id": str(uuid4()),
        "role": "sales",
        "audience": "customer",
        "channel": "meeting",
        "state": "verified",
        "submitted_by": ids["editor"],
        "verified_by": ids["admin"],
        "item_revision": 1,
        "current_revision": 1,
        "sha256": "a" * 64,
        "confirmed_at": (now - timedelta(days=8)).isoformat(),
        "verified_at": (now - timedelta(days=7)).isoformat(),
    }
    ledger["rows"] = [
        contact,
        {
            **contact,
            "channel": "internal",
            "sha256": "b" * 64,
            "confirmed_at": now.isoformat(),
        },
    ]
    inputs = {
        **common,
        "ledger": ledger,
        "opening": opening,
        "closing": closing,
        "cutoff": (now - timedelta(days=4)).isoformat(),
    }
    out = bridge.inspect(get, **inputs)
    assert out["forecast"]["amounts"][0]["forecast_minus_signed"] == "80.00"
    assert out["forecast"]["loss_counts"] == {"unknown_reason": 1}
    assert out["silence"]["ignored"] == {"internal_or_service": 1}
    assert out["silence"]["items"][0]["opportunity_id"] == deal["id"]
    assert out["silence"]["items"][0]["status"] == "review_due"
    assert not any(
        t in json.dumps(out, ensure_ascii=False)
        for t in ["合成演练", ids["admin"], contact["sha256"]]
    )
    assert sum(path.endswith("/pilot/archive") for path in calls) == 2
    pin = bridge.inspect(get, **common, pin=opening)
    assert pin["cutoff"] == inputs["cutoff"]
    repeated = bridge.inspect(
        get, **common, baseline=pin, closing=closing, ledger=prepared
    )
    assert repeated["forecast"] == out["forecast"]
    with pytest.raises(ValueError):
        bridge.inspect(
            get, **common, baseline={**pin, "view_digest": "0" * 64}, closing=closing
        )
    with pytest.raises(ValueError):
        bridge.inspect(get, **{**inputs, "cutoff": now.isoformat()})
    with pytest.raises(ValueError):
        bridge.inspect(
            get,
            **common,
            ledger={**ledger, "rows": [{**contact, "customer_id": str(uuid4())}]},
        )


def test_native_denial_owner_drift_and_discard_after_edit(native):
    from test_r5_commercial_journey import sample_opportunity

    req, ids = native
    _, deal = sample_opportunity(native)
    opts = {"actor": ids["admin"], "space": ids["space"]}
    for role in ("editor", "external"):
        actor = req(role, "GET", "/api/me").json()["user_id"]
        with pytest.raises(ValueError):
            bridge.inspect(
                lambda path, role=role: req(role, "GET", path),
                space=ids["space"],
                actor=actor,
            )

    def read(path):
        return req("admin", "GET", path)

    saved = bridge.inspect(read, prepare=True, **opts)["ledger"]
    calls = 0

    def moved(path):
        nonlocal calls
        if path.startswith("/api/commercial/opportunities?"):
            calls += 1
            if calls == 2:
                r = req(
                    "admin",
                    "PATCH",
                    "/api/commercial/opportunities/" + deal["id"],
                    {"expected_revision": deal["revision"], "owner_id": ids["admin"]},
                )
                assert r.status_code == 200
        return read(path)

    with pytest.raises(ValueError):
        bridge.inspect(moved, **opts, ledger=saved)
    assert calls == 2
    with pytest.raises(ValueError):
        bridge.inspect(read, **opts, ledger=saved)
    assert bridge.inspect(read, **opts)["silence"]["counts"] == {
        "no_verified_contact": 1
    }
    checked = 0

    def revoked(path):
        nonlocal checked
        if path == "/api/me":
            checked += 1
            if checked == 2:
                assert (
                    req("admin", "POST", "/api/commercial/auth/logout").status_code
                    == 204
                )
        return read(path)

    with pytest.raises(ValueError):
        bridge.inspect(revoked, **opts)
    assert checked == 2 and read("/api/me").status_code == 401


def test_local_only_no_redirect_or_proxy(monkeypatch):
    attempts = []

    class Stub:
        def __init__(self, host, port, timeout):
            assert (host, port, timeout) == ("127.0.0.1", 3081, 30)

        def request(self, method, path, headers):
            assert method == "GET" and path == "/api/me"
            assert headers["Authorization"] == "Bearer " + "m" * 43
            attempts.append(method)

        def getresponse(self):
            return SimpleNamespace(
                status=302, headers={"Location": "https://example.invalid"}
            )

        def close(self):
            attempts.append("closed")

    monkeypatch.setattr(bridge, "HTTPConnection", Stub)
    get = bridge.local_reader(3081, "m" * 43)
    for path in ("https://example.invalid", "/api/../unsafe", "/api/me"):
        with pytest.raises(ValueError):
            get(path)
    assert attempts == ["GET", "closed"]


@pytest.mark.parametrize(
    ("port", "token"),
    [
        (0, "m" * 43),
        (65536, "m" * 43),
        ("9000", "m" * 43),
        (8100, "wrong"),
        (9000, "m" * 43 + "\n"),
    ],
)
def test_connection_validation(port, token):
    with pytest.raises(ValueError):
        bridge.local_reader(port, token)


def test_duplicate_fields_and_oversized_json_rejected(monkeypatch):
    with pytest.raises(ValueError):
        bridge.decode(b'{"item":1,"item":2}')
    monkeypatch.setattr(bridge, "LIMIT", 6)
    with pytest.raises(ValueError):
        bridge.decode(b'{"item":1}')


def test_non_tty_does_not_fall_back_to_visible_input(monkeypatch):
    monkeypatch.setattr(bridge.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    with pytest.raises(ValueError):
        bridge.credential()


def test_project_pagination_rejects_repeated_cursor_and_supports_full_page():
    space = str(uuid4())
    rows = [
        {"opportunity_id": str(uuid4()), "revision": 1, "stage": "lead"}
        for _ in range(200)
    ]
    data = [
        {
            **r,
            "id": r["opportunity_id"],
            "space_id": space,
            "owner_id": str(uuid4()),
            "account_id": str(uuid4()),
        }
        for r in rows
    ]

    def page(items):
        return SimpleNamespace(status_code=200, content=json.dumps(items).encode())

    calls = []

    def fetch(path):
        calls.append(path)
        return page(data if len(calls) == 1 else [])

    assert len(bridge.assignments(fetch, space, rows)) == 200
    assert calls[1].endswith("&after=" + rows[-1]["opportunity_id"])
    with pytest.raises(ValueError):
        bridge.assignments(lambda path: page(data), space, rows)


def test_invalid_archive_returns_no_forecast():
    response = SimpleNamespace(status_code=200, content=b"not a zip")
    with pytest.raises(ValueError, match="archive_invalid"):
        bridge.select_views(response, str(uuid4()), str(uuid4()), {str(uuid4())})
