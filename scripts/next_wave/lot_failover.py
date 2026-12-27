"""Kill a synthetic reader after commit and resume on a fresh application process.

No scheduled tasks or deployment access. The optional PostgreSQL server uses
a fresh private Unix socket and rejects TCP. Sessions only travel through stdin.
"""

import argparse
import json
import os
import signal
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"


def setup():
    sys.path[:0] = [str(BACKEND), str(BACKEND / "tests"), str(ROOT / "scripts")]
    os.environ.update(
        DATABASE_URL="sqlite://",
        COMMERCIAL_TEAM_MODE="false",
        AF_TEST_CLONE_SCHEMA="0",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        LLM_PROVIDER="mock",
        STRATEGY_LLM_PROVIDER="mock",
        LANGCHAIN_TRACING_V2="false",
        LANGSMITH_TRACING="false",
    )


def process():
    setup()
    value = json.load(sys.stdin)
    os.environ.update(DATABASE_URL=value["db"], COMMERCIAL_TEAM_MODE="true")
    from app.main import app
    from app.services import commercial_bidroom as bids
    from app.services import commercial_channels as channels
    from fastapi.testclient import TestClient
    from test_r21_channels import STAMP

    bids.clock = channels.clock = lambda: STAMP
    with TestClient(app) as client:
        reply = client.post(
            value["path"], headers={"Authorization": value["auth"]}, json=value["body"]
        )
        if reply.status_code != 200:
            print(json.dumps({"status": reply.status_code}), flush=True)
            return
        result = reply.json()
        assert result["expected"] == value["next"]
        assert result["index"]["complete"] == value["complete"]
        if value["crash"]:
            # The controller waits for this private process to die. No cleanup
            # callbacks can mask reliance on in-process state.
            os.kill(os.getpid(), signal.SIGKILL)
        print(
            json.dumps(
                {
                    "status": 200,
                    "expected": result["expected"],
                    "complete": result["index"]["complete"],
                }
            ),
            flush=True,
        )


def run_node(values, crash=False):
    proc = subprocess.run(
        [sys.executable, "-B", "-c", "from lot_failover import process;process()"],
        cwd=Path(__file__).parent,
        input=json.dumps({**values, "crash": crash}),
        capture_output=True,
        check=False,
        text=True,
        timeout=100,
    )
    if crash:
        assert proc.returncode == -signal.SIGKILL, (
            "first_batch_not_killed",
            proc.returncode,
            proc.stdout[-100:] if proc.returncode == 0 else "",
        )
        return
    assert proc.returncode == 0, "reader_process_failed"
    obj = json.loads(proc.stdout.strip().splitlines()[-1])
    assert obj["status"] == 200
    return obj


def scenario(url):
    from pytest import MonkeyPatch
    from test_commercial_v3_volumes import Reader
    from test_r5_commercial_journey import migrated_team
    from test_r21_channels import channel
    from test_r22_bids import desk

    with MonkeyPatch.context() as patch, closing(migrated_team(url, patch)) as teams:
        team = next(teams)
        reader = Reader(desk.__wrapped__(channel.__wrapped__(team, patch), patch))
        reader.new(*(f"Page {n} contract evidence" for n in range(1, 122)))
        path = reader.desk.url.replace("/bidroom", "/review-lab/evidence")
        request = reader.desk.req
        before = request("admin", "GET", path)
        assert before.status_code == 200
        lot = before.json()["lots"][0]
        assert lot["count"] == 121
        scope = {"lot": lot["lot"], "revision": lot["revision"]}
        cmd = {
            "action": "build",
            "expected": 0,
            "idempotency_key": "checkpoint-first",
            **scope,
        }
        args = {
            "db": url,
            "path": path,
            "auth": before.request.headers["Authorization"],
            "body": cmd,
            "next": 1,
            "complete": 100,
        }
        run_node(args, crash=True)
        replay = run_node(args)
        assert replay["complete"] == 100 and replay["expected"] == 1
        cmd.update(expected=1, idempotency_key="checkpoint-second")
        resume = run_node({**args, "next": 2, "complete": 121})
        assert resume["expected"] == 2
        stale = request(
            "admin", "POST", path, {**cmd, "idempotency_key": "checkpoint-conflict"}
        )
        assert stale.status_code == 409
        checked = request(
            "admin",
            "POST",
            path,
            {
                **scope,
                "action": "activate",
                "expected": 2,
                "idempotency_key": "checkpoint-switch",
            },
        )
        assert checked.status_code == 200 and checked.json()["index"]["active"]
        result = request(
            "admin", "POST", path, {**scope, "action": "search", "terms": ["contract"]}
        )
        assert result.status_code == 200 and result.json()["total"] == 121
        return {
            "pages": 121,
            "terminated_after": 100,
            "replayed_revision": 1,
            "final_revision": 3,
            "found": 121,
            "stale_status": 409,
            "fresh_worker_processes": 3,
            "physical_hosts": 1,
            "result": "passed",
        }


def main():
    if not __debug__:
        raise RuntimeError("Requires assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Choose a new receipt")
    setup()
    results = {}
    with TemporaryDirectory(prefix="af-swap-", dir="/tmp") as root:
        folder = Path(root)
        results["sqlite"] = scenario("sqlite:///" + str(folder / "trial.sqlite"))
        if args.pg_bin:
            from r5_migration_rehearsal import pg_rehearsal

            results["postgresql"] = pg_rehearsal(
                folder,
                args.pg_bin.resolve(strict=True),
                lambda db, _restore: scenario(db.render_as_string(hide_password=False)),
            )
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(results, file, indent=2)
    print(json.dumps(results))


if __name__ == "__main__":
    main()
