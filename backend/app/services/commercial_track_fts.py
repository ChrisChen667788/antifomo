"""Bounded, opt-in Find a Tender public metadata reader.

No workbench database, credentials, external documents, arbitrary web addresses,
automatic ingestion or attachment downloads. Only the public OCDS endpoint.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, UTC
from pathlib import Path
import re
import ssl
from urllib import request
from urllib.parse import urlencode

import certifi

from app.services.public_url_guard import PublicOnlyHTTPSHandler, validate_public_http_url

ENDPOINT = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages"
PAGE_MAX = 4 * 1024 * 1024
SAFE_LIMIT = 512 * 1024
PHONE_OR_ADDRESS = re.compile(r"(?i)(?:https?://|www\.)\S+|\S+@\S+|(?<!\d)\+?\d[\d .()-]{8,}\d")
NOTICE = re.compile(r"[0-9]{6}-[0-9]{4}")
PROCESS = re.compile(r"ocds-[a-z0-9]{6}-[a-zA-Z0-9-]{1,65}")
LOT = re.compile(r"[A-Za-z0-9._-]{1,40}")


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def acquire(limit=50, stage="tender"):
    if type(limit) is not int or not 1 <= limit <= 100 or stage not in {"tender", "all"}:
        raise ValueError("Unsupported stage or size")
    query = {"limit": limit}
    if stage != "all":
        query["stages"] = stage
    url = validate_public_http_url(ENDPOINT + "?" + urlencode(query))
    opener = request.build_opener(request.ProxyHandler({}), NoRedirect(),
                                  PublicOnlyHTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())))
    req = request.Request(url, headers={"Accept": "application/json", "Accept-Encoding": "identity",
                                        "User-Agent": "Anti-FOMO/1.0 (OCDS public metadata reader)"})
    with opener.open(req, timeout=15) as response:
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError("Unexpected response")
        if response.headers.get("Content-Encoding", "identity") != "identity":
            raise ValueError("Unexpected encoding")
        return project(response.read(PAGE_MAX + 1), maximum=limit)


def text(value):
    if not isinstance(value, str):
        return ""
    stripped = re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069<>@]", " ", PHONE_OR_ADDRESS.sub(" ", value[:900]))
    return " ".join(stripped.split())[:220]


def timestamp(raw):
    try:
        if not isinstance(raw, str) or not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", raw):
            return None
        dt = datetime.fromisoformat(raw)
        return dt.astimezone(UTC).isoformat(timespec="seconds") if dt.utcoffset() is not None else None
    except (ValueError, OverflowError):
        return None


def cpv(record):
    classifications = [record.get("classification"), *record.get("additionalClassifications", [])]
    return {str(c["id"]) for c in classifications if isinstance(c, dict) and c.get("scheme") == "CPV"
            and re.fullmatch(r"\d{8}", str(c.get("id", "")))}


def phase(tags, status):
    if status in {"cancelled", "unsuccessful", "withdrawn", "complete"} or any(
        t in tags for t in ("tenderCancellation", "award", "contract", "implementation", "contractTermination")
    ):
        return "closed"
    if "tenderAmendment" in tags or "tenderUpdate" in tags:
        return "update"
    if "tender" not in tags:
        return "early" if "planning" in tags else "unknown"
    return "invitation" if status == "active" else "unknown"


def release_rows(release, *, lot_pattern=LOT):
    notice, process = release.get("id"), release.get("ocid")
    published = timestamp(release.get("date"))
    if not published or not NOTICE.fullmatch(notice or "") or not PROCESS.fullmatch(process or ""):
        raise ValueError("Invalid release identity")
    tender = release.get("tender") or {}
    lots = tender.get("lots") or []
    if len(lots) > 80 or len(tender.get("items", [])) > 1000:
        raise ValueError("Lot or item limit")
    ids = {str(lot.get("id", "")) for lot in lots}
    if len(ids) != len(lots) or not all(lot_pattern.fullmatch(lot) for lot in ids):
        raise ValueError("Ambiguous lot identifiers")
    title = text(tender.get("title"))
    shared = cpv(tender)
    scoped = {key: set() for key in ids}
    unmapped = 0
    for item in tender.get("items", []):
        linked = item.get("relatedLot")
        if linked is None:
            shared.update(cpv(item))
        elif str(linked) in scoped:
            scoped[str(linked)].update(cpv(item))
        else:
            unmapped += 1
    for lot in lots or [{}]:
        key = str(lot.get("id", ""))
        own = cpv(lot) | scoped.get(key, set())
        if len(own | shared) > 60:
            raise ValueError("Too many classifications")
        stage = phase(release.get("tag", []), tender.get("status"))
        if lot.get("status") in {"cancelled", "unsuccessful", "complete"}:
            stage = "closed"
        elif lot.get("status") not in (None, "active") and stage == "invitation":
            stage = "unknown"

        def clock(name):
            period = lot[name] if name in lot else tender.get(name)
            return timestamp((period or {}).get("endDate"))

        yield dict(notice=notice, process=process, published=published, title=title, lot=key,
                   subject=text(lot.get("title")), stage=stage, own=sorted(own), shared=sorted(shared),
                   unmapped=unmapped, enquiry=clock("enquiryPeriod"), deadline=clock("tenderPeriod"))


def project(raw, maximum=100):
    if not isinstance(raw, bytes) or len(raw) > PAGE_MAX:
        raise ValueError("Oversized input")
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or data.get("version") != "1.1" or not str(data.get("uri")).startswith(ENDPOINT + "?"):
        raise ValueError("Unexpected publisher")
    releases = data.get("releases")
    if not isinstance(releases, list) or not 1 <= len(releases) <= maximum:
        raise ValueError("Unexpected release count")
    result, seen = [], set()
    for release in releases:
        if release["id"] in seen:
            raise ValueError("Duplicate release")
        seen.add(release["id"])
        result.extend(release_rows(release))
        if len(result) > 600:
            raise ValueError("Too many lots")
    payload = dict(schema="af-fts-1", source_sha256=hashlib.sha256(raw).hexdigest(),
                   collected=datetime.now(UTC).isoformat(timespec="seconds"), rows=result)
    if len(json.dumps(payload, ensure_ascii=False).encode()) > SAFE_LIMIT:
        raise ValueError("Reduce the number of releases")
    return payload


if __name__ == "__main__":
    args = argparse.ArgumentParser(description="Fetch a fixed Find a Tender OCDS page and keep only review fields.")
    args.add_argument("--limit", type=int, default=50)
    args.add_argument("--stage", choices=["all", "tender"], default="tender")
    args.add_argument("--output", type=Path, required=True)
    options = args.parse_args()
    try:
        projected = acquire(options.limit, options.stage)
        with options.output.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(projected, ensure_ascii=False))
        print(len(projected["rows"]), "lot rows. Review locally before using.")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise SystemExit("No usable snapshot. Check the endpoint, response schema, size or output path. "
                         + type(exc).__name__) from None

