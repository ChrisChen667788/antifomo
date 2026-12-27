"""Benchmark fixed local clause classification with strict per-batch decoding."""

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


def evaluate(size, predict):
    ensure(type(size) is int and size in {1, 2, 4, 8})
    results = []
    skipped = 0
    start = monotonic()
    for offset in range(0, len(compare.CASES), size):
        part = compare.CASES[offset : offset + size]
        try:
            pairs = rt.validate(predict([row[2] for row in part]), len(part))
        except rt.adapter.Unavailable as exc:
            if str(exc) != "invalid":
                raise
            pairs = None
        for i, (identity, _, text, expected, hard) in enumerate(part, 1):
            if pairs is None:
                actual = {
                    r["topic"] for r in rt.clauses.analyse(text, "rules")["matches"]
                }
                skipped += 1
            else:
                actual = {t for n, t in pairs if n == i}
            results.append(
                {
                    "case": identity,
                    "fallback": pairs is None,
                    "exact": actual == set(expected),
                    "missed": len(set(expected) - actual),
                    "critical": len(set(hard) - actual),
                    "extra": len(actual - set(expected)),
                }
            )
    return {
        "batch": size,
        "elapsed_ms": round((monotonic() - start) * 1000),
        "fallback_lines": skipped,
        "model_exact": sum(r["exact"] and not r["fallback"] for r in results),
        "with_rules_exact": sum(r["exact"] for r in results),
        "critical": sum(r["critical"] for r in results),
        "cases": results,
    }


def main():
    parser = Parser(description=__doc__)
    parser.add_argument("mode", choices=["trial"])
    parser.parse_args()
    report = {
        "comparisons": [],
        "synthetic": True,
        "selected": "native_rules",
        "manifest": compare.MANIFEST,
    }
    try:
        with contextmanager(profile)("qwen3.5:0.8b") as (spec, reading):
            report["profile"] = reading
            identity = rt.identity(spec)

            def predict(lines):
                rt.guard_memory(reading["required_mib"])
                if not rt.budget(lines)["fits"] or identity != rt.identity(spec):
                    raise rt.adapter.Unavailable("not_verified")
                pairs, _ = rt.classify(spec, lines)
                if identity != rt.identity(spec):
                    raise rt.adapter.Unavailable("model_changed")
                return pairs

            for size in (8, 4, 2, 1):
                report["comparisons"].append(evaluate(size, predict))
    except rt.adapter.Unavailable as exc:
        report["stopped"] = str(exc) if str(exc) in rt.SAFE else "invalid"
    return report


if __name__ == "__main__":
    run(main)
