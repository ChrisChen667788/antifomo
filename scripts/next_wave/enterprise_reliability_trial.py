"""Compare frozen retrieval policies. Only automatic whole-answer matches count."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from enterprise_finder import search
from enterprise_finder_language import SEEDS
from enterprise_semantic_trial import HERE, data
from forecast_io import ensure

FILES = [
    f"enterprise_{key}.py"
    for key in (
        "request_model",
        "reliable",
        "settlement",
        "billing_math",
        "intent_context",
        "calibration",
        "reasoning",
        "quantities",
        "balance",
        "itemized",
        "budget_review",
        "finder_language",
        "finder_bge",
        "vocabulary",
        "variance",
        "finder",
    )
] + ["enterprise_finder_seeds.json", "enterprise_request_model.json"]


def old_sets():
    for tag, groups in (
        ("variance", ("questions", "holdout", "probe")),
        ("finder", ("sales", "service")),
        *(
            (name, ("sales", "service", "challenge"))
            for name in (
                "semantic",
                "unseen",
                "final",
                "reliable",
                "reliability_holdout",
                "reliability_final",
            )
        ),
    ):
        for group in groups:
            yield HERE / f"enterprise_{tag}_{group}.json"


def evaluate(cases, generation, model=None, *, group=""):
    # The independent authors specified these strata before the freeze was opened.
    # Use them only after inference, never as routing inputs.
    audit = []
    if group:
        ensure(len(cases) == 60)
    summary = Counter(
        {
            k: 0
            for k in [
                "exact",
                "positive_exact",
                "false_referrals",
                "negative_prompts",
                "positive_blank",
                "multi_exact",
                "stable_tp",
                "stable_fp",
                "clarifications",
                "exact_with_prompt",
            ]
        }
    )
    kinds = Counter()
    models = Counter()
    ms = []
    errors = []
    for pos, (q, label) in enumerate(cases.items(), 1):
        start = perf_counter()
        r = search({"_generation": generation, "_finder_model": model}, q, "交付")
        ms.append((perf_counter() - start) * 1000)
        models[r["model"]] += 1
        guide = r.get("guidance", {})
        if guide:
            kinds[guide["kind"]] += 1
        predicted = sorted(r["routes"])
        expected = sorted(label.split())
        exact = predicted == expected
        question = bool(guide.get("question"))
        options = guide.get("options", [])
        if group:
            stratum = "business"
            if group.endswith("_challenge.json") and pos > 30:
                stratum = (
                    "pending"
                    if pos <= 40
                    else "incompatible"
                    if pos <= 50
                    else "different"
                    if pos <= 55
                    else "non_cost"
                )
            elif not group.endswith("_challenge.json") and pos > 45:
                stratum = (
                    "field" if pos <= 50 else "report" if pos <= 55 else "definition"
                )
            ensure(bool(expected) == (stratum == "business"))
            audit.append(
                {
                    "n": pos,
                    "stratum": stratum,
                    "kind": guide.get("kind"),
                    "ask": question,
                    "options": options,
                    "balance": r["comparison"]["status"],
                    "exact": exact,
                    "origin": guide.get("origin"),
                    "automatic": predicted,
                }
            )
        summary["exact"] += exact
        summary["positive_exact"] += int(bool(expected) and exact)
        summary["positive_blank"] += int(bool(expected) and not predicted)
        summary["false_referrals"] += int(not expected and bool(predicted))
        summary["negative_prompts"] += int(not expected and bool(options))
        summary["multi_exact"] += int(len(expected) > 1 and exact)
        summary["stable_tp"] += int("stable" in predicted and "stable" in expected)
        summary["stable_fp"] += int("stable" in predicted and "stable" not in expected)
        summary["clarifications"] += int(question)
        summary["exact_with_prompt"] += int(question and exact)
        if not exact:
            errors.append({"n": pos, "expected": expected, "predicted": predicted})
    ensure(not models["unavailable"])
    return {
        **summary,
        "model": models,
        "audit": audit,
        "kinds": kinds,
        "errors": errors,
        "p95_ms": round(sorted(ms)[int(0.95 * (len(ms) - 1))], 2),
    }


def trial(model=None):
    seen = {q for group in SEEDS.values() for q in group}
    cohorts = {}
    total = {}
    for cohort in ["development", "fresh"]:
        groups = {}
        paths = (
            old_sets()
            if cohort == "development"
            else [
                HERE / f"enterprise_reliability_audit_{s}.json"
                for s in ("sales", "service", "challenge")
            ]
        )
        for path in paths:
            cases = data(path)
            ensure(not seen.intersection(cases))
            seen.update(cases)
            name = path.name if cohort == "fresh" else ""
            result = {
                "count": len(cases),
                "sha256": sha256(path.read_bytes()).hexdigest(),
                "multi": sum(len(x.split()) > 1 for x in cases.values()),
                "negative": sum(not x for x in cases.values()),
                "stable": sum("stable" in x.split() for x in cases.values()),
                "v18": evaluate(cases, 18, group=name),
                "local": evaluate(cases, 19, group=name),
            }
            if model is not None and cohort == "fresh":
                result.update(
                    v18_hybrid=evaluate(cases, 18, model, group=name),
                    hybrid=evaluate(cases, 19, model, group=name),
                )
            groups[path.name] = result
        cohorts[cohort] = groups
        total[cohort] = {}
        for row in groups.values():
            for k, v in row.items():
                if type(v) is int:
                    total[cohort][k] = total[cohort].get(k, 0) + v
                if type(v) is dict:
                    total[cohort].setdefault(k, Counter()).update(
                        {name: x for name, x in v.items() if type(x) is int}
                    )
    ensure(total["development"]["count"] == 1360 and total["fresh"]["count"] == 180)
    return {
        "synthetic": True,
        "production_approved": False,
        "generation": 19,
        "engine": {k: sha256((HERE / k).read_bytes()).hexdigest() for k in FILES},
        "totals": total,
        "sets": cohorts["fresh"],
        "development": cohorts["development"],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bge-dir", type=Path)
    args = p.parse_args()
    model = None
    if args.bge_dir:
        from enterprise_finder_bge import from_directory

        model = from_directory(args.bge_dir)
        ensure(callable(model))
    print(json.dumps(trial(model), indent=2))


if __name__ == "__main__":
    main()
