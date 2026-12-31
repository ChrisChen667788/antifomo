"""Aggregate local fieldcheck exports by anonymous site. Never export paths or rows."""

import argparse
import json
from collections import Counter
from pathlib import Path

from enterprise_fieldcheck import CAUSES, KINDS, ROLES
from forecast_io import ensure

ARMS = ("baseline", "candidate")


def unique(pairs):
    ensure(len(pairs) == len(dict(pairs)))
    return dict(pairs)


def labels(x):
    ensure(type(x) is list and all(type(k) is str and k in CAUSES for k in x))
    ensure(x == sorted(set(x)))
    return set(x)


def check(sample, kind):
    ensure(
        type(sample) is dict
        and set(sample)
        == {"version", "verified_real", "expected", "comparison", "role", "kind"}
    )
    ensure(
        type(sample["version"]) is int
        and sample["version"] == 1
        and sample["verified_real"] is False
    )
    ensure(sample["role"] in ROLES and sample["kind"] == kind)
    expected = labels(sample["expected"])
    match = {}
    rows = sample["comparison"]
    ensure(type(rows) is dict and set(rows) == set(ARMS))
    for arm in ARMS:
        r = rows[arm]
        ensure(
            type(r) is dict and set(r) == {"guess", "exact", "missed", "extra", "model"}
        )
        got = labels(r["guess"])
        ensure(
            labels(r["missed"]) == expected - got
            and labels(r["extra"]) == got - expected
        )
        ensure(type(r["model"]) is str and r["exact"] is (expected == got))
        match[arm] = got
    return expected, match


def summarize(folders, kind):
    ensure(kind in KINDS and len(folders) >= 2)
    sites = set()
    files = set()
    counts = {arm: Counter() for arm in ARMS}
    averages = Counter()
    outcomes = Counter({"gain": 0, "loss": 0, "unchanged": 0})
    for folder in folders:
        ensure(
            not folder.is_symlink()
            and folder.is_dir()
            and folder.resolve() not in sites
        )
        sites.add(folder.resolve())
        rows = sorted(folder.glob("*.json"))
        ensure(5 <= len(rows) <= 10000)
        hits = Counter()
        for f in rows:
            ensure(f.is_file() and not f.is_symlink() and f.stat().st_size <= 8192)
            key = f.stat().st_dev, f.stat().st_ino
            ensure(key not in files)
            files.add(key)
            expected, pred = check(
                json.loads(f.read_text(encoding="utf8"), object_pairs_hook=unique), kind
            )
            for arm, got in pred.items():
                exact = expected == got
                hits[arm] += exact
                counts[arm].update(
                    {
                        "exact": int(exact),
                        "multi": int(len(expected) > 1),
                        "multi_exact": int(len(expected) > 1 and exact),
                        "negative": int(not expected),
                        "false_referrals": int(not expected and bool(got)),
                        "stable": int("stable" in expected),
                        "stable_hit": int("stable" in expected & got),
                        "stable_fp": int("stable" in got - expected),
                    }
                )
            diff = int(pred["candidate"] == expected) - int(
                pred["baseline"] == expected
            )
            outcomes[("unchanged", "gain", "loss")[diff]] += 1
        for arm in ARMS:
            averages[arm] += hits[arm] / len(rows)
    return {
        "declared_kind": kind,
        "verified_real": False,
        "production_approved": False,
        "folders": len(sites),
        "files": len(files),
        "pairs": dict(outcomes),
        "outcomes": {
            k: dict(counts[k], macro_exact=round(averages[k] / len(sites), 5))
            for k in ARMS
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--declared-redacted",
        action="store_true",
        help="Only accept exports marked as authorized deidentified samples.",
    )
    p.add_argument("folders", type=Path, nargs="+")
    args = p.parse_args()
    try:
        result = summarize(args.folders, KINDS[int(args.declared_redacted)])
    except (ValueError, OSError, TypeError, RecursionError):
        p.error(
            "Invalid or inconsistent samples. Use 2+ distinct folders of 5+ exports each, from the same source type."
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
