"""Handover invariants independently of any evaluation manifest."""

import json
from copy import deepcopy

import pytest
from enterprise_discourse import reconcile
from enterprise_lifecycle import advance
from enterprise_structured import _route


def seed(text):
    prior = _route(text)
    return reconcile(text, prior, "交付", protect=set(prior["excluded"]))


def assert_consistent(text, result, expected):
    keys = result["routes"].keys()
    assert keys == set(expected.split())
    assert not keys & set(result["excluded"])
    assert text not in json.dumps(result, ensure_ascii=False)
    if result.get("transitions"):
        assert not result["guidance"]["options"]
        for row, part in zip(result["events"], result["segments"], strict=True):
            assert row["part"] == part["part"]
            assert row["causes"] == part["accepted"]
            assert set(row["causes"]) <= keys
            assert not set(part["accepted"]) & set(part["excluded"])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("客户想免费加合同外导出。该要求已经撤回。", ""),
        ("客户想免费加合同外导出。该要求已经撤回。现在又说这项还是得加。", "scope"),
        ("客户希望免费加合同外通知，需求还没撤回。", "scope"),
        ("客户要加合同外的推送。假如他们撤回就不用做了。", "scope"),
        ("客户要加合同外的推送。客户预计明天撤回。", "scope"),
        ("供应商没给证书，资料已经给齐。", "dependency"),
        ("客户没给账号，账号已经开了。", ""),
        ("客户没给账号，账号已经开了。刚才账号又失效了。", "dependency"),
        ("我们想沿用旧的培训课件。课件改成从零编写。", ""),
        ("我们想沿用旧的培训课件。课件改成从零编写。现在还是想复用。", "reuse"),
        ("上线需要多少人天？工作量已敲定。", ""),
        ("上线需要多少人天？工作量已敲定。又要重估部署人天。", "estimate"),
        ("交付的后台报错了，需要返工。问题已经修好并通过复验。", ""),
        (
            "交付的后台报错了，需要返工。问题已经修好并通过复验。缺陷又复发了。",
            "rework",
        ),
        ("客户要加合同外内容，设备商没交账号。当前只想问如何催。", "dependency"),
        ("原厂欠测试账号，客户还要加合同外报表。目前只想查加项。", "scope"),
        ("本周客户提出合同外的新增报表，刚刚取消了。另想沿用旧的接口脚本。", "reuse"),
        (
            "客户要加合同外的运维，厂商没有发证书。客户撤回要求，厂商没给证书。",
            "dependency",
        ),
        ("下周实施需要估几个人天？如果人力定下来就不用估了。", "estimate"),
        ("现在要复用上次的验收文档，决定放弃旧文档，从头写。", ""),
        ("客户要免费加合同外对账。现在已撤回。上期预算八万元，已付八万元。", "stable"),
        (
            "客户想免费加合同外培训。供应商没给账号。但客户已撤销培训，原厂还没发密钥。",
            "dependency",
        ),
    ],
)
def test_sequential_updates(text, expected):
    before = seed(text)
    result = advance(text, before, "交付")
    assert_consistent(text, result, expected)
    assert not result["guidance"]["question"]


@pytest.mark.parametrize("source", ["selected", "reviewed", "project"])
def test_human_decisions_are_immutable(source):
    text = "客户要免费加合同外处理。该要求已撤回。"
    data = seed(text)
    data["routes"]["scope"] = source
    snapshot = deepcopy(data)
    assert advance(text, data, "交付", set()) == snapshot


def test_human_dismissal_survives_reopen():
    text = "客户想免费加合同外推送。已撤回。现在又说这项还是得加。"
    data = seed(text)
    data["routes"].pop("scope", None)
    data["excluded"] = ["scope"]
    assert "scope" not in advance(text, data, "交付", {"scope"})["routes"]


def test_fiscal_clarification_and_privacy():
    text = "玉山测试客户想免费加合同外对账。客户已经撤了。预算八万元，已付八万元，还有尾款没付。"
    before = seed(text)
    expected = deepcopy(before["comparison"])
    result = advance(text, before, "交付")
    assert result["comparison"] == expected
    assert result["guidance"]["origin"] == "ledger"
    assert result["guidance"]["question"]
    assert result["transitions"]
    assert not any(
        secret in str(result["transitions"]) for secret in ("玉山", "八万", "对账")
    )
    assert_consistent(text, result, "")


