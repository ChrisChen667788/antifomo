import json

import pytest
from enterprise_budget_bridge import resolve
from enterprise_structured import route


@pytest.mark.parametrize(
    "text,expected",
    [
        ("预算6000元，实际付了6300元，后来退了300元。净花费持平没？", "equal"),
        (
            "原批9000元，额度下调两成。实际采购花了7500元，又退货收回200元，跟预算相等吗？",
            "different",
        ),
        (
            "预算7000元，标价8000元，打八五折，加收运费200元，实际就按这个付了。持平了吗？",
            "equal",
        ),
        (
            "施工工时预算30小时，三名工人各记了9小时40分钟，主管又记了1小时，工时有差吗？",
            "equal",
        ),
        ("预算1200元，实际共借了5台，每台每月240元，持平了吗？", "ambiguous"),
        (
            "演示项目预算1500元，已付1500元，一笔退款100元尚未到账，持平了吗？",
            "ambiguous",
        ),
        (
            "印刷预算分成讲义400元、手册600元，讲义付了总预算的30%，手册花了680元。整体开销持平没？",
            "different",
        ),
        (
            "预算12500元，实际付了5000元，又付了6500元，其他费用1000元不清楚包不包含在内，预算持平了吗？",
            "ambiguous",
        ),
        (
            "课程每月工时预算是上期实耗的六成，上期80小时。这期用了28小时，复核用了20小时，实际总工时等于计划吗？",
            "equal",
        ),
        (
            "预留15人时。三个人从下午二点干到晚上七点，各休息半小时，组长另外做了一小时。工时相等吗？",
            "different",
        ),
        (
            "培训按两天每天1200元做的预算，实际每天1300元，最后减了200元，支出是否持平？",
            "equal",
        ),
        ("预算3600元，实际花了3600元，另有800元未入账，持平吗？", "ambiguous"),
        (
            "项目预算5000元，原价6000元实际打八折，另付运费100元，是否持平？",
            "different",
        ),
    ],
)
def test_protocol(text, expected):
    r = route(text)
    assert r["comparison"]["status"] == expected, r["comparison"]
    assert ("stable" in r["routes"]) == (expected == "equal")
    assert bool(r["guidance"]["question"]) == (expected == "ambiguous")
    assert text not in json.dumps(r, ensure_ascii=False)


@pytest.mark.parametrize(
    "text",
    [
        "预算100元，原价125元，实际打了八折，还有费用没结清。",
        "预算1000元，项目还等审批，实际做了5次每次200元，另有税费未付。",
        "甲项目预算5000元，乙项目实际付了6000元，退款1000元。",
        "项目预算500元，实际用了5台，每台每月100元。",
        "预算2000元，若每件20元，实际计划采购100件。",
        "预算100元，标价100元，实付八折，追加项可能有20元。",
        "预算1000元，实际支付500元，另有假设开销500元。",
    ],
)
def test_bridge_may_not_prove_unsupported_equality(text):
    x = resolve(text)
    assert not x or x[0]["status"] != "equal"


@pytest.mark.parametrize(
    "ledger,total",
    [
        (
            "审图实际用了三人各两小时，制表用了九十分钟。原计划{}人时，正式加批2人时。",
            "5.5",
        ),
        (
            "外勤用了四个人各三小时，内勤用了45分钟。原计划{}小时，后来压缩了1小时。",
            "13.75",
        ),
        (
            "值班排了{}人时。前三天每天两人各做五小时，第四天单独做了90分钟。实际跟排班一样吗？",
            "31.5",
        ),
        (
            "我在核对年度印刷费。先批了{}元，再批了350元。制版花去420元，印刷付了510元，已退回30元。",
            "550",
        ),
        (
            "预算给了{}人日，削减了半个人日。每人日按7.5小时，实际用了10小时和5小时。",
            "2.5",
        ),
        (
            "预算{}人时校对和2人时排版。实际用了五小时，补做了三小时。总工时有差吗？",
            "6",
        ),
        (
            "费用分为两批，第一批预算{}元，第二批预算200元。实际分两次支付350元和50元。核对总预算。",
            "200",
        ),
    ],
)
def test_amended_ledger_changes_with_plan(ledger, total):
    for plan, expected in ((total, "equal"), (str(float(total) + 1), "different")):
        text = ledger.format(plan)
        proof = resolve(text)
        assert proof and proof[0]["status"] == expected, proof
        assert plan not in json.dumps(proof, ensure_ascii=False)


@pytest.mark.parametrize(
    "text",
    [
        "计划20人时，追加了额度，没看到审批数字。实际用了16小时和4小时。",
        "原预算4000元，调减金额那栏模糊了。实际付了3600元。",
        "计划六小时，实地用了六小时，另有一组没记工作时长。",
        "预算300元，实际花了250元，运费50元是否计入还没定。",
    ],
)
def test_unresolved_basis_blocks_numeric_comparison(text):
    answer, _ = resolve(text)
    assert answer["status"] == "ambiguous"
    assert answer["clarify"]


@pytest.mark.parametrize(
    "text",
    [
        "预算10人时，两天每天两人合计做了五小时，实际工时相等吗？",
        "原预算6人日，调减了半个人日。实际用了44小时。每人日折几小时还没定。",
        "预算分成三批，第一批预算100元，第二批预算150元，实际付了250元，跟总预算相等吗？",
        "原批100元，申请加批50元。实际付了150元。",
        "实耗三小时，另用了五小时，原计划10小时，压缩至2小时。",
    ],
)
def test_unsupported_or_partial_amendment_cannot_prove_equality(text):
    proof = resolve(text)
    assert not proof or proof[0]["status"] != "equal"
