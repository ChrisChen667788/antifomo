"""Explicit, bounded EU tender discovery. One request per confirmed page. Public filters only, no document fetch."""

import json
import re
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from time import monotonic
from typing import Literal

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from app.services import commercial_bidroom_fts as fts
from app.services import commercial_v3_radar_lease as lease
from app.services.commercial_identity import require_role

API = "https://api.ted.europa.eu/v3/notices/search"
PROVIDER = "eu-ted-notices"
# Team budget, deliberately much smaller than TED's public paging limit.
PAGE_CAP = 10
COOLDOWN_SECONDS = 3
FIELDS = (
    "publication-number",
    "publication-date",
    "classification-cpv",
    "buyer-country",
    "notice-type",
    "notice-title",
    "form-type",
)


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["ted_search"]
    cpv: str = Field(pattern=r"^[0-9]{8}$")
    country: str = Field(pattern=r"^[A-Z]{3}$")
    since: date
    until: date
    limit: int = Field(strict=True, ge=1, le=20)
    page: int = Field(default=1, strict=True, ge=1, le=PAGE_CAP)
    confirmed: StrictBool

    @model_validator(mode="after")
    def validate_selection(self):
        if (
            not self.confirmed
            or not 0 <= (self.until - self.since).days < 31
            or self.cpv == "00000000"
        ):
            raise ValueError("confirm public filters and select up to 31 days")
        return self


def payload(command):
    return {
        "query": f"classification-cpv = {command.cpv} AND buyer-country = {command.country} AND publication-date >= {command.since:%Y%m%d} AND publication-date <= {command.until:%Y%m%d} AND form-type = competition",
        "fields": list(FIELDS),
        "page": command.page,
        "paginationMode": "PAGE_NUMBER",
        "limit": command.limit,
        "scope": "ALL",
    }


def fetch(criteria):
    started = monotonic()
    with (
        httpx.Client(
            timeout=httpx.Timeout(10, connect=5),
            trust_env=False,
            follow_redirects=False,
        ) as client,
        client.stream(
            "POST",
            API,
            json=criteria,
            headers={"Accept": "application/json", "Accept-Encoding": "identity"},
        ) as response,
    ):
        response.raise_for_status()
        if response.headers.get("content-encoding", "identity") != "identity":
            raise ValueError("unsupported encoding")
        raw = bytearray()
        for chunk in response.iter_raw(65536):
            if len(raw) + len(chunk) > 2_000_000 or monotonic() - started > 20:
                raise ValueError("response exceeds limits")
            raw.extend(chunk)
        return bytes(raw)


def notice(item, command):
    if not isinstance(item, dict) or item.get("form-type") != "competition":
        return None
    number = item.get("publication-number")
    stamp = item.get("publication-date")
    countries = item.get("buyer-country")
    cpvs = item.get("classification-cpv")
    if (
        not isinstance(number, str)
        or not re.fullmatch(r"[0-9]{1,9}-[0-9]{4}", number)
        or not isinstance(stamp, str)
        or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:Z|[+-][0-9]{2}:[0-9]{2})?", stamp
        )
        or not isinstance(countries, list)
        or command.country not in countries
        or not isinstance(cpvs, list)
        or not all(isinstance(v, str) and re.fullmatch("[0-9]{8}", v) for v in cpvs)
    ):
        return None
    try:
        issued = date.fromisoformat(stamp[:10])
    except ValueError:
        return None
    if not command.since <= issued <= command.until:
        return None
    codes = sorted(set(cpvs))
    if not codes or len(codes) > 200:
        return None
    titles = item.get("notice-title")
    if not isinstance(titles, dict):
        return None
    language = next(
        (
            lang
            for lang in ("eng", "fra", *sorted(titles))
            if re.fullmatch("[a-z]{3}", lang)
            and isinstance(titles.get(lang), str)
            and titles[lang].strip()
        ),
        None,
    )
    if not language:
        return None
    # A broad CPV match at notice level never implies eligibility for every lot.
    match = [c for c in codes if c.startswith(command.cpv.rstrip("0"))]
    return {
        "number": number,
        "published": issued.isoformat(),
        "language": language,
        "title": " ".join(titles[language].split())[:420],
        "codes": codes,
        "match": "verify"
        if not match
        else "mixed"
        if len(match) != len(codes)
        else "category",
        "original": f"https://ted.europa.eu/en/notice/-/detail/{number}",
    }


class PageChanged(ValueError):
    """A continuation cannot be reconciled with the provider's current total."""


def replay(command, raw):
    if len(raw) > 2_000_000:
        raise ValueError("oversized response")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("timedOut") is not False:
        raise ValueError("incomplete search")
    notices = data.get("notices")
    total = data.get("totalNoticeCount")
    if (
        not isinstance(notices, list)
        or type(total) is not int
        or not 0 <= len(notices) <= command.limit
        or not len(notices) <= total <= 2**53 - 1
    ):
        raise ValueError("no reliable total")
    offset = (command.page - 1) * command.limit
    end = offset + len(notices)
    if command.page > 1 and (not notices or end > total):
        raise PageChanged("reported range no longer exists")
    if total and not notices:
        raise ValueError("empty first page with positive total")
    # Never advance past holes. The next page would skip unreturned notices.
    short = end < total and len(notices) < command.limit
    more = end < total and not short and command.page < PAGE_CAP
    items = {}
    duplicates = 0
    for item in notices:
        row = notice(item, command)
        if row:
            if row["number"] in items:
                duplicates += 1
            else:
                items[row["number"]] = row
    return {
        "mode": "ted_search",
        "items": list(items.values()),
        "total": total,
        "retrieved": len(notices),
        "excluded": len(notices) - len(items),
        "duplicates": duplicates,
        "invalid": len(notices) - len(items) - duplicates,
        "page": command.page,
        "page_cap": PAGE_CAP,
        "range_start": offset + 1 if notices else 0,
        "range_end": end,
        "short_page": short,
        "next_page": command.page + 1 if more else None,
        "truncated": end < total,
        "response_sha256": sha256(raw).hexdigest(),
        "filters": command.model_dump(
            mode="json", exclude={"confirmed", "action", "page"}
        ),
    }


def search(db, actor, sid, command):
    require_role(db, sid, actor, "editor")
    now = datetime.now(UTC)
    criteria = payload(command)
    generation = lease.reserve(db, actor, criteria, now, provider=PROVIDER)
    until = None
    try:
        response = replay(command, fetch(criteria))
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in {429, 503}:
            until = fts.wait_until(
                exc.response.headers.get("Retry-After"), datetime.now(UTC)
            )
            raise HTTPException(
                429, {"code": "ted_limited", "until": until.isoformat()}
            ) from None
        raise HTTPException(502, {"code": "ted_unavailable"}) from None
    except PageChanged:
        raise HTTPException(409, {"code": "ted_page_changed"}) from None
    except (httpx.HTTPError, ValueError, RecursionError):
        raise HTTPException(502, {"code": "ted_unavailable"}) from None
    finally:
        finished = datetime.now(UTC)
        lease.release(
            db,
            generation,
            finished,
            until or finished + timedelta(seconds=COOLDOWN_SECONDS),
            provider=PROVIDER,
        )
    require_role(db, sid, actor, "editor")
    response["cooldown_seconds"] = COOLDOWN_SECONDS
    return response