@pytest.mark.parametrize(
    "q,label",
    [
        ("打算沿用去年那套巡检脚本，没必要再从头写。", "reuse"),
        ("场地方没给确认函，敲定后得留多少工时？", "estimate"),
        (
            "下阶段培训需多少人天帮估算下。前期接入已经完工，核准与实耗都是32人天。",
            "estimate",
        ),
    ],
)
def test_preserve_unresolved_forecasts_and_negation(q, label):
    from enterprise_structured import route

    assert label in route(q)["routes"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "原定只供一套纸质稿，甲方今天确认要补到各门店。设计稿里又把型号拼错了，得重新导出。",
            "scope rework",
        ),
        ("客户想把合同中原定的远程验收改为逐家门店验收。", "scope"),
        ("甲方想把原定的录播课程改成两期现场班。现在双方确认按原约定交付。", ""),
        ("客户提出把原定合同里的在线支持改为上门培训。决定恢复在线支持。", ""),
        ("上次交付的门票把日期印错了，得重新印一批。修好后已经通过复核。", ""),
        (
            "供应商还没确认人员名单，进场停了。名单已经确认，改问部署要多少人天。",
            "estimate",
        ),
        ("项目还要估录入工作量，先别估了，等供应商发证书。", "dependency"),
        ("工期得估多少人天？这轮不用报工时了。", ""),
        ("开发和测试分别估一下，部署大概多少人天？", "estimate"),
        (
            "客户想加一套合同外的培训，如何估人天？如果取消这个需求，就不用估了。",
            "scope estimate",
        ),
        ("合同只签制作画册，客户临时要求加赠海报。后来他们决定自己做了。", ""),
        ("客户想免费加培训，培训需求撤回。后来又正式加回来了。", "scope"),
        ("原厂没给脚本，暂时不能发布。", "dependency"),
        ("可以把上回做的检查表用到原有的培训里省点事吗？", "reuse"),
        ("想把旧的排版公式用到这次校对里省点人工。", "reuse"),
        ("原厂没给条码，客户没发授权书。授权书已经签收，条码还没消息。", "dependency"),
        (
            "原厂没给条码，客户没发授权书。授权书已经签收，条码还没消息。条码刚补齐。",
            "",
        ),
        ("客户要求把原定的培训扩到全国。预算五万，实际三万。", "scope"),
        (
            "客户要在合同外加送一份报告。这份报告已经取消了，想用原有的脚本省点手工制表。",
            "reuse",
        ),
        ("帮我估一下翻译施工手册需要几个人？", "estimate"),
        ("填单时把数量录错，必须重新导出。", "rework"),
        ("测试时把接口地址写反了，得回去改。", "rework"),
        (
            "客户提出合同外需求，我们要估开发人天。先别估，等厂商发证书。",
            "scope dependency",
        ),
        (
            "客户要求加合同外的电子版。先别估工时。厂商还没开接口权限。",
            "scope dependency",
        ),
        ("客户提出原来约定的一次验收改成分批验收。甲方说只是假设变更，暂时不改。", ""),
        ("客户把合同预算调整为十万元，已付十万元。", "stable"),
        (
            "客户要求改变原定的交付范围，增加一个项目。原厂没给账号。",
            "scope dependency",
        ),
        ("客户要求修改原合同范围，原本只做安装，现在扩展到培训。", "scope"),
        (
            "旧项目的营销素材想复用。另一个项目里的广告词写反了，设计图要重画。",
            "reuse rework",
        ),
    ],
)
def test_activity_changes_and_distinct_deliverables(text, expected):
    result = advance(text, seed(text), "交付")
    assert_consistent(text, result, expected)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "客户还没发测试账号，联调卡着。原先交给我的工时估算，主管通知取消了。",
            "dependency",
        ),
        (
            "客户想要额外加一个合同外报表。工时估算交给我。主管决定取消报表。",
            "estimate",
        ),
        ("客户临时想加一个合同外的说明页，后来取消了。今天对方再次正式提出。", "scope"),
        ("原先撤回的合同外功能，刚才客户决定重新提出。", "scope"),
        (
            "合同外的培训已撤回。今天客户又提了出来。我们还要估部署人天。",
            "scope estimate",
        ),
        (
            "客户要求保留合同外培训。曾想试试老课件能不能直接套，试用后决定放弃。",
            "scope",
        ),
        ("若客户批准才做返工，现在尚未批准。仍要估安装工时。", "estimate"),
        ("如果客户同意，就复用以前的脚本。目前还没同意。现场还要估人天。", "estimate"),
        (
            "只有复验失败后才安排返修，目前还没出结果。客户想沿用上个项目的脚本。",
            "reuse",
        ),
        ("客户说下期再讨论合同外功能，现在要估上线人天。", "estimate"),
        (
            "如果客户确认，就复用老课件。刚刚已经确认。还要估实施人天。",
            "reuse estimate",
        ),
        (
            "客户确认要返工旧系统。若客户批准才安排另一处返工，那里暂时还没批准。",
            "rework",
        ),
        ("客户承诺提供测试证书。现在尚未提供。联调无法开始。", "dependency"),
        ("客户承诺提供白名单。团队还没有给测试报告，联调无法开始。", ""),
        ("客户之前答应发账号，到现在还是没提供。现场没法联调。", "dependency"),
        (
            "原先要等供应商交新版脚本。现在改用上个项目的脚本，我们已经用它开工了。",
            "reuse",
        ),
        (
            "原先要等供应商交新版脚本。现在改用上个项目的脚本，我们已经用它开工了。但是客户还没发密码，远程登录卡住。",
            "reuse dependency",
        ),
        (
            "原来等客户发接口文档，后来确认改用旧文档。还没真正开工。",
            "reuse dependency",
        ),
        (
            "如果老板同意就要重新估算工作量。还没同意。客户现在要加合同外的文案。",
            "scope",
        ),
        ("当前缺供应商的密钥。若客户同意才安排返工，客户还没同意。", "dependency"),
        (
            "原厂没给账号，客户没有批准具体改造。如果客户批准，就复用上一次的模板。",
            "dependency",
        ),
        ("客户还没有确认是否重做。现在仅需要估一下现场所需人天。", "estimate"),
        (
            "客户要求新增的合同外培训还要做。原来要算实施工时，昨天主管取消了这项估算。",
            "scope",
        ),
        (
            "上次提过的合同外报表先搁置，下次再讨论。眼下还在等原厂发密钥。",
            "dependency",
        ),
        (
            "原厂没给密钥，我们没法上线。假如客户同意才安排返修，客户还没确认。",
            "dependency",
        ),
    ],
)
def test_conditional_tasks_and_handover_decisions(text, expected):
    result = advance(text, seed(text), "交付")
    assert_consistent(text, result, expected)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("原厂没给接口文档，联调没法继续。刚发来的只是截图。", "dependency"),
        ("现场要等客户提供原件。刚收到的只是复印件，仍然开不了工。", "dependency"),
        ("原厂没给接口文档，联调没法继续。刚发来了接口文档。", ""),
        ("售前要估上线工作量。改由客户自行估算。", ""),
        ("实施要估现场值守工时。今天测算工作转交给同组同事。", "estimate"),
        ("现场要估人天，客户另要加合同外培训。估算改由甲方负责。", "scope"),
        ("原厂还没给网络权限，部署停了。还得给出预计工时。", "dependency estimate"),
        ("客户没给设计规范，制作停了。规范刚到。接下来想复用之前的模板。", "reuse"),
        (
            "客户想用老项目的演示环境。后来要求用新环境。还在等甲方给账号。",
            "dependency",
        ),
        ("客户退回了交付文档，字段有误，文档尚未修改。", "rework"),
        (
            "客户答复原厂批准了账号。今天确认申请被驳回。拿不到账号无法部署。",
            "dependency",
        ),
        ("验收被打回，要返工。复测已确认问题已解决。", ""),
        ("我们需重做模块。客户刚确认复验通过的是另一批。", "rework"),
        ("供应商没交数据，调试停了。客户撤回了合同外加项的要求。", "dependency"),
        ("原厂没给密钥，部署暂停。收到的是手册，仍然无法开始。", "dependency"),
        ("合同外培训要加，现场还要估人天。刚撤掉了测算要求，培训照旧。", "scope"),
        ("项目要预估安装工时，甲方还没给接口。现在改由甲方自行测算。", "dependency"),
        (
            "客户退回交付的报告，要修复。资料还缺甲方提供的流水。刚收到全部流水。",
            "rework",
        ),
    ],
)
def test_specific_prerequisite_and_owner(text, expected):
    result = advance(text, seed(text), "交付")
    assert_consistent(text, result, expected)


@pytest.mark.parametrize(
    "text",
    [
        "客户原来取消了免费加场的要求，我们在等供应商确认名单。供应商已发名单，客户再次要求免费增加两次演练。",
        "甲方先撤回无偿加装一台的要求，施工一直在等入场许可。入场许可批下来了，甲方重新提出无偿加装。",
    ],
)
def test_explicit_renewal_after_distinct_input_arrives(text):
    from enterprise_structured import route

    assert_consistent(text, route(text), "scope")
