"""Run a short, opt-in two-round trial on Shenzhen's official procurement column."""

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
from test_r5_commercial_journey import team  # noqa: F401


def test_public_cycle(team, tmp_path):  # noqa: F811
    request, ids = team
    space = "/api/commercial/spaces/" + ids["space"]

    def call(method, path, data=None):
        response = request("admin", method, path, data)
        response.raise_for_status()
        return response.json()

    source = call(
        "POST",
        space + "/source-catalog/shenzhen-hsa/register",
        {
            "authorization_ref": "深圳市医保局公开采购栏目限量实测",
        },
    )
    # This temporary team explicitly permits 2 notices per run and one run per five minutes.
    call(
        "PATCH",
        "/api/intelligence/sources/" + source["id"],
        {
            **source["config"],
            "expected_revision": source["revision"],
            "interval_minutes": 5,
            "max_items": 2,
        },
    )
    track = call(
        "POST",
        space + "/tracks",
        {
            "name": "数字化建设与服务",
            "terms": ["数字化", "知识库"],
            "aliases": ["数智化"],
            "title_exclusions": ["监理"],
            "source_ids": [source["id"]],
            "idempotency_key": "live-topic",
        },
    )
    base = space + "/radar-cycles"
    cycle = call(
        "POST",
        base,
        {
            "track_id": track["id"],
            "duration_hours": 1,
            "max_rounds": 2,
            "sample_size": 4,
            "idempotency_key": "public-cycle",
        },
    )
    path = base + "/" + cycle["id"]
    receipt = {
        "source": source["config"]["entry_url"],
        "mode": "disposable team; public body only",
        "interval_minutes": 5,
        "terms": track["data"]["terms"],
        "aliases": track["data"]["aliases"],
        "title_exclusions": track["data"]["title_exclusions"],
        "rounds": [],
    }
    destination = Path(os.environ["AF_R12_PUBLIC_OUTPUT"])
    for number in (1, 2):
        if number > 1:
            health = call("GET", space + "/coverage/tracks/" + track["id"] + "/report")
            due = health["sources"][0]["next_allowed_at"]
            if due:
                remaining = (
                    datetime.fromisoformat(due) - datetime.now(UTC)
                ).total_seconds()
                assert remaining < 330, "Unexpectedly long registered source interval"
                time.sleep(max(remaining + 2, 0))
        cycle = call("GET", path)
        if number == 1:
            call(
                "POST",
                path + "/advance",
                {
                    "expected_revision": cycle["revision"],
                    "idempotency_key": f"advance-{number}",
                },
            )
        else:
            database = (tmp_path / "r5.sqlite").resolve(strict=True)
            worker = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "app.services.commercial_r12_radar",
                    "--space-id",
                    ids["space"],
                    "--actor-id",
                    ids["admin"],
                    "--once",
                ],
                cwd=ROOT / "backend",
                env={**os.environ, "DATABASE_URL": f"sqlite:///{database}"},
                check=True,
                text=True,
                stdout=subprocess.PIPE,
                timeout=120,
            )
            result = json.loads(worker.stdout.strip().splitlines()[-1])
            assert not result["skipped"] and len(result["processed"]) == 1
        cycle = call("GET", path)
        jobs = call("GET", space + "/tracks/" + track["id"] + "/runs")["items"]
        assert len(jobs) == number, (
            "Advance did not create the expected number of source runs"
        )
        job = jobs[0]
        src = job["sources"][0]
        signals = call("GET", "/api/intelligence/signals?space_id=" + ids["space"])
        receipt["rounds"].append(
            {
                "number": number,
                "trigger": "workspace" if number == 1 else "standalone_worker",
                "started_at": job.get("started_at") or job["created_at"],
                "status": job["status"],
                "source_status": src["status"],
                "source_error": src.get("error_code"),
                "captured": src.get("captured", 0),
                "documents": src.get("documents", 0),
                "bytes": src.get("bytes", 0),
                "pending_urls": len((src.get("cursor") or {}).get("pending", [])),
                "readable_notices": [
                    {"url": s["url"], "title": s["title"]} for s in signals
                ],
                "candidates": [
                    {k: c.get(k) for k in ("url", "title", "disposition", "deadline")}
                    for c in job["candidates"]
                ],
            }
        )
        receipt["campaign"] = {
            "status": cycle["status"],
            "stop_reason": cycle.get("reason"),
            "rounds": [
                {
                    k: item.get(k)
                    for k in (
                        "ordinal",
                        "status",
                        "new_count",
                        "repeat_count",
                        "pending_list",
                        "pending_detail",
                    )
                }
                for item in cycle["rounds"]
            ],
        }
        receipt["finished_at"] = datetime.now(UTC).isoformat()
        destination.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
        assert src["status"] in {"succeeded", "partial"} and src.get("documents", 0) > 0
        if not src.get("cursor"):
            break
    assert request("external", "GET", path).status_code in (403, 404)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sys.exit(
        subprocess.call(
            [sys.executable, "-m", "pytest", "-q", str(Path(__file__).resolve())],
            cwd=ROOT / "backend",
            env={
                **os.environ,
                "AF_R12_PUBLIC_OUTPUT": str(args.output.resolve()),
                "COMMERCIAL_TEAM_MODE": "true",
                "WECHAT_AGENT_AUTO_START": "false",
                "RESEARCH_JOB_WORKER_ENABLED": "false",
                "PENDING_ITEM_RECOVERY_ENABLED": "false",
                "LLM_PROVIDER": "mock",
                "STRATEGY_LLM_PROVIDER": "mock",
            },
        )
    )
