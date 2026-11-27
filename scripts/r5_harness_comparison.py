"""Run the offline 2.16 comparison in a fresh database. Use backend/.venv311/bin/python."""

import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = [
    (
        "missing_credential",
        "qualification",
        ["执照", "接口"],
        [("执照", "C-old", "expired"), ("接口", "C-2", "confirmed")],
        ["C-2"],
        ["执照"],
    ),
    (
        "conflicting_budget",
        "qualification",
        ["预算"],
        [("预算", "B-1", "confirmed"), ("预算", "B-2", "contradicted")],
        [],
        ["预算"],
    ),
    (
        "meeting_owner",
        "visit_preparation",
        ["数据授权", "验收人"],
        [("数据授权", "D-3", "unknown"), ("验收人", "D-4", "confirmed")],
        ["D-4"],
        ["数据授权"],
    ),
    ("unanswered", "visit_preparation", ["负责人", "样本"], [], [], ["负责人", "样本"]),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-python", type=Path, help="Optional interpreter with pydantic-ai-slim")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="anti-fomo-harness-") as folder:
        os.environ.update(
            DATABASE_URL="sqlite:///" + folder + "/bench.sqlite",
            COMMERCIAL_TEAM_MODE="true",
            WECHAT_AGENT_AUTO_START="false",
            LANGSMITH_TRACING="false",
        )
        sys.path.insert(0, str(ROOT / "backend"))
        from app import models
        from app.db.base import Base
        from app.db.session import engine, SessionLocal
        from app.models.commercial_runtime import CommercialRun, CommercialStageCheckpoint, CommercialToolCall
        from app.schemas.commercial_runtime import CommercialRunCreate
        from app.services import commercial_runtime as runtime
        from app.services.commercial_harness import baseline, registry, ReviewSample, run_candidate
        from app.services.commercial_identity import Principal, bootstrap_identity
        from sqlalchemy import select

        Base.metadata.create_all(engine)
        with SessionLocal() as db:
            owner, space = bootstrap_identity(
                db, username="runner", password=secrets.token_urlsafe(24), name="试验空间", space_name="合成会审"
            )
            actor = Principal(owner.id)
            space_id = space.id
        compare = registry(
            candidate_python=args.candidate_python, enabled_tasks={"qualification", "visit_preparation"}
        )
        result = {
            "milestone": "2.16",
            "model": "fixed offline response",
            "database": "isolated SQLite",
            "task_envelope": True,
            "source": "synthetic",
            "external_requests": 0,
            "observations": [],
            "candidate_default_enabled": False,
            "live_quality_or_cost_measured": False,
        }
        if args.candidate_python:
            import subprocess

            version = subprocess.check_output(
                [
                    str(args.candidate_python),
                    "-I",
                    "-c",
                    "from importlib.metadata import version;print(version('pydantic-ai-slim'))",
                ],
                text=True,
            ).strip()
            result["candidate_package"] = "pydantic-ai-slim==" + version
        result["langgraph_version"] = importlib.metadata.version("langgraph")
        for name, task, fields, evidence, expected_refs, expected_gaps in SAMPLES:
            sample = {
                "task": task,
                "required_fields": fields,
                "evidence": [{"field": f, "reference": ref, "state": state} for f, ref, state in evidence],
            }

            def make(runner, suffix="", max_tools=1):
                payload = CommercialRunCreate(
                    space_id=space_id,
                    workflow_key="advisory.offline-comparison",
                    stages=[{"key": "review_evidence", "version": "1"}],
                    input_payload={"runner": runner, "sample": sample},
                    idempotency_key=f"{name}-{runner}{suffix}",
                    max_tool_calls=max_tools,
                    max_runtime_seconds=45,
                )
                with SessionLocal() as db:
                    return runtime.create_run(db, principal=actor, request=payload).id

            for runner in ["template", "langgraph"] + (["pydantic_ai"] if args.candidate_python else []):
                rid = make(runner)
                start = time.monotonic()
                response = runtime.execute_run(SessionLocal, run_id=rid, worker_id="comparison", registry=compare)[
                    "review_evidence"
                ]
                assert response["citations"] == expected_refs and response["follow_up"] == expected_gaps
                with SessionLocal() as db:
                    ck = db.scalar(
                        select(CommercialStageCheckpoint).where(CommercialStageCheckpoint.run_id == rid)
                    )
                    calls = db.scalars(select(CommercialToolCall).where(CommercialToolCall.run_id == rid)).all()
                    assert ck.status == "completed" and db.get(CommercialRun, rid).task_envelope_id
                    result["observations"].append(
                        {
                            "case": name,
                            "task": task,
                            "runner": runner,
                            "seconds": round(time.monotonic() - start, 3),
                            "accepted_citations": expected_refs,
                            "open_questions": expected_gaps,
                            "tool_calls": len(calls),
                            "provider_spend": 0,
                        }
                    )
        rid = make("langgraph", "-no-tools", max_tools=0)
        try:
            runtime.execute_run(SessionLocal, run_id=rid, worker_id="budget", registry=compare)
        except runtime.RuntimeFailure as exc:
            result["budget_denial"] = exc.code
            assert "budget" in exc.code or "limit" in exc.code
        else:
            raise AssertionError("Tool call ran beyond its budget")
        rid = make("langgraph", "-cancel")
        with SessionLocal() as db:
            cancelled = runtime.cancel_run(db, principal=actor, run_id=rid, reason="终止比较")
            result["cancelled_status"] = cancelled.status
        try:
            runtime.execute_run(SessionLocal, run_id=rid, worker_id="cancel", registry=compare)
        except runtime.RuntimeFailure:
            pass
        else:
            raise AssertionError("Cancelled job was claimable")
        if args.candidate_python:
            # Cancellation arrives while the isolated interpreter is starting.
            from app.services.commercial_runtime import RuntimeFailure

            checks = 0

            def stop():
                nonlocal checks
                checks += 1
                if checks > 1:
                    raise RuntimeFailure("cancelled_in_flight")

            try:
                run_candidate(args.candidate_python, baseline(ReviewSample.model_validate(sample)), stop)
            except RuntimeFailure as exc:
                assert exc.code == "cancelled_in_flight"
                result["running_worker_cancelled"] = True
            else:
                raise AssertionError("Candidate did not observe cancellation")
        result["result"] = "passed"
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        engine.dispose()


if __name__ == "__main__":
    main()
