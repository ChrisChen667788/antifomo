"""Bounded public UK and EU notice snapshots. No team credentials or free-form outbound query."""

import argparse
import json
import os
import re
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from app.services import commercial_channels_uk as uk
from app.services import commercial_track_fts as fts
from enterprise_pursuit_feed import CODE, text
from forecast_io import day, ensure, fields, instant, invalid, load
from guarded import digest

HOSTS = {
    "UK": "www.find-tender.service.gov.uk",
    "TED": "ted.europa.eu",
    "LAB": "procurement.example.org",
}
EXTRA = [
    "buyer-name",
    "deadline-receipt-tender-date-lot",
    "deadline-receipt-tender-time-lot",
    "procedure-identifier",
    "notice-identifier",
    "notice-version",
    "description-proc",
]
CAP = 320000


def filters(source, since, until, limit, country="FRA", cpv="72000000"):
    start = day(since)
    end = day(until)
    ensure(0 <= (end - start).days <= 30 and type(limit) is int and 1 <= limit <= 20)
    ensure(
        source in ("UK", "TED")
        and re.fullmatch("[A-Z]{3}", country)
        and re.fullmatch("[0-9]{8}", cpv)
        and cpv != "00000000"
    )
    return {
        "source": source,
        "since": since,
        "until": until,
        "limit": limit,
        "country": country if source == "TED" else "GBR",
        "cpv": cpv if source == "TED" else None,
    }


def period(profile):
    return {
        "stages": "tender",
        "limit": str(profile["limit"]),
        "updatedFrom": profile["since"] + "T00:00:00",
        "updatedTo": profile["until"] + "T23:59:59",
    }


def cursor_token(value):
    ensure(type(value) is str and re.fullmatch(r"[-a-zA-Z0-9_+=/]{1,1024}", value))
    return value


def check_url(url, p):
    ensure(
        type(url) is str
        and len(url) <= 3600
        and url.startswith(fts.ENDPOINT + "?")
        and not urlsplit(url).fragment
    )
    values = parse_qs(
        urlsplit(url).query,
        keep_blank_values=True,
        max_num_fields=6,
        strict_parsing=True,
    )
    more = values.pop("cursor", None)
    ensure(values == {k: [v] for k, v in period(p).items()})
    if more is not None:
        ensure(len(more) == 1)
        return cursor_token(more[0])


def ted_request(p, page):
    from app.services import commercial_ted_search as ted

    return ted.Search(
        action="ted_search",
        since=p["since"],
        until=p["until"],
        country=p["country"],
        cpv=p["cpv"],
        limit=p["limit"],
        confirmed=True,
        page=page,
    )


def acquire(p, page, cursor):
    # Rebuild each URL from validated filters. A response never controls the destination.
    ensure(1 <= page <= 5)
    if p["source"] == "UK":
        params = period(p)
        if page > 1:
            params["cursor"] = cursor_token(cursor)
        return uk._fetch(fts.ENDPOINT + "?" + urlencode(params))
    ensure(p["source"] == "TED")
    from app.services import commercial_ted_search as ted

    payload = ted.payload(ted_request(p, page))
    payload["fields"] += EXTRA
    return ted.fetch(payload)


def clean(value, limit=900):
    if type(value) is not str:
        return ""
    return " ".join(
        fts.PHONE_OR_ADDRESS.sub(
            " ", re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069<>]", " ", value[:4096])
        ).split()
    )[:limit].strip()


def united(record):
    tender = record.get("tender") or {}
    buyer = (record.get("buyer") or {}).get("name")
    if not buyer:
        candidates = [
            x.get("name")
            for x in record.get("parties", [])
            if "buyer" in (x.get("roles") or [])
        ]
        buyer = candidates[0] if len(candidates) == 1 else ""
    lots = {str(l.get("id")): l for l in tender.get("lots", [])}
    for x in fts.release_rows(record):
        lot = lots.get(x["lot"], {})
        title = x["subject"] or x["title"]
        body = clean(lot.get("description") or tender.get("description")) or title
        stage = x["stage"]
        if lot.get("status") == "withdrawn":
            stage = "closed"
        if stage in ("unknown", "early"):
            stage = "verify"
        if stage != "closed" and (
            not body or not title or not buyer or len(buyer) > 80 or x["unmapped"]
        ):
            stage = "verify"
        yield {
            "source": "UK",
            "area": "GBR",
            "process": x["process"],
            "lot": x["lot"] or "ALL",
            "number": x["notice"],
            "title": title[:180].strip() or x["notice"],
            "body": body or x["notice"],
            "buyer": clean(buyer, 80),
            "codes": sorted(set(x["own"] + x["shared"])),
            "stage": stage,
            "published": x["published"],
            "due": x["deadline"],
            "whole": not x["lot"],
        }


