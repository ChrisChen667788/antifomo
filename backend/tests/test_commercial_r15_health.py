"""Isolated operations replay with distinct evidence for transport, lookup and adoption."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from test_commercial_memory import approved, candidate, context  # noqa: F401

from app.models.commercial_memory_entities import CommercialConnectorEvent
from app.services import commercial_connector_health as health
from app.services import commercial_r12_radar as radar
from app.services.commercial_identity import Principal
from app.services.commercial_memory import MemOSCoreProvider


def test_independent_clocks_and_source_progress():
    now = datetime.now(UTC)
    earlier = now - timedelta(minutes=4)
    state = {"source_revisions": {"a": 1, "b": 1, "d": 1}, "rounds": [], "pending": 1}
    sources = [
        {"source_id": "a", "status": "succeeded"},
        {
            "source_id": "b",
            "status": "partial",
            "cursor": {"pending": [["opaque-url", "detail"], ["second", "list"]]},
        },
        {"source_id": "d", "status": "failed"},
    ]
    job = SimpleNamespace(
        id=uuid4(),
        status="succeeded",
        updated_at=earlier,
        output_payload={radar.tracks.STAGE: {"sources": sources}},
    )
    state["rounds"].append(radar._run_summary(state, job))
    state["pending"] = 2
    job.updated_at = now
    current = radar._run_summary(state, job)
    job.status = "running"
    job.lease_expires_at = earlier
    rows = current["health"] + radar.health_rows({"source_revisions": {"c": 1}}, {}, [], job, at=now)
    assert {r["source_id"]: r["state"] for r in rows} == {
        "a": "no_match",
        "b": "backlog",
        "c": "stalled",
        "d": "source_failure",
    }
    assert (
        rows[1]["pending"] == 2
        and rows[1]["oldest_pending_at"] == rows[1]["last_progress_at"] == earlier.isoformat()
    )
    assert not current["clear"] and "opaque-url" not in json.dumps(current)


def test_external_denominator_is_independent_of_top_answer_and_adoption(context):
    db, service, scope, owner, users = context
    calls = []
    mode = None

    def transport(method, path, payload):
        calls.append(path)
        if path == "/product/add":
            return {
                "code": 200,
                "data": [{"cube_id": "private-cube", "memory_id": remote}] if remote else [],
            }
        if remote == "503":
            raise RuntimeError("503 private-query")
        if remote == "timeout":
            raise TimeoutError("secret")
        return {
            "code": 200,
            "data": {
                "text_mem": [
                    {
                        "cube_id": "other" if remote == "wrong_cube" else "private-cube",
                        "memories": [{"id": remote, "memory": "secret"}],
                    }
                ],
                "diagnostics": {"mode_verified": mode is not None, "actual_mode": mode or "hybrid"},
            },
        }

    service.providers = {
        "memos": MemOSCoreProvider(
            transport, "private-binding", scope.space_id, "private-cube", "private-user"
        )
    }

    def write(key):
        record = approved(
            context,
            candidate(key, content=f"企业 AI 项目核实证据 {key}", audience="project", destination="memos"),
        )
        with health.observe(db, scope):
            receipt = service.publish(db, scope=scope, principal=owner, memory_id=record.id)
        return record.id, receipt.status

    remote = None
    assert write("empty")[1] == "unknown"

    def report():
        return health.report(db, owner, scope.space_id, "memos")

    assert report()["valid_writes"] == 0 and report()["pending"] == {"unknown": 1}
    remote = "wrong"
    write(remote)
    remote = "correct"
    right = write(remote)[0]

    def search():
        with health.observe(db, scope, expected=right):
            service.recall(
                db, scope=scope, principal=owner, query="企业 AI 项目 private-query", use_providers=True
            )

    for remote in ("503", "timeout", "wrong_cube", "unregistered", "wrong", "correct"):
        search()
    data = report()
    assert (
        data["explicit"],
        data["registered"],
        data["assessed"],
        data["top_correct"],
        data["confirmed_tasks"],
    ) == (6, 2, 2, 1, 0)
    assert (data["transport_ok"], data["timeouts"], data["fallback"]) == (4, 1, 4)
    assert data["reasons"]["wrong_cube"] == 1 and data["valid_writes"] == 2
    for mode in ("hybrid_degraded", "empty_vector", None):
        search()
        assert report()["latest"]["actual_mode"] == (mode or "unknown")
    n = len(calls)
    assert report() == report()
    assert len(calls) == n
    service.providers = {}
    with health.observe(db, scope, local=True):
        service.recall(db, scope=scope, principal=owner, query="企业 AI 项目核实证据")
    assert report()["local_total"] == 1 and len(calls) == n
    serialized = json.dumps(
        [report(), [r.metrics for r in db.scalars(select(CommercialConnectorEvent))]], ensure_ascii=False
    )
    assert not any(token in serialized for token in ("private", "secret", "企业", "unregistered"))
    with pytest.raises(HTTPException):
        health.report(db, Principal(users["viewer"]), scope.space_id, "memos")
