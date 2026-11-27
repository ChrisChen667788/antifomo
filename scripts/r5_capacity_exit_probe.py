"""Exercise workspace exit while a real stage holds a reserved local tool call."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event


def probe(frozen, folder):
    sys.path[:0] = [str(frozen / "scripts"), str(frozen / "backend")]
    os.environ.update(
        DATABASE_URL="sqlite:///" + str(folder / "runtime.sqlite"),
        WECHAT_AGENT_AUTO_START="false",
        LLM_PROVIDER="mock",
        STRATEGY_LLM_PROVIDER="mock",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
    )
    from r5_capacity_trial import prepare_db, stable_id
    from sqlalchemy import select
    from app.api.commercial_pilot import Exit
    from app.models.commercial_runtime import CommercialRun, CommercialToolCall
    from app.schemas.commercial_runtime import CommercialRunCreate, CommercialToolReconcile
    from app.services import commercial_pilot as pilot, commercial_runtime as runtime
    from app.services.commercial_identity import Principal

    manifest_path = frozen / "frozen-manifest.json"
    pinned = json.loads(manifest_path.read_text())["files"]
    origin = {}
    for module in (pilot, runtime):
        path = Path(module.__file__).resolve()
        key = str(path.relative_to(frozen))
        digest = sha256(path.read_bytes()).hexdigest()
        assert digest == pinned[key]
        origin[key] = digest
    factory = prepare_db(folder)
    a = Principal(stable_id("owner-a"))
    b = Principal(stable_id("owner-b"))

    def enqueue(actor, team, key):
        body = CommercialRunCreate(
            space_id=stable_id(team),
            workflow_key="capacity.exit",
            stages=[{"key": "read", "version": "1"}],
            idempotency_key=key,
            budget_minor_units=5,
        )
        with factory() as db:
            return runtime.create_run(db, principal=actor, request=body).id

    ongoing = enqueue(a, "a", "active")
    queued = enqueue(a, "a", "waiting")
    reserved, release = Event(), Event()
    callbacks = []

    def read_local():
        callbacks.append("entered")
        reserved.set()
        if not release.wait(10):
            raise RuntimeError("The isolation control did not complete")
        return {"count": 1}

    def stage(ctx, _state):
        return ctx.call_tool(
            "test-local-counter",
            idempotency_key="once",
            input_payload={},
            cost_ceiling=5,
            actual_cost=2,
            call=read_local,
        )

    with ThreadPoolExecutor(max_workers=1) as pool:
        worker = pool.submit(
            runtime.execute_run,
            factory,
            run_id=ongoing,
            worker_id="before-exit",
            registry={"read": runtime.StageDefinition("1", stage)},
        )
        try:
            assert reserved.wait(10)
            with factory() as db:
                call = db.scalar(select(CommercialToolCall).where(CommercialToolCall.run_id == ongoing))
                assert call.status == "reserved"
                call_id = call.id
                exit_record = pilot.exit_space(
                    db,
                    a,
                    stable_id("a"),
                    Exit(
                        reason="Local isolated exit drill",
                        reconciliation_owner_id=a.user_id,
                        idempotency_key="close",
                    ),
                )
                assert {"kind": "tool", "run_id": str(ongoing), "id": str(call_id)} in exit_record["data"][
                    "unresolved"
                ]
                assert db.get(CommercialRun, queued, populate_existing=True).status == "cancelled"
                assert db.get(CommercialToolCall, call_id, populate_existing=True).status == "unknown"
            try:
                enqueue(a, "a", "after-exit")
                raise AssertionError("Exited workspace accepted a new job")
            except runtime.RuntimeFailure as err:
                assert err.code == "workspace_scheduling_stopped"
            other = enqueue(b, "b", "unrelated")
            other_output = runtime.execute_run(
                factory,
                run_id=other,
                worker_id="unrelated",
                registry={
                    "read": runtime.StageDefinition("1", lambda _ctx, _state: {"control": "completed"})
                },
            )
            assert other_output["read"]["control"] == "completed"
        finally:
            release.set()
        try:
            worker.result(timeout=10)
            raise AssertionError("Worker from the exited workspace accepted a late result")
        except runtime.LeaseLost:
            pass
    with factory() as db:
        assert not db.get(CommercialRun, ongoing).output_payload
        resolved = runtime.reconcile_tool(
            db,
            principal=a,
            run_id=ongoing,
            request=CommercialToolReconcile(
                tool_call_id=call_id,
                resolution="succeeded",
                actual_cost=2,
                evidence_ref="local callback control",
                note="Synthetic minor units; no external provider",
            ),
        )
        assert (
            resolved.status == "cancelled"
            and resolved.reserved_minor_units == 0
            and resolved.spent_minor_units == 2
        )
        assert runtime.claim_run(factory, run_id=ongoing, worker_id="retry") is None
    assert len(callbacks) == 1
    return {
        "status": "passed",
        "measured_at": datetime.now(UTC).isoformat(),
        "release": "2.21",
        "frozen_manifest_sha256": sha256(manifest_path.read_bytes()).hexdigest(),
        "source_sha256": origin,
        "scope": "isolated SQLite, genuine concurrent local worker and mock read callback",
        "queued_before_exit": "cancelled",
        "reserved_during_exit": "unknown",
        "late_worker_result": "fenced",
        "new_job_in_exited_space": "rejected",
        "other_workspace_while_callback_waited": "succeeded",
        "after_reconciliation": "cancelled",
        "automatic_requeue": False,
        "local_callback_invocations": len(callbacks),
        "synthetic_booked_minor_units": 2,
        "remaining_reservation": 0,
        "provider_charges": 0,
        "wechat_tested": False,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("frozen", type=Path)
    p.add_argument("--receipt", type=Path, required=True)
    args = p.parse_args()
    with TemporaryDirectory(prefix="af-exit-guard-") as tmp:
        result = probe(args.frozen.resolve(), Path(tmp))
    args.receipt.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print("Verified workspace exit, late-stage fencing, independent progress and reconciliation.")
