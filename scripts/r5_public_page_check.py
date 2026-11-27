"""Opt-in, single-page checks for the three public portal adapters. Does not register sources."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services.commercial_source_parsers import (
    PORTAL_USER_AGENT,
    ROBOTS_MAX_BYTES,
    decode_portal_html,
    parse_site_page,
    portal_robots_policy,
)

PAGES = {
    "ccgp": "https://www.ccgp.gov.cn/cggg/zygg/gkzb/202610/t20261016_27507704.htm",
    "ggzy": "https://www.ggzy.gov.cn/information/deal/html/a/620000/0201/20261014/00625a645e8a4599459386c2d5c8a920c03e.html",
    "gov_policy": "https://www.gov.cn/zhengce/content/202508/content_7037861.htm",
}
BOT = PORTAL_USER_AGENT
MAX_BYTES = 2 * 1024 * 1024


def bounded_bytes(response, maximum, error):
    raw = bytearray()
    for chunk in response.iter_bytes():
        if len(raw) + len(chunk) > maximum:
            raise ValueError(error)
        raw.extend(chunk)
    return bytes(raw)


def check(client, key, url):
    result = {
        "adapter": key,
        "url": url,
        "fetched": False,
        "parsed": False,
        "pages": [],
        "stage": "robots",
    }
    try:
        origin = urlsplit(url)
        with client.stream(
            "GET", f"{origin.scheme}://{origin.netloc}/robots.txt"
        ) as robots:
            result["robots_http"] = robots.status_code
            policy = portal_robots_policy(
                robots.status_code,
                bounded_bytes(robots, ROBOTS_MAX_BYTES, "robots_unavailable")
                if robots.status_code == 200
                else b"",
            )
        target = url
        remaining = MAX_BYTES
        for hop in range(2):
            result["stage"] = "robots"
            if policy is not None and not policy.can_fetch(BOT, target):
                return {**result, "outcome": "robots_disallow"}
            result["stage"] = "page"
            with client.stream("GET", target) as response:
                mime = response.headers.get("content-type", "")
                event = {
                    "url": target,
                    "http": response.status_code,
                    "content_type": mime,
                }
                result["pages"].append(event)
                if hop == 0:
                    result.update(http=response.status_code, content_type=mime)
                if response.status_code != 200:
                    return {**result, "outcome": "http_unavailable"}
                raw = bounded_bytes(response, remaining, "page_over_limit")
                remaining -= len(raw)
                body = decode_portal_html(
                    raw,
                    mime.partition(";")[0].strip().lower(),
                    response.charset_encoding,
                )
            event.update(bytes=len(raw), sha256=sha256(raw).hexdigest())
            if hop == 0:
                result.update(fetched=True, bytes=len(raw), page_sha256=event["sha256"])
            result["stage"] = "parse"
            parsed = parse_site_page(body, target, key, expected="detail")
            if parsed.get("detail_target"):
                target = parsed["detail_target"]
                continue
            doc = parsed["document"]
            if not doc:
                return {**result, "outcome": "site_body_selector_missing"}
            result.update(
                parsed=True,
                outcome="detail_read",
                document_url=doc["url"],
                title=doc["title"],
                text_characters=len(doc["body"]),
                total_bytes=MAX_BYTES - remaining,
            )
            if key == "ggzy":
                number = re.search(r"^项目编号[：:]\s*([^\n]{1,80})", doc["body"], re.M)
                buyer = re.search(
                    r"采购人信息\s*\n名称[：:]\s*([^\n]{1,120})", doc["body"]
                )
                result["project_number"] = number[1].strip() if number else None
                result["buyer"] = buyer[1].strip() if buyer else None
            return result
        return {**result, "outcome": "source_request_budget_exceeded"}
    except (httpx.HTTPError, ValueError, LookupError) as error:
        return {
            **result,
            "outcome": str(error)
            if isinstance(error, ValueError)
            else type(error).__name__,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument(
        "--direct",
        action="store_true",
        help="Use a direct HTTPS connection with normal TLS verification",
    )
    args = parser.parse_args()
    with httpx.Client(
        headers={"User-Agent": BOT, "Accept-Encoding": "identity"},
        timeout=12,
        follow_redirects=False,
        trust_env=not args.direct,
    ) as client:
        pages = [check(client, key, url) for key, url in PAGES.items()]
    report = {
        "at": datetime.now(timezone.utc).isoformat(),
        "scope": "one public detail per portal, at most one validated same-record static continuation",
        "transport": "direct" if args.direct else "environment",
        "subscriptions_enabled": 0,
        "scheduled_fetches": 0,
        "results": pages,
    }
    args.receipt.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
