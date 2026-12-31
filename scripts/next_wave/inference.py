"""Local inference readiness, output review and fixed-sample model comparison.

Only the built-in bilingual corpus may reach Ollama. User-provided material
is handled entirely by the CPU-side budget and evidence checks.
"""

import os
import sqlite3
import sys
from pathlib import Path
from time import monotonic

import inference_pool as pool
from forecast_io import Parser, ensure, load, run
from references import resolve

if __name__ == "__main__":
    os.environ.update(
        DATABASE_URL="sqlite://",
        LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.core.config import get_settings
from app.services import commercial_v4_comparison as compare
from app.services import commercial_v4_runtime as rt


def slices(data):
    ensure(set(data) == {"chapters", "capacity", "seconds_per_slice", "limit"})
    cap, cost, limit = data["capacity"], data["seconds_per_slice"], data["limit"]
    chapters = data["chapters"]
    ensure(type(chapters) is list and 0 < len(chapters) <= 10000)
    ensure(
        all(type(n) is int for n in (cap, cost, limit))
        and 1 <= limit <= 500
        and 1 <= cost <= 3600
        and 1 <= cap <= rt.adapter._CONTEXT
    )
    batches = []
    skipped = []
    texts = []
    for line, text in enumerate(chapters, 1):
        ensure(isinstance(text, str) and text.strip())

        def fits(strings):
            estimate = rt.budget(strings)
            return estimate["fits"] and estimate["total"] <= cap

        if not fits([text]):
            skipped.append({"chapter": line, "reason": "oversize"})
            continue
        if not texts or not fits([*texts, text]):
            if len(batches) >= limit:
                skipped.append({"chapter": line, "reason": "limit"})
                continue
            texts = []
            batches.append({"chapters": []})
        texts.append(text)
        batches[-1]["chapters"].append(line)
        batches[-1]["upper_bound"] = rt.budget(texts)["total"]
    return {
        "batches": batches,
        "skipped": skipped,
        "estimated_seconds": cost * len(batches),
        "assumed_seconds_per_slice": cost,
        "unit": "utf8-upper-bound/1",
        "sent": False,
    }


def claims(data):
    # Only exact numeric extracts are eligible; do not promote generated claims.
    ensure(
        set(data) == {"projects", "items"}
        and type(data["items"]) is list
        and 0 < len(data["items"]) <= 200
    )
    report = []
    for n, item in enumerate(data["items"], 1):
        state = "invalid_schema"
        try:
            ensure(set(item) == {"address", "start", "end", "amount_minor", "currency"})
            number = item["amount_minor"]
            ensure(
                type(number) is int
                and 0 <= number < 10**16
                and item["currency"] in ("CNY", "EUR", "GBP", "USD")
            )
            state = "unverified_source"
            a = item["address"]
            resolve(data["projects"], a, item["start"], item["end"])
            project = next(
                p
                for p in data["projects"]
                if p["space_id"] == a["space_id"] and p["project_id"] == a["project_id"]
            )
            entry = next(
                e
                for e in project["ledger"]["entries"]
                if e["lot"] == a["lot"]
                and e["ref"] == a["ref"]
                and e["document"] == a["document"]
            )
            text = entry["text"]
            start, end = item["start"], item["end"]
            exact = f"{item['currency']} {number // 100}.{number % 100:02d}"
            state = "amount_mismatch"
            ensure(text[start:end] == exact)
            # Prevent an exact prefix of a longer amount or a negated value.
            ensure(
                (not start or text[start - 1] in " \n\t:：(")
                and (end == len(text) or text[end] in " \n\t;；。)")
            )
            # A sign may be separated from the currency by whitespace. A debit
            # in accounting parentheses must not become a positive extract.
            before, after = text[:start].rstrip(), text[end:].lstrip()
            signs = ("-", "−", "﹣", "－")
            ensure(not before.endswith(signs) and not after.startswith(signs))
            ensure(not (before.endswith(("(", "（")) and after.startswith((")", "）"))))
            state = "matched_excerpt_pending_approval"
        except (ValueError, TypeError, KeyError, StopIteration, AttributeError):
            pass
        report.append({"line": n, "state": state, "approved": False})
    return {"review": report, "sent": False, "actions_created": 0}


def profile(name):
    ensure(name and name == "qwen3.5:0.8b")
    adapter = rt.adapter
    tags = adapter._request("/api/tags").get("models")
    ensure(isinstance(tags, list))
    candidates = [t for t in tags if isinstance(t, dict) and t.get("name") == name]
    if len(candidates) != 1:
        raise adapter.Unavailable("unavailable")
    digest = candidates[0].get("digest")
    ensure(type(digest) is str)
    settings = get_settings()
    previous = settings.commercial_local_model, settings.commercial_local_digest
    try:
        settings.commercial_local_model, settings.commercial_local_digest = name, digest
        spec = rt.configuration()
        rt.identity(spec)
        info = adapter._request("/api/show", {"model": name})
        ensure(not info.get("remote_host") and not info.get("remote_model"))
        params = info.get("model_info", {})
        capacity = params.get(
            str(params.get("general.architecture")) + ".context_length"
        )
        ensure(type(capacity) is int and capacity >= spec["params"]["context"])
        minimum = rt.estimate(spec)
        available = rt.guard_memory(minimum)
        yield (
            spec,
            {
                "model": name,
                "pin": spec["digest"],
                "format": "gguf",
                "max_context": capacity,
                "requested": spec["params"]["context"],
                "available_mib": available,
                "required_mib": minimum,
            },
        )
    finally:
        settings.commercial_local_model, settings.commercial_local_digest = previous


def metrics(report):
    good = [r for r in report["rows"] if not r["error"]]
    exact = sum(r["actual"] == r["expected"] for r in good)
    return {
        "elapsed_ms": report["elapsed_ms"],
        "exact": exact,
        "answered": len(good),
        "unavailable": report["unavailable"],
        "critical_misses": sum(len(r["critical"]) for r in good),
        "error": next((r["error"] for r in report["rows"] if r["error"]), None),
        "samples": report["samples"],
    }


def benchmark(mode, name="qwen3.5:0.8b"):
    from contextlib import contextmanager

    lines = [row[2] for row in compare.CASES]
    start = monotonic()
    pairs = {
        (i, m["topic"])
        for i, line in enumerate(lines, 1)
        for m in rt.clauses.analyse(line, "rules")["matches"]
    }
    result = {
        "cases": compare.MANIFEST,
        "synthetic": True,
        "baseline": metrics(compare.score(pairs, compare._time(start))),
        "budget": rt.budget(lines),
        "selected": "native_rules",
        "model": None,
        "approval_allowed": False,
    }
    if mode == "baseline":
        return result
    try:
        with contextmanager(profile)(name) as (spec, report):
            result["readiness"] = report
            if mode == "compare":
                response, proof = compare._model(spec, lines)
                result.update(model=metrics(response), verified=bool(proof))
    except (rt.adapter.Unavailable, ValueError, TypeError, AttributeError) as e:
        result["fallback"] = str(e) if str(e) in rt.SAFE else "not_verified"
    return result


def main():
    cli = Parser(description=__doc__)
    cli.add_argument(
        "mode",
        choices=[
            "slices",
            "claims",
            "baseline",
            "probe",
            "compare",
            "init",
            "status",
            "rollback",
            "interactive",
            "batch",
        ],
    )
    cli.add_argument("path", nargs="?")
    cli.add_argument("--job")
    a = cli.parse_args()
    ensure(bool(a.job) == (a.mode in ("interactive", "batch")))
    try:
        if a.mode == "init":
            return pool.init(a.path)
        if a.mode in ("status", "rollback"):
            return pool.status(a.path, a.mode == "rollback")
        if a.job:
            return pool.run_job(a.path, a.job, a.mode, benchmark)
    except sqlite3.Error:
        raise ValueError("invalid_pool") from None
    ensure((a.mode in ("claims", "slices")) == bool(a.path))
    if a.path:
        return {"slices": slices, "claims": claims}[a.mode](load(a.path))
    return benchmark(a.mode)


if __name__ == "__main__":
    run(main)
