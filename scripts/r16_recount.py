"""Recompute the synthetic cycle from work intervals and ballot flags using stdlib only."""

import hashlib
import json
import sys
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path


def recount(raw, report):
    encoded = json.dumps(
        raw, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    if hashlib.sha256(encoded).hexdigest() != report["source_sha256"]:
        raise ValueError("source_digest")
    groups = defaultdict(lambda: defaultdict(int))
    seen = set()
    for x in raw:
        ident = (x["cohort"], x["pair"], x["arm"])
        if ident in seen:
            raise ValueError("duplicate_task")
        seen.add(ident)
        g = groups[x["role"], x["experience"], x["arm"]]
        passed = (
            x["outcome"] == "completed"
            and x["votes"] == ["pass", "pass"]
            and set(x["retold"]) == {"next_action", "stop_condition", "owner", "due_on"}
            and all(x["retold"].values())
        )
        g["assigned"] += 1
        g["qualified"] += passed
        g["retries"] += int(x["returned"])
        spent = Decimal(0)
        booked = set()
        for e in x["rows"]:
            if e["fee"]:
                spent += e["fee"][1]
            length = e["end"] - e["start"]
            if length <= 0:
                raise ValueError("invalid_interval")
            if e["phase"] == "wait":
                g["waiting"] += length
                continue
            if e["hourly_fen"] is None:
                raise ValueError("missing_rate")
            for minute in range(e["start"], e["end"]):
                marker = (e["actor"], minute)
                if marker in booked:
                    raise ValueError("overlap")
                booked.add(marker)
            spent += Decimal(e["hourly_fen"]) * length / 60
            g["minutes"] += length
            g["failed_minutes"] += length * int(not passed)
        g["total_fen"] += int(spent.quantize(Decimal(1), rounding=ROUND_HALF_UP))

    def require(ok):
        if not ok:
            raise ValueError("aggregate_mismatch")

    result = report["costs"]
    require(len(groups) == len(result["groups"]))
    for out in result["groups"]:
        k = out["role"], out["experience"], out["arm"]
        g = groups[k]
        require(all(out[key] == v for key, v in g.items()))
        require(sum(out["phase_minutes"].values()) == g["minutes"])
        require(
            out["unit_fen"]
            == int(
                (Decimal(g["total_fen"]) / g["qualified"]).quantize(
                    Decimal(1), rounding=ROUND_HALF_UP
                )
            )
        )
    checks = 0
    for comparison in result["comparisons"]:
        left, right = (
            groups.get((comparison["role"], comparison["experience"], a))
            for a in [comparison["base"], comparison["arm"]]
        )
        if (
            left
            and right
            and left["qualified"]
            == right["qualified"]
            == left["assigned"]
            == right["assigned"]
        ):
            delta = left["minutes"] - right["minutes"]
            require(
                comparison["saving_pct"] == round(delta * 100 / left["minutes"], 4)
                and comparison["net_minutes"] == delta
            )
            checks += 1
        else:
            require(comparison["saving_pct"] is None)
    return dict(tasks=len(seen), groups=len(groups), comparable=checks, actual_roi=None)


if __name__ == "__main__":
    base = Path(sys.argv[1])
    print(
        json.dumps(
            recount(
                *(
                    json.loads((base / f"2.163-{k}.json").read_text())
                    for k in ("observations", "report")
                )
            )
        )
    )
