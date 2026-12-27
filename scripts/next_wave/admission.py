"""Read-only synthetic evidence review. This command cannot enable a model."""

from collections import Counter
from math import ceil

from forecast_io import Parser, ensure, load, run


def summarize(batch, trial):
    ensure(batch["synthetic"] is True and trial["synthetic"] is True)
    ensure(
        batch["model"]["model"] == trial["model"]
        and trial["schema"] == "boolean-topic-map/1"
    )
    ensure(trial["automatic_use"] is False)
    evidence = batch["records"]
    ensure(batch["complete"] is True and len(evidence) == 100)
    latency = {"short": [], "long": []}
    counts = Counter()
    fallback = 0
    for seq, item in enumerate(evidence, 1):
        ensure(type(item["n"]) is int and item["n"] == seq)
        ensure(type(item["lines"]) is int and item["lines"] == (1 if seq % 2 else 24))
        value = item["elapsed_ms"]
        ensure(type(value) is int and value >= 0)
        latency["short" if seq % 2 else "long"].append(value)
        status = item["status"]
        ensure(
            status
            in {
                "invalid",
                "incomplete",
                "schema_valid",
                "timeout",
                "unavailable",
                "busy",
                "low_memory",
                "model_changed",
                "budget",
            }
        )
        counts[status] += 1
        if status != "schema_valid":
            ensure(item["native_fallback"] is True)
            fallback += 1
    ensure(counts["schema_valid"] == batch["schema_valid"])
    results = trial["rows"]
    expected = {
        "S01": "sales",
        "S02": "sales",
        "P01": "presales",
        "P02": "presales",
        "D01": "delivery",
        "D02": "delivery",
        "H01": "service",
        "H02": "service",
    }
    ensure(
        len(results) == len(expected)
        and {r["case"]: r["role"] for r in results} == expected
    )
    for r in results:
        ensure(
            all(
                type(r[k]) is bool
                for k in ("schema_valid", "model_exact", "native_exact")
            )
        )
        if not r["schema_valid"]:
            ensure(
                not r["model_exact"]
                and r["critical_misses"] is None
                and r["extra"] is None
            )
        else:
            for k in ("critical_misses", "extra"):
                ensure(type(r[k]) is int and 0 <= r[k] <= 6)
                ensure(not r["model_exact"] or r[k] == 0)
    for key in ("schema_valid", "model_exact", "native_exact"):
        ensure(type(trial[key]) is int and sum(r[key] for r in results) == trial[key])
    losses = [r["case"] for r in results if r["critical_misses"]]
    ensure(
        sum(r["critical_misses"] or 0 for r in results)
        == trial["critical_misses_valid_only"]
    )
    blockers = []
    if fallback:
        blockers.append("mixed_batch_rejected")
    if trial["schema_valid"] != len(results):
        blockers.append("unreadable_prediction")
    if losses:
        blockers.append("critical_condition_omitted")
    if trial["model_exact"] <= trial["native_exact"]:
        blockers.append("no_observed_advantage")
    return {
        "synthetic": True,
        "model": trial["model"],
        "status_counts": dict(counts),
        "fallback_requests": fallback,
        "p95_ms": {k: sorted(v)[ceil(0.95 * len(v)) - 1] for k, v in latency.items()},
        "critical_cases": losses,
        "model_exact": trial["model_exact"],
        "native_exact": trial["native_exact"],
        "extra_predictions": sum(r["extra"] or 0 for r in results),
        "sample_size": len(results),
        "observed_blockers": blockers,
        "policy": "keep_native",
        "independent_validation_required": True,
        "automatic_use": False,
        "production_approved": False,
    }


def main():
    parser = Parser(description=__doc__)
    parser.add_argument("mixed")
    parser.add_argument("trial")
    args = parser.parse_args()
    return summarize(load(args.mixed), load(args.trial))


if __name__ == "__main__":
    run(main)
