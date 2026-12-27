from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Event

import inference as app
import inference_pool as pool
import pytest
from references import plan
from test_references import sample


def test_budget_handles_long_skip_and_limits():
    data = {
        "chapters": ["A" * 10000, *["一" for _ in range(25)]],
        "capacity": 4096,
        "limit": 1,
        "seconds_per_slice": 4,
    }
    result = app.slices(data)
    assert result["estimated_seconds"] == 4 and result["skipped"] == [
        {"chapter": 1, "reason": "oversize"},
        {"chapter": 26, "reason": "limit"},
    ]
    assert result["batches"][0]["chapters"] == list(range(2, 26))
    data["capacity"] = True
    with pytest.raises(ValueError):
        app.slices(data)


def test_strict_amounts_span_and_revocation():
    data = sample()
    entry = data["projects"][0]["ledger"]["entries"][0]
    text = entry["text"] = "金额：CNY 123.45。 CNY 123.456"
    entry["text_digest"] = sha256(text.encode()).hexdigest()
    claim = {
        "address": plan(data)["rows"][0]["address"],
        "start": 3,
        "end": 13,
        "currency": "CNY",
        "amount_minor": 12345,
    }
    raw = {
        "projects": data["projects"],
        "items": [
            claim,
            dict(claim, amount_minor=0),
            dict(claim, start=15, end=25),
            dict(claim, currency="USD"),
            dict(claim, approved=True),
            {},
            None,
        ],
    }
    result = app.claims(raw)
    assert [r["state"] for r in result["review"]] == [
        "matched_excerpt_pending_approval",
        *["amount_mismatch"] * 3,
        *["invalid_schema"] * 3,
    ]
    assert all(not r["approved"] for r in result["review"])
    entry["event"] = {"action": "withdraw"}
    assert app.claims(raw)["review"][0]["state"] == "unverified_source"


def test_native_answers_when_provider_offline(monkeypatch):
    def offline(*_):
        raise app.rt.adapter.Unavailable("unavailable")

    monkeypatch.setattr(app.rt.adapter, "_request", offline)
    result = app.benchmark("compare")
    assert result["selected"] == "native_rules" and result["fallback"] == "unavailable"
    assert result["baseline"]["answered"] == 8 and result["model"] is None
    assert not result["approval_allowed"]


def good(_):
    return {
        "baseline": {"elapsed_ms": 2},
        "budget": {"input": 6},
        "model": {"unavailable": 0, "exact": 8, "samples": 8, "elapsed_ms": 15},
        "verified": True,
        "readiness": {"pin": "a" * 64},
        "content": "private body",
    }


def key(n):
    return f"10000000-0000-4000-8000-{n:012d}"


def test_exclusive_batch_and_interactive_reserve(tmp_path):
    path = tmp_path / "local.db"
    pool.init(path)
    started = Event()
    done = Event()

    def slow(kind):
        started.set()
        assert done.wait(10)
        return good(kind)

    with ThreadPoolExecutor() as executor:
        f = executor.submit(pool.run_job, path, key(1), "batch", slow)
        try:
            assert started.wait(10)
            assert pool.run_job(path, key(1), "batch", good)["state"] == "running"
            assert pool.run_job(path, key(2), "batch", good)["state"] == "busy"
            assert pool.run_job(path, key(3), "interactive", good)["state"] == "done"
        finally:
            done.set()
        assert f.result()["state"] == "done"
    assert (
        pool.run_job(path, key(1), "batch", lambda _: pytest.fail("replayed task"))[
            "state"
        ]
        == "replayed"
    )
    with pytest.raises(ValueError):
        pool.run_job(path, key(1), "interactive", good)
    assert b"private body" not in path.read_bytes()
    assert pool.status(path)["completed"] == 2
    assert pool.status(path, True)["benchmark_profile"] == "native_rules"
    with pytest.raises(ValueError):
        pool.status(path, True)


def test_failed_candidate_reverts_only_benchmark_profile(tmp_path):
    path = tmp_path / "test.db"
    pool.init(path)
    pool.run_job(path, key(1), "batch", good)
    assert pool.status(path)["benchmark_profile"] == "a" * 64

    def failed(mode):
        if mode == "compare":
            raise TimeoutError
        return good(mode)

    assert pool.run_job(path, key(2), "batch", failed)["state"] == "fallback"
    assert pool.status(path)["benchmark_profile"] == "native_rules"
    assert not pool.status(path)["application_changed"]


def test_fenced_worker_cannot_publish_late_answer(tmp_path, monkeypatch):
    path = tmp_path / "lease.sqlite"
    pool.init(path)
    with monkeypatch.context() as patch:

        class Clock:
            now = 50

            def time(self):
                return self.now

        clock = Clock()
        patch.setattr(pool, "time", clock)

        def late(_):
            clock.now += 160
            assert pool.run_job(path, key(1), "batch", good)["state"] == "done"
            return good("compare")

        assert pool.run_job(path, key(1), "batch", late)["state"] == "lost_lease"
    assert pool.status(path)["completed"] == 1
