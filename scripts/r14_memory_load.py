"""Exercise authenticated experience recall over TCP with a private PostgreSQL cluster.

Default: inject HTTP faults with a downstream double. Pass --plugin-root to
benchmark the pinned upstream local plugin via a test-only HTTP facade instead.
"""

import argparse
import json
import os
import re
import secrets
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter, sleep
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

os.environ.update(COMMERCIAL_MEMORY_CONFIG_PATH="", WECHAT_AGENT_AUTO_START="false")
# This helper adds the backend and its test fixtures to sys.path before app imports.
from r13_tcp_load import bootstrap_identity, server

# isort: split
from app.models.commercial_workspace import OrganizationProfile
from r5_migration_rehearsal import pg_rehearsal, upgrade
from test_commercial_memory_role_workflows import review_procedure
from test_commercial_r7_radar import capture, ok, project, source

ROLES = {
    "admin": ("sales", "预算归口", "区分采购意向与招标，向责任部门确认立项窗口。"),
    "editor": ("sa", "资格偏离", "逐条核实本包答疑，能力证明缺件时交回澄清。"),
    "delivery": ("delivery", "工况回放", "核对签发承诺，附验收环境和追踪编号。"),
    "service": ("service", "维护窗口", "按合同日历查询未决工单，记录客户确认人。"),
}
CUBE = "synthetic-role-cube"
FOREIGN_TEXT = "仅来自模拟服务的未经审核正文"


@contextmanager
def product_double():
    state = {"mode": "normal", "ids": {}, "calls": [], "entered": Event(), "release": Event()}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            mode = state["mode"]
            state["calls"].append((self.path, mode))
            if self.path == "/product/add":
                key = request["messages"][0]["content"].split("：")[0]
                remote = "stored-" + request["info"]["antifomo_record_id"]
                state["ids"][key] = remote
                result = [{"cube_id": CUBE, "memory_id": remote}]
            elif self.path == "/product/search":
                if mode == "http503":
                    self.send_error(503)
                    return
                if mode == "timeout":
                    sleep(2)
                if mode == "held":
                    state["entered"].set()
                    state["release"].wait(3)
                query = "维护窗口" if mode == "irrelevant_registered" else request["query"]
                remote = state["ids"].get(query, "unknown-id")
                if mode == "unregistered":
                    remote = "unknown-id"
                group = "other-cube" if mode == "wrong_cube" else CUBE
                result = {
                    "text_mem": [
                        {"cube_id": group, "memories": [{"id": remote, "memory": FOREIGN_TEXT}]}
                    ]
                }
            else:
                self.send_error(404)
                return
            payload = json.dumps({"code": 200, "data": result}).encode()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass  # The client discarded a deliberately delayed response.

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as httpd:
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}", state
        finally:
            state["release"].set()
            httpd.shutdown()
            thread.join()


def accounts(url):
    engine = create_engine(url)
    ids, logins = {}, {}
    try:
        with Session(engine) as db:
            for role in [*ROLES, "outside"]:
                password = secrets.token_urlsafe(24)
                persona = "sales" if role == "outside" else ROLES[role][0]
                scope = (
                    {"space_name": "合成空间" + role}
                    if role in ("admin", "outside")
                    else {"space_id": UUID(ids["space"])}
                )
                user, space = bootstrap_identity(
                    db,
                    username="r14." + role,
                    name="演练" + role,
                    password=password,
                    persona=persona,
                    **scope,
                )
                ids[role] = str(user.id)
                if role == "admin":
                    ids["space"] = str(space.id)
                logins[role] = {"username": "r14." + role, "password": password}
            db.add(
                OrganizationProfile(
                    space_id=UUID(ids["space"]),
                    revision=1,
                    payload={"memory_policy": {"memos_enabled": True, "team_promotion_enabled": True}},
                )
            )
            db.commit()
    finally:
        engine.dispose()
    return ids, logins