def eu(record, cmd):
    from app.services import commercial_ted_search as ted

    item = ted.notice(record, cmd)
    ensure(item)
    dates = record.get("deadline-receipt-tender-date-lot") or []
    times = record.get("deadline-receipt-tender-time-lot") or []
    due = None
    if len(dates) == len(times) == 1:
        due = fts.timestamp(dates[0][:10] + "T" + times[0])
    names = record.get("buyer-name", {})
    names = names.get(item["language"]) or next(iter(names.values()), [])
    name = names[0] if len(names) == 1 else ""
    desc = record.get("description-proc") or {}
    description = desc.get(item["language"]) or next(iter(desc.values()), "")
    proc = record.get("procedure-identifier") or item["number"]
    if not CODE.fullmatch(proc):
        proc = item["number"]
    stage = "update" if int(record.get("notice-version", "1")) > 1 else "invitation"
    if not due or item["match"] != "category" or not name or len(name) > 80:
        stage = "verify"
    # TED is a notice-level search. Do not invent a lot identifier.
    return {
        "source": "TED",
        "area": cmd.country,
        "process": proc,
        "lot": "ALL",
        "number": item["number"],
        "title": clean(item["title"], 180),
        "body": clean(description) or clean(item["title"]),
        "buyer": clean(name, 80),
        "codes": item["codes"],
        "stage": stage,
        "published": item["published"] + "T00:00:00Z",
        "due": due,
        "whole": True,
    }


def address(row):
    number = row["number"]
    if row["source"] == "UK":
        ensure(fts.NOTICE.fullmatch(number))
        return "https://" + HOSTS["UK"] + "/Notice/" + number
    if row["source"] == "TED":
        ensure(re.fullmatch("[0-9]{1,9}-[0-9]{4}", number))
        return "https://" + HOSTS["TED"] + "/en/notice/-/detail/" + number
    ensure(row["source"] == "LAB" and CODE.fullmatch(number))
    return "https://" + HOSTS["LAB"] + "/notice/" + number


def validate(row):
    ensure(
        set(row)
        == {
            "source",
            "area",
            "process",
            "lot",
            "number",
            "title",
            "body",
            "buyer",
            "codes",
            "stage",
            "published",
            "due",
            "whole",
        }
    )
    address(row)
    ensure(
        row["stage"] in {"invitation", "update", "verify", "closed"}
        and re.fullmatch("[A-Z]{3}", row["area"])
    )
    ensure(
        type(row["whole"]) is bool
        and CODE.fullmatch(row["process"])
        and CODE.fullmatch(row["lot"])
    )
    ensure(
        type(row["codes"]) is list
        and len(row["codes"]) <= 200
        and all(re.fullmatch("[0-9]{8}", v) for v in row["codes"])
    )
    text(row["title"], 180)
    text(row["body"], 1200, multiline=True)
    if row["buyer"]:
        text(row["buyer"], 80)
    else:
        ensure(row["buyer"] == "" and row["stage"] in ("closed", "verify"))
    ensure(
        not re.search(
            r"@|https?://|\+\d[\d .()-]{8,}\d",
            " ".join(row[k] for k in ("title", "body", "buyer")),
            re.IGNORECASE,
        )
    )
    instant(row["published"])
    if row["due"] is not None:
        instant(row["due"])


def project(p, page, raw, cursor=None, previous=None):
    ensure(type(raw) is bytes and len(raw) <= fts.PAGE_MAX)
    d = json.loads(
        raw.decode("utf-8"), object_pairs_hook=fields, parse_constant=invalid
    )
    ensure(type(d) is dict)
    if p["source"] == "UK":
        ensure(d["version"] == "1.1" and check_url(d["uri"], p) in (None, cursor))
        notices = d["releases"]
        more = (d.get("links") or {}).get("next")
        nxt = check_url(more, p) if more else None
        ensure(not more or (nxt and nxt != cursor and notices))
        total = None
    else:
        from app.services import commercial_ted_search as ted

        cmd = ted_request(p, page)
        total = d["totalNoticeCount"]
        notices = d["notices"]
        ensure(
            type(total) is int
            and 0 <= total <= 2**53 - 1
            and d.get("timedOut") is False
        )
        end = (page - 1) * p["limit"] + len(notices)
        ensure(
            end <= total
            and (end == total or len(notices) == p["limit"])
            and (page == 1 or (notices and total == previous))
        )
        nxt = page + 1 if end < total else None
        ensure(len(raw) <= 2_000_000 and page <= ted.PAGE_CAP)
    ensure(type(notices) is list and len(notices) <= p["limit"])
    accepted = []
    invalids = []
    for index, n in enumerate(notices, 1):
        try:
            rows = list(united(n)) if p["source"] == "UK" else [eu(n, cmd)]
            for row in rows:
                validate(row)
                ensure(p["since"] <= row["published"][:10] <= p["until"])
        except (
            TypeError,
            ValueError,
            AttributeError,
            KeyError,
            IndexError,
            OverflowError,
        ):
            invalids.append(index)
        else:
            accepted.extend(rows)
    ensure(len(accepted) <= 80)
    package = {
        "schema": "af.intake.1",
        "profile": p,
        "page": page,
        "more": nxt is not None,
        "received": len(notices),
        "quarantined": invalids,
        "rows": accepted,
        "evidence": sha256(raw).hexdigest(),
    }
    package["seal"] = digest(package)
    ensure(len(json.dumps(package, ensure_ascii=False).encode()) <= CAP)
    return package, nxt, total


