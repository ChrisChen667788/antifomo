"""Recheck two pinned public records or rehearse a source move over loopback HTTP."""

import argparse
import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib import error, request
from urllib.parse import urlsplit

from radar_recheck import audit, relocated

ROOT = Path(__file__).resolve().parents[2]
PREFIX = "https://www.ccgp.gov.cn/cggg/zygg/gkzb/202612/t20261218_"
# Only two pre-existing, sanitised archive rows. No CLI URL or redirect parameter.
PINS = (
    ("27909003", "c1397eb4a9a9dfbe127e9e301f14cae57c9566af8aa0164ff29eb16ed15e6d96"),
    ("27908953", "a9c6931214d99dc49b6d9783fa4faf136238a0e319f649f0703e9018ba40c803"),
)
MOVES = (301, 302, 303, 307, 308)
BODY = "合成测试公告。技术团队应提交两份履约证明。人工复核资质时需要检查授权日期、标包编号及营业执照有效期。"
ORIGINAL = PREFIX + "101.htm"
SAME = PREFIX + "102.htm"
DIFFERENT = PREFIX + "103.htm"
BROKEN = PREFIX + "104.htm"
MAX_BYTES = 262144


def services():
    if str(ROOT / "backend") not in sys.path:
        sys.path.insert(0, str(ROOT / "backend"))
    from app.services import commercial_intelligence, commercial_source_parsers

    return commercial_intelligence, commercial_source_parsers


def now():
    return datetime.now(UTC).isoformat()


def rows():
    archive = json.loads((ROOT / "docs/r19/radar/fresh.json").read_bytes())["rows"]
    result = [
        {"url": PREFIX + suffix + ".htm", "sha256": expected}
        for suffix, expected in PINS
    ]
    if any(
        archive[i]["url"] != item["url"] or archive[i]["sha256"] != item["sha256"]
        for i, item in enumerate(result)
    ):
        raise ValueError("source baseline changed")
    return result


def public():
    intelligence, parsers = services()
    originals = rows()
    cache = {}
    receipts = []
    for n, row in enumerate(originals):
        if n:
            time.sleep(2)
        captured = {}

        def read(url, config, remaining, *, robots_cache, row=row, captured=captured):
            if (
                url != row["url"]
                or remaining != MAX_BYTES
                or config["approved_domains"] != ["www.ccgp.gov.cn"]
            ):
                raise ValueError("unapproved request")
            captured.update(
                intelligence.http_read(
                    url, config, remaining, robots_cache=robots_cache
                )
            )
            return captured

        result = audit(row, read, parsers.parse_site_page, cache)
        receipts.append(
            {
                "url": row["url"],
                "expected_sha256": row["sha256"],
                "status": captured.get("status"),
                "checked_at": now(),
                **result,
            }
        )

        if result["state"] == "unavailable":
            return {
                "mode": "official_baseline",
                "receipts": receipts,
                "negative_control_passed": False,
                "real_move_observed": False,
                "replacement_approved": False,
                "stopped": "source_unavailable",
            }

    # Compare the second *different* notice against the first digest from the
    # stored response. Do not issue a third request or call this a relocation.
    def reuse(url, *args, **kw):
        if url != originals[1]["url"]:
            raise ValueError("unexpected response")
        return captured

    control = relocated(
        originals[0], originals[1]["url"], reuse, parsers.parse_site_page, cache
    )
    return {
        "mode": "official_baseline",
        "receipts": receipts,
        "different_notice_negative_control": control,
        "negative_control_passed": control["state"] == "changed"
        and control["review"]
        and not control["replacement_approved"],
        "real_move_observed": False,
        "replacement_approved": False,
    }


def page(text, attachment=False):
    link = '<a href="/missing.pdf">附件</a>' if attachment else ""
    return (
        '<html><title>合成公告</title><div class="vF_detail_content"><p>'
        + text
        + "</p>"
        + link
        + "</div></html>"
    ).encode()


@contextmanager
def server():
    log = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            log.append(self.path)
            status = 200
            destination = None
            mime = "text/html; charset=utf-8"
            if self.path == "/robots.txt":
                raw = b"User-agent: *\nAllow: /\n"
                mime = "text/plain"
            elif self.path in ("/current", "/moved"):
                raw = page(BODY)
            elif self.path == "/different":
                raw = page(BODY.replace("两份", "三份"))
            elif self.path == "/unreadable":
                raw = b"<html><p>not an article</p></html>"
            elif self.path == "/unfetched":
                raw = page(BODY, True)
            elif self.path in {f"/move-{code}" for code in MOVES}:
                status = int(self.path.split("-")[-1])
                destination = "https://other-column.invalid/notice/123"
                raw = b""
            elif self.path == "/within":
                status, destination, raw = 301, "/moved", b""
            else:
                status, raw = (410 if self.path == "/gone" else 404), b""
            self.send_response(status)
            if destination:
                self.send_header("Location", destination)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = Thread(
        target=http.serve_forever, kwargs={"poll_interval": 0.03}, daemon=True
    )
    worker.start()
    try:
        yield "http://127.0.0.1:" + str(http.server_port), log
    finally:
        http.shutdown()
        worker.join(timeout=2)
        http.server_close()