@contextmanager
def sessions(env, folder, logins):
    with ExitStack() as stack:
        base = stack.enter_context(server(env, folder))
        clients = {}
        for actor, login in logins.items():
            client = stack.enter_context(httpx.Client(base_url=base, trust_env=False, timeout=45))
            token = ok(client.post("/api/commercial/auth/login", json=login))["access_token"]
            client.headers["Authorization"] = "Bearer " + token
            clients[actor] = client

        def request(actor, method, path, body=None):
            return clients[actor].request(method, path, json=body)

        yield request


def prepare(call, ids, extra=""):
    team = call, ids
    src = source(team, "procurement")
    notice = capture(
        call, src, "演练采购", "archive/main", "演练采购原文：按标包核实授权、承诺及交接。" + extra
    )
    opportunity = project(team, notice)
    other = capture(call, src, "另一个标包", "archive/other", "演练中的其他采购项目，环境独立。")
    secondary = ok(
        call(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": ids["space"],
                "account_id": opportunity["account_id"],
                "signal_id": other["id"],
                "title": "另一个项目",
                "owner_id": ids["editor"],
                "next_action": "另一项目授权",
                "reason": "其他采购",
                "idempotency_key": "second-project",
            },
        )
    )
    ref = {
        "resource_type": "evidence",
        "resource_id": notice["revision_id"],
        "revision": notice["version"],
        "content_digest": notice["content_sha256"],
    }
    return src, opportunity["id"], secondary["id"], ref


def measure(name, concurrency, sequence, check):
    def one(item):
        start = perf_counter()
        try:
            status, match = check(item)
        except (httpx.HTTPError, KeyError, ValueError, IndexError) as exc:
            status, match = type(exc).__name__, False
        return str(status), match, round(1000 * (perf_counter() - start), 3)

    started = perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        rows = list(pool.map(one, sequence))
    elapsed = perf_counter() - started
    latencies = sorted(row[2] for row in rows)
    result = {
        "name": name,
        "concurrency": concurrency,
        "n": len(rows),
        "http": dict(Counter(row[0] for row in rows)),
        "matched": sum(row[1] for row in rows),
        "seconds": round(elapsed, 3),
        "rps": round(len(rows) / elapsed, 2),
        "p50_ms": latencies[ceil(len(rows) * 0.50) - 1],
        "p95_ms": latencies[ceil(len(rows) * 0.95) - 1],
        "max_ms": max(latencies),
    }
    print(result, flush=True)
    return {**result, "elapsed_ms_in_dispatch_order": [row[2] for row in rows]}


def sql_sample(folder, url, recall):
    # Only the six isolated probes enable query logging in the disposable cluster.
    # Keep counts, never log text or request contents in the receipt.
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    log = folder / "pg.log"
    counts = {}
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("ALTER SYSTEM SET log_statement = 'all'")
            conn.exec_driver_sql("SELECT pg_reload_conf()")
            sleep(0.2)
            for assisted in (False, True):
                offset = log.stat().st_size
                data = ok(recall("admin", "采购意向与预算归口", assisted))
                assert data["items"]
                with log.open("rb") as stream:
                    stream.seek(offset)
                    lines = stream.read().splitlines()
                selects = sum(
                    bool(
                        re.search(
                            rb"LOG:\s+(?:statement|execute [^:]*):\s*SELECT\b", line, re.IGNORECASE
                        )
                    )
                    for line in lines
                )
                assert selects, "PostgreSQL did not log SELECT statements"
                counts["plugin" if assisted else "local"] = selects
            conn.exec_driver_sql("ALTER SYSTEM RESET log_statement")
            conn.exec_driver_sql("SELECT pg_reload_conf()")
            sleep(0.2)
    finally:
        engine.dispose()
    return counts


