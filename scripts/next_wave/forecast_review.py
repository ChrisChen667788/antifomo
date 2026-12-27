"""Compare two authorized portfolio_checkpoint archive views, without reading live predictions."""

import re
from collections import Counter, defaultdict
from decimal import Decimal

from forecast_io import SHANGHAI, Parser, day, ensure, identifier, instant, load, run

REASONS = {
    "price",
    "budget",
    "competition",
    "fit",
    "timing",
    "procurement_cancelled",
    "other",
}


def checkpoint(raw, space):
    ensure(
        raw["space_id"] == identifier(space) and raw["kind"] == "portfolio_checkpoint"
    )
    ensure(raw.get("opportunity_id") is None)
    identifier(raw["id"])
    at = instant(raw["data"]["as_at"])
    states = raw["data"]["states"]
    ensure(isinstance(states, dict) and len(states) <= 10000)
    for key, row in states.items():
        ensure(identifier(key) == row["opportunity_id"])
        facts = row.get("facts", {})
        ensure(
            type(facts) is dict
            and len(set(facts) & {"signed", "declined", "pending", "deferred"}) <= 1
        )
    return at, states


def fact(row, kind, at):
    f = row.get("facts", {}).get(kind)
    if f is None:
        return None
    ensure(f["kind"] == kind and f["opportunity_id"] == row["opportunity_id"])
    recorded = instant(f["recorded_at"])
    ensure(recorded <= at and day(f["as_of"]) <= recorded.astimezone(SHANGHAI).date())
    for field in ("revision_id", "signal_id", "span_id"):
        identifier(f["evidence"][field])
    return f


def amount(f):
    if not f or f.get("value") is None or f.get("currency") is None:
        return None
    ensure(f["currency"] in ("CNY", "USD", "EUR"))
    ensure(
        type(f["value"]) in (str, int)
        and re.fullmatch(r"(0|[1-9][0-9]{0,15})(?:\.[0-9]{1,2})?", str(f["value"]))
    )
    return (f["currency"], Decimal(str(f["value"])))


def labels(raw, space, closing):
    if raw is None:
        return {}
    ensure(
        set(raw) == {"space_id", "checkpoint", "items"}
        and raw["space_id"] == space
        and raw["checkpoint"] == closing
    )
    ensure(isinstance(raw["items"], list) and len(raw["items"]) <= 10000)
    result = {}
    for entry in raw["items"]:
        ensure(set(entry) == {"opportunity_id", "revision_id", "span_id", "reason"})
        oid = identifier(entry["opportunity_id"])
        ensure(oid not in result and entry["reason"] in REASONS)
        result[oid] = entry
    return result


