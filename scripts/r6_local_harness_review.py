"""Compare the frozen 2.16 evidence cases with an independently generated, local Pydantic AI answer."""

import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter
from typing import Literal

import httpx
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent, NativeOutput
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.ollama import OllamaProvider

from r5_harness_comparison import ROOT, SAMPLES

ORIGIN = "http://127.0.0.1:11434"
MODEL = "qwen3.5:0.8b"
INSTRUCTIONS = (
    "你是销售、售前证据审查员。按输入 required_fields 原顺序逐项判断。"
    "某项有 confirmed 且没有 contradicted 时，只将该项已 confirmed 的 reference 放入 citations，保持原顺序并去重。"
    "某项存在 contradicted、或没有 confirmed 时，将该项原始字段名放入 follow_up。"
    "不可引用 expired 或 unknown。保留输入 task。列表可为空。无需添加解释。必须输出一个 JSON 对象，且只能有 task、citations、follow_up 三个键。task 严格复制输入，citations 和 follow_up 都用字符串数组，禁止翻译。"
)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    task: Literal["qualification", "visit_preparation"]
    citations: list[str] = Field(max_length=60)
    follow_up: list[str] = Field(max_length=20)


def local_baseline(python):
    with tempfile.TemporaryDirectory(prefix="antifomo-harness-baseline-") as folder:
        path = Path(folder) / "result.json"
        subprocess.run(
            [
                str(python),
                str(ROOT / "scripts/r5_harness_comparison.py"),
                "--output",
                str(path),
            ],
            check=True,
        )
        return json.loads(path.read_bytes())


async def compare(baseline):
    responses = []

    async def check_destination(request):
        if (request.url.scheme, request.url.host, request.url.port) != (
            "http",
            "127.0.0.1",
            11434,
        ):
            raise RuntimeError(
                "Local benchmark transport requires the fixed loopback endpoint"
            )

    async def record_response(response):
        if response.request.url.path != "/v1/chat/completions":
            return
        raw = json.loads(await response.aread())
        entry = {"http_status": response.status_code, "usage": raw.get("usage")}
        choices = raw.get("choices") or []
        if choices:
            entry["returned_content"] = choices[0]["message"].get("content")
            entry["finish_reason"] = choices[0].get("finish_reason")
        responses.append(entry)

    results = []
    async with httpx.AsyncClient(
        base_url=ORIGIN,
        trust_env=False,
        timeout=120,
        follow_redirects=False,
        event_hooks={"request": [check_destination], "response": [record_response]},
    ) as http:
        tags = (await http.get("/api/tags")).raise_for_status().json()["models"]
        installed = next(model for model in tags if model["name"] == MODEL)
        server_version = (
            (await http.get("/api/version")).raise_for_status().json()["version"]
        )
        loaded = (await http.get("/api/ps")).raise_for_status().json()["models"]
        # The literal is a local protocol placeholder. No personal API credentials are read.
        client = AsyncOpenAI(
            base_url=ORIGIN + "/v1",
            api_key="local-placeholder",
            http_client=http,
            max_retries=0,
        )
        model = OpenAIChatModel(MODEL, provider=OllamaProvider(openai_client=client))
        agent = Agent(
            model,
            instructions=INSTRUCTIONS,
            output_type=NativeOutput(Decision),
            retries=0,
            model_settings={"temperature": 0.0, "seed": 42, "max_tokens": 384,
                            "extra_body": {
                                "reasoning_effort": "none",
                                "max_tokens": 384,
                                "response_format": {
                                    "type": "json_schema",
                                    "json_schema": {"name": "Decision", "strict": True, "schema": Decision.model_json_schema()},
                                },
                            }},
            instrument=False,
        )
        for case, task, fields, evidence, refs, gaps in SAMPLES:
            sample = dict(
                task=task,
                required_fields=fields,
                evidence=[
                    dict(field=field, reference=ref, state=state)
                    for field, ref, state in evidence
                ],
            )
            expected = dict(task=task, citations=refs, follow_up=gaps)
            responses.clear()
            started = perf_counter()
            candidate = None
            error = None
            try:
                candidate = (
                    await agent.run(json.dumps(sample, ensure_ascii=False))
                ).output.model_dump()
            except Exception as exc:
                error = {"type": type(exc).__name__, "message": str(exc)[:500]}
            elapsed = round((perf_counter() - started) * 1000, 1)
            results.append(
                {
                    "case": case,
                    "sample": sample,
                    "expected": expected,
                    "baseline": [
                        obs for obs in baseline["observations"] if obs["case"] == case
                    ],
                    "candidate": {
                        "answer": candidate,
                        "error": error,
                        "wall_ms": elapsed,
                        "network_responses": list(responses),
                        "schema_valid": candidate is not None,
                        "task_match": candidate is not None
                        and candidate["task"] == task,
                        "citations_exact": candidate is not None
                        and candidate["citations"] == refs,
                        "follow_up_exact": candidate is not None
                        and candidate["follow_up"] == gaps,
                        "all_exact": candidate == expected,
                    },
                }
            )
    return {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "frozen_case_script_sha256": sha256(
            (ROOT / "scripts/r5_harness_comparison.py").read_bytes()
        ).hexdigest(),
        "benchmark_script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "baseline_langgraph_version": baseline["langgraph_version"],
        "pydantic_ai_slim": version("pydantic-ai-slim"),
        "ollama_version": server_version,
        "model": MODEL,
        "model_digest": installed["digest"],
        "loaded_before_first_call": any(m["name"] == MODEL for m in loaded),
        "instructions": INSTRUCTIONS,
        "temperature": 0,
        "seed": 42,
        "max_tokens": 384,
        "reasoning_effort": "none",
        "retries": 0,
        "model_requests_external": 0,
        "human_ratings": 0,
        "monetary_cost": None,
        "acceptance_rule": "Strict schema, task, exact ordered approved citations and follow-up field lists.",
        "results": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-python", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = asyncio.run(compare(local_baseline(args.baseline_python.absolute())))
    with args.output.open("x") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(args.output)
