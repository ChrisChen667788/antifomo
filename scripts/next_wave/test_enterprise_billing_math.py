"""Contrast tests for fully specified equations and unsupported premises."""

import pytest
from enterprise_billing_math import reconcile


@pytest.mark.parametrize(
    "question,correct,off",
    [
        (
            "原批了3000元，已批调整至{}元，搭建结了1800元，撤场结了300元，已结清",
            "2100",
            "2100.01",
        ),
        ("预算{}元，实际刷了965元，95元已原路退回", 870, 871),
        ("每月预算{}元，按季核算。最终扣款依次为10、20、30元", 20, 21),
        ("活动实付450元，我方承担24%，已入账，项目预算{}元", 108, 109),
        ("预算{}元，培训4场每场60元、演练2场每场25元，已付清", 290, 291),
        ("预算{}元，采购100本，单价6元，整单优惠25元，已付款", 575, 576),
        ("预算不含税{}元，结算价含税1130元，税率13%，税额剔除", 1000, 1001),
        ("预算人民币{}元，最终付了120美元，汇率每美元7.25元，无手续费", 870, 871),
        ("原定{}人日，实际登记27小时，每人日9小时", 3, 4),
        (
            "排了{}小时，一位同事去了两天，每天9点签到、17点半签退，休息30分钟不计",
            16,
            15,
        ),
        ("核了250小时，正式批复增加8%，完工锁定{}小时", 270, 271),
        ("工时表共64小时，其中2小时15分记了两遍，已去重，原定{}小时", "61.75", "61.76"),
        (
            "已结账，总计42小时，甲用了13小时，乙用了7小时，剩余归丙，丙的计划{}小时",
            22,
            21,
        ),
        ("复用省下8小时，计划{}小时，工时合计22小时", 22, 14),
        ("录入用3小时，验收用6小时，全部完工，核对{}小时的总计划", 9, 8),
        ("计划{}小时，结账研发18小时、测试7小时，下期按每天8小时预估", 25, 26),
    ],
)
def test_contrasting_equations(question, correct, off):
    for value, label in ((correct, "equal"), (off, "different")):
        result = reconcile(question.format(value))
        assert result and result["status"] == label, result
        assert result["scope"] == "budget" and not result["clarify"]
        assert result["basis"] and not any(c.isdigit() for c in result["basis"])


@pytest.mark.parametrize(
    "question",
    [
        "预算1000元，实付1000美元",
        "预算1000元，实付1000美元，汇率每美元7元，另收手续费",
        "预算800元，实际刷了900元，100元退款在途",
        "预算800元，实际刷了900元，100元已退回，尾款未结清",
        "预算990元，预计印了100本，单价10元，整单优惠10元，已付款",
        "预算三个人日，实际24小时",
        "实际登记24小时，按每天8小时换算",
        "预算3人日，实际24小时，每人日0小时",
        "预计开支80元，我方承担50%，预算40元",
        "预算不含税500元，结算价含税530元，税率6%",
        "预算400元，培训四场每节100元，已付清",
        "预算400元，培训四场每场100元，已付清，另有差旅",
        "今年同比持平，人数28名",
        "合同外赠送账号，帮我估一下多少工时",
        "预算20元，实际20元",
        "9" * 1000,
    ],
)
def test_decline_incomplete_or_unrelated_equations(question):
    assert reconcile(question) is None


