"""Measure whole-query label sets and false referrals without project records."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from enterprise_finder_language import SEEDS, classify
from enterprise_reasoning import route
from enterprise_variance import CAUSES, intent
from forecast_io import ensure

HERE = Path(__file__).parent


def data(path):
    def pairs(rows):
        ensure(len(dict(rows)) == len(rows))
        return dict(rows)

    cases = json.loads(path.read_text(), object_pairs_hook=pairs)
    ensure(
        type(cases) is dict
        and cases
        and all(
            type(v) is str
            and set(v.split()) <= set(CAUSES)
            and len(v.split()) == len(set(v.split()))
            for v in cases.values()
        )
    )
    return cases


def measure(cases, model=None, *, legacy=False):
    errors = []
    correct = abstain = misroute = multi = positive = npred = ntarget = tp = 0
    times = []
    routes = {}
    for n, (query, labels) in enumerate(cases.items(), 1):
        target = set(labels.split())
        clock = perf_counter()
        if model == "literal":
            pred = {k for k, (v, _, _) in CAUSES.items() if v in query}
        elif model == "v14":
            pred = intent(query)
        else:
            result = (classify if legacy else route)(query, model=model)
            pred = set(result["routes"])
            key = result["model"]
            routes[key] = routes.get(key, 0) + 1
        times.append((perf_counter() - clock) * 1000)
        npred += len(pred)
        ntarget += len(target)
        tp += len(target & pred)
        correct += int(target == pred)
        positive += int(bool(target))
        multi += int(len(target) > 1 and pred == target)
        abstain += int(not pred)
        misroute += int(not target and bool(pred))
        if pred != target:
            errors.append(
                {"n": n, "expected": sorted(target), "predicted": sorted(pred)}
            )
    return {
        "exact": correct,
        "on_topic_exact": correct - (len(cases) - positive - misroute),
        "multi_exact": multi,
        "false_referrals": misroute,
        "abstained": abstain,
        "extra_labels": npred - tp,
        "missed_labels": ntarget - tp,
        "micro_f1": round(2 * tp / max(1, npred + ntarget), 4),
        "timing_ms_p95": round(sorted(times)[int(0.95 * (len(times) - 1))], 2),
        "model": routes,
        "errors": errors,
    }


def evaluate(paths, model=None):
    seen = {q for examples in SEEDS.values() for q in examples}
    datasets = {}
    for path in paths:
        cases = data(path)
        duplicate = seen.intersection(cases)
        ensure(not duplicate and path.name not in datasets)
        seen.update(cases)
        d = {
            "count": len(cases),
            "sha256": sha256(path.read_bytes()).hexdigest(),
            "multi": sum(len(x.split()) > 1 for x in cases.values()),
            "unrelated": sum(not x for x in cases.values()),
        }
        for key, worker in [("literal", "literal"), ("v14", "v14"), ("local", None)]:
            d[key] = measure(cases, worker)
        d["v16"] = measure(cases, legacy=True)
        if model:
            d["v16_hybrid"] = measure(cases, model, legacy=True)
            ensure(not d["v16_hybrid"]["model"].get("unavailable"))
            d["hybrid"] = measure(cases, model)
            ensure(not d["hybrid"]["model"].get("unavailable"))
        datasets[path.name] = d
    return datasets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bge-dir", type=Path)
    parser.add_argument("extra", type=Path, nargs="*")
    args = parser.parse_args()
    model = None
    load_time = 0
    if args.bge_dir:
        from enterprise_finder_bge import from_directory

        start = perf_counter()
        model = from_directory(args.bge_dir)
        ensure(callable(model))
        load_time = round(perf_counter() - start, 2)
    paths = [
        HERE / f"enterprise_variance_{tag}.json"
        for tag in ("questions", "holdout", "probe")
    ]
    paths.extend(HERE / f"enterprise_finder_{x}.json" for x in ("sales", "service"))
    files = [
        HERE / f"enterprise_finder_{name}"
        for name in ("language.py", "seeds.json", "bge.py")
    ]
    files.extend(
        HERE / f"enterprise_{x}.py"
        for x in ("balance", "quantities", "itemized", "reasoning", "variance")
    )
    print(
        json.dumps(
            {
                "synthetic": True,
                "production_approved": False,
                "engine": {p.name: sha256(p.read_bytes()).hexdigest() for p in files},
                "build_seconds": load_time,
                "sets": evaluate(paths + args.extra, model),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