def verify(package):
    ensure(
        type(package) is dict
        and set(package)
        == {
            "seal",
            "schema",
            "profile",
            "page",
            "more",
            "received",
            "quarantined",
            "rows",
            "evidence",
        }
    )
    ensure(
        package["schema"] == "af.intake.1"
        and package["seal"] == digest({k: v for k, v in package.items() if k != "seal"})
    )
    ensure(len(json.dumps(package, ensure_ascii=False).encode()) <= CAP)
    p = package["profile"]
    ensure(p == filters(**{**p, "cpv": p["cpv"] or "72000000"}))
    ensure(
        re.fullmatch("[0-9a-f]{64}", package["evidence"])
        and type(package["more"]) is bool
    )
    ensure(
        type(package["page"]) is int
        and 1 <= package["page"] <= 5
        and type(package["received"]) is int
        and 0 <= package["received"] <= p["limit"]
    )
    ensure(type(package["rows"]) is list and len(package["rows"]) <= 80)
    q = package["quarantined"]
    ensure(
        type(q) is list
        and q == sorted(set(q))
        and all(type(i) is int and 1 <= i <= package["received"] for i in q)
    )
    for row in package["rows"]:
        validate(row)
        ensure(
            row["source"] == p["source"]
            and row["area"] == p["country"]
            and p["since"] <= row["published"][:10] <= p["until"]
        )


def save(root, name, data):
    # Stage on the same volume. Linking a complete file publishes it atomically
    # and fails rather than overwriting another worker's checkpoint.
    with TemporaryDirectory(dir=root) as stage:
        pending = Path(stage) / name
        with pending.open("x", encoding="utf-8") as out:
            json.dump(
                data, out, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            )
            out.flush()
            os.fsync(out.fileno())
        os.link(pending, root / name)


def pull(p, root, pages=1, *, resume=False, reader=acquire, wait=sleep):
    """Immutable page files. An interrupted request will not advance the cursor."""
    ensure(type(pages) is int and 1 <= pages <= 5 and not root.is_symlink())
    ensure(p == filters(**{**p, "cpv": p["cpv"] or "72000000"}))
    if not resume:
        root.mkdir(mode=0o700)
    else:
        ensure(root.is_dir())
    cursor = total = None
    seen = set()
    receipts = []
    for i in range(1, pages + 1):
        name = f"page-{i:02}.json"
        checkpoint = f"cursor-{i:02}.json"
        if resume and (root / checkpoint).is_file():
            prior = load(root / checkpoint)
            ensure(
                prior["seal"] == digest({k: v for k, v in prior.items() if k != "seal"})
            )
            bundle = load(root / name)
            verify(bundle)
            ensure(
                bundle["profile"] == p
                and bundle["page"] == i
                and prior["page"] == bundle["seal"]
                and prior["start"] == cursor
            )
            cursor = prior["next"]
            total = prior["total"]
        else:
            if i > 1:
                wait(4)
            raw = reader(p, i, cursor)
            bundle, nxt, total = project(p, i, raw, cursor, total)
            ensure(nxt not in seen)
            if (root / name).exists():
                ensure(resume and load(root / name) == bundle)
            else:
                save(root, name, bundle)
            record = {
                "start": cursor,
                "next": nxt,
                "total": total,
                "page": bundle["seal"],
            }
            save(root, checkpoint, {**record, "seal": digest(record)})
            cursor = nxt
        ensure(cursor not in seen)
        seen.add(cursor)
        receipts.append(
            {
                k: bundle[k]
                for k in ("page", "more", "received", "quarantined", "evidence", "seal")
            }
            | {"lots": len(bundle["rows"])}
        )
        if cursor is None:
            break
    return {"source": p["source"], "pages": receipts, "more": cursor is not None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=("UK", "TED"))
    parser.add_argument("--since", required=True)
    parser.add_argument("--until", required=True)
    parser.add_argument("--country", default="FRA")
    parser.add_argument("--cpv", default="72000000")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--pages", type=int, default=1)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    try:
        p = filters(
            args.source, args.since, args.until, args.limit, args.country, args.cpv
        )
        result = pull(p, args.directory, args.pages, resume=args.resume)
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        RecursionError,
        OverflowError,
        OSError,
        httpx.HTTPError,
    ) as exc:
        raise SystemExit(
            f"{type(exc).__name__}: request or snapshot refused; use --resume after checking the source"
        ) from None
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
