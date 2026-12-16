"""Project stop races, independent store controls and bounded collector restart."""
# ruff: noqa: F811 -- pytest fixtures are imported from the existing commercial test harness.

import multiprocessing
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from test_commercial_business import ctx, opportunity  # noqa: F401
from test_commercial_connectors import policy
from test_commercial_memory import approved, candidate
from test_commercial_memory_config import private_json
from test_commercial_r7_radar import ok
from test_r5_commercial_journey import team  # noqa: F401
from test_r12_radar import cycle, db_factory, due, read
from test_r15_manifest import ENTRY, fixture

from app.db.session import configure_sqlite_connection
from app.services import commercial_connector as gates
from app.services import commercial_connector_health as health
from app.services import commercial_r12_radar as radar
from app.services import commercial_track_subscriptions as tracks
from app.services.commercial_identity import Principal
from app.services.commercial_memory import (
    CommercialMemoryService,
    MemoryBoundaryError,
    MemoryScope,
    MemOSCoreProvider,
)
from app.services.commercial_memory_config import load_memory_runtime


def setup(ctx, transport):
    db, sid, (owner, *_), *_ = ctx
    a, b = (UUID(opportunity(ctx, key=key)[0]["id"]) for key in ("A", "B"))
    runtime = SimpleNamespace(
        bindings=[
            SimpleNamespace(
                space_id=sid,
                project_id=project,
                provider="memos",
                effective_binding_key=str(project),
                enabled=True,
            )
            for project in (a, b)
        ]
    )
    provider = MemOSCoreProvider(transport, str(a), sid, "test", "test", project_id=a)
    scope = MemoryScope(space_id=sid, actor_id=owner.user_id, project_id=a)
    service = CommercialMemoryService(
        providers={"memos": provider}, source_guard=lambda *_: True, provider_guard=lambda *_: True
    )
    gates.save(db, owner, sid, "memos", policy(allowed_actions=["search", "publish", "delete"]))
    return db, sid, owner, scope, service, a, b, runtime


def test_project_stop_before_late_write_and_renewal(ctx):
    calls = []

    def transport(_, path, __):
        calls.append(path)
        if len(calls) == 1:
            raise TimeoutError
        if len(calls) == 3:
            with Session(db.get_bind()) as other:
                assert sorted(
                    x["status"]
                    for x in gates.project_report(other, owner, sid, "memos", a, runtime)["receipts"]
                ) == ["dispatching", "unknown"]
                gates.change_project(other, owner, sid, "memos", command, runtime)
        return {"code": 200, "data": [{"cube_id": "test", "memory_id": "registered-" + str(len(calls))}]}

    db, sid, owner, scope, service, a, b, runtime = setup(ctx, transport)

    def report(project):
        return gates.project_report(db, owner, sid, "memos", project, runtime)

    def publish(memory_id):
        with health.observe(db, scope):
            return service.publish(db, scope=scope, principal=owner, memory_id=memory_id)

    command = gates.ProjectCommand(
        project_id=a,
        permit_revision=1,
        expected_revision=0,
        binding_hash=report(a)["binding_hash"],
        action="stop",
        idempotency_key="halt",
    )
    before = report(b)
    ids = []
    for n in range(3):
        row = approved(
            (db, service, scope, owner, None),
            candidate(
                "stop-" + str(n), destination="memos", audience="project", content="企业验收授权 " + str(n)
            ),
        )
        ids.append(row.id)
        assert publish(row.id).status == ("written" if n == 1 else "unknown")
    assert report(b) == before
    state = report(a)
    assert state["stopped"] and len(state["receipts"]) == 2 and not state["can_resume"]
    assert all(row["status"] == "unknown" for row in state["receipts"])
    assert health.report(db, owner, sid, "memos", a)["valid_writes"] == 1
    for mid in ids:
        with pytest.raises(HTTPException):
            publish(mid)
    result = service.recall(db, scope=scope, principal=owner, query="企业验收授权", use_providers=True)
    assert result.items and result.provider_status["memos"] == "external_query_not_authorized"
    resume = command.model_copy(
        update={"action": "resume", "expected_revision": 1, "idempotency_key": "resume"}
    )
    with pytest.raises(HTTPException):
        gates.change_project(db, owner, sid, "memos", resume, runtime)
    gates.save(
        db,
        owner,
        sid,
        "memos",
        policy(expected_revision=1, idempotency_key="renew", allowed_actions=["search", "publish"]),
    )
    assert report(a)["can_resume"]
    gates.change_project(db, owner, sid, "memos", resume.model_copy(update={"permit_revision": 2}), runtime)
    assert not report(a)["stopped"]
    with pytest.raises(MemoryBoundaryError):
        publish(ids[-1])
    assert len(calls) == 3


