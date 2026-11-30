from types import SimpleNamespace

from app.services import commercial_intelligence as intel
from app.services.commercial_track_scan import scan


def test_two_4266_byte_pages_progress_under_5290_byte_cap_with_two_items(monkeypatch):
    entry, a, b = (f"https://example.org/{name}" for name in ("list", "A", "B"))
    cfg = {
        "entry_url": entry,
        "parser_key": "rss",
        "approved_domains": ["example.org"],
        "max_items": 2,
        "max_pages": 1,
        "max_bytes": 5290,
    }
    monkeypatch.setattr(intel, "_source_from_ctx", lambda ctx, req: (cfg, []))
    prefix = "<html><article>Official purchasing notice for the next engineering project."
    detail = prefix + "x" * (4266 - len(prefix) - len("</article></html>")) + "</article></html>"
    listing = (
        "<rss><channel>" + "".join(f"<item><link>{url}</link></item>" for url in (a, b)) + "</channel></rss>"
    )
    requests = []

    def transport(url, config, remaining):
        body = listing if url == entry else detail
        size = len(body.encode())
        requests.append((url, remaining))
        return (
            {"error": "source_byte_budget_exceeded"}
            if size > remaining
            else {"url": url, "body": body, "bytes": size}
        )

    ctx = SimpleNamespace(call_tool=lambda name, **kwargs: kwargs["call"]())

    def window(cursor):
        return scan(ctx, {"request": {"track_cursor": cursor}}, transport)

    first = window(None)
    assert [doc["url"] for doc in first["documents"]] == [a]
    assert first["cursor"]["pending"] == [[b, "detail"]]
    assert first["cursor"]["overlap"] == a and first["cursor"]["overlap_bytes"] == 4266
    assert not first["review"] and first["status"] == "success"
    requests.clear()
    second = window(first["cursor"])
    assert [doc["url"] for doc in second["documents"]] == [b]
    assert not second["review"] and second["cursor"] is None
    assert requests == [(b, 5290)]
    # A persisted pre-upgrade cursor has no size hint. Skip the optional replay until its size is available.
    requests.clear()
    legacy = {"pending": [[b, "detail"]], "overlap": a}
    recovered = window(legacy)
    assert [doc["url"] for doc in recovered["documents"]] == [b]
    assert recovered["status"] == "success" and not recovered["review"] and recovered["cursor"] is None
    assert requests == [(b, 5290)]

    # A larger budget can still capture a revision from yesterday's overlap, after new work.
    cfg["max_bytes"] = 9000
    requests.clear()
    wider = window(first["cursor"])
    assert [doc["url"] for doc in wider["documents"]] == [b, a]
    assert requests == [(b, 9000), (a, 4734)]


def test_detail_over_full_window_goes_to_review_and_releases_following_page(monkeypatch):
    entry, oversized, normal = [f"https://example.org/{name}" for name in ("rss", "large", "notice")]
    config = dict(entry_url=entry, parser_key="rss", approved_domains=["example.org"],
                  max_items=3, max_pages=1, max_bytes=1200)
    monkeypatch.setattr(intel, "_source_from_ctx", lambda *_: (config, []))
    ctx = SimpleNamespace(call_tool=lambda name, **kwargs: kwargs["call"]())
    pending = {"pending": [[oversized, "detail"], [normal, "detail"]]}
    body = "<html><article>A public engineering procurement notice with installation requirements.</article></html>"

    # A transport may reject on size before reading the body, or discover the limit after reading it.
    for charged in (0, 1200):
        fetched = []

        def transport(url, _cfg, remaining):
            fetched.append(url)
            if url == oversized:
                assert remaining == config["max_bytes"]
                return {"error": "source_byte_budget_exceeded", "bytes": charged}
            assert url == normal
            return {"url": url, "body": body, "bytes": len(body.encode())}

        result = scan(ctx, {"request": {"track_cursor": pending}}, transport)
        assert [(item["url"], item["error_code"]) for item in result["review"]] == [
            (oversized, "source_byte_budget_exceeded")
        ]
        assert result["status"] == "partial"
        if charged:
            assert result["documents"] == []
            assert result["cursor"]["pending"] == [[normal, "detail"]]
            result = scan(ctx, {"request": {"track_cursor": result["cursor"]}}, transport)
            assert result["review"] == []
        assert [doc["url"] for doc in result["documents"]] == [normal]
        assert fetched == [oversized, normal] and result["cursor"] is None


def test_rss_skips_denied_links_and_cleans_unread_entries_of_old_cursors(monkeypatch):
    entry = "https://example.org/allowed/feed"
    good = [f"https://example.org/allowed/notice-{i}" for i in range(3)]
    denied = [
        "https://other.example.org/foreign-marker",
        "https://example.org/private/column-marker",
        "https://example.org/allowed/private?token=sensitive-marker",
    ]
    cfg = dict(entry_url=entry, parser_key="rss", approved_domains=["example.org"], path_prefixes=["/allowed"],
               max_items=1, max_pages=1, max_bytes=8192)
    monkeypatch.setattr(intel, "_source_from_ctx", lambda *_: (cfg, []))
    listing = "<rss><channel>" + "".join(f"<item><link>{u}</link></item>" for u in denied + good) + "</channel></rss>"
    fetched = []

    def transport(url, config, remaining):
        assert url in [entry, *good]
        fetched.append(url)
        body = listing if url == entry else "<article>Current public procurement notice for an equipment upgrade.</article>"
        return {"url": url, "body": body, "bytes": len(body.encode())}

    ctx = SimpleNamespace(call_tool=lambda name, **kwargs: kwargs["call"]())
    def window(cursor):
        result = scan(ctx, {"request": {"track_cursor": cursor}}, transport)
        assert all(url not in str(result) for url in denied)
        assert not result["review"] and result["status"] == "success"
        return result

    first = window(None)
    assert first["cursor"]["pending"] == [[url, "detail"] for url in good[1:]]
    old = dict(first["cursor"], visited_pages=[entry, denied[1]], overlap=denied[2], overlap_bytes=8)
    old["pending"] = [[denied[0], "detail"], *old["pending"], [denied[2], "detail"]]
    second = window(old)
    assert [doc["url"] for doc in second["documents"]] == [good[1]]
    assert second["cursor"]["pending"] == [[good[2], "detail"]]
    assert window(second["cursor"])["cursor"] is None
    assert fetched == [entry, *good]
