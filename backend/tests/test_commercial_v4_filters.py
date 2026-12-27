"""Local document search. Currency, date and visibility boundaries."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from app.services import commercial_v4_filters as filters
from app.services import commercial_v4_retrieval as search
from test_commercial_v4_retrieval import _snapshot

NOW = datetime(2026, 12, 31, 17, tzinfo=UTC)


def read(text, zone="Asia/Shanghai"):
    return filters.parse(text, NOW, zone)


@pytest.mark.parametrize(
    ("query", "issue"),
    [
        ("under USD 20 GBP", "mixed_currency"),
        ("under 100 USD and above 20 GBP", "mixed_currency"),
        ("under AUD 100", "unknown_currency"),
        ("under QAR 100", "unknown_currency"),
        ("under $100", "unknown_currency"),
        ("under 1,22 USD", "invalid_amount"),
        ("under 1.2345678 USD", "invalid_amount"),
        ("under 123456789012345 USD", "invalid_amount"),
        ("under -100", "invalid_amount"),
        ("under 100-200 USD", "ambiguous_range"),
        ("under 10k USD", "ambiguous_range"),
        ("under USD 1 million", "ambiguous_range"),
        ("before 2026-02-30", "invalid_date"),
        ("before 05/06/2026", "invalid_date"),
        ("before 2026-02-01T23:00Z", "invalid_date"),
        ("after 2026-02/01", "invalid_date"),
        ("early before 2026-01-01 after 2026-01-01", "empty_range"),
        ("under 100 USD and at least 100 USD", "empty_range"),
        ("under USD 100 or above USD 90", "ambiguous_range"),
        ("under 100 under 500", "ambiguous_range"),
    ],
)
def test_ambiguous_constraints_stop_before_matching(query, issue):
    result = read(query)
    assert result.issue == issue
    assert not filters.allowed("USD 1", result.limits)


@pytest.mark.parametrize(
    "candidate",
    [
        "USD 100",
        "USD 20 GBP",
        "GBP 20",
        "100",
        "USD 10 and USD 50",
        "USD 20-80",
        "50-60 USD",
        "USD 2,2",
        "USD 10k",
        "-$50",
        "USD 20 EUR",
        "USD 20 and AUD 30",
    ],
)
def test_never_pick_convenient_amount(candidate):
    assert not filters.allowed(candidate, read("under USD 100").limits)


@pytest.mark.parametrize(
    "candidate",
    [
        "2027-02-01",
        "2027-01-40",
        "2027-01-20 or 2027-02-20",
        "2027-01-20 or 01/02/2027",
        "2027/01-30",
        "2027年2月30日",
        "2027-01-001",
    ],
)
def test_ambiguous_or_invalid_dates(candidate):
    assert not filters.allowed(candidate, read("下月前").limits)


@pytest.mark.parametrize(
    ("query", "candidate", "currency"),
    [
        ("under 100,000", "99，999.25 元", "CNY"),
        (">= 1.5亿人民币", "150,000,000 元", "CNY"),
        ("at least £100", "100英镑", "GBP"),
        ("不高于 5万欧元", "€50,000", "EUR"),
        ("at most US$100", "USD 100.000000", "USD"),
        ("低于S$ 2,001", "2,000新加坡元", "SGD"),
        ("不低于100美元", "2026-10-20 USD 100", "USD"),
    ],
)
def test_single_currency(query, candidate, currency):
    result = read(query)
    assert result.limits["currency"] == currency
    assert filters.allowed(candidate, result.limits)


def test_dates_and_amount_bounds_and_single_removal():
    result = read(
        "Training and at least USD 20 and under 50 USD and after 2026-09-01 and on or before 2026/10/01"
    )
    assert result.terms == "Training" and len(result.facets) == 4
    for facet in result.facets:
        reduced = read(facet["without"])
        assert reduced.terms == "Training"
        assert reduced.limits == {
            k: v for k, v in result.limits.items() if k != facet["kind"]
        }
    assert filters.allowed("2026年10月1日 USD 20", result.limits)
    assert not filters.allowed("2026-09-01 40 USD", result.limits)
    assert not filters.allowed("2026-10-01 USD 50", result.limits)
    assert read("before next month", "Europe/London").limits == {"before": "2027-01-01"}
    assert read("下月前").limits == {"before": "2027-02-01"}
    assert not read("response under 4 hours").limits
    assert not read("超过50页").limits


def test_local_scope_and_interactive_repair(monkeypatch):
    snapshot = _snapshot("Training USD 100", "Training GBP 20", "Delivery GBP 50")
    snapshot["timezone"] = "Europe/London"
    cmd = SimpleNamespace(
        volume="vol",
        historical=None,
        filters=True,
        hybrid=True,
        expand=False,
        domain="",
        rerank=False,
        query="Training under 100",
    )
    monkeypatch.setattr(
        search, "_model", lambda: pytest.fail("no model on ambiguous input")
    )

    def run():
        return search.query(cmd, {}, snapshot, None, NOW)

    issue = run()
    assert issue["issue"] == "currency_needed" and issue["groups"] == []
    cmd.query = next(item["query"] for item in issue["fixes"] if item["code"] == "GBP")
    cmd.hybrid = False
    reply = run()
    assert reply["eligible"] == 2 and reply["accessible"] == 3
    assert reply["groups"][0]["top"] == ["1"]
    cmd.query = reply["facets"][0]["without"]
    assert len(run()["groups"][0]["top"]) == 2
    cmd.volume = "other"
    assert run()["accessible"] == 0
    cmd.query = "Training under GBP 20"
    cmd.filters = False
    assert run()["facets"] == []


@pytest.mark.parametrize(
    "query",
    [
        "Training between USD 100 and USD 300",
        "预算 100-200 万元",
        "under USD 1 000",
        "under USD 10 GBP 5",
        "少于约3万",
        "under around 2,000 USD",
        "not under USD 100",
        "under USD 100+",
        "Delivery USD 40 to 90",
    ],
)
def test_require_explicit_operators_for_ambiguous_bounds(query):
    assert read(query).issue in {"mixed_currency", "ambiguous_range"}


@pytest.mark.parametrize(
    "candidate",
    [
        "USD 20 million",
        "USD 20-50",
        "about 25 USD",
        "约20美元",
        "20美元起",
        "20至80美元",
        "USD 20+",
        "USD 20 GBP 60",
        "USD 20 USD GBP",
        "USD 20以上",
    ],
)
def test_reject_approximate_prices(candidate):
    assert not filters.allowed(candidate, read("under 100 USD").limits)


@pytest.mark.parametrize(
    "candidate",
    ["2027-01-20T23:00:00-08:00", "2027年1月10日至18日", "around 2027-01-15"],
)
def test_reject_partial_ranges_and_unconverted_timestamps(candidate):
    assert not filters.allowed(candidate, read("下月前").limits)


def test_negated_bounds_and_chinese_example():
    limits = read("Training not less than 10 USD not after 2027-01-01").limits
    assert limits == {"at_least": "10", "currency": "USD", "through": "2027-01-01"}
    example = read("培训 不低于1000美元 且 低于2000美元 截至2027-06-30")
    assert example.terms == "培训"
    assert filters.allowed("培训 1,500美元 2027年6月30日", example.limits)
    assert not filters.allowed("培训 1,500美元 2027年7月1日", example.limits)


def test_source_bounds_are_not_exact_values_and_contract_is_not_an_approximation():
    amount = read("under 100 USD").limits
    assert not filters.allowed("over USD 60", amount)
    assert not filters.allowed("不少于60美元", amount)
    assert filters.allowed("合约 60 美元", amount)
    assert not filters.allowed("after 2026-01-01", read("before 2027-01-01").limits)
    assert read("under 100 QAR").issue == "unknown_currency"


def test_local_line_filtering_batch_preserves_source_order():
    limits = read(
        "Training at least USD 1,000 and under USD 2,000 on or before 2027-06-30",
        "Asia/Singapore",
    ).limits
    cases = [
        "Training USD 1,500 due 2027-06-30",
        "Training EUR 1,500 due 2027-06-30",
        "Training USD 2,000 due 2027-06-30",
        "Training USD 1,999.99 due 2027-07-01",
    ] * 300
    assert [i for i, line in enumerate(cases) if filters.allowed(line, limits)] == list(
        range(0, 1200, 4)
    )
