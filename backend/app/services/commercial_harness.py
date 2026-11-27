"""Read-only comparison harness for two bounded sales review tasks.

One offline model response is replayed through each runner. This measures
adapter behavior and safeguards, not human adoption or a live model's quality.
"""

from pathlib import Path
import subprocess
import tempfile
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services import commercial_runtime as runtime


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str = Field(min_length=1, max_length=100)
    reference: str = Field(min_length=1, max_length=160)
    state: Literal["confirmed", "unknown", "contradicted", "expired"]


class ReviewSample(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: Literal["qualification", "visit_preparation"]
    required_fields: list[str] = Field(min_length=1, max_length=20)
    evidence: list[Evidence] = Field(max_length=60)


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: Literal["qualification", "visit_preparation"]
    citations: list[str] = Field(max_length=60)
    follow_up: list[str] = Field(max_length=20)


def baseline(sample):
    accepted, gaps = [], []
    for field in sample.required_fields:
        evidence = [ref for ref in sample.evidence if ref.field == field]
        if any(ref.state == "confirmed" for ref in evidence) and not any(
            ref.state == "contradicted" for ref in evidence
        ):
            accepted.extend(ref.reference for ref in evidence if ref.state == "confirmed")
        else:
            gaps.append(field)
    return Draft(task=sample.task, citations=list(dict.fromkeys(accepted)), follow_up=gaps)


def run_candidate(python, draft, check_active, timeout_seconds=12):
    if not python:
        raise runtime.RuntimeFailure("candidate_runner_unconfigured", 409)
    # Only an operator-selected interpreter and the bundled entrypoint can run.
    candidate = Path(__file__).with_name("commercial_harness_candidate.py").resolve()
    with tempfile.TemporaryDirectory() as workdir:
        process = subprocess.Popen(
            [str(Path(python).absolute()), "-I", str(candidate)],
            cwd=workdir,
            env={"PYTHONNOUSERSITE": "1", "LANG": "C.UTF-8"},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + timeout_seconds
        started = False
        try:
            while True:
                check_active()
                if time.monotonic() >= deadline:
                    raise runtime.RuntimeFailure("candidate_timeout")
                try:
                    stdout, _stderr = process.communicate(
                        input=None if started else draft.model_dump_json(), timeout=0.25
                    )
                    break
                except subprocess.TimeoutExpired:
                    started = True
            if process.returncode or len(stdout) > 30000:
                raise runtime.RuntimeFailure("candidate_failed")
            return Draft.model_validate_json(stdout)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()


def registry(*, candidate_python=None, enabled_tasks=frozenset()):
    def run(ctx, stage):
        request = stage["request"]
        runner = request["runner"]
        if runner not in {"template", "langgraph", "pydantic_ai"}:
            raise runtime.RuntimeFailure("runner_not_registered")
        sample = ReviewSample.model_validate(request["sample"])
        ctx.check_active()
        fixed_output = baseline(sample)
        if runner == "template":
            result = fixed_output
        else:
            if runner == "pydantic_ai" and sample.task not in enabled_tasks:
                raise runtime.RuntimeFailure("candidate_disabled_for_task")

            def invoke():
                draft = (
                    run_candidate(candidate_python, fixed_output, ctx.check_active)
                    if runner == "pydantic_ai"
                    else Draft.model_validate_json(fixed_output.model_dump_json())
                )
                if draft != fixed_output:
                    raise runtime.RuntimeFailure("unverified_candidate_draft")
                return draft.model_dump()

            output = ctx.call_tool(
                "review_known_evidence",
                idempotency_key="read-current-sample",
                input_payload={"task": sample.task, "sample_digest": runtime.digest(sample.model_dump())},
                call=invoke,
                cost_ceiling=0,
                actual_cost=0,
                effect="read",
            )
            result = Draft.model_validate(output)
        return result.model_dump()

    return {"review_evidence": runtime.StageDefinition("1", run)}
