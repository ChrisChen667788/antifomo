"""Authorized project actions, live citation reads and a separate synthetic queue."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
import runtime_check as rt
from app.main import app
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_commercial_r7_radar import capture, ok, restrict, source
from test_r5_commercial_journey import team as team  # noqa: PLC0414


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("No local or external inference permitted")

    monkeypatch.setattr(rt.inference.rt.adapter, "_request", blocked)


def complete(**changes):
    return {
        "verified": True,
        "readiness": {"pin": "a" * 64},
        "cases": rt.inference.compare.MANIFEST,
        "model": {
            "exact": 8,
            "answered": 8,
            "unavailable": 0,
            "critical_misses": 0,
            "samples": 8,
            "elapsed_ms": 10,
            **changes,
        },
    }


def test_persisted_fifo_reserves_capacity_while_heavy_job_waits(tmp_path):
    path = tmp_path / "slots.sqlite"
    rt.init(path)
    a, b, c = [str(uuid4()) for _ in range(3)]
    rt.submit(path, a, "batch")
    rt.submit(path, b, "batch")
    entered, finish = Event(), Event()

    def slow():
        entered.set()
        assert finish.wait(15)
        return complete()

    with ThreadPoolExecutor(3) as workers:
        heavy = workers.submit(rt.serve, path, "batch", slow)
        try:
            assert entered.wait(10)
            assert rt.submit(path, a, "batch") == "pending"
            assert rt.serve(path, "batch", complete)["state"] == "busy"
            rt.submit(path, c, "interactive")
            answer = workers.submit(
                rt.serve, path, "interactive", lambda: pytest.fail("Unexpected model")
            ).result(timeout=5)
            assert answer["job"] == c and answer["state"] == "done" and not heavy.done()
        finally:
            finish.set()
        assert heavy.result()["job"] == a
    assert rt.serve(path, "batch", complete)["job"] == b
    assert rt.serve(path, "batch", complete)["state"] == "empty"
    assert rt.submit(path, a, "batch") == "done"
    with pytest.raises(ValueError):
        rt.submit(path, a, "interactive")


@pytest.mark.parametrize(
    "bad",
    [
        lambda: complete(exact=7),
        lambda: complete(critical_misses=1),
        lambda: {"verified": True},
        lambda: {**complete(), "cases": "wrong"},
        lambda: complete(unavailable=False),
        lambda: (_ for _ in ()).throw(TimeoutError()),
    ],
)
def test_only_validated_batch_profile_can_survive(bad, tmp_path):
    path = tmp_path / "revert.sqlite"
    rt.init(path)
    rt.submit(path, str(uuid4()), "batch")
    rt.serve(path, "batch", complete)
    assert rt.pool.status(path)["benchmark_profile"] == "a" * 64
    rt.submit(path, str(uuid4()), "batch")
    result = rt.serve(path, "batch", bad)
    assert result["state"] == "fallback" and result["metrics"]["available"] is False
    assert rt.pool.status(path)["benchmark_profile"] == "native_rules"


def test_lost_receipt_reconciles_without_repeating_work(tmp_path, monkeypatch):
    path = tmp_path / "receipt.sqlite"
    rt.init(path)
    key = str(uuid4())
    rt.submit(path, key, "batch")
    real = rt.pool.run_job

    def disconnect(*args):
        assert real(*args)["state"] == "done"
        raise ConnectionResetError

    with monkeypatch.context() as patch:
        patch.setattr(rt.pool, "run_job", disconnect)
        with pytest.raises(ConnectionResetError):
            rt.serve(path, "batch", complete)
    assert rt.serve(path, "batch", complete)["state"] == "busy"
    with closing(rt.pool.connect(path)) as db, db:
        db.execute("UPDATE pending SET until=0")
    recovered = rt.serve(path, "batch", lambda: pytest.fail("already completed"))
    assert recovered["state"] == "replayed"
    assert rt.pool.status(path)["completed"] == 1


@pytest.fixture
def project_lab(team):
    req, ids = team
    src = source(team, "procurement")
    signal = capture(
        req,
        src,
        "合成项目",
        "runtime",
        "采购预算为 CNY 123.45。\n禁止提前付款。\n交付前需在现场验收。",
    )
    account = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/accounts",
            {
                "space_id": ids["space"],
                "name": "Lab",
                "signal_ids": [signal["id"]],
                "idempotency_key": "lab-account",
            },
        )
    )
    project = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": ids["space"],
                "account_id": account["id"],
                "signal_id": signal["id"],
                "title": "Runtime trial",
                "owner_id": ids["editor"],
                "next_action": "Old step",
                "reason": "Synthetic",
                "idempotency_key": "lab-opportunity",
            },
        )
    )
    path = f"/api/commercial/opportunities/{project['id']}"

    def read():
        return ok(req("editor", "GET", path))

    tokens = {
        name: req(name, "GET", "/api/me").request.headers["authorization"]
        for name in ("admin", "editor", "external")
    }

    def send(data, code=200, who="editor", drop=False):
        # Each call rebuilds the candidate app. Persistence is in SQL only.
        isolated = FastAPI()
        isolated.dependency_overrides.update(app.dependency_overrides)
        isolated.include_router(rt.router)

        async def wire(scope, receive, send_response):
            async def respond(message):
                if drop and message["type"] == "http.response.start":
                    assert message["status"] == 200
                    raise ConnectionResetError
                await send_response(message)

            await isolated(scope, receive, respond)

        with TestClient(wire) as client:
            res = client.post(
                path + "/review-lab/runtime-check",
                headers={"Authorization": tokens[who]},
                json=data,
            )
            assert res.status_code == code, res.text[:240]
            if code == 200:
                assert "no-store" in res.headers["cache-control"]
            if data.get("action") != "sources":
                assert "禁止提前付款" not in res.text
            return res.json()

    def source_for(n, text):
        span = next(s for s in signal["spans"] if text in s["text"])
        start = span["text"].index(text)
        return {
            "span": span["id"],
            "revision": signal["revision_id"],
            "start": start,
            "end": start + len(text),
            "sentence": n,
        }

    a, b = "禁止提前付款。", "交付前需在现场验收。"
    answer = {
        "action": "review",
        "text": a + b,
        "sources": [source_for(1, a), source_for(2, b)],
    }

    def command():
        review = send({**answer, "next_action": "核对现场验收负责人"})
        assert review["complete"] and not review["approved"]
        return {
            **answer,
            "action": "record",
            "next_action": "核对现场验收负责人",
            "expected_revision": review["revision"],
            "idempotency_key": uuid4().hex,
            "stamp": review["stamp"],
            "confirmed": True,
        }

    return SimpleNamespace(**locals())


def test_sentence_review_missing_retracted_partial_and_fabricated(project_lab):
    p = project_lab
    good, other = p.answer["sources"]
    linked = p.send({"action": "sources"})
    assert linked["signal_revision"] == good["revision"]
    assert [good["start"], good["end"]] in next(
        s["ranges"] for s in linked["spans"] if s["span"] == good["span"]
    )
    p.send({"action": "sources"}, 403, "external")
    for invalid in (
        [],
        [other],
        [good, good, other],
        [{**good, "revision": str(uuid4())}, other],
        [{**good, "span": str(uuid4())}, other],
    ):
        result = p.send({**p.answer, "sources": invalid})
        assert (
            not result["complete"]
            and result["items"][0]["state"] == "needs_verification"
        )
    partial = p.send(
        {**p.answer, "text": "提前付款。", "sources": [p.source_for(1, "提前付款。")]}
    )
    assert not partial["complete"]
    forged = p.send({**p.answer, "text": p.answer["text"] + "未核实的承诺。"})
    assert not forged["complete"] and len(forged["items"]) == 3
    p.send(p.answer, 403, "external")
    cmd = p.command()
    p.send({**cmd, "confirmed": False}, 409)
    p.send({**cmd, "next_action": "Unreviewed change"}, 409)
    p.send({**cmd, "text": cmd["text"] + "扩充。"}, 409)
    assert len(p.read()["actions"]) == 1
    restrict(p.req, p.src)
    p.send(p.answer, 403)
    p.send(cmd, 403)


def test_lost_reply_after_real_native_commit_changes_project_once(project_lab):
    p = project_lab
    cmd = p.command()
    with pytest.raises(ConnectionResetError):
        p.send(cmd, drop=True)
    after = p.read()
    assert len(after["actions"]) == 2 and after["next_action"] == cmd["next_action"]
    assert p.send(cmd)["action_id"] == after["actions"][0]["id"]
    p.send({**cmd, "next_action": "altered"}, 409)
    p.send({**cmd, "idempotency_key": uuid4().hex}, 409)
    assert p.read()["actions"] == after["actions"]
    restrict(p.req, p.src)
    p.send(cmd, 403)


def test_native_action_rollback_before_receipt(project_lab, monkeypatch):
    p = project_lab
    cmd = p.command()
    original = rt.business.update_opportunity

    def fail(*args):
        original(*args)
        raise RuntimeError("force rollback before receipt")

    with monkeypatch.context() as patch:
        patch.setattr(rt.business, "update_opportunity", fail)
        with pytest.raises(RuntimeError):
            p.send(cmd)
    assert len(p.read()["actions"]) == 1
    assert p.send(cmd)["current"] and len(p.read()["actions"]) == 2


def test_real_worker_exit_recovers_pending_id(tmp_path):
    import subprocess
    import sys

    path = tmp_path / "restart.sqlite"
    rt.init(path)
    key = str(uuid4())
    rt.submit(path, key, "interactive")
    worker = """
