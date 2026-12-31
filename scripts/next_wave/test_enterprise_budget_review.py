"""Synthetic contrast pairs. No database, model, stored query or evaluation key."""

import re

import pytest
from enterprise_budget_review import review
from enterprise_reasoning import route

CASES = {
    "equal": [
        "原预算8万元，已批调至9万元，实付90000元",
        "原批30万，正式调减两成，实际支出24万元",
        "原预算5万，已获批追加1.5万，最终实耗6.5万",
        "原批8万，已批调到10万，最新批复改为9万，实耗9万",
        "一期计划4人天，实际4人天；二期计划6人天，实际6人天",
        "一期预算90元，实际80元，二期预算70元，实付80元，全项目合计",
        "总预算3万元，一期花了18000元，二期实付12000元",
        "一期预算8万，实际8万；二期预算5万，实际4万；只看一期",
        "预算120元，实际80元+40元，总计120元",
        "预算10万，实际7万+3万=10万",
        "两期合计预算10万，一期实付4万，二期实付6万",
        "一期计划5万，实际5万，二期计划6万，实际6万，两期合计11万",
        "原预算三万，调整至四万且完成审批，实付四万",
        "没超支，也没有结余",
        "有没有实际成本正好等于预计成本的单子？",
        "比较预计成本和实际成本相等的项目",
        "第1阶段预算8万，实付7万，第2阶段预算5万，实付6万，全项目合计",
        "Phase 1 budget 100, spent 90. Phase 2 budget 60, spent 70, overall",
        "预算120元，实付120元，其中住宿80元、交通40元",
        "预算120元，实际80元，另付40元，合计120元，净支出120元",
        "预算120元，实付150元，已收到30元退款，净支出120元",
        "预算90元，实付100元，退款10%已到账",
        "预算0.3元，实付0.10元，另付0.20元",
        "每人天按7小时，原排2.5人天，实录17.5小时",
        "预留三小时一刻钟，实际登记195分钟",
        "原排10人天，甲组报了3人日，乙组报了7个人日",
        "计划3人×4天，实际2人×6天",
        "预算执行率百分之一百",
        "预算100元，实付100元，预算执行率100%",
        "计划12人天，实际12人天，另有三家门店想追加接口",
    ],
    "different": [
        "原批8万，已批调至9万，决算8万",
        "原批30万，正式调减20%，实付239999.99元",
        "一期预算90元，实付80元，二期预算70元，实付80元，各期分别核对",
        "一期预算90元，实付80元，二期预算70元，实付81元，全项目合计",
        "一期预算8万，实际8万；二期预算5万，实际4万；只看二期",
        "预算120，已付80，再付39，合计119",
        "预算100元，实付100元，后续退回5%已到账",
        "预算12小时，实耗7.5小时+4小时",
        "预算使用率99.999%",
        "预算120元，实付120.0001元",
    ],
    "ambiguous": [
        "预算10万，拟调到12万，已花12万",
        "预算10万，调整后预算12万，实际12万，尚未审批",
        "预算10万，调整后预算12万，实际12万",
        "一期预算8万，二期实际花了8万",
        "一期预算8万，实付7万，二期预算3万，实付3万",
        "预算8万，实付7万，尚有1万未报销",
        "预算8万，实际8万，剩下的交通费还没报",
        "预算8万，实付8万，尾款未结清",
        "预算8万，实际9万，退款1万元在途",
        "预算8万，实付8万，退款中",
        "工时计划80小时，实报80小时，另外测试还没有报工",
        "工时计划60小时，实报60小时，运维没录全",
        "一期计划两万，实际两万，二期计划三万，实际三万，整个项目退款中",
        "预算8万，实付9万，退款1万办理中",
        "一期计划5万，实际5万，二期计划6万，实际6万，两期合计10万",
        "预算8万，实付8万，还有差旅费还需报销",
        "预算8万，已支出7万，另1万待确认",
        "预算8万，实际预计8万",
        "计划8万，预估最终支出8万",
        "预算8万，实付8万，账单未全部入账",
        "预算90元，实际60元，住宿30元，合计100元",
        "预算90元，实付90美元",
        "计划2人天，实际16小时",
        "预算10万，实际支出9万元，预算执行率100%",
        "预算执行率目标100%",
        "预计预算执行率100%",
        "预算100元，实际100%",
        "预算100元，实付约100元",
        "预算100元，实付100元，另有支出",
        "预算100元，实付100元，可能还要付一笔",
    ],
    "outside": [
        "计划投四名顾问，实际也是四名顾问",
        "项目人头预算20人，实际20人",
        "计划 300 家门店，实际 300 家门店",
        "计划上线120家门店，实际上线120家",
        "门店数计划三百，实际300",
        "目标转化率和实际转化率恰好都是8%",
        "今年销售额与去年持平，同比增长0%",
        "计划营收80万，实际收入80万元",
        "计划覆盖8个城市，实际8个城市",
        "去年费用与本年费用基本持平，同比未变",
        "预计引入6位员工，实际到岗6位",
    ],
}


