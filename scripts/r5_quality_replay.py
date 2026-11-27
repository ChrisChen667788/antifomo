"""Replay 60 synthetic, labelled role tasks via signed-in team HTTP requests."""

import argparse
from collections import Counter
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.update(
    DATABASE_URL="sqlite://",
    COMMERCIAL_TEAM_MODE="true",
    WECHAT_AGENT_AUTO_START="false",
    RESEARCH_JOB_WORKER_ENABLED="false",
    PENDING_ITEM_RECOVERY_ENABLED="false",
    LANGCHAIN_TRACING_V2="false",
    LANGSMITH_TRACING="false",
)
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from app.db.session import configure_sqlite_connection, get_db
from app.main import app
from app.services.commercial_identity import bootstrap_identity
from r5_migration_rehearsal import upgrade

GOLD = ROOT / "backend/tests/fixtures/commercial_delivery/architecture-scenarios.json"
ROLES = ("sales", "presales", "delivery", "service")
QUESTIONS = ("当前业务问题是什么", "验证环境是什么", "验收指标是什么", "复发后的回退办法是什么")


def cases(row, i):
    labels = (row["selection_reason"], row["environment"], row["metric"], row["rollback"])
    lines = ["方案范围仅供隔离演练", "采购人：演练客户" + str(i)]
    if i % 3 == 0:
        lines.append("历史计划的验证环境和验收指标：另行约定，此版本已作废")
    for name, value in zip(("当前业务问题", "验证环境", "验收指标", "复发后的回退办法"), labels):
        lines.append(name + "：" + value)
    jobs = []
    for n, (role, question, answer) in enumerate(zip(ROLES, QUESTIONS, labels)):
        unknown = (i + n) % 7 == 0
        jobs.append(
            {
                "role": role,
                "question": "数据跨境许可证编号" if unknown else question,
                "answerable": not unknown,
                "evidence_quote": "" if unknown else answer,
                "difficulty": "insufficient" if unknown else "complex" if i % 3 == 0 else "routine",
            }
        )
    return "\n".join(lines), jobs


def compare(tenant, url, case, opp, index):
    cid = tenant(
        "author",
        "POST",
        url + "/samples",
        {
            **case,
            "opportunity_id": opp,
            "baseline_tool": "按文档原顺序定位",
            "provenance": "synthetic",
            "authorization_ref": "冻结的合成场景",
            "idempotency_key": "register-" + str(index),
        },
    )
    path = url + "/samples/" + cid["id"]
    rev = 1
    measures = {}
    latencies = []
    for baseline, candidate in [("source_order", "ranked"), ("ranked", "grounded_draft")]:

        def run_replay(key, revision):
            then = perf_counter()
            response = tenant(
                "author",
                "POST",
                path + "/replay",
                {
                    "expected_revision": revision,
                    "idempotency_key": key + "-" + candidate,
                    "baseline": baseline,
                    "candidate": candidate,
                    "reference_limit": 1,
                },
            )
            latencies.append((perf_counter() - then) * 1000)
            return response["data"]["comparisons"][-1]

        pair = run_replay("select", rev)
        repeat = run_replay("repeat", rev + 1)
        assert repeat["input_digest"] == pair["input_digest"]
        assert sorted(d["text"] for d in pair["outputs"].values()) == sorted(
            d["text"] for d in repeat["outputs"].values()
        )
        assert pair["methods"] is None and repeat["methods"] is None
        for n, who in enumerate(("review1", "review2")):
            resp = tenant(
                who,
                "POST",
                path + "/reviews",
                {
                    "expected_revision": rev + 2 + n,
                    "idempotency_key": "blind-" + who + "-" + candidate,
                    "replay_id": pair["id"],
                    "preferred": "A" if who == "review1" else "B",
                    "reason": "模拟独立提交，验证分歧保留",
                },
            )
            judged = next(c for c in resp["data"]["comparisons"] if c["id"] == pair["id"])
            if n == 0:
                assert judged["methods"] is None
        assert judged["disagreement"]
        for label, value in judged["measures"].items():
            method = judged["methods"][label]
            if method in measures:
                assert measures[method]["output_digest"] == value["output_digest"]
            measures[method] = value
        rev += 4
    for slot, method in enumerate(("source_order", "grounded_draft")):
        m = measures[method]
        # Only the timed offline computation is entered. No human time is imputed.
        import datetime as dt

        end = datetime.now(UTC)
        begin = end - dt.timedelta(milliseconds=m["elapsed_ms"])
        tenant(
            "author",
            "POST",
            path + "/observations",
            {
                "expected_revision": rev + slot,
                "idempotency_key": "observe-" + method,
                "started_at": begin.isoformat(),
                "ended_at": end.isoformat(),
                "workflow": "baseline" if slot == 0 else "assisted",
                "outcome": "completed" if m["citation_correct"] else "failed",
                "revisions": 0,
                "model_cost_minor": 0,
                "human_cost_minor": None,
                "reason": "" if m["citation_correct"] else "固定引用标签未命中",
                "business_error": "none" if m["citation_correct"] else "other",
            },
        )
    return {
        "case": index,
        "split": cid["data"]["split"],
        "role": case["role"],
        "difficulty": case["difficulty"],
        "answerable": case["answerable"],
        "matched": {method: v["citation_correct"] for method, v in measures.items()},
        "http_ms": latencies,
    }


