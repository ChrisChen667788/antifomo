"""Held-out ledger triads. Compute status accuracy separately from referral recall."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from enterprise_reasoning import route as v18
from enterprise_reliability_trial import FILES, HERE
from enterprise_reliable import route as v19
from forecast_io import ensure

SOURCE = Path(__file__).with_suffix(".json")
DIGEST = "ec2654b92cb5b8097eea33e502ef1be402965b77dc87fb3c7611422b72bd4d0d"


def score():
    raw = SOURCE.read_bytes()
    ensure(sha256(raw).hexdigest() == DIGEST)
    cases = json.loads(raw)
    ensure(Counter(cases.values()) == {"equal": 20, "different": 20, "ambiguous": 20})
    totals = {}
    for name, func in (("v18", v18), ("v19", v19)):
        results = []
        for i, (q, gold) in enumerate(cases.items(), 1):
            answer = func(q)
            status = answer["comparison"]["status"]
            results.append(
                {
                    "number": i,
                    "gold": gold,
                    "status": status,
                    "auto": "stable" in answer["routes"],
                    "prompt": bool(answer.get("guidance", {}).get("question")),
                }
            )
        totals[name] = {
            "exact": sum(r["status"] == r["gold"] for r in results),
            "matrix": {
                g: dict(Counter(r["status"] for r in results if r["gold"] == g))
                for g in sorted(set(cases.values()))
            },
            "stable_tp": sum(r["auto"] and r["gold"] == "equal" for r in results),
            "stable_fp": sum(r["auto"] and r["gold"] != "equal" for r in results),
            "ambiguous_with_prompt": sum(
                r["gold"] == r["status"] == "ambiguous" and r["prompt"] for r in results
            ),
            "audit": results,
        }
    return {
        "synthetic": True,
        "production_approved": False,
        "source": DIGEST,
        "engine": {k: sha256((HERE / k).read_bytes()).hexdigest() for k in FILES},
        "results": totals,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2))