def report(before, after, *, space, baseline, cutoff, reasons=None):
    start, opening = checkpoint(before, space)
    end, closing = checkpoint(after, space)
    ensure(
        before["id"] == baseline
        and before["id"] != after["id"]
        and start == instant(cutoff)
        and start < end
    )
    tags = labels(reasons, space, after["id"])
    coverage = Counter(
        {
            "baseline": len(opening),
            "added_after_cutoff": len(closing.keys() - opening.keys()),
        }
    )
    results = Counter()
    buckets = defaultdict(Counter)
    losses = Counter()

    # One money span used by two opportunities must not double the total.
    def reference(entry):
        ref = entry["evidence"]
        return identifier(ref["revision_id"]), identifier(ref["span_id"])

    known_revisions = {
        reference(f)[0]
        for row in opening.values()
        for f in row.get("facts", {}).values()
    }
    forecasts = Counter(
        reference(row["facts"]["forecast"])
        for row in opening.values()
        if "forecast" in row.get("facts", {})
    )
    outcomes = Counter(
        reference(f)
        for row in closing.values()
        for kind, f in row.get("facts", {}).items()
        if kind in ("signed", "declined")
    )

    def add(key, currency, expected, actual):
        for group in (key, "total"):
            b = buckets[(currency, group)]
            b["count"] += 1
            b["forecast"] += expected
            b["signed"] += actual
            b["absolute_error"] += abs(expected - actual)

    for oid, old in opening.items():
        # Never obtain prediction, probability, amount or classification from closing.
        if old.get("stage") in ("won", "lost") or set(old.get("facts", {})) & {
            "signed",
            "declined",
            "income",
        }:
            coverage["already_closed"] += 1
            continue
        estimate = fact(old, "forecast", start)
        if not estimate:
            coverage["no_frozen_forecast"] += 1
            continue
        expected = amount(estimate)
        confidence = estimate.get("confidence")
        ensure(confidence in (None, "likely", "unlikely", "uncertain"))
        if oid not in closing:
            coverage["not_visible_at_close"] += 1
            continue
        row = closing[oid]
        signed = fact(row, "signed", end)
        lost = fact(row, "declined", end)
        decision = signed or lost
        if not decision:
            coverage["unresolved"] += 1
            continue
        # as_of is a business date, not an instant. Exclude the entire opening day.
        if (
            instant(decision["recorded_at"]) <= start
            or day(decision["as_of"]) <= start.astimezone(SHANGHAI).date()
        ):
            coverage["decision_not_provably_later"] += 1
            continue
        # A different span from the same source revision is still potentially known at baseline.
        if reference(decision)[0] in known_revisions:
            coverage["shared_evidence"] += 1
            continue
        if forecasts[reference(estimate)] > 1 or outcomes[reference(decision)] > 1:
            coverage["ambiguous_allocation"] += 1
            continue
        group = "won"
        if lost:
            tag = tags.pop(oid, None)
            if tag:
                ensure(
                    all(
                        tag[k] == lost["evidence"][k]
                        for k in ("revision_id", "span_id")
                    )
                )
            group = tag["reason"] if tag else "unknown_reason"
            losses[group] += 1
        coverage["resolved"] += 1
        if confidence in ("likely", "unlikely"):
            key = (
                "hit"
                if (confidence == "likely") == bool(signed)
                else ("overcalled" if lost else "undercalled")
            )
            results[key] += 1
        else:
            results["unscored"] += 1
        actual = amount(signed) if signed else None
        if expected is None or (signed and actual is None):
            coverage["missing_amount"] += 1
            continue
        if actual and actual[0] != expected[0]:
            coverage["currency_mismatch"] += 1
            continue
        add(group, expected[0], expected[1], actual[1] if actual else Decimal(0))
    ensure(not tags)
    groups = []
    for (currency, key), bucket in sorted(buckets.items()):
        groups.append(
            {
                "currency": currency,
                "group": key,
                "count": bucket["count"],
                **{
                    k: format(bucket[k], ".2f")
                    for k in ("forecast", "signed", "absolute_error")
                },
                "forecast_minus_signed": format(
                    bucket["forecast"] - bucket["signed"], ".2f"
                ),
            }
        )
    denominator = results["hit"] + results["overcalled"] + results["undercalled"]
    return {
        "mode": "offline_forecast",
        "forecast_at": start.isoformat(),
        "review_at": end.isoformat(),
        "coverage": dict(coverage),
        "loss_counts": dict(losses),
        "direction": dict(results),
        "directional_cases": denominator,
        "hit_rate": round(results["hit"] / denominator, 6) if denominator else None,
        "amounts": groups,
    }


def main():
    p = Parser(description=__doc__, allow_abbrev=False)
    for name in ["opening", "closing", "space", "baseline", "cutoff"]:
        p.add_argument("--" + name, required=True)
    p.add_argument("--reasons")
    args = p.parse_args()
    return report(
        load(args.opening),
        load(args.closing),
        space=args.space,
        baseline=args.baseline,
        cutoff=args.cutoff,
        reasons=load(args.reasons) if args.reasons else None,
    )


if __name__ == "__main__":
    run(main)
