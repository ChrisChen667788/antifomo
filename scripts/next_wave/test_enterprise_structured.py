"""Product-level invariants, unrelated to the holdout scores."""

import json

import pytest
from enterprise_event_chain import close_effort
from enterprise_finder import search
from enterprise_structured import route


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("不要看返工，客户还没提供资料", "dependency"),
        ("验收打回，原厂账号没给，客户还要免费加一套接口", "rework dependency scope"),
        (
            "合同只约定一个大屏，客户想顺便多做三套，还得安排几个工程师？",
            "scope estimate",
        ),
        ("原厂密钥已发，不用再等了，客户还想免费增加一套报表", "scope"),
        ("我们没给客户开通权限，导致客户没法进场", ""),
        ("客户原先没给权限，后来开通了，现在可以联调了", ""),
        ("修改交付脚本后复验，需要几个同事做几天？", "rework estimate"),
        (
            "上期预算120万元，实际已付120万元。下期还需要多少开发人天？",
            "estimate stable",
        ),
        ("上周返工次数的折线图在哪个页面？", ""),
        ("把‘预算100元，最终支出100元’的提示语改成红色", ""),
        ("我家台灯坏了，怎么把灯罩复用到另一盏？", ""),
        ("外部依赖这个词怎么理解？", ""),
        ("银行那边的白名单迟迟没开，排期往后顺延了几天？", "dependency"),
    ],
)
def test_route(text, expected):
    result = search({"_generation": 20}, text, "售前")
    assert set(result["routes"]) == set(expected.split())
    assert not result["guidance"]["question"]
    assert text not in json.dumps(result, ensure_ascii=False)
    for event in result["events"]:
        assert set(event) == {
            "part",
            "actor",
            "link",
            "object",
            "period",
            "kind",
            "causes",
        }
        assert set(event["causes"]) <= result["routes"].keys()


def test_partial_answer_is_not_an_approval():
    mixed = route("验收被打回，预算八万，已付八万，另有尾款未结清")
    assert set(mixed["routes"]) == {"rework"}
    assert mixed["comparison"]["status"] == "ambiguous"
    assert mixed["guidance"]["origin"] == "ledger" and mixed["guidance"]["question"]
    assert (
        route("甲项目立项10万，乙项目花费10万，是否持平？")["comparison"]["status"]
        == "ambiguous"
    )


def test_approved_change_and_no_sensitive_slots():
    r = route("原预算300元，正式下调10%，第一期支付了200元，第二期付清70元")
    assert r["comparison"]["status"] == "equal"
    assert len(r["operations"]) >= 2
    assert "300" not in json.dumps(r, ensure_ascii=False)
    r = route("这事卡着了")
    assert r["guidance"]["options"] == ["dependency"]
    assert r["guidance"]["question"] and not r["routes"]


@pytest.mark.parametrize(
    "actual", ["18", "82", "一十八", "不到八", "80", "八十", "超过八", "八万"]
)
def test_dont_consume_digits_in_equality(actual):
    assert not close_effort(f"计划八个工时，实际也是{actual}。")
    assert not close_effort(f"计划8个工时，实际也是{actual}。")


def test_scoped_work_binds_to_its_own_event():
    result = route("验收打回，原厂账号没给，客户还要免费加一套接口")
    assert [row["causes"] for row in result["events"]] == [
        ["rework"],
        ["dependency"],
        ["scope"],
    ]
    assert close_effort("计划二十八个工时，实际也是二十八。")
    assert not close_effort("计划二十八个工时，实际也是二十八。另有加班工时未计入。")


@pytest.mark.parametrize(
    "question",
    [
        "算算返工的影响，项目全年预算18万元，只有末季度实际支出18万元，其他季度的数字没附。",
        "返工后重新结算，原计划开发加测试15人日，只写开发实际用了15人日，没给测试投入。",
        "交付报告要重做，甲项目预算12万元，乙项目实际12万元，能算相等吗？",
        "预算一百小时，实际也花了一百小时，另有加班未入账。交付要返工。",
        "同事明天能不能一起去露营，预算200块实际花了200块",
    ],
)
def test_incomplete_or_private_is_not_stable(question):
    result = route(question)
    assert result["comparison"]["status"] != "equal"
    assert "stable" not in result["routes"]


def test_training_restricted_to_disclosed_sets():
    from enterprise_structured import _weights

    sources = _weights()["sources"]
    assert {s.split("/")[0] for s in sources if "/" in s} == {
        "first",
        "second",
        "third",
    }
    assert len([k for k in sources if "/" in k]) == 12


@pytest.mark.parametrize(
    "text",
    [
        "客户还想加一个合同外需求，计划30小时实际用了37小时，客户说刚好一样。",
        "工单退回。项目预算30万，实付32万，口头说相等。",
        "验收退回，项目预算五千元，费用五千，尚有未报销发票。",
    ],
)
def test_words_do_not_override_numbers_or_gaps(text):
    r = route(text)
    assert r["comparison"]["status"] in ("different", "ambiguous")
    assert "stable" not in r["routes"]


def test_explicit_claim_is_labelled():
    r = route(
        "财务确认上期已付金额和批下来的预算分毫不差。本期还差云厂商的资源配额，机器现在起不来。"
    )
    assert "stable" in r["routes"]
    assert any("未独立复算" in step for step in r["operations"])


def test_factual_negative_is_different_from_question():
    earlier = "验收失败得重新来。"
    assert set(route(earlier + "能不能用以前的测试脚本来做？")["routes"]) == {
        "rework",
        "reuse",
    }
    assert "reuse" not in route(earlier + "以前的测试脚本不能用，不能复用。")["routes"]


def test_missing_labor_never_settles():
    text = "工时预算72小时，开发确认32小时，测试确认40小时，部署还有一张工单缺工时。现在总数跟批准的一样吗？"
    r = route(text)
    assert r["comparison"]["status"] == "ambiguous"
    assert "stable" not in r["routes"]
    assert r["guidance"]["question"]
