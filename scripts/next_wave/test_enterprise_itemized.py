"""Synthetic arithmetic examples with counterexamples for every itemized dimension."""

import pytest
from enterprise_balance import analyze
from enterprise_itemized import resolve
from enterprise_quantities import refine


def status(text):
    prior = refine(text, analyze(text))
    old = prior.copy()
    result = resolve(text, prior)
    assert prior == old and set(result) == {"status", "basis"}
    assert not any(c.isdigit() for c in result["basis"])
    return result["status"]


@pytest.mark.parametrize(
    "text",
    [
        "季度支出预算2.3万元，实际花了1.1万，另付9000元，再付3000元",
        "预算3万，账单分别为1.2万元、8000元和10000元",
        "一年预算2.4万元，四个季度各扣0.6万元",
        "预算100元，实付120元，已收到20元退款",
        "预算2000元，先付2200元，退款200元已到账",
        "预算700，花500元，支出300元，收到100元退款",
        "原定10工时，实际写了3小时15分，又用了6小时45分",
        "计划四个半工时，做了1小时30分钟，另用了180分钟",
        "计划12人时，三个人各干了3小时，最后又记了三小时",
        "排了14人天，验收用了8人日，收尾用了6人天",
        "原计划两人各做三天，最后三人各干了二天",
        "原排10小时，甲乙两个人上午一起做了3小时，下午又一起做了2小时",
        "每天按7小时计，计划3人天。三个人各干了4、7、10小时",
        "计划6人日，甲和乙分别用了2天和4天",
        "计划20人日，第一组用了计划的一半，其他组分别用了4人日和6人日",
        "预算360元，实际发了1.2万条，每条结算3分钱",
        "每次预留半小时，计划10次，实际用了300分钟",
        "按每张15分钟排了20张，前10张用了3小时，后10张各12分钟",
    ],
)
def test_reconciled_totals(text):
    assert status(text) == "equal"


@pytest.mark.parametrize(
    "text",
    [
        "预算1万，实付了10000元，后面又扣了200元",
        "计划10人日，实际先用了10人天，后面又用了4人日",
        "计划8小时，实际两人各干4小时，临时又做了半小时",
        "预算2000元，先付2200元，退款199.99元已到账",
        "预算1000元，三笔付款分别是500元、200元和300.01元",
        "排了3人天，两个人各做了两天",
        "计划一百元，实际发了三千条，每条结算四分钱",
    ],
)
def test_itemized_difference_beats_first_payment(text):
    assert status(text) == "different"


@pytest.mark.parametrize(
    "text",
    [
        "预算1000元，实付1000元，另有支出",
        "预算100，实际花了100，保险费另计",
        "预算2000元，先付2200元，退款200元待到账",
        "预算100元，实付120元，退款20元还没到账",
        "预算100元，实付120元，申请退回20元",
        "计划2人天，实际两人各做8小时",
        "预算三万元，实际先付一万美元，另付二万元",
        "预算10万元，实付5万，另付5万美元",
        "计划10个小时，实际做了5人天和5小时",
        "预算1万，实付5千，预计下月再付5千",
        "计划销售额15万，甲方回款10万，乙方回款5万",
        "计划合计15人日，工时还没录完，周报能写预算执行率百分之百吗",
        "预算360元，实际发了1.2万条，每件结算3分钱",
        "计划投入10人日，实付金额有三笔，算起来正好10元",
    ],
)
def test_do_not_infer_missing_units_or_final_settlement(text):
    assert status(text) != "equal"


def test_decimal_currency_never_uses_float_tolerance():
    for delta in ("0.19", "0.20", "0.21"):
        text = f"预算0.3元，支付0.1元，另付{delta}元"
        assert (status(text) == "equal") == (delta == "0.20")