class ExactRequest(request.BaseHandler):
    """Refuse any second request even if the production redirect handler regresses."""

    handler_order = 100

    def __init__(self, url):
        self.allowed = url

    def http_request(self, req):
        if (
            self.allowed is None
            or req.full_url != self.allowed
            or req.get_method() != "GET"
        ):
            raise RuntimeError("unexpected request during rehearsal")
        self.allowed = None
        return req

    https_request = http_request


def rehearsal():
    intelligence, parsers = services()
    base = {"url": ORIGINAL, "sha256": sha256(BODY.encode()).hexdigest()}
    checks = []
    with server() as (origin, requests):

        def fetch(path):
            url = origin + path
            opener = request.build_opener(
                request.ProxyHandler({}),
                intelligence._NoPortalRedirect(),
                ExactRequest(url),
            )
            try:
                with opener.open(url, timeout=3) as response:
                    raw = response.read(MAX_BYTES + 1)
                    if len(raw) > MAX_BYTES:
                        raise ValueError("oversized fixture")
                    if path == "/robots.txt":
                        return {"status": response.status, "body": raw.decode("ascii")}
                    return {
                        "status": response.status,
                        "body": parsers.decode_portal_html(
                            raw,
                            response.headers.get_content_type(),
                            response.headers.get_content_charset(),
                        ),
                    }
            except error.HTTPError as exc:
                with exc:
                    target = urlsplit(exc.headers.get("Location", ""))
                    return {
                        "status": exc.code,
                        "error": "http_" + str(exc.code),
                        "redirect_host": target.hostname
                        or ("same_origin" if target.path else None),
                    }

        robots = fetch("/robots.txt")
        policy = parsers.portal_robots_policy(robots["status"], robots["body"].encode())

        def probe(path, expected, code, candidate=None):
            before = len(requests)
            response = {}

            def local(url, config, remaining, *, robots_cache):
                if (
                    url != (candidate or ORIGINAL)
                    or remaining != MAX_BYTES
                    or config["parser_key"] != "ccgp"
                ):
                    raise ValueError("unexpected address")
                # The alias is data only. The sole socket address is generated by server().
                if policy and not policy.can_fetch(parsers.PORTAL_USER_AGENT, url):
                    raise ValueError("robots disallow")
                response.update(fetch(path))
                return response

            check = (
                relocated(base, candidate, local, parsers.parse_site_page, {})
                if candidate
                else audit(base, local, parsers.parse_site_page, {})
            )
            state = check["state"]
            review = bool(candidate) or expected != "same"
            if (
                requests[before:] != [path]
                or state != expected
                or response["status"] != code
                or check["review"] != review
                or check.get("replacement_approved", False)
            ):
                raise RuntimeError("source control failed")
            # No generated official-looking URLs or full text in the evidence.
            checks.append(
                {
                    "fixture_path": path,
                    "status": response["status"],
                    "redirect_host": response.get("redirect_host"),
                    "candidate": bool(candidate),
                    "state": state,
                    "review": review,
                    "replacement_approved": False,
                    "requests": 1,
                }
            )

        probe("/current", "same", 200)
        for code in MOVES:
            probe(f"/move-{code}", "unavailable", code)
        probe("/within", "unavailable", 301)
        probe("/missing", "unavailable", 404)
        probe("/gone", "unavailable", 410)
        probe("/unreadable", "unreadable", 200, BROKEN)
        probe("/moved", "same", 200, SAME)
        probe("/different", "changed", 200, DIFFERENT)
        doc = parsers.parse_site_page(
            fetch("/unfetched")["body"], ORIGINAL, "ccgp", expected="detail"
        )["document"]
        attachments = [f["state"] for f in doc["attachments"]]
        if attachments != ["not_fetched"] or "/missing.pdf" in requests:
            raise RuntimeError("unexpected attachment access")
        return {
            "mode": "loopback_http",
            "checked_at": now(),
            "checks": checks,
            "local_requests": len(requests),
            "synthetic": True,
            "attachments": attachments,
            "redirects_followed": 0,
            "replacement_approved": False,
        }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--public",
        action="store_true",
        help="Explicitly revisit two pinned official CCGP notices",
    )
    args = cli.parse_args()
    os.environ.update(
        DATABASE_URL="sqlite:///:memory:",
        LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    result = public() if args.public else rehearsal()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.public and not (
        result["negative_control_passed"]
        and all(r["state"] == "same" for r in result["receipts"])
    ):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
