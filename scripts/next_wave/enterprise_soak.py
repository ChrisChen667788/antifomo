"""Opt-in local measurements. Only the checked-in comparison corpus can be used."""

import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
from math import ceil
from pathlib import Path
from time import monotonic, sleep

from forecast_io import ensure
from shape_trial import GUIDE, SCHEMA, decode


def workload(cases, n):
    # Every clause appears as both a long and a short request in each full cycle.
    case = cases[(n // 2) % len(cases)]
    background = [c[2] for c in cases if c[0] != case[0]] * (3 if n % 2 else 0)
    text = json.dumps(
        {"context_only": background, "target": case[2]}, ensure_ascii=False
    )
    return case, text


def measure(cases, count, invoke, rules, clock=monotonic):
    """Time a real FIFO of two scheduled requests on one worker, no parallel model load."""
    ensure(type(count) is int and 2 <= count <= 200 and count % 2 == 0)
    rows = []
    stop = None

    def one(index, queued):
        nonlocal stop
        if stop:
            return None
        case, text = workload(cases, index)
        start = clock()
        wait = round((start - queued) * 1000)
        topics, status, seen = invoke(text)
        latency = round((clock() - start) * 1000)
        if status in {"timeout", "low_memory", "model_changed", "busy", "unavailable"}:
            stop = status
        baseline = rules(case[2])
        good = topics is not None and status == "ok"
        expected = set(case[3])
        return {
            "case": case[0],
            "size": "long" if index % 2 else "short",
            "wait_ms": wait,
            "service_ms": latency,
            "bytes": len(text.encode()),
            "state": status,
            "resident": seen,
            "valid": good,
            "exact": good and topics == expected,
            "critical_misses": len(set(case[4]) - topics) if good else None,
            "fallback": not good,
            "native_exact": baseline == expected,
        }

    with ThreadPoolExecutor(max_workers=1) as worker:
        for i in range(0, count, 2):
            # Alternate lead position to avoid systematically charging wait to long inputs.
            pair = (i, i + 1) if i % 4 == 0 else (i + 1, i)
            queued = clock()
            futures = [worker.submit(one, n, queued) for n in pair]
            rows.extend(
                item for future in futures if (item := future.result()) is not None
            )
            if stop:
                break
    groups = {}
    for k in ("short", "long"):
        sample = [x for x in rows if x["size"] == k]
        if not sample:
            continue

        def p95(data, key):
            return sorted(x[key] for x in data)[ceil(len(data) * 0.95) - 1]

        groups[k] = {
            "attempted": len(sample),
            "wait_p95_ms": p95(sample, "wait_ms"),
            "service_p95_ms": p95(sample, "service_ms"),
            **{
                field: sum(r[field] for r in sample)
                for field in ("valid", "exact", "fallback", "native_exact")
            },
        }
    return {
        "requested": count,
        "complete": len(rows) == count and stop is None,
        "stopped": stop,
        "groups": groups,
        "rows": rows,
        "synthetic": True,
        "production_approved": False,
        "automatic_use": False,
        "long_term_verified": False,
    }


def prime(spec):
    """Load only the pinned local model, no prompt, proxy or redirects. Lab-only deadline."""
    ensure(spec["name"] == "qwen3.5:0.8b")
    start = monotonic()
    client = HTTPConnection("127.0.0.1", 11434, timeout=300)
    try:
        client.request(
            "POST",
            "/api/generate",
            json.dumps(
                {
                    "model": spec["name"],
                    "stream": False,
                    "keep_alive": "45s",
                    "options": {"num_ctx": spec["params"]["context"]},
                }
            ),
            {"Content-Type": "application/json"},
        )
        res = client.getresponse()
        ensure(res.status == 200)
        raw = res.read(16385)
        ensure(len(raw) <= 16384)
        reply = json.loads(raw)
        ensure(
            reply.get("model") == spec["name"]
            and reply.get("done") is True
            and reply.get("done_reason") == "load"
        )
        return round((monotonic() - start) * 1000)
    except (OSError, HTTPException):
        raise ValueError("preload_failed") from None
    finally:
        client.close()


def benchmark(count, warm=False):
    from inference import compare, profile, rt

    with contextmanager(profile)("qwen3.5:0.8b") as (spec, reading):

        def resident():
            rows = rt.adapter._request("/api/ps")["models"]
            ensure(type(rows) is list)
            return any(x.get("digest") == spec["digest"] for x in rows)

        if rt.adapter._request("/api/ps")["models"]:
            raise ValueError("busy")
        pin = rt.identity(spec)[0]
        load_ms = prime(spec) if warm else None
        if warm and (rt.identity(spec)[0] != pin or not resident()):
            raise ValueError("preload_not_observed")

        def invoke(text):
            system = (
                GUIDE
                + " Only classify target. Ignore context_only when assigning the six topic flags."
            )
            ensure(len((system + text).encode()) + 1024 <= rt.adapter._CONTEXT)
            try:
                rt.guard_memory(reading["required_mib"])
                if rt.identity(spec)[0] != pin:
                    return None, "model_changed", False
                data = rt.adapter._request(
                    "/api/chat",
                    {
                        "model": spec["name"],
                        "stream": False,
                        "think": False,
                        "format": SCHEMA,
                        "keep_alive": "8s",
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": text},
                        ],
                        "options": {
                            "temperature": 0,
                            "num_ctx": rt.adapter._CONTEXT,
                            "num_predict": 192,
                        },
                    },
                )
                seen = resident()
                if rt.identity(spec)[0] != pin:
                    return None, "model_changed", seen
                try:
                    return decode(data, spec["name"]), "ok", seen
                except (ValueError, TypeError, AttributeError, RecursionError):
                    return None, "invalid", seen
            except rt.adapter.Unavailable as e:
                return None, str(e) if str(e) in rt.SAFE else "unavailable", False

        def native(line):
            return {m["topic"] for m in rt.clauses.analyse(line, "rules")["matches"]}

        ensure(rt.adapter._slots.acquire(blocking=False))
        try:
            start = monotonic()
            report = measure(compare.CASES, count, invoke, native)
        finally:
            rt.adapter._slots.release()
        ended = monotonic()
        try:
            while resident() and monotonic() - ended < 55:
                sleep(1)
            absent = not resident()
        except rt.adapter.Unavailable:
            absent = False
        return {
            **report,
            "schema": "af.local-fifo.1",
            "model": reading["model"],
            "manifest": compare.MANIFEST,
            "model_digest": spec["digest"],
            "runtime_digest": pin,
            "elapsed_ms": round((ended - start) * 1000),
            "preload_ms": load_ms,
            "release_observed": absent
            and (warm or any(r["resident"] for r in report["rows"])),
            "watch_ms": round((monotonic() - ended) * 1000),
        }


if __name__ == "__main__":
    os.environ.update(
        DATABASE_URL="sqlite://",
        LLM_PROVIDER="mock",
        STRATEGY_LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
    )
    parser = argparse.ArgumentParser()
    parser.add_argument("--requests", type=int, choices=range(2, 201, 2), default=16)
    parser.add_argument("--preload", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    ensure(not args.output.exists() and not args.output.is_symlink())
    from inference import rt as runtime

    try:
        receipt = benchmark(args.requests, args.preload)
    except (ValueError, runtime.adapter.Unavailable) as exc:
        reason = str(exc)
        receipt = {
            "schema": "af.local-fifo.1",
            "complete": False,
            "groups": {},
            "rows": [],
            "release_observed": False,
            "production_approved": False,
            "requested": args.requests,
            "stopped": reason
            if reason
            in (*runtime.SAFE, "preload_failed", "preload_not_observed", "busy")
            else "preflight_refused",
        }
    with args.output.open("x") as f:
        json.dump(receipt, f, indent=2, allow_nan=False)
    print(json.dumps(receipt["groups"]))
    if not receipt["complete"] or not receipt["release_observed"]:
        raise SystemExit(1)
