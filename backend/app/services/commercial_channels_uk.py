"""Read-only bounded Find a Tender process history. Never open a document URL from a release."""

from __future__ import annotations

import hashlib
import json
import re
import ssl
from datetime import datetime
from decimal import Decimal
from urllib import request
from urllib.parse import urlencode

import certifi

from app.services import commercial_track_fts as fts

LOT_CODE = re.compile(r"[A-Za-z0-9._-][A-Za-z0-9 ._-]{0,39}")

# Historical notices sometimes use a whole organisation name as their lot reference.
# Keep the exact source key for matching relatedLot only in memory. The synthetic
# prefix cannot collide with an ordinary lot code or be used for a referral.
LEGACY_REFERENCE = re.compile(r"[A-Za-z0-9._-][A-Za-z0-9 ._&(),\u00a0'-]{0,191}")


def lot_reference(ocid, value):
    if not value or (LOT_CODE.fullmatch(value) and value.strip() == value):
        return value
    token = hashlib.sha256((ocid + "\0" + value).encode()).hexdigest()
    return "~" + token[:24]


def _fetch(url):
    checked = fts.validate_public_http_url(url)
    opener = request.build_opener(
        request.ProxyHandler({}),
        fts.NoRedirect(),
        fts.PublicOnlyHTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())),
    )
    req = request.Request(
        checked,
        headers={
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "User-Agent": "Anti-FOMO/1.0 (OCDS public metadata reader)",
        },
    )
    with opener.open(req, timeout=15) as response:
        if (
            response.status != 200
            or response.headers.get_content_type() != "application/json"
            or response.headers.get("Content-Encoding", "identity") != "identity"
        ):
            raise ValueError("Unexpected response")
        raw = response.read(fts.PAGE_MAX + 1)
    if len(raw) > fts.PAGE_MAX:
        raise ValueError("Oversized snapshot")
    return raw


def capture_sample(until, limit=50):
    """Offline audit helper only. No arbitrary URL, headers or data from a project."""
    stamp = datetime.strptime(until + "+0000", "%Y-%m-%dT%H:%M:%S%z")
    if type(limit) != int or not 1 <= limit <= 100:
        raise ValueError("Unsupported sample size")
    url = (
        fts.ENDPOINT
        + "?"
        + urlencode(
            {
                "stages": "tender",
                "limit": limit,
                "updatedTo": stamp.strftime("%Y-%m-%dT%H:%M:%S"),
            }
        )
    )
    return _fetch(url)


def capture_process(ocid):
    if not fts.PROCESS.fullmatch(ocid):
        raise ValueError("Bad process")
    url = fts.ENDPOINT + "/" + ocid
    return _fetch(url)


def _amount(value):
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, float)):
        return None
    result = Decimal(str(value))
    if (
        not result.is_finite()
        or result < 0
        or result > Decimal(999999999999999999)
        or result.as_tuple().exponent < -6
    ):
        return None
    return format(result, "f")


def budget(value):
    if not isinstance(value, dict) or not re.fullmatch(r"[A-Z]{3}", str(value.get("currency", ""))):
        return None
    net, gross = _amount(value.get("amount")), _amount(value.get("amountGross"))
    if net is None and gross is None:
        return None
    # Never infer VAT or add several lots. Preserve separate, quoted amounts.
    return {"currency": value["currency"], "amount": net, "amount_gross": gross}


def clock(raw):
    if (
        not isinstance(raw, str)
        or len(raw) > 40
        or raw.endswith("-00:00")
        or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|[+-](?:0[0-9]|1[0-3]):[0-5][0-9]|[+-]14:00)",
            raw,
        )
    ):
        return None
    if not fts.timestamp(raw):
        return None
    return raw


def _end(lot, tender, period):
    block = lot.get(period, tender.get(period))
    return clock(block.get("endDate")) if isinstance(block, dict) else None


def release(raw):
    """One notice, keyed by (process, notice). No parties, contact fields or attachment URLs."""
    tender = raw.get("tender") or {}
    lots = tender.get("lots") or [{}]
    tags = raw.get("tag", [])
    published = clock(raw.get("date"))
    if not published or not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise ValueError("Bad publication")
    stage = fts.phase(tags, tender.get("status"))
    if "tenderCancellation" in tags or tender.get("status") in (
        "withdrawn",
        "cancelled",
    ):
        stage = "withdrawn"
    elif set(tags).intersection(
        {
            "awardUpdate",
            "awardCancellation",
            "contractUpdate",
            "contractAmendment",
            "implementationUpdate",
        }
    ):
        stage = "closed"
    elif tender.get("amendments") and stage == "invitation":
        stage = "update"
    rows = []
    for row, lot in zip(fts.release_rows(raw, lot_pattern=LEGACY_REFERENCE), lots, strict=True):
        if lot and (type(lot.get("id")) not in (str, int) or not str(lot["id"]).strip()):
            raise ValueError("Ambiguous lot")
        reference = lot_reference(raw["ocid"], row["lot"])
        lot_stage = stage
        if lot.get("status") in ("cancelled", "withdrawn"):
            lot_stage = "withdrawn"
        elif row["stage"] == "closed" and stage != "withdrawn":
            lot_stage = "closed"
        elif row["stage"] == "unknown" and stage == "invitation":
            lot_stage = "unknown"
        rows.append(
            {
                "lot": reference,
                "subject": "" if reference.startswith("~") else row["subject"],
                "stage": lot_stage,
                "deadline": _end(lot, tender, "tenderPeriod"),
                "enquiry": _end(lot, tender, "enquiryPeriod"),
                "budget": budget(lot.get("value")),
                "classification": row["own"],
                "shared_classification": row["shared"],
                "unmapped": row["unmapped"],
            }
        )
    return {
        "notice": raw["id"],
        "process": raw["ocid"],
        "published": published,
        "title": fts.text(tender.get("title")),
        "stage": stage,
        "budget": budget(tender.get("value")),
        "lots": rows,
    }


