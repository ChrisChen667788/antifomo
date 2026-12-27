"""Opt-in bounded mixed-length local benchmark. No project data or remote endpoints."""

import os
from contextlib import contextmanager
from time import monotonic

from forecast_io import Parser, ensure, run

if __name__ == "__main__":
    os.environ.update(
        DATABASE_URL="sqlite://",
        LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
    )

from inference import compare, profile, rt


def sample(index):
    corpus = [r[2] for r in compare.CASES]
    if index % 2 == 0:
        return [corpus[(index // 2) % len(corpus)]]
    lines = corpus * 3
    while lines and not rt.budget(lines)["fits"]:
        lines.pop()
    ensure(len(lines) > 1)
    return lines


def measure(count):
    ensure(type(count) is int and 2 <= count <= 100)
    report = {
        "synthetic": True,
        "records": [],
        "complete": False,
        "long_term_verified": False,
    }
    origin = monotonic()
    try:
        with contextmanager(profile)("qwen3.5:0.8b") as (spec, reading):
            report["model"] = reading
            fingerprint, _ = rt.identity(spec)
            for n in range(count):
                lines = sample(n)
                start = monotonic()
                record = {
                    "n": n + 1,
                    "lines": len(lines),
                    "available_before_mib": rt.free_mib(),
                    "elapsed_start_ms": round((start - origin) * 1000),
                }
                try:
                    rt.guard_memory(reading["required_mib"])
                    if rt.identity(spec)[0] != fingerprint:
                        raise rt.adapter.Unavailable("model_changed")
                    pairs, _ = rt.classify(spec, lines)
                    rt.validate(pairs, len(lines))
                    if rt.identity(spec)[0] != fingerprint:
                        raise rt.adapter.Unavailable("model_changed")
                    record["status"] = "schema_valid"
                except rt.adapter.Unavailable as e:
                    record["status"] = str(e) if str(e) in rt.SAFE else "invalid"
                    record["native_fallback"] = all(
                        "matches" in rt.clauses.analyse(line, "rules") for line in lines
                    )
                record.update(
                    elapsed_ms=round((monotonic() - start) * 1000),
                    available_after_mib=rt.free_mib(),
                )
                report["records"].append(record)
                if record["status"] in {
                    "low_memory",
                    "model_changed",
                    "timeout",
                    "busy",
                    "unavailable",
                }:
                    break
    except (ValueError, TypeError, AttributeError, rt.adapter.Unavailable):
        report["blocked"] = True
    report["complete"] = len(report["records"]) == count
    report["schema_valid"] = sum(
        r["status"] == "schema_valid" for r in report["records"]
    )
    return report


def main():
    cli = Parser(description=__doc__)
    cli.add_argument("count", type=int)
    return measure(cli.parse_args().count)


if __name__ == "__main__":
    run(main)
