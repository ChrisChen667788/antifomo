"""Explicitly revisit bounded public notice URLs. This command never follows a relocation."""

import argparse
import json
import os
import re
import sys
import time
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
URL = re.compile(
    r"https://www\.ccgp\.gov\.cn/cggg/(?:zygg|dfgg)/gkzb/\d{6}/t\d{8}_\d+\.htm"
)
HASH = re.compile("[a-f0-9]{64}")


def audit(row, read, parse, cache):
    url = row["url"]
    if not URL.fullmatch(url) or not HASH.fullmatch(row["sha256"]):
        raise ValueError("unsupported notice or digest")
    config = {
        "entry_url": url.rsplit("/", 2)[0] + "/",
        "parser_key": "ccgp",
        "approved_domains": [urlsplit(url).hostname],
        "path_prefixes": ["/cggg"],
        "max_bytes": 262144,
    }
    result = read(url, config, 262144, robots_cache=cache)
    if "error" in result:
        return {"state": "unavailable", "review": True}
    try:
        doc = parse(result["body"], url, "ccgp", expected="detail")["document"]
        if not doc["body"].strip():
            raise ValueError("empty")
    except (KeyError, ValueError, TypeError):
        return {"state": "unreadable", "review": True}
    after = sha256(doc["body"].encode()).hexdigest()
    return {
        "state": "same" if after == row["sha256"] else "changed",
        "review": after != row["sha256"],
        "observed_sha256": after,
    }


def relocated(original, candidate, read, parse, cache):
    if not URL.fullmatch(original["url"]) or candidate == original["url"]:
        raise ValueError("expected a different approved public notice")
    result = audit({**original, "url": candidate}, read, parse, cache)
    return {
        **result,
        "candidate": candidate,
        "review": True,
        "replacement_approved": False,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    direction = cli.add_mutually_exclusive_group(required=True)
    direction.add_argument("--recheck-first", type=int, choices=range(1, 6))
    direction.add_argument(
        "--compare-location", type=int, choices=range(1, 49), metavar="ROW"
    )
    cli.add_argument("--candidate")
    args = cli.parse_args()
    from datetime import UTC, datetime

    os.environ.update(
        DATABASE_URL="sqlite:///:memory:",
        LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    sys.path.insert(0, str(ROOT / "backend"))
    from app.services.commercial_intelligence import http_read
    from app.services.commercial_source_parsers import parse_site_page

    rows = json.loads((ROOT / "docs/r19/radar/fresh.json").read_bytes())["rows"]
    cache = {}
    if args.compare_location:
        if not args.candidate or not URL.fullmatch(args.candidate):
            cli.error("supply a CCGP notice in the supported directories")
        item = rows[args.compare_location - 1]
        if args.candidate == item["url"]:
            cli.error("expected a different location")
        print(
            json.dumps(
                {
                    "index": args.compare_location,
                    "expected_sha256": item["sha256"],
                    "checked": datetime.now(UTC).isoformat(),
                    **relocated(
                        item, args.candidate, http_read, parse_site_page, cache
                    ),
                }
            )
        )
        return
    if args.candidate:
        cli.error("--candidate requires --compare-location")
    for i, row in enumerate(rows[: args.recheck_first]):
        if i:
            time.sleep(2)
        receipt = audit(row, http_read, parse_site_page, cache)
        print(
            json.dumps(
                dict(
                    index=i + 1,
                    checked=datetime.now(UTC).isoformat(),
                    expected_sha256=row["sha256"],
                    **receipt,
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
