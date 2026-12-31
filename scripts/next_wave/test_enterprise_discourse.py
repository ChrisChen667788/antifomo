"""Independent clause permutations. No evaluation manifests are inputs."""

import json

import pytest
from enterprise_finder import search
from enterprise_structured import route


def check(text, expected):
    result = route(text)
    assert set(result["routes"]) == set(expected.split()), text
    assert not result["guidance"]["question"], text
    assert not set(result["excluded"]) & result["routes"].keys()
    assert text not in json.dumps(result, ensure_ascii=False)
    for event in result["events"]:
        assert set(event["causes"]) <= result["routes"].keys()
    return result


@pytest.mark.parametrize(
    "first",
    ["甲方迟迟没给接口", "原厂暂时没批权限", "客户的账号还没开", "供应商的样本没发"],
)
@pytest.mark.parametrize(
    ("last", "expected"),
    [
        ("后来他们给齐了", ""),
        ("不过现在都已到位", ""),
        ("刚才已发过来", ""),
        ("昨天已经解决", ""),
        ("现在无需再等了", ""),
        ("刚收到，联调可以继续", ""),
        ("他们补发了才能进场", "dependency"),
        ("等他们给齐才能继续", "dependency"),
        ("拿到后才能联调", "dependency"),
        ("现在我们在等对方", "dependency"),
        ("要是明天开通了就能进场", "dependency"),
        ("只有他们给了才可以开始", "dependency"),
        ("后来答应下周给齐", "dependency"),
    ],
)
def test_promised_conditional_and_completed(first, last, expected):
    check(first + "。" + last + "。", expected)


@pytest.mark.parametrize(
    "first",
    [
        "合同没包对账，客户要加",
        "签约只含维护，甲方又要求多做配置",
        "客户要求免费加系统",
        "之前约定只做安装，对方临时又加了个培训",
    ],
)
@pytest.mark.parametrize(
    ("last", "expected"),
    [
        ("后来撤回了这个要求", ""),
        ("这项已经取消", ""),
        ("现在又说不用加了", ""),
        ("他已取消增项", ""),
        ("但后来又说不做了", ""),
        ("这个要求已经作废", ""),
        ("如果他们取消就不用做", "scope"),
        ("但还得等原厂批接口", "scope dependency"),
        ("工期要估几人天", "scope estimate"),
        ("还没定排期", "scope"),
        ("等他们给样本才能开始", "scope dependency"),
        ("接口已开通", "scope"),
    ],
)
def test_withdrawal_and_parallel_work(first, last, expected):
    check(first + "。" + last + "。", expected)


@pytest.mark.parametrize(
    "first",
    [
        "甲方没给账号，后来开通了",
        "客户没给证书，后来发来了",
        "现在授权已经下发不用等了",
    ],
)
@pytest.mark.parametrize(
    "last",
    [
        "不过供应商又没给测试资料",
        "但另一家公司还未提供图纸",
        "还得等甲方盖章才能进场",
        "又卡在原厂的白名单",
        "对方又收回了访问许可",
        "但还得等他们补发密钥",
    ],
)
def test_reopening(first, last):
    check(first + "。" + last + "。", "dependency")


@pytest.mark.parametrize("first", ["客户没给账号", "厂商没批权限", "原厂还没交样机"])
@pytest.mark.parametrize(
    ("last", "expected"),
    [
        ("研发这边的缺陷修复好了", "dependency rework"),
        ("后续的新需求被撤回了", "dependency"),
        ("测试那边已给齐资料", "dependency"),
        ("供应商的证书已经下发", "dependency"),
        ("我们的验收报告已经修改完成", "dependency"),
    ],
)
def test_unrelated_completion(first, last, expected):
    check(first + "。" + last + "。", expected)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("我方提交给甲方的表格漏了两列，我们要补齐后再提交。", "rework"),
        ("客户等我们补发证书，才能做验收。", ""),
        ("供应商交来的资料缺了两页。要等他们补发才能施工。", "dependency"),
        (
            "原厂没给资料，等他们补齐才能做。客户后来提出新增培训。还要估多少人日？",
            "dependency scope estimate",
        ),
        (
            "上期验收打回，这次想拿旧脚本复测。需要估多少开发人日？",
            "reuse rework estimate",
        ),
        (
            "合同没包监控，客户又要追加，但后来撤回了这个需求。原厂还没发接口。",
            "dependency",
        ),
        ("上周移交字段映射做反，回去重做。", "rework"),
        ("新厂区想整套复制以前的门店权限配置，少点鼠标。", "reuse"),
        ("给新项目搭灾备，切换演练要安排几个工程师？", "estimate"),
        ("售前课堂培训是假设客户想免费加接口。", ""),
        ("现在不用返工，字段映射的定义是什么？", ""),
        ("谁能告诉我项目预算持平的项目有哪些，按部门汇总。", ""),
        ("甲方没给接口。后来给了。我们已能继续部署。", ""),
        ("我们拿到原厂的接口后才能对接。供应商之前已开通了白名单。", "dependency"),
    ],
)
def test_purpose_and_actor(text, expected):
    check(text, expected)