@pytest.mark.parametrize(
    "text,correct,off",
    [
        ("原预算{}元，正式调增30元，最终账单研发140元、测试170元", 280, 280.01),
        ("计划{}元，先转出40元，后转回10元，关账实际支出110元、90元", 230, 231),
        ("按计划第一期{}小时、第二期4小时，整个项目已结算，实际分别记了2和8小时", 6, 7),
        ("物料预算{}元、安装预算200元，一并结算，实付450元、150元，已付清", 400, 401),
        ("原计划4小时{}分，最后实际上午2小时10分、下午2小时40分", 50, 51),
        ("一天按8小时，计划{}人日，实记24小时、实报8小时，全部签认", 4, 4.2),
        (
            "预算人民币{}元，实际支付分别为20和30美元，按1美元折7.2元人民币入账，无手续费",
            360,
            360.01,
        ),
        ("预算{}元，最终4笔各付100元", 400, 399.99),
        (
            "预算按含税考核，批了{}元，结算不含税100元，税率6%，价税合计已付清",
            106,
            105.99,
        ),
        ("总盘子{}元，甲组2天每天100元、乙组1天每天400元，已付清", 600, 601),
    ],
)
def test_closed_line_items_and_minimal_changes(text, correct, off):
    from enterprise_reliable import route

    for number, status in [(correct, "equal"), (off, "different")]:
        q = text.format(number)
        solved = reconcile(q)
        assert solved and solved["status"] == status, q
        answer = route(q)
        assert answer["comparison"]["status"] == status, q
        assert ("stable" in answer["routes"]) == (status == "equal"), q


@pytest.mark.parametrize(
    "text",
    [
        "原预算280元，申请调增30元，最终账单研发140元、测试170元",
        "原预算280元，调增30元未批准，最终账单研发140元、测试170元",
        "预算人民币360元，实际支付分别为20和30美元，按10美元折7.2元人民币入账，无手续费",
        "原计划4小时70分，最后实际上午2小时40分、下午2小时30分",
        "一天按8小时，计划4人日，实记24小时、合计实报8小时，全部签认",
        "预算400元，预计4笔各付100元",
        "计划80元，先转出20元，已结算支出60元，另收服务费",
    ],
)
def test_no_partial_arithmetic(text):
    assert reconcile(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "一天按8小时，计划4人日，实记24小时、合计实报8小时，全部签认",
        "预算80元，最终实付80元，另收服务费",
    ],
)
def test_declined_equation_cannot_be_restored_by_fallback(text):
    from enterprise_reliable import route

    result = route(text)
    assert result["comparison"]["status"] == "ambiguous"
    assert "stable" not in result["routes"] and result["guidance"]["question"]


@pytest.mark.parametrize(
    "question,correct,off",
    [
        ("库存预算{}元，实际采购3件，每件100元，最后付了20元快递费。", 320, 320.01),
        ("预算{}元，实际费用，分别是160和60元，最终冲销了20元", 200, 199),
        ("项目预算{}元，累计已付150元，包含首付50元，最后付清50元", 200, 250),
        ("工时预算1小时{}分，分段计时，实际记录30分钟和40分钟", 10, 11),
        ("原预算{}元，正式下调10%，第一期支付了200元，第二期付清70元", 300, 301),
        ("总预算{}小时，实际值班从23点到次日4点30分，中间休息30分钟不计工时", 5, 6),
        ("排了{}小时，实际9点至11点，14点至17点，分段计时", 5, 4),
    ],
)
def test_adjustments_leave_no_unallocated_quantity(question, correct, off):
    from enterprise_reliable import route

    for n, status in [(correct, "equal"), (off, "different")]:
        value = question.format(n)
        assert reconcile(value)["status"] == status
        decisions = route(value)
        assert decisions["comparison"]["status"] == status
        assert ("stable" in decisions["routes"]) == (status == "equal")


@pytest.mark.parametrize(
    "q",
    [
        "原计划5小时，实际从21点到2点。",
        "原计划5小时，实际从23点到次日4点，休息期间是否扣减未定。",
        "原计划5小时，实际从9点到12点和11点到13点，分段计时。",
        "原计划5小时，实际从9点到12点和下午1点到3点，分段计时。",
        "总预算1万元，付清了1万元，运费还在等确认。",
        "预算100元，支付100元，尾款还没有定数。",
    ],
)
def test_missing_context_never_proves_an_equality(q):
    from enterprise_reliable import route

    assert reconcile(q) is None
    assert "stable" not in route(q)["routes"]
