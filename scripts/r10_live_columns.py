"""Opt-in read of fixed public columns through the real subscription API, using a disposable team."""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend/tests"))
from app.api.commercial_source_catalog import COLUMNS
from test_r5_commercial_journey import team  # noqa: F401


DEFAULT_COLUMNS = ["ccgp-central", "hebut", "shenzhen-hsa", "tibet-nr"]


def test_live_columns(team):  # noqa: F811
    request, ids = team
    base = "/api/commercial/spaces/" + ids["space"]
    selected = json.loads(os.environ["R10_LIVE_COLUMNS"])
    sources = []
    for key in selected:
        result = request(
            "admin",
            "POST",
            base + "/source-catalog/" + key + "/register",
            {"authorization_ref": "公开栏目工程抽样 · 隔离空间"},
        )
        assert result.is_success, result.text
        sources.append(result.json()["id"])
    created = request(
        "admin",
        "POST",
        base + "/tracks",
        {
            "name": "AI 与企业数字化",
            "terms": ["知识图谱", "知识库", "数字化"],
            "source_ids": sources,
            "idempotency_key": "live-sample",
        },
    )
    assert created.is_success, created.text
    path = base + "/tracks/" + created.json()["id"] + "/runs"
    run = request("admin", "POST", path, {"idempotency_key": "sample-1"})
    assert run.is_success, run.text
    read = request("admin", "GET", path)
    assert read.is_success, read.text
    result = read.json()["items"][0]
    report = {
        "environment": "disposable signed-in team; public HTTP origins; no public index",
        "status": result["status"],
        "coverage": result.get("coverage"),
        "error_code": result.get("error_code"),
        "terms": ["知识图谱", "知识库", "数字化"],
        "sources": [],
        "candidates": [],
    }
    report["observed_at"] = result.get("started_at") or result.get("created_at")
    for src in result.get("sources", []):
        report["sources"].append(
            {
                k: src[k]
                for k in (
                    "name",
                    "entry_url",
                    "status",
                    "error_code",
                    "elapsed_ms",
                    "captured",
                    "documents",
                    "bytes",
                    "review",
                )
                if k in src
            }
            | {"pending_urls": len((src.get("cursor") or {}).get("pending", []))}
        )
    for candidate in result.get("candidates", []):
        signal_id = candidate.get("signal_id")
        verified = (
            signal_id
            and request(
                "admin", "GET", base + "/radar-work/signals/" + signal_id
            ).is_success
        )
        report["candidates"].append(
            {
                k: candidate.get(k)
                for k in (
                    "title",
                    "url",
                    "stage",
                    "disposition",
                    "deadline",
                    "matched_terms",
                )
            }
            | {"readable_in_team_board": bool(verified)}
        )
    Path(os.environ["R10_LIVE_OUTPUT"]).write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    )
    assert len(report["sources"]) == len(selected), result


if __name__ == "__main__":
    import subprocess

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--column", action="append", choices=sorted(COLUMNS),
                        help="Select an official column. May be repeated.")
    args = parser.parse_args()
    sys.exit(
        subprocess.call(
            [sys.executable, "-m", "pytest", "-q", str(Path(__file__).resolve())],
            cwd=ROOT / "backend",
            env=dict(
                os.environ,
                R10_LIVE_OUTPUT=str(args.output.resolve()),
                R10_LIVE_COLUMNS=json.dumps(list(dict.fromkeys(args.column or DEFAULT_COLUMNS))),
                COMMERCIAL_TEAM_MODE="true",
                WECHAT_AGENT_AUTO_START="false",
                RESEARCH_JOB_WORKER_ENABLED="false",
                PENDING_ITEM_RECOVERY_ENABLED="false",
                LLM_PROVIDER="mock",
                STRATEGY_LLM_PROVIDER="mock",
            ),
        )
    )
