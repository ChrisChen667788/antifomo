"""Replay bounded public FTS projection checks. No parties, attachments, raw data or customer fields persisted."""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))
from app.services import commercial_channels_uk as uk


def raw_time(v):
    if not v:
        return None
    x = datetime.fromisoformat(v)
    return v if x.utcoffset() is not None else None


def check(raw, row, totals):
    tender = raw.get("tender", {})
    assert row["process"] == raw["ocid"] and row["notice"] == raw["id"]
    assert row["published"] == raw["date"]
    amounts = tender.get("value") or {}
    if amounts.get("amount") is not None:
        assert (
            float(row["budget"]["amount"]) == amounts["amount"]
            and row["budget"]["currency"] == amounts["currency"]
        )
        totals["values"] += 1
    if amounts.get("amountGross") is not None:
        assert float(row["budget"]["amount_gross"]) == amounts["amountGross"]
        totals["gross"] += 1
    lots = tender.get("lots") or [{}]
    assert len(lots) == len(row["lots"])
    if len(lots) > 1 and row["budget"]:
        totals["multi_lot_totals"] += 1
    for lot, item in zip(lots, row["lots"], strict=True):
        assert str(lot.get("id", "")) == item["lot"]
        totals["lot_rows"] += 1
        for key, field in [("tenderPeriod", "deadline"), ("enquiryPeriod", "enquiry")]:
            time = (lot.get(key, tender.get(key)) or {}).get("endDate")
            assert raw_time(time) == item[field]
            if not item[field]:
                totals[field + "_unknown"] += 1
        amount = lot.get("value") or {}
        if not amount:
            assert item["budget"] is None
        if amount.get("amount") is not None:
            assert (
                item["budget"]["currency"] == amount["currency"]
                and float(item["budget"]["amount"]) == amount["amount"]
            )
        if amount.get("amountGross") is not None:
            assert float(item["budget"]["amount_gross"]) == amount["amountGross"]


def cohort(until, ocids, buyers):
    raw = uk.capture_sample(until, 50)
    live = json.loads(raw)
    totals = Counter()
    processes = []
    for notice, row in zip(live["releases"], uk.audit_page(raw), strict=True):
        buyer = re.sub(
            r"[\W_]+", "", (notice.get("buyer", {}).get("name") or "").casefold()
        )
        if not buyer or buyer in buyers or notice["ocid"] in ocids:
            totals["excluded"] += 1
            continue
        buyers.add(buyer)
        ocids.add(notice["ocid"])
        check(notice, row, totals)
        processes.append([row["process"], row["notice"], len(row["lots"])])
    assert len(processes) > 0
    return {
        "until": until,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "fetched": len(live["releases"]),
        "kept": len(processes),
        "totals": totals,
        "manifest": processes,
    }


def chain(ocid):
    raw = uk.capture_process(ocid)
    item = uk.projection(raw, ocid)
    source = {r["id"]: r for r in json.loads(raw)["releases"]}
    counts = Counter()
    for row in item["notices"]:
        check(source[row["notice"]], row, counts)
    current = uk.triage(item, datetime.now(UTC))["current"]
    return {
        "ocid": ocid,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "totals": counts,
        "notices": [
            {
                "notice": r["notice"],
                "published": r["published"],
                "phase": r["stage"],
                "lots": len(r["lots"]),
                "deadlines": sorted(
                    {x["deadline"] for x in r["lots"] if x["deadline"]}
                ),
            }
            for r in item["notices"]
        ],
        "decisions": Counter(row["decision"] for row in current),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__ or args.output.exists():
        raise SystemExit("Enable assertions and use a fresh output file.")
    ocids, buyers = set(), set()
    batches = [
        cohort(day + "T15:15:00", ocids, buyers) for day in ("2026-11-17", "2026-12-18")
    ]
    assert len(buyers) == len(ocids) == sum(x["kept"] for x in batches)
    histories = [
        chain("ocds-h6vhtk-" + key) for key in ("05e41a", "060303", "059582", "07d6f5")
    ]
    receipt = {
        "source": uk.fts.ENDPOINT,
        "checked": datetime.now(UTC).isoformat(timespec="seconds"),
        "cohorts": batches,
        "unique_ocids": len(ocids),
        "unique_normalized_buyers": len(buyers),
        "histories": histories,
    }
    args.output.write_text(json.dumps(receipt, indent=2) + "\n")
    print(len(ocids), len(buyers), len(histories))
