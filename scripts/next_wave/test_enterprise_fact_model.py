import json
from collections import Counter

import pytest

import enterprise_reconciliation as calc
from enterprise_fact_model import CAL, TRAIN, fit, predict
from enterprise_finder import search


def test_disjoint_calibration_support():
    seen = set("|".join(TRAIN.values()).split("|"))
    test = "|".join(CAL.values()).split("|")
    assert not seen.intersection(test)
    assert max(Counter(test).values()) == 1
    low, high = fit()[1]
    assert sum(x[0] for x in (low, high)) == len(test)
    assert low[2] < high[2] < 1 and high[0] >= 20
    assert not predict("一二三").admit


@pytest.mark.parametrize(
    "q",
    [
        "合同应收3万元，资金已经回笼30000元，还差多少？",
        "本月应收2100元，已回笼2100元，差多少？",
    ],
)
def test_assisted_calculation_and_ablation(monkeypatch, q):
    result = search({"_generation": 20}, q, "销售")
    assert result.get("role_assisted")
    assert result["comparison"]["status"] == "equal"
    assert q not in json.dumps(result, ensure_ascii=False)
    assert "stable" not in result["routes"]
    monkeypatch.setattr(calc, "assist", lambda x: x)
    assert calc.compare(q).status != "equal"


@pytest.mark.parametrize(
    "q",
    [
        "合同应收2万元，预计资金回笼2万元，还差多少？",
        "甲项目应收2万元，乙项目已回笼2万元，持平吗？",
        "合同应收2万元，尚未回笼2万元，持平吗？",
        "合同约定交付12台，计划下周送达12台，能交齐吗？",
        "应收100元，还未收款，假如已到账100元，是否持平？",
        "应收100元，客户承诺下周到账100元，齐了吗？",
        "应收100元，其他项目已到账100元，这笔应收是否收齐？",
        "应收100元，客户已汇来100美元，这笔是否收齐？",
    ],
)
def test_model_cannot_override_safety(q):
    assert search({"_generation": 20}, q, "销售")["comparison"]["status"] != "equal"


@pytest.mark.parametrize(
    "q,target,actual",
    [
        (
            "项目合同金额100000元，本期回款目标70000元，到账70000元，回款是否达标？",
            70000,
            70000,
        ),
        ("本月服务目标100次，共做了70次，其中线上30次，现场40次，达标了吗？", 100, 70),
        ("仓库原有100台，出库20台，退库5台，月底实盘85台，账实相符吗？", 85, 85),
        ("季度目标巡检12次，1月4次，2月4次，3月4次，是否达标？", 12, 12),
        ("计划巡检20次，做了10次，另外10次安排在下个月，已达标吗？", 20, 10),
        ("原订单20台，签收18台，另有2台是样品不计，差多少？", 20, 18),
        ("订单金额12000元，应交10件，已交9件，还差几件能交齐？", 10, 9),
    ],
)
def test_scope_against_derived_numbers(q, target, actual):
    x = calc.compare(q)
    assert (x.target, x.actual) == (target, actual), x
