from fractions import Fraction

import pytest
from enterprise_workload import workload


@pytest.mark.parametrize(
    "text,plan,actual",
    [
        (
            "上周校稿原本安排三个人各做八小时，实际两个人各做了十小时，另一个做了四小时。合计投入跟计划差了多少人时？",
            24,
            24,
        ),
        (
            "原定十二人时，实际两名同事每人工作五小时，另外一人做了一点五小时。与计划相差多少？",
            12,
            Fraction(23, 2),
        ),
        (
            "计划4人×2.25小时，实际甲组记了5工时，乙组记了3.5工时。投入一致吗？",
            9,
            Fraction(17, 2),
        ),
        ("甲组记了32人时，乙组记了27人时，计划投入60人时，差多少？", 60, 59),
        ("计划甲组12人时，乙组8人时。实际甲组10人时，乙组11人时。合计差多少？", 20, 21),
        ("计划24人时，实际3人，每人投入8小时。是否持平？", 24, 24),
        (
            "计划合计20人时，实际甲组记了8人时，乙组记了12人时，合计20人时。一致吗？",
            20,
            20,
        ),
        ("原定十七人时，实际安排两个人各做八小时半。相差多少？", 17, 17),
        ("计划0人时，实际甲组0人时，乙组0人时。实际与计划相同吗？", 0, 0),
    ],
)
def test_exact_effort(text, plan, actual):
    target, spent, method, issue = workload(text)
    assert isinstance(target, Fraction) and isinstance(spent, Fraction)
    assert (target, spent, issue) == (plan, actual, "")
    assert method and text not in method


@pytest.mark.parametrize(
    "text,issue",
    [
        (
            "这轮数据整理，甲组记了32人时，乙组记了27人时，计划投入只说另行通知。眼下能算出实际工时跟计划差多少吗？",
            "target",
        ),
        ("甲组12人时，乙组18人时，和计划差多少？", "target"),
        ("计划未确定，实际4人各做8小时。差了多少？", "target"),
        ("计划18人时，实际甲组18人时，乙组未报。持平吗？", "actual"),
        ("计划3人各用8小时，实际只记了两人天。差多少？", "unit"),
        ("计划24人时，实际甲组12人时，乙组还没统计，差多少？", "actual"),
        ("计划24人时，实际两组各记12人时，差多少？", "scope"),
        ("计划24人时，实际甲组12人时，甲组12人时，差多少？", "scope"),
        ("预算24人时，实际甲组12人时乙组8人时，计划变成20人时，差多少？", "scope"),
        ("计划18人时，实际甲组大约10人时，乙组8人时。一致吗？", "range"),
        (
            "计划20人时，实际甲组记了10人时，乙组记了5人时，合计20人时。和计划一样吗？",
            "scope",
        ),
        ("计划2人各用8小时，实际总计16人时，其中甲组8人时。相同吗？", "scope"),
        ("计划3人各用5小时，实际3人用了5小时。一致吗？", "scope"),
    ],
)
def test_unresolved_effort(text, issue):
    assert workload(text) == (None, None, "", issue)


@pytest.mark.parametrize(
    "text",
    [
        "预算一万元，实际花了一万元。持平吗？",
        "预算20工时，实际20工时。和计划一致吗？",
        "计划两个人各做八小时，时薪100元，实际支出1600元。差多少？",
        "计划每人8小时，实际每人8小时，差多少？",
        "计划安排3人各做4小时，怎么排班？",
        "上线保障核准了200小时，四个夜班每班5人各做8小时，日间巡检实际合计36小时，全都结束了。实际比计划差几个小时？",
        "计划40人时，实际两批每批5人各做4小时。和计划一致吗？",
        "计划40人时，实际每个工作日2人各做4小时。和计划一致吗？",
        "计划巡检20组，实际完成20组，差多少？",
    ],
)
def test_other_questions_defer(text):
    assert workload(text) is None


def test_explicit_total_effort_can_supply_the_baseline_unit():
    question = "检修计划15小时，实际三人各做5小时，按总工时核对。"
    assert workload(question)[:2] == (15, 15)
    assert workload(question.replace("计划", "计划窗口"))[-1] == "unit"
