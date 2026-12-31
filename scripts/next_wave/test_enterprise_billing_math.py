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