def _json(raw):
    if not isinstance(raw, bytes) or len(raw) > fts.PAGE_MAX:
        raise ValueError("Oversized response")
    package = json.loads(raw.decode("utf-8"), parse_float=Decimal)
    if not isinstance(package, dict) or package.get("version") != "1.1":
        raise ValueError("Unexpected publisher")
    rows = package.get("releases")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
        raise ValueError("No complete result")
    return package


def projection(raw, ocid):
    if not fts.PROCESS.fullmatch(ocid):
        raise ValueError("Invalid process")
    page = _json(raw)
    if str(page.get("uri")).partition("?")[0] != fts.ENDPOINT + "/" + ocid or (page.get("links") or {}).get(
        "next"
    ):
        raise ValueError("Partial or mismatched process")
    timeline = [release(r) for r in page["releases"]]
    if any(r["process"] != ocid for r in timeline) or len({r["notice"] for r in timeline}) != len(timeline):
        raise ValueError("Conflicting process")
    timeline.sort(key=lambda r: (datetime.fromisoformat(r["published"]), r["notice"]))
    # A change to the source (even a field omitted from the UI) requires a fresh preview.
    stamp = hashlib.sha256(
        json.dumps(
            sorted(page["releases"], key=lambda r: r["id"]),
            sort_keys=True,
            ensure_ascii=False,
            default=str,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    item = {"ocid": ocid, "notices": timeline, "fingerprint": stamp}
    if sum(len(n["lots"]) for n in timeline) > 600 or len(json.dumps(item).encode()) > fts.SAFE_LIMIT:
        raise ValueError("Process too large")
    return item


def read_process(ocid):
    return projection(capture_process(ocid), ocid)


def _changed(previous, current):
    if not previous:
        return ["new"]
    return [
        k
        for k in (
            "stage",
            "deadline",
            "enquiry",
            "budget",
            "subject",
            "classification",
            "shared_classification",
        )
        if previous.get(k) != current.get(k)
    ]


def triage(process, now):
    """Do not silently retain earlier terms after an amendment or assume an omitted lot remains active."""
    history = process["notices"]
    latest = history[-1]
    tied = len(history) > 1 and datetime.fromisoformat(history[-2]["published"]) == datetime.fromisoformat(
        latest["published"]
    )
    previous = {}
    for prior in history[:-1]:
        for row in prior["lots"]:
            previous[row["lot"]] = row
    active = []
    for row in latest["lots"]:
        key = row["lot"]
        prev = previous.pop(key, None)
        stage = row["stage"]
        if tied:
            decision = "ambiguous"
        elif stage in ("withdrawn", "closed"):
            decision = stage
        elif key.startswith("~"):
            decision = "verify_reference"
        elif stage == "early":
            decision = "watch"
        elif not row["deadline"]:
            decision = "missing_time"
        elif datetime.fromisoformat(row["deadline"]) <= now:
            decision = "past"
        elif row["unmapped"]:
            decision = "unmapped"
        elif stage == "update" or (len(history) > 1 and any(n["stage"] != "early" for n in history[:-1])):
            decision = "review_change"
        elif stage == "invitation":
            decision = "screen"
        else:
            decision = "unknown"
        active.append(dict(**row, decision=decision, changes=_changed(prev, row)))
    for key in previous:
        # An award without lot references cannot be assigned to a particular lot.
        if key:
            active.append(
                {
                    "lot": key,
                    "subject": "",
                    "stage": "unknown",
                    "budget": None,
                    "deadline": None,
                    "enquiry": None,
                    "unmapped": 0,
                    "decision": "withdrawn"
                    if latest["stage"] == "withdrawn" and not tied
                    else "missing_lot",
                    "changes": ["absent"],
                }
            )
    return dict(
        **process,
        current=active,
        budget_changed=len(history) > 1 and latest["budget"] != history[-2]["budget"],
    )


def audit_page(raw):
    data = _json(raw)
    if not str(data.get("uri")).startswith(fts.ENDPOINT + "?"):
        raise ValueError("Unexpected publisher")
    return [release(n) for n in data["releases"]]
