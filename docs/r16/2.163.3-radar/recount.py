"""Recompute the public source study. No network, third-party packages or original bodies."""
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import argparse
import json

ROOT = Path(__file__).parent


def ratio(a, b, scale=100):
    return float((Decimal(a) * scale / b).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if b else None


def evaluate(items, rule, minutes, hourly):
    assessed = [s for s in items if s["verdict"] in ("valid", "invalid")]
    tp = sum(bool(s[rule]) and s["verdict"] == "valid" for s in assessed)
    fp = sum(bool(s[rule]) and s["verdict"] == "invalid" for s in assessed)
    fn = sum(not s[rule] and s["verdict"] == "valid" for s in assessed)
    tn = len(assessed) - tp - fp - fn
    selected = sum(bool(s[rule]) for s in items)
    expense = selected * minutes * hourly
    return dict(TP=tp, FP=fp, FN=fn, TN=tn, comparable=len(assessed),
                precision_pct=ratio(tp, tp + fp), false_discovery_pct=ratio(fp, tp + fp),
                false_positive_pct=ratio(fp, fp + tn), miss_pct=ratio(fn, tp + fn),
                queue=selected, outside_comparison=selected - tp - fp,
                minutes=selected * minutes, CNY=ratio(expense, 60, 1),
                CNY_per_valid=ratio(expense, 60 * tp, 1))


def report(minutes, hourly):
    data = json.loads((ROOT / "sample.json").read_bytes())
    rows = data["rows"]
    assert len({s["url"] for s in rows}) == len(rows)
    assert len({s["sha256"] for s in rows}) == len(rows)
    assert sum(s["read"] for s in data["sources"]) - len(rows) == data["repeated"]
    assert minutes > 0 and hourly > 0
    results = {}
    for mode in ("all", "unseen", "earlier"):
        subset = [s for s in rows if mode == "all" or (s["batch"] == "confirm") == (mode == "unseen")]
        results[mode] = dict(
            counts=dict(Counter(s["verdict"] for s in subset)),
            old=evaluate(subset, 'old', minutes, hourly),
            frozen=evaluate(subset, 'frozen', minutes, hourly),
            new=evaluate(subset, 'new', minutes, hourly),
        )
    return dict(synthetic_time=True, people_minutes_per_notice=minutes, hourly_CNY=hourly, groups=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--minutes", type=int, default=4)
    cli.add_argument("--hourly", type=int, default=120)
    args = cli.parse_args()
    print(json.dumps(report(args.minutes, args.hourly), indent=2, ensure_ascii=False))
