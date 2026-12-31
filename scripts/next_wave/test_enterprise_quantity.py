"""Local invariants. No access to any acceptance cohort."""

import itertools
import json
from fractions import Fraction as F

import pytest
from enterprise_finder import search
from enterprise_quantity import Book, Factor, Measure, Unresolved, product
from enterprise_quantity_flow import resolve
from enterprise_quantity_variants import families


def actual(q):
    return search({"_generation": 20}, q, "交付")


def test_order_independent_dimensional_reduction():
    factors = [
        Factor(Measure(F("1.2"), "USD"), ("seat", "month")),
        Factor(Measure(F(3), "month")),
        Factor(Measure(F(4), "seat")),
    ]
    for order in itertools.permutations(factors):
        assert product(order) == Measure(F("14.4"), "USD")
    for bad in [factors[0:2], factors[1:], factors + factors]:
        with pytest.raises(Unresolved):
            product(bad)


def test_typed_conflicts():
    book = Book(Measure(F(100), "CNY"))
    with pytest.raises(Unresolved):
        book.post(Measure(F(100), "USD"))
    book.post(Measure(F(100), "CNY"))
    with pytest.raises(Unresolved):
        book.post(Measure(F(101), "CNY"), "total")
    with pytest.raises(Unresolved):
        book.amend(Measure(F(1), "CNY"), 1)
    assert book.close() == "equal"


@pytest.mark.parametrize(
    "text",
    [
        "项目预算100元，实际支出100元，原来有运费未结，后来确认已含在实付中。",
        "项目预算100元，实际支出100元，运费另计20元，随后退回20元已到账。",
        "项目原批预算100元，批准增加20元，再正式下调25%，结算实付90元。",
        "采购原预算8万元，预算已批准调为7万，先付3万再付4万，全部结清。",
        "采购预算100元，支付110元。审核后已退差价10元，退回款已到账。",
        "运维预算2人日，实际16小时，1人日按8小时。",
        "运维预算18小时，实际3人各做2天，每人每天3小时。",
        "项目预算9600元，实付每人每小时300元，2人各做2天，每天8小时。",
        "项目预算6800元，实际租用17台，每台每季度100元，覆盖12个月。",
        "服务费总预算10600元，实际不含税付了1万，另付税款600元，账结清了。",
        "合同预算为人民币14.4万元，已付12500和7500美元，按1美元兑7.2元入账。",
    ],
)
def test_balanced_with_amounts(text):
    r = actual(text)
    assert r["comparison"]["status"] == "equal" and "stable" in r["routes"]
    assert not r["guidance"]["question"]
    assert r["operations"]


@pytest.mark.parametrize(
    "text",
    [
        "A号项目预算400元，B号项目实际支出400元。",
        "甲合同预算12万元，乙合同已付12万元。",
        "标包A预算600元，标包B实际600元。",
        "项目每月预算600元，三个月实际一共600元。",
        "项目全年预算600元，实际只给了三个月的支出600元。",
        "季度预算100元，实际每月100元。",
        "上季度计划10人日，本季度实际10人日。",
        "项目预算600小时，实际600元。",
        "项目预算6人日，实际6小时。",
        "项目预算600元，实际600新币。",
        "项目预算600元，实际支付600元，运费另计。",
        "项目预算600元，实付600元，另有5元运费是否包含待查。",
        "项目预算600元，实际支付600元，还有20元仓储，是否包含不清楚。",
        "项目预算600元，实际支付600元，明细为材料400元，安装300元。",
        "采购预算500元，实际用了5台，每件100元。",
        "项目预算500元，实际用了5台，每台每月100元。",
        "项目预算600元，实际若完成将付600元。",
        "项目预算600元，已付600元，退款100元还未收到。",
        "项目预算600元，已付600元，退款等审批通过才会到账。",
        "项目预算600元，已付600元，附加费金额还不知道。",
        "项目预算600元，已付600元，运费未结，税款未结，随后确认运费已含在实付中。",
        "项目预算600元，已付600元，预计另付20元。",
        "项目预算600元，已付600元，加班工时尚未入账。",
        "项目预算600元，已付600元，明细为材料300元，其中人工200元。",
        "实际支出100美元，项目预算720元，按1美元折7.2元，财务又说1美元折7.1元。",
    ],
)
def test_guard_survives_fallback(text):
    r = actual(text)
    assert r["comparison"]["status"] == "ambiguous"
    assert "stable" not in r["routes"]
    assert r["guidance"]["origin"] == "ledger" and r["guidance"]["question"]


