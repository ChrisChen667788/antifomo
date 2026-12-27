"""Search publicly indexed result pages; fetching or importing a hit is a separate operation."""

import asyncio
import re
from unicodedata import normalize
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

import httpx
from fastapi import HTTPException

from app.services.commercial_intelligence import checked_url
from app.services.research.web_search import (
    SearchHit,
    _DuckDuckGoResultParser,
    _SoResultParser,
)

# All requests go to these fixed search hosts. A result or redirect is never fetched here.
PROVIDERS = (
    ("360", "https://www.so.com/s", _SoResultParser),
    ("Bing RSS", "https://www.bing.com/search", None),
    ("DuckDuckGo", "https://html.duckduckgo.com/html/", _DuckDuckGoResultParser),
)
MAX_BYTES = 2 * 1024 * 1024
EXCLUDED_DOMAINS = ("weixin.qq.com", "wechat.com", "weixin.sogou.com", "weixin.com")
HOST = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?"
)


class SearchResponseError(ValueError):
    """A provider response could not be interpreted as search results."""


def _inputs(terms, domains):
    words = list(
        dict.fromkeys(
            " ".join(normalize("NFKC", x).split()) for x in terms if x.strip()
        )
    )
    if not 1 <= len(words) <= 24 or any(
        len(w) > 100
        or '"' in w
        or re.search(r"\b(?:site|inurl|intitle):", w, re.IGNORECASE)
        for w in words
    ):
        raise ValueError("Provide 1–24 plain topic terms of up to 100 characters")
    hosts = list(
        dict.fromkeys(
            x.strip().lower().rstrip(".").encode("idna").decode() for x in domains
        )
    )
    if not 1 <= len(hosts) <= 64:
        raise ValueError("Provide 1–64 approved hostnames")
    for host in hosts:
        if not HOST.fullmatch(host) or any(
            host == x or host.endswith("." + x) for x in EXCLUDED_DOMAINS
        ):
            raise ValueError("Unsupported public discovery hostname")
        checked_url("https://" + host + "/", [host])
    return words, hosts


def _queries(words, hosts, budget):
    # First cover each approved source; use remaining slots for narrower purchasing intents.
    alternatives = " OR ".join('"' + word + '"' for word in words)
    planned = []
    for intent in ("", "采购意向", "招标公告", "项目建设", "采购需求", "采购公告"):
        for host in hosts:
            planned.append(
                (
                    host,
                    " ".join(
                        x
                        for x in (f"site:{host}", "(" + alternatives + ")", intent)
                        if x
                    ),
                )
            )
            if len(planned) >= budget:
                return planned
    return planned


async def _provider_hits(client, provider, query, timeout):
    name, endpoint, parser = provider
    params = {"q": query}
    if name == "Bing RSS":
        params.update(format="rss", setlang="zh-Hans")
    async with client.stream(
        "GET", endpoint, params=params, timeout=timeout, follow_redirects=False
    ) as response:
        response.raise_for_status()
        data = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=65536):
            if len(data) + len(chunk) > MAX_BYTES:
                raise SearchResponseError("response_too_large")
            data.extend(chunk)
    if parser is None:
        feed = ET.fromstring(data)
        channel = feed.find("channel")
        if feed.tag != "rss" or channel is None:
            raise SearchResponseError("unexpected_result_format")
        return [
            SearchHit(
                item.findtext("title") or "",
                item.findtext("link") or "",
                item.findtext("description") or "",
                query,
            )
            for item in channel.findall("item")
        ]
    body = data.decode(response.encoding or "utf-8", errors="replace")
    page = parser()
    page.begin_query(query)
    page.feed(body)
    page.close()
    if not page.results and not re.search(
        r"no results found|没有找到相关|未找到相关|没有找到与", body, re.IGNORECASE
    ):
        raise SearchResponseError("unrecognized_results_page")
    return page.results


