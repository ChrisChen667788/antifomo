"""Prepare a blinded daily review or replay redacted R18/R19 notice receipts."""

import argparse
import json
import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
STAGES = ("first", "first_and_rescue", "priority")
OUTCOMES = {"valid", "invalid", "uncertain", "expired", "intent", "policy"}
CN = timezone(timedelta(hours=8))


def notices():
    history = json.loads((ROOT / "docs/r18/radar/public.json").read_bytes())["rows"]
    later = json.loads((ROOT / "docs/r19/radar/fresh.json").read_bytes())
    held = set(later["history_secondary"])
    if not held.issubset({r["sha256"] for r in history}):
        raise ValueError("unknown history row")
    for row in history:
        row["priority"] = row["first_and_rescue"] and row["sha256"] not in held
    combined = history + later["rows"]
    for key in ["url", "sha256"]:
        if len({row[key] for row in combined}) != len(combined):
            raise ValueError("duplicate " + key)
    for row in combined:
        when = datetime.fromisoformat(row["observed"])
        if when.tzinfo is None or not all(
            type(row.get(stage)) is bool for stage in STAGES
        ):
            raise ValueError("incomplete receipt")
        row["day"] = when.astimezone(CN).date().isoformat()
        row["channel"] = urlsplit(row["url"]).hostname
    return combined


def blind(rows):
    packet = [
        {k: row[k] for k in ("url", "sha256", "day")} | {"verdict": ""} for row in rows
    ]
    random.SystemRandom().shuffle(packet)
    return packet


def apply_labels(rows, packet):
    if not isinstance(packet, list) or any(
        not isinstance(r, dict)
        or set(r) != {"url", "sha256", "day", "verdict"}
        or r["verdict"] not in OUTCOMES
        for r in packet
    ):
        raise ValueError("review is incomplete or not a blind packet")
    outcomes = {(r["url"], r["sha256"], r["day"]): r["verdict"] for r in packet}
    expected = {(r["url"], r["sha256"], r["day"]) for r in rows}
    if len(outcomes) != len(packet) or set(outcomes) != expected:
        raise ValueError("review must cover every original item exactly once")
    return [
        dict(row, verdict=outcomes[row["url"], row["sha256"], row["day"]])
        for row in rows
    ]


def ratio(x, y):
    return round(x / y, 6) if y else None


def evaluate(rows, stage, review_seconds, rate_fen, collect_fen):
    if stage not in STAGES or any(
        type(n) is not int or not 0 <= n <= 10**8
        for n in (review_seconds, rate_fen, collect_fen)
    ):
        raise ValueError("invalid method or unit assumptions")
    stats = Counter()
    for r in rows:
        label = r["verdict"]
        picked = r[stage]
        if label not in OUTCOMES or type(picked) is not bool:
            raise ValueError("ambiguous outcome")
        stats["read"] += picked
        if label in ("valid", "invalid"):
            stats[
                ("t" if picked == (label == "valid") else "f")
                + ("p" if picked else "n")
            ] += 1
        else:
            stats["outside"] += 1
            stats["read_outside"] += picked
    tp, fp, fn, tn = [stats[k] for k in ("tp", "fp", "fn", "tn")]
    seconds = stats["read"] * review_seconds
    cost = Decimal(len(rows) * collect_fen) + Decimal(seconds) * rate_fen / 3600

    def money(fen):
        return str((fen / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    return {
        "total": len(rows),
        "selected": stats["read"],
        "excluded": stats["outside"],
        "selected_excluded": stats["read_outside"],
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": ratio(tp, tp + fp),
        "false_discovery_rate": ratio(fp, tp + fp),
        "false_positive_rate": ratio(fp, fp + tn),
        "miss_rate": ratio(fn, tp + fn),
        "review_minutes": ratio(seconds, 60),
        "estimated_cny": money(cost),
        "estimated_cny_per_confirmed": money(cost / tp) if tp else None,
        "review_minutes_per_confirmed": ratio(seconds, 60 * tp),
    }


def report(rows, seconds, rate, cost, source):
    channels = defaultdict(list)
    for r in rows:
        channels[r["channel"]].append(r)

    def scores(sample):
        return {stage: evaluate(sample, stage, seconds, rate, cost) for stage in STAGES}

    return {
        "labels": source,
        "observed_days_cn": sorted({r["day"] for r in rows}),
        "estimated": True,
        "assumptions": {
            "seconds_per_selected": seconds,
            "labor_fen_per_hour": rate,
            "collection_fen_per_observed": cost,
        },
        "all": scores(rows),
        "channels": {k: scores(v) for k, v in sorted(channels.items())},
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--day", help="Observation day in China Standard Time")
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument("--blind", type=Path)
    action.add_argument("--labels", type=Path)
    action.add_argument("--replay", action="store_true")
    p.add_argument("--seconds", type=int)
    p.add_argument("--hourly-fen", type=int)
    p.add_argument("--capture-fen", type=int)
    opts = p.parse_args()
    rows = [r for r in notices() if not opts.day or r["day"] == opts.day]
    if not rows:
        p.error("empty observation day")
    if opts.blind:
        if not opts.day:
            p.error("choose one day for a blind review")
        with opts.blind.open("x", encoding="utf-8") as out:
            json.dump(blind(rows), out, indent=2)
        return
    if opts.labels:
        if not opts.day:
            p.error("choose the same day as the blind review")
        rows = apply_labels(rows, json.loads(opts.labels.read_bytes()))
    if None in (opts.seconds, opts.hourly_fen, opts.capture_fen):
        p.error("specify every cost assumption")
    result = report(
        rows,
        opts.seconds,
        opts.hourly_fen,
        opts.capture_fen,
        "imported_unverified" if opts.labels else "historical",
    )
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
