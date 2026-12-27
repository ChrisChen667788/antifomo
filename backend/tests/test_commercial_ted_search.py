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
