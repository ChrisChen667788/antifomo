"""Only synthetic local evidence and explicit in-process model stubs."""

# ruff: noqa: F811
import json
from datetime import timedelta
from uuid import uuid4

import pytest
from app.services import commercial_v4_comparison as compare
from app.services import commercial_v4_runner as runner
from app.services import commercial_v4_runtime as rt
from app.services import commercial_wave_runtime as api
from app.services import commercial_wave_runtime_lab as lab
from test_commercial_v3_volumes import channel, desk, reader, team  # noqa: F401


@pytest.fixture
def run(reader):
    reader.new("Budget CNY 120.00", "Do not use CNY 120.001")
    path = reader.desk.url.replace("/bidroom", "/review-lab/runtime")

    def send(body=None, status=200, actor="admin"):
        resp = reader.desk.req(actor, "POST", path, {} if body is None else body)
        assert resp.status_code == status, resp.text[:200]
        assert "no-store" in resp.headers["cache-control"]
        return resp.json()

    return send


def job(mode, revision=0):
    return {"action": mode, "revision": revision, "request_key": uuid4().hex}


def test_authorized_budget_claims_and_redactions(run):
    initial = run()
    lot = initial["lots"][0]
    body = {"action": "budget", "lot": lot["lot"], "revision": lot["revision"]}
    plan = run(body)
    assert plan["batches"][0]["lines"] == [1, 2] and plan["estimated_seconds"] == 15
    assert not plan["project_material_sent"] and not plan["actions_created"]
    assert len(run({**body, "capacity": 1})["skipped"]) == 2
    run({**body, "revision": "a" * 64}, 409)
    run({**body, "lot": "unknown"}, 403)

    def claim(row):
        start = row["text"].index("CNY")
        return {
            **{k: row[k] for k in ("ref", "document", "text_digest")},
            "currency": "CNY",
            "amount_minor": 12000,
            "start": start,
            "end": start + len("CNY 120.00"),
        }

    a, b = map(claim, plan["sources"])
    report = run(
        {
            **body,
            "action": "verify",
            "items": [
                a,
                b,
                {**a, "document": "0" * 64},
                {**a, "amount_minor": True},
                {"secret": "private"},
            ],
        }
    )
    assert [r["state"] for r in report["review"]] == [
        "excerpt_only",
        "amount_mismatch",
        "unverified_source",
        "invalid_schema",
        "invalid_schema",
    ]
    assert not any(r["approved"] for r in report["review"])
    assert "Budget" not in json.dumps(report) and "private" not in json.dumps(report)


def test_limits_and_record_redaction(run, monkeypatch):
    monkeypatch.setattr(rt.adapter, "configured", lambda: None)
    assert run({"action": "probe"})["reason"] == "disabled"
    run({"action": "probe"}, 403, "editor")
    assert "private" not in json.dumps(
        run({"action": "compare", "input": "private"}, 422)
    )
    command = job("compare")
    result = run(command)
    assert (
        result["state"] == "fallback" and result["status"]["profile"] == "native_rules"
    )
    assert run(command)["state"] == "replayed"
    run({**command, "action": "baseline"}, 409)
    basic = run(job("baseline", 1))
    assert basic["record"]["baseline"]["samples"] == 8
    assert basic["status"]["revision"] == 2 and len(basic["status"]["history"]) == 2
    assert "Budget" not in json.dumps(basic) and "Payment" not in json.dumps(basic)
    assert not run(actor="editor")["status"]["history"]
    run(job("rollback", 2), 409)
    run(job("baseline", 0), 409)


def fake_pin(monkeypatch):
    monkeypatch.setattr(rt.adapter, "configured", lambda: ("sample:1", "b" * 64))
    monkeypatch.setattr(rt, "identity", lambda spec: ("c" * 64, "ok"))
    monkeypatch.setattr(rt, "estimate", lambda spec: 24)
    monkeypatch.setattr(rt, "free_mib", lambda: 1000)
    monkeypatch.setattr(
        rt.adapter,
        "_request",
        lambda path, payload: {
            "model_info": {"general.architecture": "test", "test.context_length": 4096}
        },
    )

    def predict(spec, lines):
        assert lines == [row[2] for row in compare.CASES]
        return {(i, t) for i, row in enumerate(compare.CASES, 1) for t in row[3]}, None

    monkeypatch.setattr(rt, "classify", predict)


def test_only_fixed_corpus_and_explicit_rollback(run, monkeypatch):
    fake_pin(monkeypatch)
    resp = run({"action": "probe"})
    assert resp["ready"] and resp["format"] == "gguf"
    first = run(job("compare"))
    assert first["record"]["model"]["exact"] == 8
    assert first["status"]["can_rollback"]
    restored = run(job("rollback", 1))
    assert (
        restored["state"] == "restored"
        and restored["status"]["profile"] == "native_rules"
    )
    run(job("compare", 2))
    monkeypatch.setattr(rt, "classify", lambda spec, lines: (set(), None))
    result = run(job("compare", 3))
    assert result["record"]["reason"] == "mismatch"
    assert result["status"]["profile"] == "native_rules"
    assert not result["status"]["application_changed"]


def test_busy_native_queue_still_accepts_rules(run, monkeypatch):
    monkeypatch.setattr(runner, "_jobs", lambda db: [object()])
    assert run(job("compare"))["state"] == "busy"
    assert run(job("baseline"))["state"] == "done"


def test_no_model_call_when_unready(monkeypatch):
    fake_pin(monkeypatch)
    spec = rt.configuration()
    monkeypatch.setattr(rt, "free_mib", lambda: 10)
    assert lab.probe(spec)["reason"] == "low_memory"
    monkeypatch.setattr(
        rt.adapter, "_request", lambda path, payload: {"remote_model": "ignored"}
    )
    assert lab.probe(spec)["reason"] == "invalid"
    monkeypatch.setattr(
        rt.adapter,
        "_request",
        lambda path, payload: {
            "model_info": {"general.architecture": "test", "test.context_length": 20}
        },
    )
    assert lab.probe(spec)["reason"] == "budget"


def test_slices_never_drop_excluded_lines():
    rows = [
        {"text": "a" * 320, "document": "d", "text_digest": "t", "ref": "r", "page": 1}
    ] * 4
    cmd = api.Budget.model_validate(
        {
            "action": "budget",
            "revision": "c" * 64,
            "lot": "A",
            "capacity": rt.budget(["a" * 320])["total"],
            "limit": 1,
        }
    )
    plan = api.slices(rows, cmd)
    assert plan["batches"][0]["lines"] == [1]
    assert [s["line"] for s in plan["skipped"]] == [2, 3, 4]
    assert not lab.held({"until": (runner.now() - timedelta(minutes=1)).isoformat()})


def test_runtime_fault_releases_reservation(run, monkeypatch):
    fake_pin(monkeypatch)

    def fault(*args):
        raise RuntimeError("private text")

    monkeypatch.setattr(compare, "_model", fault)
    result = run(job("compare"))
    assert result["state"] == "fallback" and "private text" not in json.dumps(result)
    assert run(job("compare", 1))["state"] == "fallback"