@pytest.mark.parametrize(
    "text",
    [
        "项目预算12.34元，已结算实际12.3399元。对方说刚好持平。",
        "预算100元，已付100元，平台费另计20元。",
        "项目预算600元，实际分期支付300元和310元。",
        "员工预算工时10小时，实际10小时，另有90分钟已入账。",
        "运维预算300元，实际2人干了3天，每人每天80元。",
    ],
)
def test_exact_difference(text):
    r = actual(text)
    assert r["comparison"]["status"] == "different"
    assert "stable" not in r["routes"] and not r["guidance"]["question"]


def test_only_safe_operations():
    q = "示范团队折旧项目预算556677元，实际支付550000元，另付税款6677元。"
    r = actual(q)
    assert "stable" in r["routes"] and resolve(q)
    body = json.dumps(r, ensure_ascii=False)
    for token in ("556677", "550000", "6677", "示范团队"):
        assert token not in body
    assert not actual("把‘预算100元，最终支出100元’的提示语改成红色")["routes"]


def test_dimensions_have_order_and_sign_controls():
    for _, rows in families():
        for _, amount, unit, expression in rows:
            for delta, status in [(0, "equal"), (-1, "different"), (1, "different")]:
                proof = resolve(
                    f"项目预算{amount + delta}{unit}，{expression}，全部结清。"
                )
                assert proof and proof[0]["status"] == status


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("原先卡在厂商审批，现在已经放行，客户又希望免费加一项接口。", {"scope"}),
        (
            "原来在等客户开通数据库权限，权限今天已经开通，但联调验收失败得重新做。",
            {"rework"},
        ),
        ("供应商的测试账号已经开通，但客户的账号还没开通，无法联调。", {"dependency"}),
        (
            "部署时原本预算500元，已付500元，运输发票没报。交付验收被打回要重做。",
            {"rework"},
        ),
    ],
)
def test_independent_work_is_preserved(q, expected):
    r = actual(q)
    assert set(r["routes"]) == expected
    assert all(set(e["causes"]) <= expected for e in r["events"])


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("批准采购费100元，后来正式补批35元，实付135元。", "equal"),
        ("批复1000元，口头提议补批22元，已付1022元。", "ambiguous"),
        ("结算共三笔，实付2000元、400元、690元。预算是3100元。", "different"),
        ("批了90人天，3人每人实际做30天。", "equal"),
        ("项目准了200小时，三个早班每班7人各做8小时，另实际工作32小时。", "equal"),
        (
            "项目准了31小时，工时登记时发现原登记的34小时里有3小时重复记录，已扣除。",
            "equal",
        ),
        ("预算100元，实际付款90元，另10元需仓库验收后再付。", "ambiguous"),
        ("甲项目按原批的18万付清，另外还有一笔退款在途。", "ambiguous"),
        ("项目预算100元，实际支付含税100元，税后预算和税前支出怎么比？", "ambiguous"),
        ("年预算1200元，实际每月100元，数据只报了三个月。", "ambiguous"),
        ("投标服务费预算1060元，实际未税1000元加6%的税全额付清。", "equal"),
        ("采购预算1000元，实际费用1000元，另有发票下周才入账。", "ambiguous"),
        ("已付咨询费85万元，获批总预算85万元。", "equal"),
    ],
)
def test_reordered_evidence(text, status):
    r = actual(text)
    assert r["comparison"]["status"] == status
    assert (status == "equal") == ("stable" in r["routes"])
    assert (status == "ambiguous") == bool(r["guidance"]["question"])


@pytest.mark.parametrize(
    "question",
    [
        "原先预估三天搞定割接，漏算了数据回灌的工时。",
        "灾备从冷备升级到双活，回退演练要排多少人天？",
        "先别看追加需求，只查漏估的人力成本和工时。",
    ],
)
def test_estimate_without_a_reconciliation_request(question):
    r = actual(question)
    assert "estimate" in r["routes"] and "stable" not in r["routes"]
    assert r["comparison"]["status"] == "absent"


def test_do_not_discard_realized_costs_when_estimate_was_wrong():
    r = actual(
        "原来预估人力时漏算了巡检。批准预算500元，实际支出500元，还有差旅费没报。"
    )
    assert "stable" not in r["routes"] and r["comparison"]["status"] == "ambiguous"


def test_rehearsal_example_stays_out_of_real_work():
    r = actual("课堂角色扮演的练习题，回退演练要排多少人天？帮忙把题干翻译成英文。")
    assert not r["routes"]
