"""Offline comparison independent of the product's projection, date and budget helpers."""

import hashlib
import json
import sys
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def amount(price):
    currency, base, gross = price
    if base is None and gross is None:
        return None
    return (
        currency,
        Decimal(base) if base is not None else None,
        Decimal(gross) if gross is not None else None,
    )


def view_price(row):
    b = row["budget"]
    if b is None:
        return None
    return amount([b["currency"], b["amount"], b["amount_gross"]])


def date(value):
    try:
        v = datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None
    return v if v.utcoffset() is not None and not value.endswith("-00:00") else None


def lines(raw):
    # No identifier means one whole-tender row. No lot budget inheritance.
    records = raw["lots"] or [{"id": "", "price": [None, None, None]}]
    return {
        x["id"]: {
            "deadline": x.get("end") if x.get("own_period") else raw["end"],
            "enquiry": x.get("ask") if x.get("own_enquiry") else raw["ask"],
            "budget": amount(x["price"]),
            "status": x.get("status"),
        }
        for x in records
    }


def check(item, c):
    fails = []

    def require(condition, name):
        if not condition:
            fails.append(name)

    if item.get("raw"):
        published = sorted(item["raw"], key=lambda n: (date(n["date"]), n["id"]))
        c["downloaded_notices"] += len(published)
        c["downloaded_latest_rows"] += max(1, len(published[-1]["lots"]))
        c["downloaded_amendments"] += sum(
            bool(set(n["tag"]) & {"tenderAmendment", "tenderUpdate"} or n["amendments"])
            for n in published
        )
        c["downloaded_withdrawals"] += sum(
            "tenderCancellation" in n["tag"]
            or n["status"] in ("withdrawn", "cancelled")
            for n in published
        )
        c["downloaded_cancelled_lot_rows"] += sum(
            x.get("status") in ("withdrawn", "cancelled")
            for n in published
            for x in n["lots"]
        )
        c["unsupported_ids"] += sum(
            x.get("unsupported_id", False) for n in published for x in n["lots"]
        )
    if item.get("error"):
        c["unavailable"] += 1
        return [item["error"]]
    c["checked"] += 1
    raw = sorted(item["raw"], key=lambda n: (date(n["date"]), n["id"]))
    out = item["notices"]
    current = {v["lot"]: v for v in item["current"]}
    require(not item["next"] and all(x["same_ocid"] for x in raw), "incomplete")
    require(item["seed"] in {x["id"] for x in raw}, "sample_missing")
    require([x["id"] for x in raw] == [y["notice"] for y in out], "notice_or_order")
    c["notices"] += len(raw)
    c["multi_release"] += len(raw) > 1
    c["newer_than_sample"] += item["seed"] != raw[-1]["id"]
    now = date(item["at"])
    for i, n in enumerate(raw):
        x = next((v for v in out if v["notice"] == n["id"]), None)
        if not x:
            continue
        last = i == len(raw) - 1
        amended = bool(
            {"tenderUpdate", "tenderAmendment"} & set(n["tag"]) or n["amendments"]
        )
        cancelled = "tenderCancellation" in n["tag"] or n["status"] in (
            "cancelled",
            "withdrawn",
        )
        closed = bool(
            set(n["tag"])
            & {"award", "contract", "implementation", "contractTermination"}
            or n["status"] in ("unsuccessful", "complete")
        )
        c["amendments"] += amended
        c["withdrawals"] += cancelled
        c["closures"] += closed
        if amended and not (cancelled or closed):
            require(x["stage"] == "update", "missed_amendment")
        if cancelled:
            require(x["stage"] == "withdrawn", "missed_withdrawal")
        if closed and not cancelled:
            require(x["stage"] == "closed", "missed_closure")
        require(n["date"] == x["published"], "published")
        require(amount(n["price"]) == view_price(x), "process_value")
        expected = lines(n)
        received = {l["lot"]: l for l in x["lots"]}
        require(
            expected.keys() == received.keys()
            and len(received) == len(x["lots"]) == max(1, len(n["lots"])),
            "lot_ids",
        )
        if last:
            require(
                not any(
                    v["decision"] == "screen" and v["lot"] not in expected
                    for v in item["current"]
                ),
                "spurious_active_lot",
            )
            if any(v["decision"] == "screen" for v in item["current"]):
                require(
                    not any(set(h["tag"]) != {"planning"} for h in raw[:-1]),
                    "prior_tender_not_checked",
                )
            c["latest_lot_rows"] += len(expected)
            c["latest_process_prices"] += amount(n["price"]) is not None
            c["latest_shared"] += len(expected) > 1 and amount(n["price"]) is not None
            c["latest_gross"] += n["price"][2] is not None
            c["latest_without_screen"] += not any(
                k["decision"] == "screen" for k in item["current"]
            )
        for key, lot in expected.items():
            c["all_lot_rows"] += 1
            if key not in received:
                continue
            actual = received[key]
            if lot["status"] in ("cancelled", "withdrawn"):
                c["matched_cancelled_lot_rows"] += 1
                require(actual["stage"] == "withdrawn", "missed_lot_cancellation")
            require(lot["budget"] == view_price(actual), "lot_value")
            for field in ("deadline", "enquiry"):
                val = lot[field]
                require((val if date(val) else None) == actual[field], field)
            if last:
                c["latest_lot_prices"] += lot["budget"] is not None
                c["latest_unknown_deadline"] += date(lot["deadline"]) is None
                c["latest_unknown_zone"] += (
                    bool(lot["deadline"]) and date(lot["deadline"]) is None
                )
                c["latest_date_only"] += (
                    bool(lot["deadline"]) and len(lot["deadline"]) == 10
                )
                c["latest_unknown_enquiry"] += date(lot["enquiry"]) is None
                require(key in current, "missing_current")
                if key not in current:
                    continue
                kind = current[key]["decision"]
                c["decision_" + kind] += 1
                if kind == "screen":
                    require(
                        not (cancelled or closed or amended)
                        and "tender" in n["tag"]
                        and n["status"] == "active"
                        and lot["status"] in ("active", None)
                        and date(lot["deadline"])
                        and date(lot["deadline"]) > now,
                        "unsafe_screen",
                    )
        if last and i:
            previous = raw[i - 1]
            older = lines(previous)
            changed = amount(n["price"]) != amount(previous["price"])
            c["process_value_changed"] += changed
            require(item["budget_changed"] == changed, "missed_total_delta")
            for key in older.keys() - expected.keys():
                c["lots_removed"] += int(bool(key))
                if key:
                    require(
                        current.get(key, {}).get("decision")
                        in ("withdrawn", "missing_lot"),
                        "stale_lot",
                    )
            for key in expected.keys() & older.keys():
                if (
                    date(expected[key]["deadline"])
                    and date(older[key]["deadline"])
                    and date(expected[key]["deadline"]) != date(older[key]["deadline"])
                ):
                    c["actual_cutoff_shift"] += 1
                for field in ("deadline", "enquiry", "budget"):
                    if expected[key][field] != older[key][field]:
                        c["changed_" + field] += 1
                        require(
                            field in current.get(key, {}).get("changes", []),
                            "missed_" + field + "_delta",
                        )
    return sorted(set(fails))


def compare(report):
    original = (ROOT / "public.json").read_bytes()
    if report["manifest_sha256"] != hashlib.sha256(original).hexdigest():
        raise ValueError("Unexpected source")
    registered = {
        (i, x[0], x[1])
        for i, s in enumerate(json.loads(original)["cohorts"], 1)
        for x in s["manifest"]
    }
    seen = set()
    batches = {1: Counter(), 2: Counter()}
    failures = {}
    for row in report["rows"]:
        k = row["batch"], row["ocid"], row["seed"]
        if k not in registered or k in seen:
            raise ValueError(k)
        seen.add(k)
        misses = check(row, batches[k[0]])
        if misses:
            failures[k[1]] = misses
    return {
        "attempted": len(seen),
        "unread": len(registered - seen),
        "counts": batches,
        "sum": batches[1] + batches[2],
        "differences": failures,
    }


if __name__ == "__main__":
    data = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "comparison.json"
    print(json.dumps(compare(json.loads(data.read_bytes())), indent=2))
