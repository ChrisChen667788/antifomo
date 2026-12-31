"""Independent examples for explicit quantities, incomplete actuals and contradictions."""

import pytest
from enterprise_balance import analyze
from enterprise_quantities import refine


def check(text):
    before = analyze(text)
    old = before.copy()
    result = refine(text, before)
    assert before == old
    assert set(result) == {"status", "basis"}
    assert not any(c.isdigit() for c in result["basis"])
    return result["status"]


@pytest.mark.parametrize(
    "text",
    [
        "开发原来配了三个人月，收尾核下来是三人月",
        "年初定的是24人天，最后实际投入二十四个人日",
        "准备阶段排了十个工时，收尾核下来是600分钟",
        "财务原来打算花六千元，两个环节分别花了一千五百和四千五百元",
        "原先排了9工时，两次分别用了2.5和6.5小时",
        "计划三人各两周，实际两人各三周",
        "原定五个人各四天，实际二十人天",
        "计划2人各做满2个月，最后4个人月",
        "这期实际支出7千，查了计划，正好是这个数",
        "收尾总投入刚好是原计划的十四人天",
        "实际投入与原计划一小时都不差",
        "这次预算一万二，实付12000元",
        "预算60元，实际60元，是否一样？",
    ],
)
def test_extended_quantities_same(text):
    assert check(text) == "equal"


@pytest.mark.parametrize(
    "text",
    [
        "预算十万元，实付八万元，嘴上说持平",
        "原计划三人各七天，实际二十人天",
        "安排了三个人各一周，实际三个人各一天",
        "原来安排了三人月，收尾核下来是3人天",
        "预算十万元，实际十万美元",
        "预算5万，实付是否5万？",
        "预算300元，实际也花300元吗？",
        "计划10小时，分别用5小时和6小时，跟原定一样",
        "预算20元，最后支出20元，差额1元",
        "预算一万二，实际10002元",
        "预算10万，实际也是这个数，还有2万没算",
        "预计花三万元，结算也是这个数吗？",
        "预估花100，实际打算花100",
        "计划投入10天，实际要投入10天",
        "预算100，实际是否和预算一致",
        "下月的实际开销预计跟预算完全一样",
        "费用还未确定，是否与原计划相等",
        "差旅支出还没有报齐，最后会和预算一样吗",
        "计划十人天，实际超出十人天",
        "预计最终会跟原计划一样",
        "项目计划给2个人，实际也是2个人",
        "给实施组配了五人天，估计收尾核下来也是五人天左右",
        "一期和二期分别花了三千和四千",
    ],
)
def test_never_infer_equality(text):
    assert check(text) != "equal"


def test_sum_is_an_exact_fraction_and_not_an_approximation():
    for left in (1, 7, 41):
        for delta in (-1, 0, 1):
            amount = left + 13 + delta
            text = f"原先排了{amount}小时，分两次分别用了{left}和13小时"
            assert (check(text) == "equal") == (delta == 0)


def test_statement_of_actual_cannot_be_derived_from_assignment_alone():
    for text in (
        "售前配了五人月",
        "原先排了六人天，定的是6人天",
        "周一批了预算，怎么填？",
    ):
        assert check(text) != "equal"


@pytest.mark.parametrize(
    "text",
    [
        "计划营收20万，实际到账20万",
        "预算三十万，实际三十万美元",
        "预算港币90万，实际90万",
        "计划销量三千，实际三千",
        "计划收入十万元，实际十万元",
        "预计销售额500万，实收500万",
    ],
)
def test_no_other_business_metric_or_unproven_foreign_currency(text):
    assert check(text) != "equal"