@pytest.mark.parametrize(
    "expected,text", [(k, q) for k, examples in CASES.items() for q in examples]
)
def test_budget_decisions(expected, text):
    previous = route(text)["comparison"]
    before = previous.copy()
    result = review(text, previous)
    assert before == previous
    assert result["scope"] == ("outside" if expected == "outside" else "budget")
    assert result["status"] == ("absent" if expected == "outside" else expected), result
    assert bool(result["clarify"]) == (expected == "ambiguous")
    assert result["basis"] and not re.search(r"\d", str(result))


def test_no_customer_text_or_amount_in_diagnostics():
    one, two = [
        review(
            f"{name}预算{n}元，实际{n}元，报销中", {"status": "equal", "basis": name}
        )
        for name, n in (("红杉", 887799), ("杜鹃", 76543))
    ]
    assert one == two and one["status"] == "ambiguous"
    assert review("如何恢复权限", {"status": "absent"})["scope"] == "unknown"


@pytest.mark.parametrize("amount", [32, 71, 1600])
def test_no_cross_stage_cancellation_without_explicit_scope(amount):
    text = f"一期预算{amount}元，实付{amount - 3}元；二期预算{amount}元，实付{amount + 3}元"
    for suffix, expected in (("，逐期比较", "different"), ("，合并看总额", "equal")):
        query = text + suffix
        assert review(query, route(query)["comparison"])["status"] == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("预算五万，财务补批一万，实付六万", "equal"),
        ("原批五万，后来又批两万，支付五万", "different"),
        ("预计下月再付两万，原批五万，实际已付五万", "ambiguous"),
        ("计划用工20小时，实际也用了20小时，客户进场证还没出", "equal"),
        ("计划用工20小时，实际也用了20小时，账单还没出", "ambiguous"),
        ("每人月按22人天，预算1.5人月，实际登记33人天", "equal"),
        ("每人月按20人天，预算1.5人月，实际登记33人天", "different"),
        ("分部上半年排了12人天，下半年排了19人天，考勤合计31人天", "equal"),
        ("分部上半年排了12人天，下半年排了19人天，考勤合计32人天", "different"),
        ("总费用预算5万，一月花了2万，二月3万，已关账", "equal"),
        ("总费用预算5万，一月花了2万，二月3万，差旅待确认", "ambiguous"),
        ("材料比预算多600元，仓储比预算少600元，就这两笔", "equal"),
        ("材料比预算多600元，仓储比预算少601元，就这两笔", "different"),
        ("材料比预算多600元，仓储比预算少600美元，就这两笔", "ambiguous"),
        ("预算100美元，实付100元，预算执行率100%", "ambiguous"),
        ("预算1e309元，实付1e309元", "ambiguous"),
        ("预算100，实付100，退款申请中", "ambiguous"),
        (
            "第一期预算三万美元，实付三万美元；第二期预算三万元，实付三万元，全项目合计",
            "ambiguous",
        ),
        ("实际和计划都用了二十人天", "equal"),
        ("计划安排四个工程师，实际也到了四个", "absent"),
        ("计划本月五名顾问，实际五名顾问", "absent"),
    ],
)
def test_periods_dimensions_and_settlement(text, expected):
    assert review(text, route(text)["comparison"])["status"] == expected


def test_unsupported_magnitude_may_not_reuse_prior_equality():
    q = "预算" + "9" * 5000 + "元，已结清"
    assert review(q, {"status": "equal"})["status"] == "ambiguous"
