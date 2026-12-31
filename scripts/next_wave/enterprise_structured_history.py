"""Replay public historical data explicitly. This is training data, never a blind test."""

import json
from collections import Counter

from enterprise_reliability_trial import HERE, data, old_sets
from enterprise_reliable import route as baseline
from enterprise_structured import route as candidate


def run():
    queries = set()
    drift = []
    counts = Counter()
    for path in [
        *old_sets(),
        *sorted(HERE.glob("enterprise_reliability_audit_*.json")),
    ]:
        for index, (text, target) in enumerate(data(path).items(), 1):
            if text in queries:
                raise ValueError("Duplicate historical query")
            queries.add(text)
            before = sorted(baseline(text)["routes"])
            after = sorted(candidate(text)["routes"])
            wanted = sorted(target.split())
            counts["n"] += 1
            counts["baseline_exact"] += before == wanted
            counts["candidate_exact"] += after == wanted
            counts["gained"] += before != wanted == after
            counts["regressed"] += before == wanted != after
            counts["false_stable"] += "stable" in after and "stable" not in wanted
            if before == wanted != after:
                drift.append(
                    {
                        "source": path.name,
                        "index": index,
                        "expected": wanted,
                        "actual": after,
                    }
                )
    if len(queries) != 1540:
        raise ValueError("Historical cohort changed")
    return {"sample": "in_sample", "counts": counts, "regressions": drift}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