def plugin_trial(folder, url, seed, records, recall):
    from r14_paired import DATA, body
    from r14_paired import ROLES as ACTORS

    cards = DATA["cards"]
    sql_counts = {}
    labels = {}
    for card in cards:
        seed(ACTORS[card[1]], card[0], body(card))
        labels[records[card[0]]["id"]] = card[0]
        if len(records) in (1, 4, 16):
            sql_counts[len(records)] = sql_sample(folder, url, recall)
    print("SELECT samples", sql_counts, flush=True)
    sequence = [
        (ACTORS[role], *bank[index]) for index in range(12) for role, bank in DATA["questions"].items()
    ]
    assert len(sequence) == len({row[-1] for row in sequence}) == 48
    batches = []
    for level in (1, 4, 10):
        for assisted in [True, False] if level == 4 else [False, True]:
            outcomes = {}
            trace = folder / "queries.jsonl"
            offset = trace.stat().st_size

            def answer(task, assisted=assisted, outcomes=outcomes):
                actor, kind, expected, query = task
                response = recall(actor, query, assisted)
                if not response.is_success:
                    return response.status_code, False
                result = response.json()
                ids = [labels[row["id"]] for row in result["items"]]
                for row, label in zip(result["items"], ids):
                    assert all(
                        row[k] == records[label][k] for k in ("content_digest", "content", "source_refs")
                    )
                outcomes[query] = {
                    "kind": kind,
                    "expected": expected,
                    "actual": ids[0] if ids else "-",
                    "retrieval": result["items"][0]["retrieval_mode"] if ids else "empty",
                    "provider_status": result["provider_status"].get("memos"),
                }
                return response.status_code, True

            batch = measure("16_plugin" if assisted else "16_local", level, sequence, answer)
            with trace.open("rb") as stream:
                stream.seek(offset)
                downstream = [json.loads(line) for line in stream]
            for row in downstream:
                outcomes[row["query"]]["plugin_candidates"] = [labels[uid] for uid in row["ids"]]
            batch["plugin_requests"] = len(downstream)
            batch["plugin_nonempty"] = sum(bool(row["ids"]) for row in downstream)
            batch["plugin_number_of_registered_candidates"] = sum(len(row["ids"]) for row in downstream)
            batch["outcomes"] = [
                outcomes[query] | {"query": query} for *_, query in sequence if query in outcomes
            ]
            batch["selected_by"] = dict(Counter(row["retrieval"] for row in outcomes.values()))
            batch["correct_first_of_40"] = sum(
                row["expected"] != "-" and row["actual"] == row["expected"] for row in outcomes.values()
            )
            batch["correct_abstain_of_8"] = sum(
                row["actual"] == row["expected"] == "-" for row in outcomes.values()
            )
            batches.append(batch)
    return {
        "checked_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        "scope": "Private PostgreSQL, one Uvicorn worker, authenticated loopback /recall?project_id=... with limit 1. Upstream local Tier-1 and ranker via test-only HTTP bridge. No Python Product service or model.",
        "dataset": "docs/r14/questions.json, 16 independently approved procedures and 48 unique questions reused at each level in each arm. Counts exclude 6 SQL probes.",
        "select_counts_single_query": sql_counts,
        "plugin": json.loads((folder / "bridge.json").read_text()),
        "batches": batches,
    }


