"""Synthetic transport. No external network in the release suite."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from app.services import commercial_ted_search as ted
from app.services import commercial_v3_radar_lease as leases
from pydantic import ValidationError
from test_r5_commercial_journey import team  # noqa: F401

REQUEST = {
    "action": "ted_search",
    "cpv": "72000000",
    "country": "FRA",
    "since": "2025-02-03",
    "until": "2025-02-07",
    "limit": 3,
    "confirmed": True,
}
ROW = {
    "form-type": "competition",
    "notice-title": {"eng": "Example", "fra": "Exemple"},
    "publication-number": "123-2025",
    "publication-date": "2025-02-06+01:00",
    "classification-cpv": ["72200000"],
    "buyer-country": ["FRA"],
    "links": {"html": {"ENG": "https://example.invalid"}},
}


def sample(*rows, timeout=False):
    return json.dumps(
        {"totalNoticeCount": 61, "notices": list(rows), "timedOut": timeout}
    ).encode()


def test_only_reviewable_official_notices():
    query = ted.Search(**REQUEST)
    mixed = {
        **ROW,
        "publication-number": "2-2025",
        "classification-cpv": ["99990000", "72000000"],
    }
    result = ted.replay(query, sample(ROW, mixed, ROW))
    assert result["truncated"] and result["excluded"] == 1 and result["retrieved"] == 3
    assert [x["match"] for x in result["items"]] == ["category", "mixed"]
    assert (
        result["items"][0]["original"]
        == "https://ted.europa.eu/en/notice/-/detail/123-2025"
    )
    assert "example.invalid" not in json.dumps(result)
    assert "72000000" in ted.payload(query)["query"] and ted.payload(query)["page"] == 1
    rejected = ted.replay(
        query,
        sample(
            {**ROW, "buyer-country": ["DEU"]},
            {**ROW, "publication-date": "2024-02-05"},
            {**ROW, "publication-number": "../../invalid"},
        ),
    )
    assert rejected["excluded"] == 3 and rejected["items"] == []
    for bad in [
        sample(ROW, timeout=True),
        sample(ROW, ROW, ROW, ROW),
        sample(),
        b"bad",
    ]:
        with pytest.raises(ValueError):
            ted.replay(query, bad)


@pytest.mark.parametrize(
    "invalid",
    [
        {"confirmed": False},
        {"confirmed": 1},
        {"cpv": "1 OR 2"},
        {"country": "FR' OR"},
        {"until": "2025-04-01"},
        {"limit": 21},
        {"url": "https://example.invalid"},
    ],
)
def test_search_filters_reject_unknown_fields(invalid):
    with pytest.raises(ValidationError):
        ted.Search(**{**REQUEST, **invalid})


def test_explicit_lookup_and_cooldown(team, monkeypatch):  # noqa: F811
    req, ids = team
    path = f"/api/commercial/spaces/{ids['space']}/tracks/followup/processes"
    calls = []

    def read(query):
        calls.append(query)
        return sample(ROW)

    monkeypatch.setattr(ted, "fetch", read)
    assert req("external", "POST", path, REQUEST).status_code in {403, 404}
    assert (
        req("editor", "POST", path, dict(REQUEST, confirmed=False)).status_code == 422
    )
    assert not calls
    response = req("editor", "POST", path, REQUEST)
    assert (
        response.status_code == 200 and "no-store" in response.headers["Cache-Control"]
    )
    assert response.json()["items"][0]["title"] == "Example"
    assert req("admin", "POST", path, REQUEST).status_code == 429
    assert calls == [ted.payload(ted.Search(**REQUEST))]


def test_provider_budget_isolated_after_429(team, monkeypatch):  # noqa: F811
    req, ids = team
    path = f"/api/commercial/spaces/{ids['space']}/tracks/followup/processes"
    calls = []

    def limited(query):
        calls.append(query)
        r = httpx.Response(
            429, request=httpx.Request("POST", ted.API), headers={"Retry-After": "300"}
        )
        r.raise_for_status()

    monkeypatch.setattr(ted, "fetch", limited)
    response = req("admin", "POST", path, REQUEST)
    assert (
        response.status_code == 429
        and response.json()["detail"]["code"] == "ted_limited"
    )
    second = req("editor", "POST", path, REQUEST)
    assert second.status_code == 429 and len(calls) == 1
    assert (
        datetime.fromisoformat(second.json()["detail"]["until"]) - datetime.now(UTC)
    ).total_seconds() > 200
    assert leases.PROVIDER != ted.PROVIDER


@pytest.mark.parametrize("page", [0, -1, 11, True, 1.0, "2", None])
def test_pages_are_strictly_bounded(page):
    with pytest.raises(ValidationError):
        ted.Search(**REQUEST, page=page)


def test_page_contract_and_duplicate_accounting():
    query = ted.Search(**REQUEST, page=2)
    criteria = ted.payload(query)
    assert criteria["paginationMode"] == "PAGE_NUMBER"
    assert criteria == {**ted.payload(ted.Search(**REQUEST)), "page": 2}
    result = ted.replay(query, sample(ROW, ROW, {**ROW, "form-type": "result"}))
    assert (
        result["page"],
        result["range_start"],
        result["range_end"],
        result["next_page"],
    ) == (2, 4, 6, 3)
    assert (result["duplicates"], result["invalid"], result["excluded"]) == (1, 1, 2)
    assert result["items"][0]["number"] == ROW["publication-number"]
    assert result["filters"] == {
        k: v for k, v in REQUEST.items() if k not in {"confirmed", "action"}
    }


def test_short_page_never_skips_missing_records():
    result = ted.replay(ted.Search(**REQUEST), sample(ROW))
    assert result["short_page"] and result["truncated"] and result["next_page"] is None
    result = ted.replay(ted.Search(**REQUEST, page=10), sample(ROW, ROW, ROW))
    assert result["page_cap"] == 10 and result["next_page"] is None
    assert (
        result["truncated"] and not result["short_page"] and result["range_end"] == 30
    )


@pytest.mark.parametrize(
    "page,total,rows,start,end",
    [(1, 0, [], 0, 0), (2, 4, [ROW], 4, 4), (2, 6, [ROW] * 3, 4, 6)],
)
def test_exact_last_page(page, total, rows, start, end):
    raw = json.dumps(
        {"totalNoticeCount": total, "timedOut": False, "notices": rows}
    ).encode()
    result = ted.replay(ted.Search(**REQUEST, page=page), raw)
    assert not result["truncated"] and result["next_page"] is None
    assert not result["short_page"] and (
        result["range_start"],
        result["range_end"],
    ) == (start, end)


@pytest.mark.parametrize("rows", [[], [ROW, ROW]])
def test_outdated_page_rejects_invalid_offsets(rows):
    raw = json.dumps(
        {"totalNoticeCount": 4, "timedOut": False, "notices": rows}
    ).encode()
    with pytest.raises(ted.PageChanged):
        ted.replay(ted.Search(**REQUEST, page=2), raw)


@pytest.mark.parametrize(
    "reason,status,code",
    [
        ("stale", 409, "ted_page_changed"),
        ("partial", 502, "ted_unavailable"),
        ("busy", 429, "ted_limited"),
    ],
)
def test_page_error_is_not_empty_result(team, monkeypatch, reason, status, code):  # noqa: F811
    req, ids = team
    path = f"/api/commercial/spaces/{ids['space']}/tracks/followup/processes"

    def fail(criteria):
        assert criteria["page"] == 2
        if reason == "busy":
            httpx.Response(
                503,
                request=httpx.Request("POST", ted.API),
                headers={"Retry-After": "240"},
            ).raise_for_status()
        return sample(timeout=reason == "partial")

    monkeypatch.setattr(ted, "fetch", fail)
    response = req("editor", "POST", path, dict(REQUEST, page=2))
    assert response.status_code == status
    assert response.json()["detail"]["code"] == code
    if reason == "busy":
        assert datetime.fromisoformat(
            response.json()["detail"]["until"]
        ) > datetime.now(UTC)
