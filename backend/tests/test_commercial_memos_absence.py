"""Deletion acknowledgements and independent store evidence use distinct trust boundaries."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.commercial_memory import router as memory_router
from app.api.commercial_pilot import router as pilot_router
from app.db.session import get_db
from app.models.commercial_memory_entities import CommercialMemoryReceipt
from app.services.commercial_identity import current_principal
from app.services.commercial_memory_config import load_memory_runtime
from app.services.commercial_memory_bridge import submit_memory_review
from app.services.commercial_pilot import EXIT, exit_with_current_memory
from app.services.commercial_workspace_archive import process_record
from test_commercial_memory_bridge import accept_review, candidate, ctx, fake_http, settings


@pytest.mark.parametrize("legacy", ["current", "old_with_reference", "old_unknown_write_without_ids"])
def test_ack_and_old_receipts_require_independent_store_evidence(ctx, fake_http, tmp_path, legacy):
    engine, runtime, scope, owner, _, _ = ctx
    url, upstream = fake_http
    binding = settings(scope, url, provider="memos", owner_user_id=None, binding_key="absence",
                       cube_id="isolated-cube", remote_user_id="isolated-account")
    runtime = replace(runtime, bindings=(binding,))
    service = runtime.service(scope)
    with Session(engine) as db:
        record = service.propose(db, scope=scope, principal=owner, request=candidate(destination="memos", audience="project"))
        review = submit_memory_review(db, service, scope, owner, record.id)
        accept_review(db, review, owner)
        service.approve(db, scope=scope, principal=owner, memory_id=record.id,
                        expected_digest=record.content_digest, expected_revision=1, review_ref=review["id"])
        receipt = service.publish(db, scope=scope, principal=owner, memory_id=record.id)
        memory = str(record.id)
        receipt_id = receipt.id
        grant = {
            "memory_id": memory, "binding_key": receipt.binding_key,
            "operation_key": receipt.operation_key, "confirmed_absent": True,
            "proof_ref": "synthetic-independent-checks", "inspected_remote_ids": receipt.remote_ids,
            "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        }
    app = FastAPI()
    app.include_router(memory_router)
    app.include_router(pilot_router)
    app.state.commercial_memory_runtime = runtime

    def session():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db] = session
    app.dependency_overrides[current_principal] = lambda: owner
    base = f"/api/commercial/spaces/{scope.space_id}"
    mem = base + "/memories/" + memory
    proof = {"reconciliation_ref": grant["proof_ref"], "confirmed_absent": True}

    def install(**entries):
        cfg = tmp_path / "server.json"
        cfg.write_text(json.dumps({"reconciliation_grants": [{**grant, **entries}]}))
        cfg.chmod(0o600)
        loaded = load_memory_runtime(cfg)
        app.state.commercial_memory_runtime = replace(runtime, reconciliation_guard=loaded.reconciliation_guard)

    with TestClient(app) as api:
        assert api.post(mem + "/revoke", json={"reason": "独立测试撤回"}).is_success
        if legacy != "old_unknown_write_without_ids":
            ack = api.post(mem + "/delete-projection").json()
            assert ack["status"] == "delete_unknown" and not ack["cross_store_absence_verified"]
        if legacy != "current":
            with Session(engine) as db:
                old = db.get(CommercialMemoryReceipt, receipt_id)
                old.status, old.last_error_code = "deleted", None
                old.reconciler_user_id, old.reconciliation_ref = owner.user_id, "historical-ambiguous-log"
                if legacy == "old_unknown_write_without_ids":
                    old.remote_ids = []
                    grant["inspected_remote_ids"] = []
                db.commit()
        assert api.get(mem).status_code in (403, 404)
        out = api.get(mem + "/receipt").json()
        assert out["status"] == "delete_unknown" and not out["cross_store_absence_verified"]
        assert api.post(mem + "/delete-projection").status_code == 409
        assert api.post(mem + "/reconcile", json={"reconciliation_ref": "synthetic", "remote_ids": ["unrelated"]}).status_code == 409
        assert api.post(mem + "/reconcile", json=proof).status_code == 403
        listed = api.get(base + "/memories/revoked-projections").json()["items"]
        assert listed[0]["memory_id"] == memory and listed[0]["status"] == "delete_unknown"
        assert not {"content", "source_refs", "binding_key", "operation_key", "remote_ids"} & set(listed[0])
        # A past exit snapshot could have omitted this row, even before this software existed.
        with Session(engine) as db:
            old_exit = exit_with_current_memory(db, scope.space_id, {"data": {"unresolved": []}})
            assert old_exit["data"]["unresolved"][0]["memory_id"] == memory
            exported = process_record(db, owner, scope.space_id, SimpleNamespace(kind=EXIT),
                                      {"data": {"unresolved": []}})
            assert exported["data"]["unresolved"] == old_exit["data"]["unresolved"]
        actual_exit = api.post(base + "/pilot/exit", json={
            "reason": "隔离退出演练", "reconciliation_owner_id": str(owner.user_id), "idempotency_key": "exit",
        })
        assert actual_exit.is_success, actual_exit.text
        assert actual_exit.json()["data"]["unresolved"][0]["memory_id"] == memory
        install()  # Legacy search-only confirmation does not attest either store.
        assert api.post(mem + "/reconcile", json=proof).status_code == 403
        install(graph_evidence_ref="graph-inspection")
        assert api.post(mem + "/reconcile", json=proof).status_code == 403
        install(graph_evidence_ref="graph-inspection", vector_evidence_ref="vector-inspection", inspected_remote_ids=["wrong"])
        assert api.post(mem + "/reconcile", json=proof).status_code == 403
        install(graph_evidence_ref="graph-inspection", vector_evidence_ref="vector-inspection")
        assert api.post(mem + "/reconcile", json=proof).status_code == 403
        install(graph_evidence_ref="graph-inspection", vector_evidence_ref="vector-inspection",
                graph_absent=True, vector_absent=True, control_evidence_ref="control-inspection",
                control_id="independent-object", control_intact=True)
        done = api.post(mem + "/reconcile", json=proof)
        assert done.is_success, done.text
        assert done.json()["status"] == ("cancelled" if legacy == "old_unknown_write_without_ids" else "deleted")
        assert done.json()["cross_store_absence_verified"] == (legacy != "old_unknown_write_without_ids")
        assert api.get(base + "/pilot").json()["exit"]["data"]["unresolved"] == []
        assert api.get(base + "/pilot").json()["exit"]["data"]["unresolved_at_exit"][0]["memory_id"] == memory
        actual_deletes = [c for c in upstream["calls"] if c[1] == "/product/delete_memory"]
        assert len(actual_deletes) == (0 if legacy == "old_unknown_write_without_ids" else 1)
        if actual_deletes:
            assert actual_deletes[0][2]["memory_ids"] == grant["inspected_remote_ids"]
