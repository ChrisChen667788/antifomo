"""Temporary database and fake local-only transport. Never contact an inference service."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.services import commercial_v4_runner as runner
from app.services import commercial_v4_runtime as rt
from test_commercial_r7_radar import ok
from test_r5_commercial_journey import team as team  # noqa: PLC0414
from test_r21_promises import office as office  # noqa: PLC0414


def host(monkeypatch):
    calls = []
    model = "fixture:1b"
    weight = "a" * 64
    monkeypatch.setattr(rt.adapter, "configured", lambda: (model, weight))
    monkeypatch.setattr(rt, "free_mib", lambda: 4096)

    def transport(path, payload=None):
        if path == "/api/version":
            return {"version": "fixture-local"}
        if path == "/api/tags":
            return {
                "models": [
                    {
                        "name": model,
                        "digest": weight,
                        "size": 1048576,
                        "details": {"format": "gguf"},
                    }
                ]
            }
        if path == "/api/show":
            return {"model_info": {"sample.context_length": 4096}}
        assert path == "/api/chat" and not payload.get("tools")
        calls.append(payload["messages"][-1]["content"])
        response = {"1": ["payment"]}
        if len(payload["format"]["required"]) == 2:
            response["2"] = []
        return {
            "model": model,
            "done": True,
            "done_reason": "stop",
            "message": {"content": json.dumps(response)},
        }

    monkeypatch.setattr(rt.adapter, "_request", transport)
    return calls


def test_400_411_isolated_lifecycle(office, monkeypatch):
    w = office
    calls = host(monkeypatch)
    board = w["send"]("submit")
    path = w["endpoint"] + "/local-runner"
    base = {
        "signal_revision": board["signal"]["revision_id"],
        "expected_revision": board["revision"],
    }

    def call(action, actor="admin", **kwargs):
        return w["request"](
            actor,
            "POST",
            path,
            {**base, "idempotency_key": str(uuid4()), "action": action, **kwargs},
        )

    def view(actor="admin"):
        return ok(w["request"](actor, "GET", path))

    status = view()
    assert not status["enabled"] and status["tools"] == [] and not calls
    assert call("queue").status_code == 409
    assert call("migrate", actor="legal").status_code == 403
    assert call("migrate", tools=["write"]).status_code == 422
    assert ok(call("migrate"))["revision"] == 1
    assert ok(call("migrate"))["revision"] == 1
    assert ok(call("probe", profile_revision=1))["verified"]
    assert ok(call("probe", profile_revision=2))["reused"]
    assert len(calls) == 1
    base["profile_revision"] = 2
    assert view()["verified"]["version"] == "fixture-local"
    assert ok(call("preview", selected=[2]))["lines"] == ["Payment within thirty days."]
    assert call("preview", selected=[99]).status_code == 422
    selected = {"selected": [2], "tools": ["read_selected_quote"]}
    first = ok(call("queue", **selected))
    assert first["position"] == 1 and not view("legal")["queue"]
    assert call("run", actor="legal", job_id=first["id"]).status_code == 404
    result = ok(call("run", job_id=first["id"]))
    assert result["state"] == "complete" and result["matches"] == [
        {"line": 2, "topic": "payment", "model": True, "rule": True}
    ]
    assert "Acceptance" not in calls[-1]
    assert "matches" not in ok(call("run", job_id=first["id"]))
    again = ok(call("queue", **selected))
    assert ok(call("run", job_id=again["id"]))["metrics"]["cache"]
    assert len(calls) == 2
    queued = ok(call("queue", selected=[1]))
    assert ok(call("cancel", job_id=queued["id"]))["state"] == "cancelled"
    assert (
        ok(call("run", job_id=queued["id"]))["state"] == "cancelled" and len(calls) == 2
    )
    abandoned = ok(call("queue", selected=[1]))
    monkeypatch.setattr(rt, "free_mib", lambda: 1)
    assert ok(call("queue"))["reason"] == "low_memory"
    assert ok(call("rollback"))["revision"] == 3
    assert not view()["enabled"] and view()["previous"]
    assert not view()["queue"]
    assert (
        next(r for r in view()["previous"] if r["id"] == abandoned["id"])["state"]
        == "cancelled"
    )
    assert w["read"]()["revision"] == board["revision"] and not w["read"]()["reviews"]


def test_budget_and_unavailable_topics_are_conservative():
    base = rt.budget(["a"])["total"]
    limit = rt.adapter._CONTEXT - base
    assert rt.budget(["a" * limit + "!"])["fits"]
    assert rt.budget(["a" * limit + "!!"])["excess"] == 1
    for wrong in [
        {(0, "payment")},
        {(1, "approve")},
        {(2, "payment")},
        {"tool": "write"},
    ]:
        with pytest.raises(rt.adapter.Unavailable):
            rt.validate(wrong, 1)


def test_rotation_recovery_and_no_single_project_metrics():
    rows = [
        SimpleNamespace(status="queued", project_id=p, metrics={"queue_ms": 30})
        for p in ["a", "a", "b", "c", "a"]
    ]
    assert [r.project_id for r in runner._order(rows, "a")][:3] == ["b", "c", "a"]
    assert not rt.aggregate([rows[0]] * 6)
    assert rt.aggregate(rows)["average_ms"]["queue_ms"] == 30
    state = {}
    for _ in range(3):
        state = rt.health_after(
            state, datetime.now(UTC) - timedelta(minutes=8), "timeout", False
        )
    with pytest.raises(rt.adapter.Unavailable):
        rt.assert_health(state)
    rt.assert_health(state, True)
    state = rt.health_after(state, datetime.now(UTC), "", True)
    assert state["until"]
    assert not rt.health_after(state, datetime.now(UTC), "", True)["until"]


def test_413_unavailable_is_a_miss_for_mandatory_clause():
    def fail(_):
        raise rt.adapter.Unavailable("timeout")

    data = rt.evaluate([("Synthetic", {(1, "payment")}, {(1, "payment")})], fail)
    assert data["unavailable"] == data["hard_missed"] == data["missed"] == 1


def test_404_cancellation_releases_lease_and_drops_late_output(office, monkeypatch):
    w = office
    host(monkeypatch)
    board = w["send"]("submit")
    path = w["endpoint"] + "/local-runner"

    def call(action, version, **kwargs):
        return ok(
            w["request"](
                "admin",
                "POST",
                path,
                {
                    "expected_revision": board["revision"],
                    "signal_revision": board["signal"]["revision_id"],
                    "action": action,
                    "profile_revision": version,
                    "idempotency_key": str(uuid4()),
                    **kwargs,
                },
            )
        )

    call("migrate", 0)
    call("probe", 1)
    first = call("queue", 2, selected=[2], force=True)
    second = call("queue", 2, selected=[1])

    def pause(lines, topics):
        assert call("run", 2, job_id=second["id"])["state"] == "queued"
        assert call("cancel", 2, job_id=first["id"])["state"] == "cancelling"
        return {(1, "payment")}, {"generation_ms": 4}

    original = rt.adapter.classify
    monkeypatch.setattr(rt.adapter, "classify", pause)
    result = call("run", 2, job_id=first["id"])
    assert result["state"] == "cancelled" and "matches" not in result
    monkeypatch.setattr(rt.adapter, "classify", original)
    assert call("run", 2, job_id=second["id"])["state"] == "complete"


def test_406_revoke_inflight(office, monkeypatch):
    w = office
    host(monkeypatch)
    board = w["send"]("submit")
    path = w["endpoint"] + "/local-runner"

    def call(actor, action, version, **kwargs):
        return w["request"](
            actor,
            "POST",
            path,
            {
                "expected_revision": board["revision"],
                "signal_revision": board["signal"]["revision_id"],
                "action": action,
                "profile_revision": version,
                "idempotency_key": str(uuid4()),
                **kwargs,
            },
        )

    ok(call("admin", "migrate", 0))
    ok(call("admin", "probe", 1))
    queued = ok(call("legal", "queue", 2, selected=[1]))

    def revoke(*_):
        w["grant"]("legal", "legal", "deny")
        return {(1, "payment")}, {"generation_ms": 7}

    monkeypatch.setattr(rt.adapter, "classify", revoke)
    result = call("legal", "run", 2, job_id=queued["id"])
    assert result.status_code in (403, 409) and "matches" not in result.text
