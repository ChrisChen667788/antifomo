"""Tariff normalization with exact cents and explicit time coverage."""

import pytest
from enterprise_balance import _normalized
from enterprise_quantity import Unresolved
from enterprise_tariff_units import normalize_tariffs


def norm(text):
    return normalize_tariffs(_normalized(text).replace(" ", ""))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("三元七角九分", "3.79元"),
        ("每笔四毛五分", "每笔0.45元"),
        ("每条两分钱", "每条0.02元"),
        ("每次三分", "每次0.03元"),
        ("每条一元零五分", "每条1.05元"),
        ("9块2角", "9.2元"),
        ("每小时4角，每分钟5厘", "每小时0.4元,每分钟5厘"),
    ],
)
def test_coins(text, expected):
    assert norm(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "打分是五分,实际做了五分钟",
        "三角形和三角函数",
        "开销占成本的三分之一",
        "前3天装设备,之后再联调",
        "半年前支付过一次,现在每月200元",
        "工期半年,实付2400元",
        "预算2万元,实付20000元",
    ],
)
def test_unrelated_expressions_are_unchanged(text):
    assert norm(text) == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("前2小时每小时12元,超出部分每小时8元,实耗5小时", "48元"),
        ("前5小时每小时12元,超出每小时8元,实耗2小时", "24元"),
        ("实际用30分钟,首半小时每小时10元,续时每小时8元", "5元"),
        ("前2小时每小时12元,超出部分每小时8元,实耗2小时", "24元"),
        ("实付4小时,首60分钟每分钟一角,超出部分每小时5元", "21元"),
        ("前3万条每条五分钱,超过部分每条二分钱,实际4万条", "1700元"),
        ("前一万分钟每分钟两角,超出部分每分钟五分,实际一万二千分钟", "2100元"),
        ("首3小时共计20元,之后每小时3元,实耗5小时", "26元"),
        ("前1000次5元/次,余下部分每100次8元,结清1200次", "5016元"),
    ],
)
def test_limit_and_marginal_rate(text, expected):
    result = norm(text)
    assert expected in result
    assert normalize_tariffs(result) == result


@pytest.mark.parametrize(
    "text",
    [
        "前2小时每小时8元,超出部分每条2元,实际3小时",
        "前2小时每小时8元,超出部分每小时2元,实际3天",
        "前2小时每小时8元,超出部分费率待定,实际3小时",
        "前2小时每小时8元,超出部分每0小时2元,实际3小时",
        "前2小时每小时8元,超出部分每小时2元",
        "首3小时共计20元,之后每小时3元,实耗2小时",
        "每条1美元五角",
    ],
)
def test_incompatible_or_incomplete_rates(text):
    with pytest.raises(Unresolved, match="^unit$"):
        norm(text)


def test_halves_are_not_charged_again_for_annual_total():
    text = norm("年度预算1600元,上半年每月付100元,下半年每月付150元,十二个月都已结清")
    assert text.count("6个月每月") == 2 and "十二个月" not in text
    assert normalize_tariffs(text) == text
    assert norm("半年预算400元,每月实付60元,另付40元").count("6个月") == 1
    assert norm("这半年每月实付100元,累计6个月").count("6个月") == 1


@pytest.mark.parametrize(
    "text",
    [
        "上半年每月300元,下半年每月400元,十一个月已结清",
        "全年预算20万,上半年每月实付3万",
        "半年每月500元,实际只结了4个月",
    ],
)
def test_conflicting_periods(text):
    with pytest.raises(Unresolved, match="^period$"):
        norm(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("预算45元,前5小时每小时7元,超出部分每小时2元,实际10小时已结清", "equal"),
        (
            "预算44.99元,前5小时每小时7元,超出部分每小时2元,实际10小时已结清",
            "different",
        ),
        ("预算1800元,上半年每月实付100元,下半年每月实付200元,12个月都已结清", "equal"),
        ("半年预算620元,每月实付100元,另按每天10元实付3天,费用已结清", "different"),
        ("预算31元,实际100条每条三角一分,已结清", "equal"),
        ("预算45元,前5小时每小时7元,超出部分每小时2元,实际10天已结清", "ambiguous"),
    ],
)
def test_quantity_journal_receives_normalized_units(text, expected):
    from enterprise_quantity_flow import resolve

    answer, _ = resolve(text)
    assert answer["status"] == expected
