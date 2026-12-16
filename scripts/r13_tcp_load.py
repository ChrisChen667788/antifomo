"""Short authenticated HTTP/1.1 loopback read test with a migrated disposable PostgreSQL 16 DB."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import datetime
import json
from math import ceil
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path[:0] = [str(BACKEND), str(BACKEND / "tests")]
os.environ.update(
    DATABASE_URL="sqlite://",
    COMMERCIAL_TEAM_MODE="true",
    WECHAT_AGENT_AUTO_START="false",
    PENDING_ITEM_RECOVERY_ENABLED="false",
    RESEARCH_JOB_WORKER_ENABLED="false",
    LLM_PROVIDER="mock",
    STRATEGY_LLM_PROVIDER="mock",
    LANGSMITH_TRACING="false",
    LANGCHAIN_TRACING_V2="false",
)
from r13_bid_engines import database
from app.services.commercial_identity import bootstrap_identity
from test_commercial_service_cases import seed_service_basis


@contextmanager
def server(env, folder):
    with socket.socket() as listener, (folder / "uvicorn.log").open("w+") as log:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--fd",
                str(listener.fileno()),
                "--workers",
                "1",
                "--no-access-log",
                "--log-level",
                "warning",
            ],
            cwd=BACKEND,
            env=env,
            pass_fds=(listener.fileno(),),
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            url = f"http://127.0.0.1:{port}"
            # Unauthenticated auth-resource requests exercise ASGI; a denial confirms route readiness.
            with httpx.Client(base_url=url, trust_env=False, timeout=2) as probe:
                for _ in range(60):
                    if process.poll() is not None:
                        raise RuntimeError("Local uvicorn exited before accepting requests")
                    try:
                        if probe.get("/api/commercial/spaces").status_code in (401, 403):
                            break
                    except httpx.TransportError:
                        pass
                    sleep(0.25)
                else:
                    raise TimeoutError("Local uvicorn startup exceeded its readiness budget")
            yield url
        finally:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def run(port, request_count):
    if request_count < 50:
        raise ValueError("Each concurrency level needs at least 50 requests")
    with database("postgres", port) as (url, version), TemporaryDirectory(prefix="r13-tcp-") as tmp:
        env = {**os.environ, "DATABASE_URL": url}
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            env=env,
            cwd=BACKEND,
            check=True,
            capture_output=True,
            timeout=120,
        )
        engine = create_engine(url)
        try:
            with ExitStack() as stack:
                base = stack.enter_context(server(env, Path(tmp)))
                clients, ids = {}, {}
                with Session(engine) as db:
                    space = None
                    for actor, persona in (("admin", "sales"), ("editor", "sa"), ("service", "service")):
                        password = secrets.token_urlsafe(24)
                        user, space = bootstrap_identity(
                            db,
                            username="load." + actor,
                            password=password,
                            name="合成" + persona,
                            persona=persona,
                            **({"space_id": space.id} if space else {"space_name": "合成TCP试用"}),
                        )
                        ids[actor], ids["space"] = str(user.id), str(space.id)
                        client = stack.enter_context(
                            httpx.Client(
                                base_url=base,
                                trust_env=False,
                                timeout=45,
                                limits=httpx.Limits(max_connections=12, max_keepalive_connections=12),
                            )
                        )
                        login = client.post(
                            "/api/commercial/auth/login",
                            json={"username": "load." + actor, "password": password},
                        )
                        login.raise_for_status()
                        client.headers["Authorization"] = "Bearer " + login.json()["access_token"]
                        clients[actor] = client

                meetings = []

                def request(actor, method, path, body=None):
                    response = clients[actor].request(method, path, json=body)
                    if method == "POST" and path == "/api/commercial/opportunities" and response.is_success:
                        meeting_url = path + "/" + response.json()["id"] + "/meetings"
                        visit = clients["admin"].post(
                            meeting_url,
                            json={
                                "idempotency_key": "tcp-first-visit",
                                "role": "sales",
                                "customer_facts": "演练中采购方要求提供权限审计。",
                                "next_action": "下一岗核对验收字段",
                                "owner_id": ids["editor"],
                            },
                        )
                        visit.raise_for_status()
                        meetings.append(visit.json()["id"])
                    return response

                call, _, case_url, body, _ = seed_service_basis((request, ids), engine)
                case = call("editor", "POST", case_url, body)
                root = case_url.removesuffix("/service-cases")
                oid = root.rsplit("/", 1)[-1]
                routes = {
                    "opportunity": ("admin", root, lambda d: d["id"] == oid and d["stage"] == "won"),
                    "meetings": (
                        "editor",
                        root + "/meetings",
                        lambda d: any(r["id"] == meetings[0] for r in d["items"]),
                    ),
                    "service_cases": (
                        "service",
                        case_url,
                        lambda d: any(r["id"] == case["id"] for r in d["items"]),
                    ),
                }

                def read(label):
                    actor, target, matches = routes[label]
                    start = perf_counter()
                    try:
                        resp = clients[actor].get(target)
                        passed = resp.is_success and matches(resp.json())
                        status = str(resp.status_code)
                    except (httpx.TransportError, KeyError, ValueError) as exc:
                        status = type(exc).__name__
                        passed = False
                    return label, (perf_counter() - start) * 1000, status, passed

                for name in routes:
                    assert read(name)[3], f"Warm-up did not return the populated synthetic {name}"
                sequence = [list(routes)[n % len(routes)] for n in range(request_count)]
                levels = []
                for concurrency in (1, 4, 10):
                    start = perf_counter()
                    with ThreadPoolExecutor(max_workers=concurrency) as executor:
                        results = list(executor.map(read, sequence))
                    elapsed = perf_counter() - start
                    per_route = defaultdict(list)
                    for label, ms, status, good in results:
                        per_route[label].append((ms, status, good))
                    metrics = {}
                    for label, rows in per_route.items():
                        latencies = sorted(row[0] for row in rows)
                        metrics[label] = {
                            "count": len(rows),
                            "match": sum(row[2] for row in rows),
                            "http": dict(Counter(row[1] for row in rows)),
                            "p50_ms": round(latencies[ceil(0.5 * len(rows)) - 1], 2),
                            "p95_ms": round(latencies[ceil(0.95 * len(rows)) - 1], 2),
                        }
                    levels.append(
                        {
                            "concurrency": concurrency,
                            "requests": len(results),
                            "seconds": round(elapsed, 3),
                            "requests_per_second": round(len(results) / elapsed, 2),
                            "mismatches_or_errors": sum(not row[3] for row in results),
                            "routes": metrics,
                        }
                    )
                return {
                    "checked_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
                    "transport": "actual HTTP/1.1 via loopback TCP, 1 uvicorn worker and shared host; warmed connections; no request retries",
                    "database": "PostgreSQL " + version,
                    "seed": "One synthetic won opportunity, one meeting, one independently accepted and frozen delivery item, one service case. Initial identities and pre-win fixture stage seeded in scratch database; business data entered via HTTP.",
                    "actors": ["sales team owner", "presales editor", "service reviewer"],
                    "warmup_reads": 3,
                    "load_requests": sum(r["requests"] for r in levels),
                    "load_wall_seconds": round(sum(r["seconds"] for r in levels), 3),
                    "percentile": "nearest rank of client elapsed time including parsed JSON and result ID checks",
                    "levels": levels,
                }
        finally:
            engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-port", type=int, required=True)
    parser.add_argument("--requests", type=int, default=60)
    parser.add_argument("--out", type=Path, required=True)
    opts = parser.parse_args()
    result = run(opts.pg_port, opts.requests)
    # Database and own uvicorn process have both been released before persisting results.
    result.update(own_database_dropped=True, own_server_stopped=True)
    opts.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    if any(batch["mismatches_or_errors"] for batch in result["levels"]):
        raise SystemExit(1)