def run(folder, panel):
    dburl = "sqlite:///" + str(folder / "quality.sqlite")
    upgrade(dburl, "head")
    engine = create_engine(dburl, connect_args={"check_same_thread": False})
    event.listen(engine, "connect", configure_sqlite_connection)
    pwd = secrets.token_urlsafe(24)
    with Session(engine) as db:
        author, space = bootstrap_identity(
            db, username="author", password=pwd, name="演练维护人", space_name="评测"
        )
        aid, sid = str(author.id), str(space.id)
        for name in ["review1", "review2"]:
            bootstrap_identity(
                db,
                username=name,
                password=pwd,
                name="隔离复核",
                space_id=space.id,
                role="reviewer",
                persona="sa",
            )

    def session():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = session
    try:
        with TestClient(app) as client:
            tokens = {
                name: client.post(
                    "/api/commercial/auth/login", json={"username": name, "password": pwd}
                ).json()["access_token"]
                for name in ("author", "review1", "review2")
            }

            def call(name, verb, path, body=None):
                res = client.request(
                    verb, path, json=body, headers={"Authorization": "Bearer " + tokens[name]}
                )
                assert res.is_success, (path, res.status_code, res.text[:300])
                return res.json()

            url = "/api/commercial/spaces/" + sid + "/quality"
            call(
                "author",
                "POST",
                url + "/policy",
                {
                    "idempotency_key": "criteria",
                    "expected_revision": 0,
                    "release": "2.20-offline",
                    "max_p95_seconds": 2,
                    "min_citation_fraction": 0.95,
                    "max_cost_minor": 0,
                    "candidate_enabled": True,
                    "reason": "先登记95%引用门槛，再运行60条固定角色任务",
                },
            )
            host = "https://quality.invalid"
            src = call(
                "author",
                "POST",
                "/api/intelligence/sources",
                {
                    "space_id": sid,
                    "name": "合成角色资料",
                    "entry_url": host,
                    "approved_domains": ["quality.invalid"],
                    "kind": "company",
                    "status": "active",
                    "authorization_ref": "合成",
                    "collection_method": "authorized_import",
                    "idempotency_key": "source",
                },
            )
            results = []
            start = 0 if panel == "calibration" else 15
            for i, row in enumerate(json.loads(GOLD.read_text())[start : start + 15], start):
                body, questions = cases(row, i)
                sig = call(
                    "author",
                    "POST",
                    "/api/intelligence/sources/" + src["id"] + "/imports",
                    {
                        "url": host + "/" + str(i),
                        "title": row["title"],
                        "body": body,
                        "authorization_ref": "合成",
                        "idempotency_key": "source-" + str(i),
                    },
                )["signals"][0]["id"]
                account = call(
                    "author",
                    "POST",
                    "/api/commercial/accounts",
                    {
                        "space_id": sid,
                        "name": "隔离客户" + str(i),
                        "signal_ids": [sig],
                        "idempotency_key": "buyer-" + str(i),
                    },
                )
                opp = call(
                    "author",
                    "POST",
                    "/api/commercial/opportunities",
                    {
                        "space_id": sid,
                        "account_id": account["id"],
                        "signal_id": sig,
                        "title": row["title"],
                        "owner_id": aid,
                        "next_action": "测试岗位任务",
                        "reason": "评测演练",
                        "idempotency_key": "opp-" + str(i),
                    },
                )
                rows = [compare(call, url, case, opp["id"], i * 4 + j) for j, case in enumerate(questions)]
                assert len({r["split"] for r in rows}) == 1
                results.extend(rows)
            board = call("author", "GET", url)
            assert len(board["samples"]) == 60 and board["gates"]["citation_denominator"] == 120
            assert "participant_trial" in board["gates"]["missing"]
            scores = {}
            for name in ("source_order", "ranked", "grounded_draft"):
                relevant = [r for r in results if name in r["matched"]]
                scores[name] = {
                    "correct": sum(r["matched"][name] for r in relevant),
                    "denominator": len(relevant),
                    "failure_cases": [
                        {"case": r["case"], "role": r["role"], "difficulty": r["difficulty"]}
                        for r in relevant
                        if not r["matched"][name]
                    ],
                }
            from app.services.commercial_quality import percentile

            return {
                "scope": "synthetic fixed inputs and scripted reviewer identities; machine duration excludes human work",
                "panel": panel,
                "case_count": len(results),
                "customers": 15,
                "role_counts": dict(Counter(r["role"] for r in results)),
                "base_fixture_sha256": hashlib.sha256(GOLD.read_bytes()).hexdigest(),
                "input_definition_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "customer_disjoint_split_checked": True,
                "module_pairs": {
                    "retrieval": ["source_order", "ranked"],
                    "generation": ["ranked", "grounded_draft"],
                },
                "same_input_replays": 120,
                "reference_budget_each_arm": 1,
                "answerable": sum(r["answerable"] for r in results),
                "release_criteria_registered_before_first_sample": True,
                "scores": scores,
                "blind_disagreement_controls": 120,
                "human_raters": 0,
                "model_calls": 0,
                "account_splits": dict(Counter(results[i]["split"] for i in range(0, 60, 4))),
                "http_comparison_p50_ms": percentile(
                    [duration for r in results for duration in r["http_ms"]], 0.5
                ),
                "http_comparison_p95_ms": percentile(
                    [duration for r in results for duration in r["http_ms"]], 0.95
                ),
                "gates": board["gates"],
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--panel", choices=["calibration", "holdout"], default="calibration")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="antifomo-quality-") as tmp:
        result = run(Path(tmp), args.panel)
    args.receipt.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print("60 role tasks, two comparisons per task finished", result["gates"])
