"""Private worker for run.py. Exercises HTTP endpoints in the supplied independent team deployment."""

import json
import math
import os
import socket
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median
from time import perf_counter, sleep
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import uvicorn
from app.db.session import engine
from app.main import app
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_service_cases as cases
from app.services.commercial_identity import bootstrap_identity
from app.services.commercial_runtime import digest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session
from test_commercial_service_cases import service_basis

# This worker only accepts an instance and database explicitly created by run.py.
if sys.flags.optimize:
    raise RuntimeError("Assertions must be enabled for this test")
REPORT = Path(os.environ["AF_BENCH_SCRATCH"])
TOTAL = 120
PAGE_SIZE = int(os.environ["AF_BENCH_PAGE_SIZE"]) or None
deals, revision_count = map(int, sys.argv[1:3])
mode = sys.argv[3]
password = os.environ["AF_BENCH_PASSWORD"]
checkpoint = REPORT / f"recovery-input-{deals}x{revision_count}.json"
with Session(engine) as db:
    endpoint = db.execute(
        text(
            "select inet_server_addr()::text, current_database(), current_setting('data_directory'), pg_is_in_recovery(), current_setting('server_version')"
        )
    ).one()
    assert endpoint[0].split("/")[0] == "127.0.0.1"
    assert endpoint[1] == os.environ["AF_BENCH_DATABASE"]
    assert Path(endpoint[2]).resolve() == Path(os.environ["AF_BENCH_DATA"]).resolve()
    assert endpoint[3] is False
    version = endpoint[4]
    if mode == "measure":
        admin, space = bootstrap_identity(
            db,
            username="r5.admin",
            password=password,
            name="合成管理员",
            space_name="合成空间",
        )
        editor, _ = bootstrap_identity(
            db,
            username="r5.editor",
            password=password,
            name="合成方案",
            space_id=space.id,
            role="editor",
            persona="sa",
        )
        ids = {"space": str(space.id), "admin": str(admin.id), "editor": str(editor.id)}
        for i in range(4):
            bootstrap_identity(
                db,
                username=f"r5.reader.{i}",
                password=password,
                name=f"合成服务{i}",
                space_id=space.id,
                role="reviewer",
                persona="service",
            )


