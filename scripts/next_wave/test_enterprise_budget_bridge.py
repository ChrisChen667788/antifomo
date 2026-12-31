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
