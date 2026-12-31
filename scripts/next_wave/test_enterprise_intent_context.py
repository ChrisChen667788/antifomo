"""Offline object recognition, distinct from recall and monetary comparisons."""

import pytest
from enterprise_intent_context import interpret


@pytest.mark.parametrize(
    "kind, question",
    [
        ("field", "把“追加需求”按钮改成蓝色"),
        ("field", "界面上的“等待；供应商”状态英文怎么翻"),
        ("field", "把验收失败这几个字改成绿色"),
        ("field", 'Where is the "rework" field in the UI?'),
        ("report", "人事要导出每月的工时明细"),
        ("report", "工时已经在系统里，怎么查上个月每个人报了多少？"),
        ("report", "补录一月份的工时怎么填"),
        ("report", "How can I export the timesheet?"),
        ("report", "下载季度工时预估报表"),
        ("report", "我要查范围外需求的审批编号"),
        ("report", "合同台账能按增补协议筛选吗"),
        ("report", "人事要查上周各部门实际投入多少人天"),
        ("definition", "怎样给新人解释“复测”这个词"),
        ("unrelated", "甲方没要求加新页面"),
        ("unrelated", "方案全部不沿用"),
        ("unrelated", "本轮不测算工时"),
        ("unrelated", "首验通过，没留下整改项"),
        ("field", "交付页的工时预估输入框怎么改宽度"),
        ("field", "返工和复测两个复选框怎么交换位置"),
        ("field", "免费增项这一栏怎么限制查看权限"),
        ("report", "按月份汇总导出所有标成追加的订单"),
        ("report", "可以查过去每个地区验收失败次数吗"),
        ("report", "项目周报里，等待供应商的项目一共有几个"),
        ("definition", "教材里提到复测和返工，这两个词怎么区分"),
        ("definition", "外部依赖用大白话怎么解释"),
        ("definition", "人月和人天有什么区别"),
        ("definition", "“范围蔓延”是什么意思？"),
        ("definition", "What does scope creep mean?"),
        ("unrelated", "车间这批工件要返工两次"),
        ("unrelated", "启用数据库连接复用能优化查询吗"),
        ("unrelated", "原合同已经包含免费加一个模块"),
        ("unrelated", "本次没有返工，先不看工时"),
    ],
)
def test_excluded_objects(kind, question):
    result = interpret(question)
    assert set(result) == {"kind", "focus", "reason"}
    assert result["kind"] == kind and result["focus"] == ""
    assert question not in result["reason"]


@pytest.mark.parametrize(
    "question",
    [
        "甲方又要免费加一份报表",
        "沿用旧项目的对照表能节约多少工时",
        "资产标签贴反了，要重新打标",
        "客户临时要求免费加个复选框",
        "扫描标签贴错了，得重贴",
        "概念验证得安排多少工时",
        "财务又想把合并报表也一起上，该如何谈增补",
        "工时明细导出报表漏掉了一列，必须重做",
        "上个项目的模板换个字段名就能用",
        "字段表供应商还没发，卡在联调",
        "验收时发现报表做错了，重做得多少人天",
        "甲方没有给联调账号",
        "验收有没有返工",
        "合同不含接口，客户却想免费加",
        "这次不用重写了，沿用旧脚本",
        "预算１２，０００元，实耗12,000.00元",
    ],
)
def test_real_work_is_preserved(question):
    result = interpret(question)
    assert result["kind"] == "business" and result["focus"] == question


@pytest.mark.parametrize(
    "question, focus",
    [
        ("批了九百，实际支出九百元，周报里怎么写", "批了九百，实际支出九百元"),
        ("工时怎么填？原定八人天，实际登记八个人天", "原定八人天，实际登记八个人天"),
        ("排了五人天，又排了三个，最后报了八人天，月报怎么写", "排了五人天，又排了三个，最后报了八人天"),
        ("工时输入框太小，预算八千，已花八千元，还有发票没入账", "预算八千，已花八千元，还有发票没入账"),
        ("复测这一栏怎么填？客户的接口还没给", "客户的接口还没给"),
        ("客户实际还没给权限，按钮叫“已开通”", "客户实际还没给权限"),
        ("不讨论返工，只查估算工时", "估算工时"),
        ("车间返工单不归我管，系统验收失败", "系统验收失败"),
        ("页面字段叫等待联调，实际是验收没通过", "实际是验收没通过"),
        ("什么叫人天？实际项目漏估工作量", "实际项目漏估工作量"),
        ("先别看报表，但客户要免费加接口，原厂没给账号", "但客户要免费加接口，原厂没给账号"),
        ("工时怎么填？预算12,000元，实耗12,000元", "预算12,000元，实耗12,000元"),
        ("Rename the button, but the vendor hasn't sent credentials.", "the vendor hasn't sent credentials."),
    ],
)
def test_mixed_question(question, focus):
    result = interpret(question)
    assert result["kind"] == "business" and result["focus"] == focus


def test_unknown_terms_are_not_lost_or_echoed_in_public_reason():
    question = "青雀九号"
    result = interpret(question)
    assert result["kind"] == "uncertain" and result["focus"] == question
    assert question not in result["reason"]


@pytest.mark.parametrize("bad", [None, "", " ", "开\n始", "问题" * 81])
def test_entire_question_is_validated_before_ignoring_clauses(bad):
    with pytest.raises(ValueError):
        interpret(bad)