def login(client, username):
    r = client.post("/api/commercial/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, (r.status_code, r.text)
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def setup():
    with TestClient(app) as client:
        tokens = {a: login(client, "r5." + a) for a in ("admin", "editor")}

        def request(actor, method, path, body=None):
            return client.request(method, path, json=body, headers=tokens[actor])

        return seed(request), tokens["admin"]


def seed(request):
    group_size = TOTAL // (deals * revision_count)
    sid = UUID(ids["space"])
    submitted = {}
    revocations = []
    scope_counts = Counter()
    anchor = datetime.now(UTC).replace(microsecond=0) - timedelta(days=1)
    for deal_index in range(deals):

        def scoped(actor, method, path, body=None, *, deal_index=deal_index):
            if body:
                body = dict(body)
                if "idempotency_key" in body:
                    body["idempotency_key"] = f"scope-{deal_index}-{body['idempotency_key']}"
                if path == "/api/intelligence/sources":
                    body.update(
                        entry_url=f"https://group-{deal_index}.example",
                        name=f"隔离源 {deal_index}",
                        approved_domains=[f"group-{deal_index}.example"],
                    )
                if path.endswith("/imports"):
                    body["url"] = f"https://group-{deal_index}.example/synthetic"
                    body["title"] += str(deal_index)
                    body["body"] += f"\n合成演练组 {deal_index}"
                if path == "/api/commercial/accounts":
                    body["name"] += str(deal_index)
                if path == "/api/commercial/opportunities":
                    body["title"] += str(deal_index)
            return request(actor, method, path, body)

        with patch(
            "test_commercial_service_cases.create_engine",
            lambda *a, **kw: create_engine(os.environ["DATABASE_URL"]),
        ):
            call, _, path, first, _ = service_basis.__wrapped__((scoped, ids), REPORT)
        deal_path = path.removesuffix("/service-cases")
        delivery_path = deal_path + "/delivery-projects/" + first["delivery_id"]
        baseline = call(
            "admin",
            "GET",
            delivery_path + "/snapshots/" + str(first["delivery_revision"]) + "?purpose=service",
        )
        ref = baseline["items"][0]["source"]
        revocations.append(ref)
        for revision_index in range(revision_count):
            if revision_index:
                saved = call(
                    "admin",
                    "POST",
                    delivery_path + "/freeze",
                    {
                        "expected_revision": first["delivery_revision"],
                        "purpose": "service",
                        "reason": f"合成基线修订 {revision_index}",
                        "idempotency_key": f"freeze-{revision_index}",
                    },
                )
                first = {**first, "delivery_revision": saved["revision"]}
            seed = call(
                "editor",
                "POST",
                path,
                {**first, "idempotency_key": f"seed-{revision_index}"},
            )
            scope_key = (seed["opportunity_id"], first["delivery_revision"])
            submitted[seed["id"]] = (deal_index, scope_key)
            scope_counts[scope_key] += 1
            # The batch deliberately uses timestamp ties to exercise the secondary UUID ordering.
            with Session(engine) as db:
                for j in range(group_size - 1):
                    key = uuid4()
                    data = {
                        **seed["data"],
                        "title": f"合成工单 {deal_index}-{revision_index}-{j}",
                    }
                    db.add(
                        WorkRecord(
                            id=key,
                            space_id=sid,
                            opportunity_id=UUID(seed["opportunity_id"]),
                            kind=cases.KIND,
                            object_key=str(key),
                            revision=1,
                        )
                    )
                    db.flush()
                    db.add(
                        WorkRecordRevision(
                            record_id=key,
                            revision=1,
                            actor_id=UUID(ids["editor"]),
                            request_key=str(key),
                            request_digest=digest(data),
                            data=data,
                            created_at=anchor + timedelta(seconds=j % 3),
                        )
                    )
                    submitted[str(key)] = (deal_index, scope_key)
                    scope_counts[scope_key] += 1
                db.commit()
    assert len(submitted) == TOTAL and len(scope_counts) == deals * revision_count
    assert len({r["entry_id"] for r in revocations}) == deals
    with Session(engine) as db:
        query = (
            select(WorkRecord.id, WorkRecordRevision.created_at)
            .join(WorkRecordRevision, WorkRecordRevision.record_id == WorkRecord.id)
            .where(WorkRecord.space_id == sid, WorkRecord.kind == cases.KIND)
        )
        ordered = [
            str(k)
            for k, t in sorted(
                db.execute(query).all(),
                key=lambda row: (row[1], str(row[0])),
                reverse=True,
            )
        ]
        assert set(ordered) == set(submitted) and len(ordered) == TOTAL
    return submitted, ordered, scope_counts, revocations


if mode == "measure":
    (submitted, ordered, scope_counts, revocations), admin_headers = setup()
elif mode == "restore":
    state = json.loads(checkpoint.read_text())
    ids = {"space": state["space"]}
    retained = state["retained"]
    assert len(retained) == TOTAL - TOTAL // deals
    submitted = {key: (None, tuple(value)) for key, value in state["scopes"].items()}
else:
    raise ValueError("Unknown workload mode")
probes = {}
probe_lock = threading.Lock()
active = ContextVar("probe", default=None)


# Use PostgreSQL itself to record the actual server backend PID once per connection.
# All measured SQL, including authentication, is counted by this request-local observer.
@event.listens_for(engine, "before_cursor_execute")
def sample_db(conn, cursor, statement, parameters, context, executemany):
    row = active.get()
    if row is None:
        return
    pid = conn.info.get("tested_pg_backend")
    if pid is None:
        lookup = conn.connection.driver_connection.cursor()
        try:
            lookup.execute("select pg_backend_pid()")
            pid = lookup.fetchone()[0]
            conn.info["tested_pg_backend"] = pid
        finally:
            lookup.close()
    t = perf_counter()
    if not row["queries"]:
        row["first"] = t
    row["last"] = t
    row["queries"] += 1
    row["pids"].add(pid)


async def measured_app(scope, receive, send):
    key = dict(scope.get("headers", ())).get(b"x-isolated-sample", b"").decode()
    ctx = active.set(probes.get(key))
    try:
        await app(scope, receive, send)
    finally:
        active.reset(ctx)


sock = socket.socket()
sock.bind(("127.0.0.1", 0))
sock.listen(32)
port = sock.getsockname()[1]
server = uvicorn.Server(
    uvicorn.Config(
        measured_app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
        lifespan="on",
    )
)
worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
worker.start()
clients = []
try:
    for _ in range(200):
        if server.started:
            break
        sleep(0.05)
    assert server.started
    clients = [
        httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=120) for _ in range(4)
    ]
    for i, client in enumerate(clients):
        client.headers.update(login(client, f"r5.reader.{i}"))

    def read(i, which, desired, barrier=None):
        key = uuid4().hex
        row = {"pids": set(), "first": 0, "last": 0, "queries": 0}
        with probe_lock:
            probes[key] = row
        if barrier:
            barrier.wait(timeout=20)
        started = perf_counter()
        response = clients[i].get(
            f"/api/commercial/spaces/{ids['space']}/{which}",
            params={"limit": PAGE_SIZE} if which == "service-cases" and PAGE_SIZE else {},
            headers={"x-isolated-sample": key},
        )
        payload = response.json()
        end = perf_counter()
        assert response.status_code == 200, (response.status_code, response.text)
        if which == "service-cases":
            assert [entry["id"] for entry in payload["items"]] == desired[:PAGE_SIZE]
            if PAGE_SIZE:
                assert bool(payload["next_cursor"]) == (len(desired) > PAGE_SIZE)
            assert all(
                (r["opportunity_id"], r["baseline"]["revision"]) == submitted[r["id"]][1]
                and r["baseline"]["acceptance"] == "连续三条回执"
                for r in payload["items"]
            )
        else:
            assert payload["service"]["cases"] == payload["service"]["unknown_target"] == len(desired)
        assert len(row["pids"]) == 1 and row["queries"] > 0
        with probe_lock:
            probes.pop(key)
        return {**row, "time_ms": round((end - started) * 1000, 1)}

    def verify_pages(desired):
        counts = []
        for client in clients:
            rows, seen, cursor = [], set(), None
            while True:
                reply = client.get(
                    f"/api/commercial/spaces/{ids['space']}/service-cases",
                    params={"limit": PAGE_SIZE, **({"cursor": cursor} if cursor else {})},
                )
                assert reply.is_success, reply.text
                page = reply.json()
                rows.extend(item["id"] for item in page["items"])
                cursor = page["next_cursor"]
                if not cursor:
                    break
                assert cursor not in seen
                seen.add(cursor)
            assert rows == desired and len(rows) == len(set(rows))
            counts.append(len(seen) + 1)
        return counts

    def wave(pool, size, which, desired, offset=0):
        barrier = threading.Barrier(size) if size > 1 else None
        submitted_futures = [
            pool.submit(read, (i + offset) % 4, which, desired, barrier) for i in range(size)
        ]
        rows = [future.result() for future in submitted_futures]
        pid_count = len(set.union(*(row["pids"] for row in rows)))
        # All transactions overlapped between their first and last business statements.
        overlap = (min(r["last"] for r in rows) - max(r["first"] for r in rows)) * 1000
        assert overlap > 0 and pid_count == size, (size, pid_count, overlap)
        return rows, {
            "distinct_overlapping_backends": pid_count,
            "overlap_ms": round(overlap, 1),
        }

    if mode == "restore":
        verified = {"full_pages_each": verify_pages(retained)} if PAGE_SIZE else {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            for route in ("service-cases", "quality"):
                _, evidence = wave(pool, 4, route, retained)
                verified[route] = {
                    "readers": 4,
                    "visible_each": len(retained),
                    "all_outputs_verified": True,
                    **evidence,
                }
        (REPORT / f"restored-{deals}x{revision_count}.json").write_text(json.dumps(verified))
    else:
        full_pages_each = verify_pages(ordered) if PAGE_SIZE else None
        results = {}
        for level in (1, 4):
            by_route = {}
            with ThreadPoolExecutor(max_workers=level) as pool:
                for route in ("service-cases", "quality"):
                    samples = []
                    waves = []
                    for n in range(12 // level):
                        rows, evidence = wave(pool, level, route, ordered, n if level == 1 else 0)
                        waves.append(evidence)
                        samples.extend({"time_ms": r["time_ms"], "sql": r["queries"]} for r in rows)
                    durations = sorted(r["time_ms"] for r in samples)
                    statements = [r["sql"] for r in samples]
                    by_route[route] = {
                        "requests": len(samples),
                        "median_ms": round(median(durations), 1),
                        "p95_nearest_rank_ms": durations[math.ceil(0.95 * len(durations)) - 1],
                        "min_sql": min(statements),
                        "max_sql": max(statements),
                        "sample_values": samples,
                        "wave_evidence": waves,
                    }
                    print(
                        "complete",
                        deals,
                        revision_count,
                        level,
                        route,
                        by_route[route]["median_ms"],
                        flush=True,
                    )
            results[str(level)] = by_route
        target = revocations[0]
        revoked = clients[0].post(
            "/api/commercial/knowledge-entries/" + target["entry_id"] + "/review",
            headers=admin_headers,
            json={
                "space_id": ids["space"],
                "expected_revision": target["entry_revision"],
                "decision": "revoke",
                "reason": "隔离基线撤权",
                "idempotency_key": "revoke-benchmark",
            },
        )
        assert revoked.status_code == 200, revoked.text
        retained = [i for i in ordered if submitted[i][0] != 0]
        withdrawn_pages_each = verify_pages(retained) if PAGE_SIZE else None
        assert len(retained) == TOTAL - TOTAL // deals
        after = {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            for route in ("service-cases", "quality"):
                rows, evidence = wave(pool, 4, route, retained)
                after[route] = {
                    "readers": 4,
                    "visible_each": len(retained),
                    "all_outputs_verified": True,
                    **evidence,
                }
        checkpoint.write_text(
            json.dumps(
                {
                    "space": ids["space"],
                    "retained": retained,
                    "scopes": {key: submitted[key][1] for key in retained},
                }
            )
        )
        result = {
            "deal_count": deals,
            "revisions_per_deal": revision_count,
            "readable_scopes": len(scope_counts),
            "initial_authorized_cases": TOTAL,
            "retained_after_withdrawal": len(retained),
            "cases_created_by_api": len(scope_counts),
            "cases_created_as_revision_seeds": TOTAL - len(scope_counts),
            "all_status_counts_and_order_asserted": True,
            **(
                {
                    "page_size": PAGE_SIZE,
                    "initial_full_pages_each": full_pages_each,
                    "withdrawn_full_pages_each": withdrawn_pages_each,
                }
                if PAGE_SIZE
                else {}
            ),
            "post_withdrawal": after,
            "measurements": results,
            "pg_version": version,
        }
        (REPORT / f"pg-{deals}x{revision_count}.json").write_text(json.dumps(result, indent=2) + "\n")
finally:
    for client in clients:
        client.close()
    server.should_exit = True
    worker.join(10)
    assert not worker.is_alive()
    sock.close()
    engine.dispose()
