"""Compare the deployed ranker and opt-in field support using identical sources and citation budgets."""

import argparse
import json
from collections import Counter
from pathlib import Path

from r5_field_check_replay import LABELS, compare, sha, synthetic_rows
from app.services import commercial_quality as quality


HOLDOUT = LABELS / "field-check-signature-holdout.json"
HOLDOUT_SHA = "e8deaabdf28391604c7e458fc7230870d5afc865c057314c77b9e0c30fdf2d01"
PANELS = ("original35", "additional20", "unseen8", "sealed10")
METHODS = ("ranked", "field_checked")


def measure(manifest):
    assert sha(HOLDOUT.read_bytes()) == HOLDOUT_SHA, "Sealed test fixture changed"
    fixture = json.loads(HOLDOUT.read_text())
    results = {}
    for method in METHODS:
        if manifest:
            rows = compare(manifest, method)["rows"]
        else:
            previous = json.loads((LABELS / "field-check-independent.json").read_text())
            rows = synthetic_rows(quality, previous, "unseen8", method)
        rows.extend(synthetic_rows(quality, fixture, "sealed10", method))
        results[method] = rows
    cases = []
    for base, candidate in zip(*results.values(), strict=True):
        identity = {key: base[key] for key in ("case", "group", "answerable")}
        assert all(key_value == candidate[key] for key, key_value in identity.items())
        identity.update({
            name: {key: row[key] for key in ("outcome", "references")}
            for name, row in zip(METHODS, (base, candidate), strict=True)
        })
        cases.append(identity)
    summary = {}
    for panel in PANELS:
        sampled = [r for r in cases if r["group"] == panel]
        if sampled:
            summary[panel] = {
                method: {
                    subset: dict(Counter(r[method]["outcome"] for r in sampled if r["answerable"] == allowed))
                    for subset, allowed in (("answerable", True), ("unsupported", False))
                }
                for method in METHODS
            }
    return {
        "protocol": "Same frozen inputs, two citations per arm, exact source offsets checked. All labels are scoring-only. Sealed10 first evaluated after candidate freeze. Earlier 63 questions were available during development.",
        "methods": {"ranked": "lexical-v3 default", "field_checked": "lexical-v4-field-support opt-in quality comparison"},
        "holdout_fixture_sha256": HOLDOUT_SHA,
        "freeze_sha256": {
            "prior_quality_service": "1838efd1af229accac084cd157e8e2538318626e84fb5d20c73ed1b0a61327ed",
            "candidate_before_routing": "6b6ce3659be9c5b78c8fe004f6d71a75f47864c7191763a4cfcb9fc9c71e18f8",
            "candidate_field_support": "1314a2363c7507529bb122cefde2c0f790391ade7b8638244a3e858c0214f90b",
        },
        "human_raters": 0,
        "model_calls": 0,
        "summary": summary,
        "rows": cases,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="Authorized source list. Without it, run the two public synthetic panels.")
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    report = measure(args.manifest)
    args.receipt.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report["summary"], ensure_ascii=False))