def exercise(folder, url, count, plugin_root):
    upgrade(url, "head")
    ids, logins = accounts(url)
    env = {**os.environ, "DATABASE_URL": str(url)}
    with sessions(env, folder, logins) as initial:
        extra = ""
        if plugin_root:
            from r14_paired import DATA, body, bridge

            extra = "\n" + "\n".join(map(body, DATA["cards"]))
        src, project_id, other_id, ref = prepare(initial, ids, extra)
    with ExitStack() as stack:
        if plugin_root:
            base, token = stack.enter_context(bridge(plugin_root, folder))
        else:
            base, state = stack.enter_context(product_double())
            token = secrets.token_urlsafe(32)
        config = folder / "binding.json"
        config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "bindings": [
                        {
                            "provider": "memos",
                            "binding_key": "synthetic-test",
                            "space_id": ids["space"],
                            "project_id": project_id,
                            "enabled": True,
                            "base_url": base,
                            "token": token,
                            "cube_id": "r14-synthetic" if plugin_root else CUBE,
                            "remote_user_id": "r14-synthetic" if plugin_root else "isolated-actor",
                            "timeout_seconds": 1.5,
                            "query_export_enabled": True,
                            "record_export_enabled": True,
                            "processing_authorized": True,
                            "approved_source_refs": [ref],
                        }
                    ],
                }
            )
        )
        config.chmod(0o600)
        env["COMMERCIAL_MEMORY_CONFIG_PATH"] = str(config)
        call = stack.enter_context(sessions(env, folder, logins))
        root = "/api/commercial/spaces/" + ids["space"] + "/memories"
        scope = "?project_id=" + project_id
        records = {}

        def seed(actor, key, content, expiry=None):
            body = {
                "audience": "project",
                "destination": "memos",
                "kind": "procedure",
                "content": content if plugin_root else key + "：" + content,
                "idempotency_key": "r14-" + str(len(records)),
                "source_refs": [ref],
            }
            if expiry:
                body["expires_at"] = expiry.isoformat()
            candidate = ok(call(actor, "POST", root + "/candidates" + scope, body))
            target = root + "/" + candidate["id"]
            reviewer = "editor" if actor == "admin" else "admin"
            record = review_procedure(call, actor, reviewer, target, candidate, scope)
            assert record["reviewer_user_id"] != record["owner_user_id"]
            result = ok(call(reviewer, "POST", target + "/publish" + scope))
            assert result["status"] == "written" and result["remote_id_count"] == 1, result
            records[key] = record

        def recall(actor, key, assisted=True, project=project_id):
            return call(
                actor,
                "POST",
                root + "/recall?project_id=" + project,
                {"query": key, "limit": 1, "use_providers": assisted},
            )

        if plugin_root:
            return plugin_trial(folder, url, seed, records, recall)

        def valid(answer, key, mode):
            if len(answer["items"]) != 1:
                return False
            row = answer["items"][0]
            return (
                all(
                    row[k] == records[key][k] for k in ("id", "content_digest", "content", "source_refs")
                )
                and row["retrieval_mode"] == mode
                and FOREIGN_TEXT not in json.dumps(answer, ensure_ascii=False)
            )

        def positive(task):
            actor, assisted = task
            key = ROLES[actor][1]
            response = recall(actor, key, assisted)
            return response.status_code, response.is_success and valid(
                response.json(), key, "provider_ranked" if assisted else "local_lexical"
            )

        for actor, (_, key, content) in ROLES.items():
            seed(actor, key, content)

        batches = []
        roles = list(ROLES)
        for size, levels in [(4, [4]), (16, [1, 4, 10])]:
            for index in range(size - len(records)):
                seed(
                    roles[index % 4],
                    f"培训指引{index}",
                    f"演练材料{index}，项目登记后检查台账和内部复核日期。",
                )
            for assisted in (False, True):
                for actor in roles:
                    assert positive((actor, assisted))[1]
            for level in levels:
                for assisted in (False, True):
                    label = "adapter_double" if assisted else "local"
                    sequence = [(roles[n % 4], assisted) for n in range(count)]
                    batches.append(measure(f"{size}_{label}", level, sequence, positive))

        faults = {}
        key = ROLES["admin"][1]
        for mode in (
            "http503",
            "timeout",
            "wrong_cube",
            "unregistered",
            "irrelevant_registered",
            "normal",
        ):
            state["mode"] = mode
            start = perf_counter()
            response = ok(recall("admin", key))
            ms = round((perf_counter() - start) * 1000, 2)
            row = response["items"][0]
            selected = next(k for k, record in records.items() if record["id"] == row["id"])
            expected_mode = (
                "provider_ranked" if mode in ("normal", "irrelevant_registered") else "local_lexical"
            )
            assert valid(response, selected, expected_mode)
            faults[mode] = {
                "asked": key,
                "selected": selected,
                "correct": selected == key,
                "source": row["retrieval_mode"],
                "overlap": row["lexical_overlap"],
                "status": response["provider_status"],
                "ms": ms,
            }
        print(faults, flush=True)

        expiring = "临时授权"
        until = datetime.now(UTC) + timedelta(seconds=3)
        seed("delivery", expiring, "临时采购办理。", expiry=until)
        assert valid(ok(recall("service", expiring)), expiring, "provider_ranked")
        state["mode"] = "held"
        revoked = ROLES["editor"][1]
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(recall, "editor", revoked)
            assert state["entered"].wait(5)
            revoked_url = root + "/" + records[revoked]["id"] + "/revoke" + scope
            ok(call("admin", "POST", revoked_url, {"reason": "演练途中撤回"}))
            state["release"].set()
            response = ok(future.result())
            assert (
                not response["items"]
                and response["provider_status"]["memos"] == "ranked_registered_ids_only"
            )
        state["mode"] = "normal"
        sleep(max(0, (until - datetime.now(UTC)).total_seconds() + 0.05))

        def mixed(item):
            if item == "outside":
                resp = recall("outside", key)
                return resp.status_code, resp.status_code == 403
            if item == "other":
                resp = recall("editor", key, project=other_id)
            elif item == "valid":
                return positive(("delivery", True))
            else:
                resp = recall("service", item)
            return resp.status_code, resp.is_success and resp.json()["items"] == []

        mixed_tasks = ["outside", "other", "valid", revoked, expiring] * 12
        previous = len(state["calls"])
        batches.append(measure("mixed_after_revoke_expiry", 10, mixed_tasks, mixed))
        mixed_queries = len(state["calls"]) - previous
        ok(
            call(
                "admin",
                "PATCH",
                "/api/intelligence/sources/" + src["id"],
                {
                    **src["config"],
                    "entry_url": src["config"]["entry_url"] + "active/",
                    "path_prefixes": ["/active/"],
                    "expected_revision": src["revision"],
                },
            )
        )
        previous = len(state["calls"])
        batches.append(measure("after_source_narrowed", 10, [key] * 24, mixed))
        blocked_queries = len(state["calls"]) - previous
        return {
            "checked_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
            "scope": "Synthetic only. Real Anti-FOMO TCP HTTP, one uvicorn worker, private PostgreSQL Unix socket. Simulated downstream Product HTTP service returns fixed IDs, no actual MemOS engine or model.",
            "seed": "5 synthetic identities in 2 spaces, 2 projects. 17 reviewed procedures on one project source. Four initial targets, 12 distractors, then one expiring sentinel.",
            "percentiles": "Nearest rank. Includes HTTP and checking response content, digest, source and ID. Persistent clients, warmed calls excluded. No retries.",
            "batches": batches,
            "faults": faults,
            "mid_search_revoke_hidden": True,
            "verified_prior_to_expiry": True,
            "mixed_calls_to_double": mixed_queries,
            "calls_after_narrowing": blocked_queries,
            "provider_calls": dict(Counter(p for p, _ in state["calls"])),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--plugin-root",
        type=Path,
        help="Use the 48-item R14 book with the upstream plugin and test bridge",
    )
    parser.add_argument("--requests", type=int, default=32)
    args = parser.parse_args()
    if args.requests < 4 or args.requests % 4:
        parser.error("--requests must be a positive multiple of four")
    with TemporaryDirectory(prefix="af-r14-", dir="/tmp") as tmp:
        folder = Path(tmp)
        result = pg_rehearsal(
            folder,
            args.pg_bin.resolve(),
            lambda url, _: exercise(folder, url, args.requests, args.plugin_root),
        )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    if any(b["n"] != b["matched"] for b in result["batches"]) or result.get("calls_after_narrowing"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