import os,sys
import runtime_check as rt
saved=rt.pool.run_job
def exit_after_commit(*args):
    result=saved(*args)
    os._exit(23 if result["state"]=="done" else 24)
rt.pool.run_job=exit_after_commit
rt.serve(sys.argv[1],"interactive")
"""
    child = subprocess.run(
        [sys.executable, "-B", "-c", worker, str(path)], timeout=30, check=False
    )
    assert child.returncode == 23
    with closing(rt.pool.connect(path)) as db, db:
        db.execute("UPDATE pending SET until=0")
    assert rt.serve(path, "interactive")["state"] == "replayed"
    assert rt.submit(path, key, "interactive") == "done"
    assert rt.pool.status(path)["completed"] == 1


def test_source_with_decimals_and_two_mixed_language_sentences():
    raw = "CNY 100.50 is due. 未通过验收前禁止提前支付。"
    assert [raw[a:b] for a, b in rt.segments(raw)] == [
        "CNY 100.50 is due.",
        "未通过验收前禁止提前支付。",
    ]


def test_simultaneous_recovery_returns_one_project_action(project_lab):
    p = project_lab
    cmd = p.command()
    with ThreadPoolExecutor(2) as workers:
        calls = [workers.submit(p.send, cmd) for _ in range(2)]
        first, second = (job.result(timeout=15) for job in calls)
    assert first == second and first["current"] and len(p.read()["actions"]) == 2
    newer = p.command()
    assert p.send(newer)["current"]
    assert not p.send(cmd)["current"] and len(p.read()["actions"]) == 3


def test_expired_batch_owner_cannot_override_replacement(tmp_path, monkeypatch):
    path = tmp_path / "takeover.sqlite"
    rt.init(path)
    key = str(uuid4())
    rt.submit(path, key, "batch")
    clock = SimpleNamespace(time=lambda: 100)
    monkeypatch.setattr(rt, "time", clock)
    monkeypatch.setattr(rt.pool, "time", clock)

    def prior():
        clock.time = lambda: 300
        replacement = rt.serve(path, "batch", lambda: complete(exact=4))
        assert replacement["state"] == "fallback"
        return complete()

    assert rt.serve(path, "batch", prior)["state"] == "lost_lease"
    assert rt.submit(path, key, "batch") == "fallback"
    assert rt.pool.status(path)["benchmark_profile"] == "native_rules"