def test_only_two_stores_plus_control_clear_a_receipt(ctx, tmp_path):
    def transport(_, path, __):
        if path == "/product/add":
            return {"code": 200, "data": [{"cube_id": "test", "memory_id": "target-" + str(n)}]}
        return {"code": 200, "data": True}

    db, sid, owner, scope, service, a, b, runtime = setup(ctx, transport)
    before = gates.project_report(db, owner, sid, "memos", b, runtime)
    closed = []
    for n in range(3):
        record = approved(
            (db, service, scope, owner, None),
            candidate(
                "case-" + str(n), destination="memos", audience="project", content="项目流程 " + str(n)
            ),
        )
        mid = record.id
        service.publish(db, scope=scope, principal=owner, memory_id=mid)
        service.revoke(db, scope=scope, principal=owner, memory_id=mid, reason="test")
        receipt = service.delete_projection(db, scope=scope, principal=owner, memory_id=mid)
        assert receipt.status == "delete_unknown"
        grant = {
            "memory_id": str(mid),
            "binding_key": receipt.binding_key,
            "operation_key": receipt.operation_key,
            "proof_ref": "pinned",
            "inspected_remote_ids": receipt.remote_ids,
            "confirmed_absent": True,
            "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            "graph_evidence_ref": "graph",
            "graph_absent": True,
            "vector_absent": n != 0,
            "vector_evidence_ref": "vector",
            "control_id": "independent",
            "control_evidence_ref": "control",
            "control_intact": n != 1,
        }

        def install(grant=grant, **changes):
            config = load_memory_runtime(
                private_json(tmp_path, {"reconciliation_grants": [grant | changes]})
            )
            service.reconciliation_guard = config.reconciliation_guard
            runtime.inspection = config.inspection

        def reconcile(mid=mid):
            return service.reconcile(
                db,
                scope=scope,
                principal=owner,
                memory_id=mid,
                reconciliation_ref="pinned",
                confirmed_absent=True,
            )

        if n == 2:
            for changes in (
                {"binding_key": "bad"},
                {"control_id": receipt.remote_ids[0]},
                {"operation_key": "old"},
                {"expires_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat()},
            ):
                install(**changes)
                with pytest.raises(HTTPException):
                    reconcile()
        install()
        assert runtime.inspection(receipt) == {"graph": True, "vector": n != 0, "control": n != 1}
        for i in range(2):
            if n == 2 and i == 0:
                closed.append(reconcile().status)
            else:
                with pytest.raises((HTTPException, MemoryBoundaryError)):
                    reconcile()
    assert closed == ["deleted_control_verified"]
    assert health.report(db, owner, sid, "memos", a)["pending"] == {"delete_unknown": 2}
    assert gates.project_report(db, owner, sid, "memos", b, runtime) == before


def resume_one(url, sid, user_id, barrier, output):
    engine = create_engine(url, connect_args={"check_same_thread": False})
    event.listen(engine, "connect", configure_sqlite_connection)
    factory = sessionmaker(bind=engine)
    seen = []

    def transport(url, *args):
        seen.append(url)
        body = "<html><title>深圳采购意向</title><article>采购标的：知识库软件实施及服务，开展持续技术支撑、集成实施和服务验收。</article></html>"
        return {"url": url, "status": 200, "body": body, "bytes": len(body.encode())}

    tracks.intel.http_read = transport
    barrier.wait(timeout=45)
    result = radar.tick(factory, Principal(UUID(user_id)), UUID(sid))
    output.put((seen, result))
    engine.dispose()


@pytest.mark.parametrize("limit", [1, 2])
def test_two_real_recovery_workers_one_remaining_item(team, monkeypatch, limit):
    req, ids = team
    src, path, tid, urls, requests, _ = fixture(team, monkeypatch, count=limit + 1, max_items=limit)
    root = path.removesuffix("/coverage-periods")
    plan = cycle(req, root, tid, max_rounds=2)
    factory = db_factory()
    with factory() as db:
        gates.save(
            db, Principal(UUID(ids["admin"])), UUID(ids["space"]), "memos", policy(status="disabled")
        )
        url = str(db.get_bind().url)
    ok(req("admin", "POST", plan + "/advance", {"expected_revision": 1, "idempotency_key": "one"}))
    assert read(req, plan)["rounds"][0]["pending_detail"] == 1 and requests == [ENTRY, *urls[:limit]]
    due(src, factory)
    mp = multiprocessing.get_context("spawn")
    queue = mp.Queue()
    barrier = mp.Barrier(2)
    workers = [
        mp.Process(target=resume_one, args=(url, ids["space"], ids["admin"], barrier, queue))
        for _ in range(2)
    ]
    try:
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(70)
            assert worker.exitcode == 0
        logs = [queue.get(timeout=2) for _ in range(2)]
    finally:
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
                worker.join()
        queue.close()
    assert [url for seen, _ in logs for url in seen] == ([urls[-1]] if limit == 1 else [urls[-1], urls[-2]])
    settled = read(req, plan)
    assert len(settled["rounds"]) == 2 and settled["rounds"][-1]["pending_detail"] == 0
    assert settled["rounds"][-1]["new_count"] == 1
    assert settled["status"] == "completed" and settled["reason"] == "drained"
    assert len({job for _, log in logs for job in log["processed"]}) == 1
    with factory() as db:
        assert not gates.allowed(db, UUID(ids["space"]), "memos", "search")


def test_control_routes_reachable_in_team_mode_without_connector(team):
    from test_r5_commercial_journey import sample_opportunity
    req,ids=team
    _,deal=sample_opportunity(team)
    base="/api/commercial/spaces/"+ids["space"]+"/connectors"
    path=base+"/diagnostics?provider=memos&project_id="+deal["id"]
    result=ok(req("admin","GET",path))
    assert result["control"]["binding_hash"] is None
    assert req("editor","GET",path).status_code==403
    assert req("admin","POST",base+"/memos/project-control",{"project_id":deal["id"],"binding_hash":"a"*64,
        "action":"stop","permit_revision":0,"expected_revision":0,"idempotency_key":"halt"}).status_code==409
