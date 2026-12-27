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
    attachments = os.environ.get("R11_SHENZHEN_ATTACHMENTS") == "1"
    sources = []
    for key in selected:
        result = request(
            "admin",
            "POST",
            base + "/source-catalog/" + key + "/register",
            {"authorization_ref": "公开栏目工程抽样 · 隔离空间"},
        )
        assert result.is_success, result.text
        source = result.json()
        sources.append(source["id"])
        if attachments and key == "shenzhen-hsa":
            # Grant only this public portal's file directory in the disposable team.
            cfg = {**source["config"], "expected_revision": source["revision"],
                   "readable_scope": "body_and_attachments", "max_items": 2,
                   "path_prefixes": [*source["config"]["path_prefixes"], "/attachment"]}
            updated = request("admin", "PATCH", "/api/intelligence/sources/" + source["id"], cfg)
            assert updated.is_success, updated.text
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
    runs_url = base + "/tracks/" + created.json()["id"] + "/runs"
    run = request("admin", "POST", runs_url, {"idempotency_key": "sample-1"})
    assert run.is_success, run.text
    read = request("admin", "GET", runs_url)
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
                    "attachment_count",
                    "attachment_network_bytes",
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
    if attachments:
        report["files"] = []
        signals = request("editor", "GET", "/api/intelligence/signals?space_id=" + ids["space"])
        assert signals.is_success, signals.text
        for signal in signals.json():
            path = f"/api/intelligence/signals/{signal['id']}/attachments"
            readback = request("editor", "GET", path)
            assert readback.is_success, readback.text
            for file in readback.json()["items"]:
                report["files"].append({
                    "notice": signal["url"], "file": file["url"], "sha256": file["sha256"],
                    "revision_matches": file["revision_id"] == signal["revision_id"],
                    "readable_characters": len(file.get("text", "").strip()),
                    "review_reason": file.get("review_reason"),
                    "located_table_rows": len(file.get("table_rows", [])),
                    "other_space_http": request("external", "GET", path).status_code,
                })
        trial_url = base + "/coverage/tracks/" + created.json()["id"] + "/preview"
        report["term_trials"] = []
        for exclusions in ([], ["监理"]):
            rules = {"aliases": ["数智化"], "exclude_terms": exclusions, "regions": []}
            trial = request("editor", "POST", trial_url, rules)
            assert trial.is_success, trial.text
            projection = trial.json()
            report["term_trials"].append({"rules": rules, "sample_size": projection["sample_size"],
                "changes": projection["counts"], "cases": [
                    {"url": item["url"], "title": item["title"], "change": item["change"],
                     "before": item["before"]["reason"], "after": item["after"]["reason"]}
                    for item in projection["cases"]
                ]})
        if projection["sample_size"] and projection["changed_rules"]:
            # Publish only in this disposable test team. A rate-limited origin can reuse
            # the just-completed captured batch without contacting the site again.
            commit = request("editor", "POST", trial_url.removesuffix("/preview") + "/adopt", {
                "rules": rules, "as_of": projection["as_of"], "token": projection["token"],
                "expected_revision": projection["revision"], "idempotency_key": "tested-public-alias",
            })
            assert commit.is_success, commit.text
            job = request("editor", "POST", runs_url, {"idempotency_key": "after-term-trial"})
            assert job.is_success, job.text
            after = request("editor", "GET", runs_url)
            assert after.is_success, after.text
            match = next(r for r in after.json()["items"] if r["id"] == job.json()["id"])
            report["revised_run"] = {
                "revision": match["track_revision"], "status": match["status"], "coverage": match["coverage"],
                "sources": [{k: src.get(k) for k in ("name", "status", "error_code", "cached_documents")}
                            for src in match["sources"]],
                "candidates": [{"title": c["title"], "url": c["url"], "stage": c["stage"],
                                "disposition": c["disposition"], "deadline": c["deadline"],
                                "deadline_excerpt": (c.get("evidence") or {}).get("deadline_quote")}
                               for c in match["candidates"]],
            }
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
    parser.add_argument("--shenzhen-attachments", action="store_true",
                        help="Read linked public attachments in a disposable Shenzhen procurement subscription")
    args = parser.parse_args()
    if args.shenzhen_attachments and args.column != ["shenzhen-hsa"]:
        parser.error("--shenzhen-attachments requires exactly --column shenzhen-hsa")
    sys.exit(
        subprocess.call(
            [sys.executable, "-m", "pytest", "-q", str(Path(__file__).resolve())],
            cwd=ROOT / "backend",
            env=dict(
                os.environ,
                R11_SHENZHEN_ATTACHMENTS="1" if args.shenzhen_attachments else "0",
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
