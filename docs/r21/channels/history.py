"""Opt-in re-read of public.json's fixed 67 process IDs. Only redacted fields reach disk."""

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import UTC, datetime
from decimal import Decimal
from itertools import zip_longest
from pathlib import Path
from urllib.error import HTTPError

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "backend"))
from app.services import commercial_channels_uk as uk


def fields(row):
    price = row.get("value") or {}
    return {
        "status": row.get("status"),
        "price": [price.get(k) for k in ("currency", "amount", "amountGross")],
        "end": (row.get("tenderPeriod") or {}).get("endDate"),
        "ask": (row.get("enquiryPeriod") or {}).get("endDate"),
        "own_period": "tenderPeriod" in row,
        "own_enquiry": "enquiryPeriod" in row,
    }


def examine(raw, ocid, now):
    page = json.loads(raw, parse_float=Decimal)
    observed = []
    for r in page["releases"]:
        t = r.get("tender") or {}
        observed.append(
            {
                "id": r["id"],
                "date": r["date"],
                "tag": r["tag"],
                "same_ocid": r["ocid"] == ocid,
                "amendments": len(t.get("amendments") or []),
                **fields(t),
                "lots": [{"id": str(l["id"]), **fields(l)} for l in t.get("lots", [])],
            }
        )
    result = {"raw": observed, "next": bool((page.get("links") or {}).get("next"))}
    try:
        source = uk.projection(raw, ocid)
        view = uk.triage(source, now)
        result["fingerprint"] = source["fingerprint"]
        result["notices"] = [
            {
                "notice": row["notice"],
                "published": row["published"],
                "stage": row["stage"],
                "budget": row["budget"],
                "lots": [
                    {k: l[k] for k in ("lot", "stage", "deadline", "enquiry", "budget")}
                    for l in row["lots"]
                ],
            }
            for row in source["notices"]
        ]
        result["current"] = [
            {k: l[k] for k in ("lot", "decision", "changes")} for l in view["current"]
        ]
        result["budget_changed"] = view["budget_changed"]
    except (TypeError, KeyError, ValueError, AttributeError) as exc:
        result["error"] = type(exc).__name__
    return result


def sanitize(record):
    # A few older tenders use hospital names as identifiers. Do not publish those.
    # Consistent aliases preserve equality and membership across all rows of a process.
    for item in record["rows"]:
        aliases = {}

        def token(key, aliases=aliases):
            if not key or re.fullmatch(r"(?:Lot )?[0-9]+", key):
                return key
            return aliases.setdefault(key, "#" + str(len(aliases) + 1))

        for n in item.get("raw", []):
            for lot in n["lots"]:
                if (
                    not re.fullmatch(r"[A-Za-z0-9._-][A-Za-z0-9 ._-]{0,39}", lot["id"])
                    or lot["id"] != lot["id"].strip()
                ):
                    lot["unsupported_id"] = True
                lot["id"] = token(lot["id"])
        for n in item.get("notices", []):
            for lot in n["lots"]:
                lot["lot"] = token(lot["lot"])
        for lot in item.get("current", []):
            lot["lot"] = token(lot["lot"])
        if aliases:
            item["aliases"] = len(aliases)
    return record


def output(record):
    # One line per OCID for line-oriented diffs and straightforward offline replay.
    text = json.dumps(record["manifest_sha256"])
    rows = ",\n".join(
        json.dumps(i, default=str, ensure_ascii=False, separators=(",", ":"))
        for i in record["rows"]
    )
    return '{"manifest_sha256":' + text + ',"rows":[\n' + rows + "\n]}\n"


def run(out, limit):
    public = (HERE / "public.json").read_bytes()
    # Alternate the batches, prioritising multi-lot records and older OCIDs.
    groups = [
        sorted(c["manifest"], key=lambda x: (x[2] == 1, x[0]))
        for c in json.loads(public)["cohorts"]
    ]
    todo = [(b, x) for pair in zip_longest(*groups) for b, x in enumerate(pair, 1) if x]
    if len(todo) != 67 or len({x[0] for _, x in todo}) != 67 or out.exists():
        raise SystemExit("Expected 67 distinct inputs and a fresh destination.")
    record = {"manifest_sha256": hashlib.sha256(public).hexdigest(), "rows": []}
    not_before = 0
    for batch, (ocid, seed, _) in todo[:limit]:
        time.sleep(max(0, not_before - time.monotonic()))
        not_before = time.monotonic() + 15
        now = datetime.now(UTC)
        item = {
            "batch": batch,
            "ocid": ocid,
            "seed": seed,
            "at": now.isoformat(timespec="seconds"),
        }
        stop = False
        try:
            raw = uk.capture_process(ocid)
            item["sha256"] = hashlib.sha256(raw).hexdigest()
            item.update(examine(raw, ocid, now))
        except HTTPError as exc:
            item["error"] = "HTTP " + str(exc.code)
            stop = exc.code != 404
        except (TypeError, KeyError, ValueError, AttributeError, OSError) as exc:
            item["error"] = type(exc).__name__
            stop = isinstance(exc, OSError)
        record["rows"].append(item)
        out.write_text(output(sanitize(json.loads(json.dumps(record, default=str)))))
        print(
            len(record["rows"]),
            ocid,
            len(item.get("raw", [])),
            item.get("error", "ok"),
            flush=True,
        )
        if stop:
            break


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int, choices=range(1, 68), default=1)
    args = parser.parse_args()
    run(args.output, args.limit)