def _result(hit, host, query, provider):
    if not hit.title or not hit.url:
        return None
    try:
        url = checked_url(hit.url, [host])
    except HTTPException:
        return None
    return {
        "url": url,
        "title": hit.title.strip()[:500],
        "snippet": hit.snippet.strip()[:2000],
        "query": query,
        "provider": provider,
        "domain": host,
    }


def _unique_url(url):
    parts = urlsplit(url)
    port = parts.port
    netloc = (parts.hostname or "").lower().rstrip(".")
    if port and port != (443 if parts.scheme == "https" else 80):
        netloc += ":" + str(port)
    return parts._replace(netloc=netloc, fragment="").geturl()


async def _search_one(client, host, query, limit, deadline):
    loop = asyncio.get_running_loop()
    started = loop.time()
    attempts = []
    hits = {}
    for index, provider in enumerate(PROVIDERS):
        remaining = deadline - loop.time()
        if remaining <= 0:
            break
        # Keep time available for an alternative index if the first is unavailable.
        timeout = remaining if index == len(PROVIDERS) - 1 else remaining * 0.55
        try:
            async with asyncio.timeout(timeout):
                raw = await _provider_hits(client, provider, query, timeout)
            for item in raw:
                row = _result(item, host, query, provider[0])
                if row:
                    hits.setdefault(_unique_url(row["url"]), row)
                if len(hits) >= limit:
                    break
            attempts.append(
                {"provider": provider[0], "status": "ok", "returned": len(raw)}
            )
            if hits:
                break
        except (httpx.TimeoutException, TimeoutError):
            attempts.append({"provider": provider[0], "status": "timeout"})
        except httpx.HTTPStatusError as exc:
            attempts.append(
                {
                    "provider": provider[0],
                    "status": "failed",
                    "http_status": exc.response.status_code,
                }
            )
        except (
            httpx.RequestError,
            SearchResponseError,
            ET.ParseError,
            UnicodeError,
            LookupError,
        ) as exc:
            code = (
                str(exc) if isinstance(exc, SearchResponseError) else type(exc).__name__
            )
            attempts.append(
                {"provider": provider[0], "status": "failed", "error": code}
            )

    states = {a["status"] for a in attempts}
    if hits:
        status = "ok"
    elif states == {"ok"} and len(attempts) == len(PROVIDERS):
        status = "no_results"
    elif "ok" in states:
        status = "partial"
    elif not states or states == {"timeout"}:
        status = "timeout"
    else:
        status = "failed"
    return {
        "query": query,
        "domain": host,
        "status": status,
        "count": len(hits),
        "elapsed_ms": round((loop.time() - started) * 1000),
        "attempts": attempts,
    }, hits


async def _discover(plan, hosts, per_query, timeout):
    deadline = asyncio.get_running_loop().time() + timeout
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; Anti-FOMO public search)",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
    }
    async with httpx.AsyncClient(
        headers=headers, limits=httpx.Limits(max_connections=4)
    ) as client:
        batches = await asyncio.gather(
            *(
                _search_one(client, host, query, per_query, deadline)
                for host, query in plan
            )
        )
    hits = {}
    receipts = []
    for receipt, batch in batches:
        receipts.append(receipt)
        for key, item in batch.items():
            saved = hits.setdefault(key, {**item, "provenance": []})
            saved["provenance"].append(
                {"query": item["query"], "provider": item["provider"]}
            )
    searched = {host for host, _ in plan}
    return {
        "queries": receipts,
        "hits": list(hits.values()),
        "skipped_domains": [h for h in hosts if h not in searched],
    }


def discover(
    *,
    terms: list[str],
    domains: list[str],
    max_queries: int = 4,
    per_query: int = 6,
    timeout_seconds: int = 8,
):
    """For synchronous worker use. timeout_seconds is the shared wall-clock search budget."""
    if (
        not 1 <= max_queries <= 12
        or not 1 <= per_query <= 30
        or not 0 < timeout_seconds <= 60
    ):
        raise ValueError("Discovery budget out of range")
    words, hosts = _inputs(terms, domains)
    return asyncio.run(
        _discover(
            _queries(words, hosts, max_queries), hosts, per_query, timeout_seconds
        )
    )