def test_subject_and_resource_bind_to_index_only():
    text = "原厂说这周给测试账号。他们没发。联调没法开始。"
    answer = check(text, "dependency")
    _, gate, effect = answer["events"]
    assert (gate["actor"], gate["link"], gate["object"]) == (
        "external",
        "condition",
        "access",
    )
    assert effect["link"] == "consequence"
    assert gate["causes"] == effect["causes"] == ["dependency"]
    assert "测试账号" not in json.dumps(answer, ensure_ascii=False)


def test_only_the_right_partys_delivery_closes_the_gate():
    r = check("原厂样本没给，客户样本也还没发。客户样本已收到。", "dependency")
    assert [row["causes"] for row in r["events"]] == [["dependency"], [], []]


def test_case_filter_is_not_a_ledger_verdict():
    result = check("有没有实际支出跟预算一致的案例？", "stable")
    assert result["comparison"]["status"] == "absent"
    assert not result["operations"]


def test_ledger_question_survives_work_recognition():
    result = route("交付时字段映射做反了，要重做，预算八万，已付八万，还有尾款未付。")
    assert set(result["routes"]) == {"rework"}
    assert result["comparison"]["status"] == "ambiguous"
    assert result["guidance"]["origin"] == "ledger" and result["guidance"]["question"]


def test_reviewed_choices_and_access_survive_reconciliation():
    rule = {
        "role": "交付",
        "phrase": "原厂迟迟",
        "add": "scope",
        "remove": "dependency",
        "exceptions": [],
    }
    ctx = {"_generation": 20, "_calibration": {"entries": [rule]}}
    result = search(ctx, "原厂迟迟没给接口", "交付")
    assert result["routes"] == {"scope": "reviewed"}
    assert not result["cards"] and result["status"] == "no_evidence"
    other = search(ctx, "原厂迟迟没给接口", "售前")
    assert set(other["routes"]) == {"dependency"}
    assert not other["cards"]


@pytest.mark.parametrize(
    "earlier",
    [
        "客户之前没给接口，现在已经给了。",
        "原厂样本之前没发，后来已送达。",
        "厂商没发资料，后来已经拿到了。",
        "客户以前卡着审批，今天已经批下来了。",
        "客户那边还没提交资料，刚才都给齐了。",
        "甲方之前没给权限，后来已经开好了。",
        "上个月客户没给账号，这个月已办妥。",
        "客户没给样本，现在不用再等了。",
    ],
)
@pytest.mark.parametrize(
    ("current", "expected"),
    [
        ("客户又要加一个合同外功能。", "scope"),
        ("想沿用旧模板，能省不少工时。", "reuse"),
        ("之前的验收被打回了，得重新做。", "rework"),
    ],
)
def test_completion_does_not_clear_other_events(earlier, current, expected):
    check(earlier + current, expected)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("去年留的版式挪过来改字体，省得从头设计。", "reuse"),
        ("样板间的菜单从旧版拿过来改一改，少做两个页面。", "reuse"),
        ("请估算搬机柜的用工量。", "estimate"),
        ("抽检页面拿旧版改几个条件，能省一周。", "reuse"),
        ("原厂没批接口权限，自动部署程序无法运行。", "dependency"),
        ("旧脚本接着用能省工时。可是客户没开授权，脚本无法执行。", "reuse dependency"),
        ("对方打回我们昨天交的验收材料，要求重新核对再送审。", "rework"),
        (
            "甲方打回了我们昨天的报表，要重新核对。后面还要免费加个合同外的功能。",
            "scope rework",
        ),
        ("甲方说加安装培训，后来确认本来就列入合同了。", ""),
        ("甲方说加安装培训，后来确认本来就列入合同了。现在又要免费加巡检。", "scope"),
        ("客户本来就在合同里写明需要出两版。", ""),
        ("上一轮的配置绝对别拿来用，模板也不适用。", ""),
        ("旧模板不能用，沿用新项目里做好的底稿可以省几天。", "reuse"),
        ("姐姐想自己手工做一个陶罐，再上一层釉需要返工吗？", ""),
        ("我给爷爷的山水画装裱，能把旧画框复用一下吗？", ""),
        ("客户的陶瓷展厅屏幕验收被打回，必须返工。", "rework"),
        (
            "客户让我们复用之前的图表，只要换数据。原厂没给账号，做不了。",
            "reuse dependency",
        ),
        (
            "请估算下个服务期维护工作量。上期交付的项目预算30万，实付30万。",
            "estimate stable",
        ),
    ],
)
def test_distinguish_actions_from_incidental_objects(text, expected):
    check(text, expected)
