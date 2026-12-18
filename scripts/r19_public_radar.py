"""Explicit, low-volume reads of fixed public pages. Never sends documents to any service."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from time import sleep
from urllib.parse import urlsplit

import r18_radar_study as prior
from app.services.commercial_attachment_capture import read_file
from app.services.commercial_intelligence import http_read
from app.services.commercial_signal_evidence import extract_page
from app.services.commercial_source_parsers import parse_site_page
from fastapi import HTTPException

STORE = prior.ROOT / "output/r19/radar"
HISTORY = prior.ROOT / "docs/r18/radar/public.json"
HOST = "www.ccgp.gov.cn"


def historical():
    return json.loads(HISTORY.read_bytes())["rows"]


def audit():
    receipts = []
    robots = {}
    for item in historical():
        if item["group"] == "known" or item["verdict"] != "uncertain":
            continue
        url = item["url"]
        if not re.fullmatch(
            r"https://www\.ccgp\.gov\.cn/cggg/(?:zygg|dfgg)/gkzb/\d{6}/t\d{8}_\d+\.htm",
            url,
        ):
            raise ValueError("Non-official page")
        cfg = {
            "parser_key": "ccgp",
            "approved_domains": [HOST],
            "path_prefixes": ["/cggg"],
            "max_bytes": 262144,
            "entry_url": url,
        }
        receipt = {"url": url, "utc": datetime.now(UTC).isoformat(), "files": []}
        receipts.append(receipt)
        sleep(3)
        doc = http_read(url, cfg, 262144, robots_cache=robots)
        if "error" in doc:
            receipt["state"] = doc["error"]
            break
        article = parse_site_page(doc["body"], url, "ccgp", expected="detail")[
            "document"
        ]
        if hashlib.sha256(article["body"].encode()).hexdigest() != item["sha256"]:
            receipt["state"] = "revision_changed"
            continue
        receipt["state"] = "same_revision"
        receipt["links"] = len(article["attachments"])
        for file in article["attachments"][:2]:
            dest = urlsplit(file["url"])
            if (dest.scheme, dest.netloc) != (
                "https",
                HOST,
            ) or not dest.path.startswith("/cggg/"):
                receipt["files"].append({"status": "outside_registered_scope"})
                continue
            suffix = Path(dest.path).suffix.lower()
            if suffix not in {".pdf", ".docx", ".txt"}:
                receipt["files"].append({"status": "format_needs_review"})
                continue
            sleep(3)
            try:
                data = read_file(file["url"], {**cfg, "max_bytes": 2 * 1024 * 1024})
                snippet, _ = extract_page(data, "public" + suffix, 1)
                receipt["files"].append(
                    {
                        "status": "first_page" if snippet.strip() else "no_text",
                        "sha256": hashlib.sha256(data).hexdigest(),
                        "characters": len(snippet),
                    }
                )
            except (HTTPException, ValueError, OSError):
                receipt["files"].append({"status": "unavailable_or_unreadable"})
        print(receipt["state"], receipt["links"], flush=True)
    STORE.mkdir(parents=True, exist_ok=True)
    (STORE / "attachment-audit.json").write_text(json.dumps(receipts, indent=2) + "\n")


def cached(path):
    return [p for g in json.loads(path.read_bytes()) for p in g["pages"]]


def rows(path):
    old = historical()
    seen = {i["url"] for i in old}
    hashes = {i["sha256"] for i in old}
    rules = list(prior.configs())
    for p in cached(path):
        result = prior.replay(p, rules)
        result["novel"] = p["url"] not in seen and p["digest"] not in hashes
        yield result
        seen.add(p["url"])
        hashes.add(p["digest"])


def metrics(rows):
    counts = {}
    for key in ["first", "first_and_rescue", "priority"]:
        resolved = [r for r in rows if r["verdict"] in {"valid", "invalid"}]
        counts[key] = {}
        for valid, accepted, category in [
            (True, True, "tp"),
            (True, False, "fn"),
            (False, True, "fp"),
            (False, False, "tn"),
        ]:
            counts[key][category] = sum(
                (r["verdict"] == "valid") == valid and r[key] == accepted
                for r in resolved
            )
        counts[key]["outside"] = len(rows) - len(resolved)
    return counts


def report():
    from app.services.commercial_track_followup import scope_warning

    raw = STORE / "private/cn.json"
    blind = json.loads((STORE / "blind.json").read_bytes())
    assert blind == list(rows(raw)), "Frozen baseline changed"
    labels = json.loads((STORE / "labels.json").read_bytes())
    assert set(labels) == {x["sha256"] for x in blind if x["novel"]}
    cache = {
        p["digest"]: p
        for f in (prior.ROOT / "output/r16patch/public").glob("*.json")
        for src in json.loads(f.read_bytes())["sources"]
        for p in src["pages"]
    }
    cache.update(
        {
            p["digest"]: p
            for f in ("cn1.json", "cn2.json")
            for p in cached(prior.STORE / "private" / f)
        }
    )
    cache.update({p["digest"]: p for p in cached(raw) if p["digest"] in labels})
    history = prior.report()["rows"]
    assert history == historical()
    fresh = [{**r, "verdict": labels[r["sha256"]]} for r in blind if r["novel"]]
    for row in history + fresh:
        page = cache[row["sha256"]]
        assert page["url"] == row["url"]
        row["secondary_reason"] = scope_warning(
            page["title"], page["body"].splitlines()
        )
        row["priority"] = row["first_and_rescue"] and not row["secondary_reason"]
    result = {
        "history": metrics(history),
        "fresh": metrics(fresh),
        "overlap": len(blind) - len(fresh),
        "rows": fresh,
        "history_secondary": [r["sha256"] for r in history if r["secondary_reason"]],
    }
    print(result["history"], result["fresh"])
    (STORE / "fresh.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    )


def main():
    cli = argparse.ArgumentParser()
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--capture", help="New .json file name for ignored private cache")
    mode.add_argument("--audit", action="store_true")
    mode.add_argument("--report", action="store_true")
    mode.add_argument("--blind", action="store_true")
    args = cli.parse_args()
    if args.capture:
        if not re.fullmatch(r"[\w-]+\.json", args.capture):
            raise ValueError("Expected a simple file name")
        prior.SOURCES = [
            (n, u + a) for a in ("", "index_2.htm") for n, u in prior.SOURCES[:2]
        ]
        prior.capture(STORE / "private" / args.capture)
    elif args.audit:
        audit()
    elif args.blind:
        data = list(rows(STORE / "private/cn.json"))
        with (STORE / "blind.json").open("x") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    else:
        report()


if __name__ == "__main__":
    main()
