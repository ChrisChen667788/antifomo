"""Isolated provider fixtures: the search adapter never connects to the public internet here."""

import asyncio
import time

import httpx
import pytest
from app.services import commercial_track_discovery as discovery
from app.services.research.web_search import SearchHit


def transport(monkeypatch, responder):
    client = httpx.AsyncClient
    monkeypatch.setattr(
        discovery.httpx,
        "AsyncClient",
        lambda **kwargs: client(**kwargs, transport=httpx.MockTransport(responder)),
    )


def rss(items):
    from xml.etree.ElementTree import Element, SubElement, tostring

    channel = Element("channel")
    root = Element("rss")
    root.append(channel)
    for name, url in items:
        item = SubElement(channel, "item")
        for field, value in [
            ("title", name),
            ("link", url),
            ("description", name + "公开采购"),
        ]:
            SubElement(item, field).text = value
    return httpx.Response(200, content=tostring(root, encoding="utf-8"))


def test_exact_host_query_budget_fallback_and_provenance(monkeypatch):
    calls = []

    def respond(request):
        calls.append(request.url)
        if request.url.host == "www.so.com":
            return httpx.Response(403)
        assert request.url.host == "www.bing.com"
        query = request.url.params["q"]
        assert '"人工智能" OR "AI平台"' in query
        host = query.split()[0].removeprefix("site:")
        return rss(
            [
                ("甲方软件招采", "https://" + host + "/news/1#anchor"),
                ("重复公告", "https://" + host.upper() + "/news/1"),
                ("其他网站", "https://other.example/news/2"),
                ("未公开的原文", "https://" + host + "/private?api_key=abc"),
            ]
        )

    transport(monkeypatch, respond)
    result = discovery.discover(
        terms=["人工智能", "AI平台"],
        domains=["one.example", "two.example", "three.example"],
        max_queries=2,
        per_query=3,
    )
    assert result["skipped_domains"] == ["three.example"]
    assert [q["status"] for q in result["queries"]] == ["ok", "ok"]
    assert {h["domain"] for h in result["hits"]} == {"one.example", "two.example"}
    assert len(result["hits"]) == 2 and len(calls) == 4
    assert all(
        h["provider"] == "Bing RSS" and h["url"].endswith("/news/1")
        for h in result["hits"]
    )
    assert all(q["attempts"][0]["http_status"] == 403 for q in result["queries"])
    assert all(h["snippet"] and h["query"] for h in result["hits"])


@pytest.mark.parametrize(
    ("partial", "expected"), [(True, "partial"), (False, "failed")]
)
def test_unreadable_provider_is_distinct_from_no_results(
    monkeypatch, partial, expected
):
    def respond(request):
        if request.url.host == "www.bing.com" and partial:
            return rss([])
        return httpx.Response(200, text="<html>请输入验证码以继续</html>")

    transport(monkeypatch, respond)
    result = discovery.discover(
        terms=["数字化"], domains=["demo.example"], max_queries=1
    )
    assert result["queries"][0]["status"] == expected
    assert result["hits"] == []


def test_all_empty_and_redirect_is_not_followed(monkeypatch):
    def empty(request):
        if request.url.host == "www.bing.com":
            return rss([])
        return httpx.Response(200, text="<html>No results found</html>")

    transport(monkeypatch, empty)
    result = discovery.discover(
        terms=["数字化"], domains=["demo.example"], max_queries=1
    )
    assert result["queries"][0]["status"] == "no_results"
    monkeypatch.undo()

    def redirected(request):
        assert request.url.host in {"www.so.com", "www.bing.com", "html.duckduckgo.com"}
        return httpx.Response(
            302, headers={"Location": "https://other.example/redirected"}
        )

    transport(monkeypatch, redirected)
    result = discovery.discover(
        terms=["数字化"], domains=["demo.example"], max_queries=1
    )
    assert all(q["http_status"] == 302 for q in result["queries"][0]["attempts"])


def test_deduplicates_across_queries_and_leaves_caller_scope(monkeypatch):
    async def search(client, provider, query, timeout):
        return [SearchHit("工业 AI 改造", "https://a.example/a?q=1", "一期采购", query)]

    monkeypatch.setattr(discovery, "_provider_hits", search)
    report = discovery.discover(terms=["AI"], domains=["a.example"], max_queries=3)
    assert len(report["queries"]) == 3 and len(report["hits"]) == 1
    assert all(q["count"] == 1 for q in report["queries"])
    assert [p["query"] for p in report["hits"][0]["provenance"]] == [
        q["query"] for q in report["queries"]
    ]


def test_shared_deadline_and_no_orphan_work(monkeypatch):
    active = set()

    async def slow(client, provider, query, timeout):
        key = query, provider[0]
        active.add(key)
        try:
            await asyncio.sleep(3)
        finally:
            active.remove(key)

    transport(monkeypatch, lambda request: httpx.Response(500))
    monkeypatch.setattr(discovery, "_provider_hits", slow)
    started = time.monotonic()
    result = discovery.discover(
        terms=["AI"],
        domains=["a.example", "b.example"],
        max_queries=2,
        timeout_seconds=0.2,
    )
    assert time.monotonic() - started < 1.5 and not active
    assert all(q["status"] == "timeout" for q in result["queries"])


@pytest.mark.parametrize(
    "host",
    ["mp.weixin.qq.com", "localhost", "127.0.0.1", "foo.wechat.com", "not.example/xxx"],
)
def test_rejects_unsupported_sources_before_a_request(monkeypatch, host):
    def no_request(request):
        pytest.fail("Unexpected provider request")

    transport(monkeypatch, no_request)
    with pytest.raises(ValueError):
        discovery.discover(terms=["工业AI"], domains=[host])


def test_provider_response_size_limit(monkeypatch):
    monkeypatch.setattr(discovery, "MAX_BYTES", 120)
    transport(monkeypatch, lambda request: httpx.Response(200, content=b"x" * 200))
    result = discovery.discover(terms=["AI"], domains=["good.example"], max_queries=1)
    assert result["queries"][0]["status"] == "failed"
    assert all(
        a["error"] == "response_too_large" for a in result["queries"][0]["attempts"]
    )


def test_real_html_result_parser_and_outbound_scope(monkeypatch):
    calls = []

    def pages(request):
        calls.append(request.url.host)
        if request.url.host != "html.duckduckgo.com":
            return httpx.Response(429)
        return httpx.Response(
            200,
            text='<a class="result__a" href="https://a.example/notice">数据采购公告</a>'
            '<a class="result__snippet">服务器采购需求</a>',
        )

    transport(monkeypatch, pages)
    run = discovery.discover(terms=["数据"], domains=["a.example"], max_queries=1)
    assert (
        run["hits"][0]["provider"] == "DuckDuckGo"
        and run["hits"][0]["url"] == "https://a.example/notice"
    )
    assert calls == ["www.so.com", "www.bing.com", "html.duckduckgo.com"]
