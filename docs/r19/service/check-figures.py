"""Synthetic independent rational-arithmetic check. Run with the backend's Python 3.11."""

import hashlib
import json
import os
from fractions import Fraction
from math import ceil, floor
from pathlib import Path
from random import Random
import sys
from types import SimpleNamespace

BASE = Path(__file__).resolve().parents[3] / "backend"
sys.path.insert(0, str(BASE))
os.environ.update(DATABASE_URL="sqlite://", WECHAT_AGENT_AUTO_START="false", LANGSMITH_TRACING="false")
from app.services.commercial_impact import figures


def half_away(value):
    return (1 if value >= 0 else -1) * floor(abs(value) + Fraction(1, 2))


def main():
    rng = Random(2432)
    summary = dict(seed=2432, groups=0, pairs=0, scenarios=0, negative=0, no_positive_margin=0)
    summary["sha256"] = hashlib.sha256(
        (BASE / "app/services/commercial_impact.py").read_bytes()
    ).hexdigest()
    for _ in range(2500):
        size = rng.randint(2, 60)
        rows = [
            SimpleNamespace(
                before=rng.randint(1, 14400),
                after=rng.randint(0, 10400),
                rework=rng.randint(0, 1200),
                quality=rng.choice(["met", "met", "met", "failed"]),
            )
            for _ in range(size)
        ]
        fees = rng.choice([0, rng.randint(0, 10**10)])
        rate = rng.randint(1, 10**7)
        volume = rng.randint(size, 10**6)
        stats = figures(SimpleNamespace(pairs=rows, cost_fen=fees, hourly_fen=rate, volume=volume))
        credits = sorted(
            (r.before if r.quality == "met" else min(r.before, r.after + r.rework)) - r.after - r.rework
            for r in rows
        )
        assert stats["without_best"] == sum(credits[:-1])
        assert stats["median"] == (credits[(size - 1) // 2] + credits[size // 2]) / 2
        assert stats["credit"] == sum(credits)
        for ratio, s in zip([25, 50, 100], stats["scenarios"], strict=True):
            assert ratio == s["share"]
            unit = sum(Fraction(c * ratio, 100) if c > 0 else c for c in credits) * Fraction(
                rate, 60 * size
            )
            assert s["net_fen"] == half_away(unit * volume) - fees
            assert s["break_even"] == (ceil(fees / unit) if unit > 0 else None)
            if unit > 0:
                assert (s["break_even"] - 1) * unit < fees <= s["break_even"] * unit
            summary["negative"] += s["net_fen"] < 0
            summary["no_positive_margin"] += unit <= 0
            summary["scenarios"] += 1
        summary["groups"] += 1
        summary["pairs"] += size
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
