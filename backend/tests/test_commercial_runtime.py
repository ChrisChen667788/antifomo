"""Isolated, synthetic runtime tests: no real DB, model, or external request."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from pathlib import Path
import subprocess
import sys
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select, update
from sqlalchemy.orm import sessionmaker

from app import models  # noqa: F401
from app.api.commercial_runs import router
from app.db.base import Base
from app.db.session import get_db
from app.models.commercial_identity import CommercialCredential
from app.models.commercial_runtime import CommercialGraphCheckpoint, CommercialGraphWrite, CommercialRun, CommercialStageCheckpoint, CommercialToolCall
from app.models.decision_studio_entities import KnowledgeSpace, KnowledgeSpaceMembership
from app.models.entities import User
from app.models.task_envelope_entities import TaskApproval, TaskEnvelope, TaskReceipt
from app.schemas.commercial_runtime import CommercialRunCreate, CommercialToolReconcile
from app.services.commercial_identity import Principal, current_principal
from app.services import commercial_runtime as runtime


@pytest.fixture
def context(tmp_path):
    url = f"sqlite:///{tmp_path / 'runtime.sqlite'}"
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 20})
    @event.listens_for(engine, "connect")
    def sqlite_pragmas(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        owner, editor, viewer, stranger = [User(id=uuid4(), name=n) for n in ["owner", "editor", "viewer", "stranger"]]
        db.add_all([owner, editor, viewer, stranger])
        db.flush()
        db.add_all([CommercialCredential(user_id=u.id, username=u.name, password_hash="synthetic-unused", is_active=True) for u in [owner, editor, viewer, stranger]])
        space = KnowledgeSpace(id=uuid4(), owner_user_id=owner.id, name="Synthetic runtime", status="active")
        db.add(space)
        db.flush()
        db.add_all([KnowledgeSpaceMembership(space_id=space.id, member_id=str(editor.id), role="editor"),
                    KnowledgeSpaceMembership(space_id=space.id, member_id=str(viewer.id), role="viewer")])
        db.commit()
        yield {"factory": factory, "url": url, "space": space.id,
               "owner": Principal(owner.id), "editor": Principal(editor.id),
               "viewer": Principal(viewer.id), "stranger": Principal(stranger.id), "tmp": tmp_path}
    engine.dispose()


def request(context, **kwargs):
    return CommercialRunCreate(space_id=context["space"], workflow_key="synthetic", stages=[{"key": "first", "version": "1"}, {"key": "second", "version": "1"}], input_payload={"value": 3}, idempotency_key="run-1", **kwargs)


def make_run(context, payload=None, actor="owner"):
    with context["factory"]() as db:
        return runtime.create_run(db, principal=context[actor], request=payload or request(context)).id


def expire(context, run_id):
    with context["factory"]() as db:
        db.execute(update(CommercialRun).where(CommercialRun.id == run_id).values(lease_expires_at=runtime.utcnow() - timedelta(seconds=1)))
        db.commit()


def simple_registry():
    return {"first": runtime.StageDefinition("1", lambda ctx, data: {"value": data["request"]["value"] + 1}),
            "second": runtime.StageDefinition("1", lambda ctx, data: {"value": data["outputs"]["first"]["value"] * 2})}


def test_real_langgraph_persists_checkpoints_and_governing_envelope(context):
    run_id = make_run(context)
    output = runtime.execute_run(context["factory"], run_id=run_id, worker_id="worker-a", registry=simple_registry())
    assert output == {"first": {"value": 4}, "second": {"value": 8}}
    with context["factory"]() as db:
        run = db.get(CommercialRun, run_id)
        envelope = db.get(TaskEnvelope, run.task_envelope_id)
        assert run.status == envelope.state == "succeeded"
        assert run.revision == 2 and run.output_digest == runtime.digest(output)
        assert db.scalar(select(func.count()).select_from(CommercialGraphCheckpoint)) >= 4
        assert db.scalar(select(func.count()).select_from(CommercialGraphWrite)) >= 2
        assert db.scalar(select(func.count()).select_from(CommercialStageCheckpoint)) == 2
        assert db.scalar(select(func.count()).select_from(TaskApproval)) == 0
        receipts = db.scalars(select(TaskReceipt).where(TaskReceipt.envelope_id == envelope.task_id).order_by(TaskReceipt.sequence)).all()
        assert [r.sequence for r in receipts] == list(range(1, len(receipts) + 1))
        assert any(r.event_type == "runtime_read_policy_authorized" and r.payload["human_approval"] is False for r in receipts)
        assert runtime.serialize_run(db, run)["review"]["status"] == "managed_by_review_binding"


def test_idempotency_conflicting_content_and_concurrent_creation(context):
    def create(_):
        return make_run(context)
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(create, range(2)))
    assert ids[0] == ids[1]
    with context["factory"]() as db:
        assert db.scalar(select(func.count()).select_from(TaskEnvelope)) == 1
        changed = request(context).model_copy(update={"input_payload": {"value": 4}})
        with pytest.raises(runtime.RuntimeFailure, match="idempotency_conflict"):
            runtime.create_run(db, principal=context["owner"], request=changed)


def test_double_worker_claim_and_old_fence_cannot_publish(context):
    run_id = make_run(context)
    def claim(worker):
        return runtime.claim_run(context["factory"], run_id=run_id, worker_id=worker)
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(claim, ["worker-a", "worker-b"]))
    assert sum(c is not None for c in claims) == 1
    old = next(c for c in claims if c)
    expire(context, run_id)
    new = claim("worker-c")
    assert new.fence == old.fence + 1
    with pytest.raises(runtime.LeaseLost):
        runtime.heartbeat(context["factory"], old)
    saver = runtime.SqlStageGraphSaver(context["factory"], old)
    with pytest.raises(runtime.LeaseLost):
        saver.put({"configurable": {"thread_id": saver.thread_id}}, {"id": "stale"}, {}, {})
    with pytest.raises(runtime.LeaseLost):
        runtime.StageContext(context["factory"], old, "first").call_tool("test", idempotency_key="stale", input_payload={}, call=lambda: pytest.fail("stale worker executed"))


def test_actual_process_death_and_restart_reuses_committed_stage(context):
    run_id = make_run(context)
    marker = context["tmp"] / "first-stage-count"
    script = '''
import os, sys
from pathlib import Path
from uuid import UUID
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.services.commercial_runtime import StageDefinition, execute_run
factory = sessionmaker(create_engine(sys.argv[1], connect_args={"timeout": 20}), expire_on_commit=False)
marker = Path(sys.argv[3])
def first(ctx, data):
    marker.write_text(marker.read_text() + "x" if marker.exists() else "x")
    return {"value": 4}
def second(ctx, data):
    if sys.argv[4] == "kill":
        os._exit(73)
    return {"value": data["outputs"]["first"]["value"] * 2}
execute_run(factory, run_id=UUID(sys.argv[2]), worker_id=sys.argv[4], registry={"first": StageDefinition("1", first), "second": StageDefinition("1", second)})
'''
    env = {**os.environ, "DATABASE_URL": context["url"], "PYTHONPATH": str(Path(__file__).resolve().parents[1]), "LANGCHAIN_TRACING_V2": "false", "LANGSMITH_TRACING": "false"}
    first = subprocess.run([sys.executable, "-c", script, context["url"], str(run_id), str(marker), "kill"], env=env, capture_output=True, text=True, timeout=25)
    assert first.returncode == 73, first.stderr
    assert marker.read_text() == "x"
    expire(context, run_id)
    restarted = subprocess.run([sys.executable, "-c", script, context["url"], str(run_id), str(marker), "restart"], env=env, capture_output=True, text=True, timeout=25)
    assert restarted.returncode == 0, restarted.stderr
    assert marker.read_text() == "x"
    with context["factory"]() as db:
        run = db.get(CommercialRun, run_id)
        assert run.status == "succeeded" and run.fence == 2
        assert db.scalar(select(func.count(func.distinct(CommercialGraphCheckpoint.fence)))) == 2


def test_tool_receipt_replay_and_budget_reserved_before_call(context):
    run_id = make_run(context, request(context, budget_minor_units=5, max_tool_calls=1))
    lease = runtime.claim_run(context["factory"], run_id=run_id, worker_id="worker")
    ctx = runtime.StageContext(context["factory"], lease, "first")
    called = []
    def tool():
        with context["factory"]() as db:
            run = db.get(CommercialRun, run_id)
            assert run.reserved_minor_units == 5 and run.tool_calls_used == 1
        called.append(True)
        return {"source": "synthetic"}
    assert ctx.call_tool("fixture", idempotency_key="one", input_payload={}, call=tool, cost_ceiling=5, actual_cost=3) == {"source": "synthetic"}
    assert ctx.call_tool("fixture", idempotency_key="one", input_payload={}, call=lambda: pytest.fail("replayed call"), cost_ceiling=5, actual_cost=3) == {"source": "synthetic"}
    with pytest.raises(runtime.RuntimeFailure, match="tool_budget_exceeded"):
        ctx.call_tool("fixture", idempotency_key="two", input_payload={}, call=lambda: pytest.fail("budget bypass"), cost_ceiling=1)
    with pytest.raises(runtime.RuntimeFailure, match="external_write_not_supported"):
        ctx.call_tool("fixture", idempotency_key="write", input_payload={}, call=lambda: pytest.fail("write"), effect="write")
    assert len(called) == 1
    with context["factory"]() as db:
        run = db.get(CommercialRun, run_id)
        assert (run.spent_minor_units, run.reserved_minor_units, run.tool_calls_used) == (3, 0, 1)


def test_unknown_call_requires_owner_reconciliation_and_no_repeat(context):
    run_id = make_run(context, request(context, budget_minor_units=5))
    called = []
    def lost():
        called.append(True)
        raise TimeoutError("secret provider response must not persist")
    def first(ctx, data):
        return ctx.call_tool("fixture", idempotency_key="query", input_payload={}, call=lost, cost_ceiling=5)
    registry = {**simple_registry(), "first": runtime.StageDefinition("1", first)}
    with pytest.raises(runtime.ToolOutcomeUnknown):
        runtime.execute_run(context["factory"], run_id=run_id, worker_id="a", registry=registry)
    with context["factory"]() as db:
        run = db.get(CommercialRun, run_id)
        call = db.scalar(select(CommercialToolCall))
        assert run.status == "reconcile_required" and run.reserved_minor_units == 5
        assert "secret" not in call.error_code
        resolution = CommercialToolReconcile(tool_call_id=call.id, resolution="succeeded", output_payload={"value": 4}, actual_cost=2, evidence_ref="fixture-receipt-1", note="Checked synthetic provider receipt")
        with pytest.raises(HTTPException):
            runtime.reconcile_tool(db, principal=context["editor"], run_id=run_id, request=resolution)
        run = runtime.reconcile_tool(db, principal=context["owner"], run_id=run_id, request=resolution)
        assert run.status == "queued" and run.reserved_minor_units == 0 and run.spent_minor_units == 2
    assert runtime.execute_run(context["factory"], run_id=run_id, worker_id="b", registry=registry)["second"] == {"value": 8}
    assert len(called) == 1


def test_worker_loss_with_reserved_call_requires_reconcile(context):
    run_id = make_run(context, request(context, budget_minor_units=4))
    lease = runtime.claim_run(context["factory"], run_id=run_id, worker_id="a")
    def crash():
        raise SystemExit(99)
    with pytest.raises(SystemExit):
        runtime.StageContext(context["factory"], lease, "first").call_tool("fixture", idempotency_key="query", input_payload={}, call=crash, cost_ceiling=4)
    expire(context, run_id)
    with pytest.raises(runtime.ToolOutcomeUnknown):
        runtime.claim_run(context["factory"], run_id=run_id, worker_id="b")
    with context["factory"]() as db:
        assert db.scalar(select(CommercialToolCall.status)) == "unknown"
        assert db.get(CommercialRun, run_id).reserved_minor_units == 4


def test_cancel_fences_worker_and_cannot_be_revived(context):
    run_id = make_run(context)
    def cancel_inside(ctx, data):
        with context["factory"]() as db:
            runtime.cancel_run(db, principal=context["owner"], run_id=run_id, reason="User stopped")
        with pytest.raises(runtime.LeaseLost):
            ctx.call_tool("fixture", idempotency_key="no", input_payload={}, call=lambda: pytest.fail("cancel bypass"))
        return {"value": 4}
    with pytest.raises(runtime.LeaseLost):
        runtime.execute_run(context["factory"], run_id=run_id, worker_id="a", registry={**simple_registry(), "first": runtime.StageDefinition("1", cancel_inside)})
    with context["factory"]() as db:
        run = db.get(CommercialRun, run_id)
        assert run.status == "cancelled" and not run.output_digest
        assert db.get(TaskEnvelope, run.task_envelope_id).state == "cancelled"


def test_live_acl_revocation_and_deadline_stop_next_stage(context):
    run_id = make_run(context, actor="editor")
    def revoke(ctx, data):
        with context["factory"]() as db:
            member = db.scalar(select(KnowledgeSpaceMembership).where(KnowledgeSpaceMembership.member_id == str(context["editor"].user_id)))
            db.delete(member)
            db.commit()
        return {"value": 4}
    with pytest.raises(runtime.RuntimeFailure, match="runtime_access_revoked"):
        runtime.execute_run(context["factory"], run_id=run_id, worker_id="a", registry={**simple_registry(), "first": runtime.StageDefinition("1", revoke)})
    with context["factory"]() as db:
        assert db.get(CommercialRun, run_id).status == "failed"
    second_id = make_run(context, request(context).model_copy(update={"idempotency_key": "deadline"}))
    with context["factory"]() as db:
        row = db.get(TaskEnvelope, db.get(CommercialRun, second_id).task_envelope_id)
        row.created_at = runtime.utcnow() - timedelta(days=2)
        db.commit()
    with pytest.raises(runtime.RuntimeFailure, match="runtime_deadline_exceeded"):
        runtime.execute_run(context["factory"], run_id=second_id, worker_id="a", registry=simple_registry())


def test_version_mismatch_and_non_json_payload_fail_closed(context):
    with context["factory"]() as db:
        with pytest.raises(runtime.RuntimeFailure, match="checkpoint_requires_finite_json"):
            runtime.create_run(db, principal=context["owner"], request=request(context).model_copy(update={"input_payload": {"value": float("nan")}}))
    run_id = make_run(context)
    with pytest.raises(runtime.RuntimeFailure, match="unregistered_stage_version"):
        runtime.execute_run(context["factory"], run_id=run_id, worker_id="a", registry={"first": runtime.StageDefinition("2", lambda c, d: {})})


def test_cancelled_inflight_tool_can_be_accounted_without_revival(context):
    run_id = make_run(context, request(context, budget_minor_units=5))
    lease = runtime.claim_run(context["factory"], run_id=run_id, worker_id="a")
    def cancelled_call():
        with context["factory"]() as db:
            runtime.cancel_run(db, principal=context["owner"], run_id=run_id, reason="Stop while provider works")
        return {"value": 4}
    with pytest.raises(runtime.LeaseLost):
        runtime.StageContext(context["factory"], lease, "first").call_tool("fixture", idempotency_key="query", input_payload={}, call=cancelled_call, cost_ceiling=5)
    with context["factory"]() as db:
        call = db.scalar(select(CommercialToolCall))
        assert call.status == "unknown"
        row = runtime.reconcile_tool(db, principal=context["owner"], run_id=run_id,
            request=CommercialToolReconcile(tool_call_id=call.id, resolution="succeeded", output_payload={"value": 4}, actual_cost=2, evidence_ref="fixture-cancelled-receipt", note="Accounting only"))
        assert row.status == "cancelled" and row.reserved_minor_units == 0 and row.spent_minor_units == 2
        assert db.get(TaskEnvelope, row.task_envelope_id).state == "cancelled"
    assert runtime.claim_run(context["factory"], run_id=run_id, worker_id="b") is None


@pytest.mark.parametrize("tamper_schema", [False, True])
def test_stage_result_tamper_and_frozen_run_tamper_are_rejected(context, tamper_schema):
    run_id = make_run(context)
    lease = runtime.claim_run(context["factory"], run_id=run_id, worker_id="a")
    runtime._run_stage(context["factory"], lease, "first", simple_registry()["first"], {"request": {"value": 3}, "outputs": {}})
    with context["factory"]() as db:
        row = db.scalar(select(CommercialStageCheckpoint))
        if tamper_schema:
            row.schema_version = 999
        else:
            row.output_payload = {"value": 900}
        db.commit()
    expire(context, run_id)
    with pytest.raises(runtime.RuntimeFailure, match="stage_contract_changed_create_new_run" if tamper_schema else "checkpoint_integrity_failed"):
        runtime.execute_run(context["factory"], run_id=run_id, worker_id="b", registry=simple_registry())
    another = make_run(context, request(context).model_copy(update={"idempotency_key": "tamper"}))
    with context["factory"]() as db:
        db.get(CommercialRun, another).budget_minor_units = 100
        db.commit()
    with pytest.raises(runtime.RuntimeFailure, match="runtime_contract_integrity_failed"):
        runtime.claim_run(context["factory"], run_id=another, worker_id="c")


def test_api_identity_space_boundary_and_cancel_contract(context):
    app = FastAPI()
    app.include_router(router)
    def db_override():
        with context["factory"]() as db:
            yield db
    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_principal] = lambda: context["owner"]
    with TestClient(app) as client:
        response = client.post("/api/commercial/runs", json=request(context).model_dump(mode="json"))
        assert response.status_code == 201, response.text
        row = response.json()
        assert row["actor_id"] == str(context["owner"].user_id)
        assert len(client.get("/api/commercial/runs", params={"space_id": str(context["space"])}).json()) == 1
        app.dependency_overrides[current_principal] = lambda: context["stranger"]
        assert client.get(f"/api/commercial/runs/{row['id']}").status_code == 403
        app.dependency_overrides[current_principal] = lambda: context["viewer"]
        assert client.get(f"/api/commercial/runs/{row['id']}").status_code == 200
        assert client.post(f"/api/commercial/runs/{row['id']}/cancel", json={"reason": "stop"}).status_code == 403
        app.dependency_overrides[current_principal] = lambda: context["owner"]
        assert client.post(f"/api/commercial/runs/{row['id']}/cancel", json={"reason": "stop"}).json()["status"] == "cancelled"
        assert client.post("/api/commercial/runs", json={**request(context).model_dump(mode="json"), "actor_id": str(context["stranger"].user_id)}).status_code == 422
