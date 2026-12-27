"""Ensure Chinese commercial constraints keep both their direction and equality."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from app.services import commercial_v4_filters as filters
from app.services import commercial_v4_retrieval as search
from test_commercial_v4_retrieval import _snapshot

NOW = datetime(2026, 12, 31, 17, tzinfo=UTC)


def parse(q, zone="Asia/Shanghai"):
    return filters.parse(q, NOW, zone)


@pytest.mark.parametrize(
    ("phrase", "kind", "exact", "lower", "upper"),
    [
        ("不得超过100元", "at_most", "100元", "99.99元", "100.01元"),
        ("不得低于100万元", "at_least", "100万元", "999999.99元", "1000000.01元"),
        ("不应大于 20 美元", "at_most", "20 USD", "USD 19.99", "USD 20.01"),
        ("不能 小于人民币 50 万元", "at_least", "50万元", "49.99万元", "50.01万元"),
        ("不可高于 CNY 10", "at_most", "10元", "9元", "11元"),
        ("不应当少于 100 欧元", "at_least", "100 EUR", "99 EUR", "101 EUR"),
        ("不允许超过 10 英镑", "at_most", "10 GBP", "9 GBP", "11 GBP"),
        ("不大于5万元", "at_most", "5万元", "1万元", "6万元"),
        ("不小于8万元", "at_least", "8万元", "7万元", "9万元"),
        ("不得晚于2027-02-01", "through", "2027-02-01", "2027-01-31", "2027-02-02"),
        ("不能早于 2027年2月1日", "since", "2027-02-01", "2027-01-31", "2027-02-02"),
        ("不应 迟于2027/02/01", "through", "2027-02-01", "2027-01-31", "2027-02-02"),
    ],
)
def test_inclusive_range_accepts_equality_and_correct_side(
    phrase, kind, exact, lower, upper
):
    result = parse("培训 " + phrase)
    assert not result.issue and kind in result.limits and result.terms == "培训"
    assert filters.allowed(exact, result.limits)
    assert filters.allowed(lower, result.limits) == (kind in {"at_most", "through"})
    assert filters.allowed(upper, result.limits) == (kind in {"at_least", "since"})
    assert result.facets[0]["without"] == "培训"
    assert not filters.allowed(phrase, result.limits)


@pytest.mark.parametrize(
    "query",
    [
        "禁止超过100元",
        "请勿低于50万元",
        "不得擅自高于100元",
        "不建议少于10万元",
        "并非不得超过100元",
        "不能不低于100元",
        "不允许再大于 40 元",
        "不宜晚于2027-02-01",
        "不可以再早于2027/01/20",
        "并非不晚于2027年1月5日",
        "禁止晚于2027-02-01",
        "不得在下月前",
        "not under USD 100",
        "must not be before 2027-02-01",
        "never after 2027-02-01",
        "not before next month",
        "不得 <= 20 元",
    ],
)
def test_unclear_negations_never_run_as_positive_constraints(query):
    result = parse(query)
    assert result.issue == "ambiguous_range"
    assert not filters.allowed("2027-01-12 8元", result.limits)


def test_combined_chinese_ranges_remove_one_facet_at_a_time():
    result = parse(
        "报价 不得低于100万元 且 不能超过100万元 且 不应早于2027-02-01 且 不得晚于2027-02-01"
    )
    assert result.terms == "报价" and len(result.facets) == 4
    assert filters.allowed("2027-02-01 100万元", result.limits)
    assert not filters.allowed("2027-02-01 99万元", result.limits)
    for facet in result.facets:
        left = parse(facet["without"])
        assert left.terms == "报价"
        assert left.limits == {
            k: v for k, v in result.limits.items() if k != facet["kind"]
        }


def test_strict_opposites_empty_ranges_natural_phrases_and_currency_repair():
    assert parse("不得超过100元且高于100元").issue == "empty_range"
    assert parse("不得晚于2027-02-01 且 晚于2027-02-01").issue == "empty_range"
    assert parse("不含税金额不得超过100元").limits == {
        "at_most": "100",
        "currency": "CNY",
    }
    assert parse("响应不得超过4小时").limits == {}
    assert parse("培训不能少于 10 人").limits == {}
    result = parse("培训 不得超过100", "Europe/London")
    assert result.issue == "currency_needed"
    query = next(f["query"] for f in result.fixes if f["code"] == "GBP")
    assert parse(query, "Europe/London").limits == {"at_most": "100", "currency": "GBP"}


def test_native_search_handles_chinese_before_or_after_amounts(monkeypatch):
    snapshot = _snapshot(
        "培训 100万元 2027-02-01", "培训 90万元 2027-02-01", "培训 100万元 2027-02-02"
    )
    snapshot["timezone"] = "Asia/Shanghai"
    cmd = SimpleNamespace(
        volume="vol",
        historical=None,
        filters=True,
        hybrid=False,
        expand=False,
        domain="",
        rerank=False,
        query="",
    )
    for cmd.query in (
        "培训 不得低于100万元 且 不得晚于2027-02-01",
        "培训 不得晚于2027-02-01 且 不得低于100万元",
    ):
        result = search.query(cmd, {}, snapshot, None, NOW)
        assert result["eligible"] == 1 and result["groups"][0]["top"] == ["0"]
    cmd.query = "培训 不建议晚于2027-02-01"
    cmd.hybrid = True
    monkeypatch.setattr(
        search,
        "_model",
        lambda: pytest.fail("unresolved ranges may not invoke a model"),
    )
    result = search.query(cmd, {}, snapshot, None, NOW)
    assert result["path"] == "clarify" and not result["groups"]
