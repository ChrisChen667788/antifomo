"""Exercise handover projections without file-backed scenarios or business writes."""

import json
from copy import deepcopy

import pytest
from enterprise_chain_state import advance
from enterprise_responsibility import apply_responsibility
from test_enterprise_lifecycle import assert_consistent, seed


def answer(text, role="交付"):
    return apply_responsibility(text, advance(text, seed(text), role), role)


TEAMS = "销售跟客户谈合同外的新增要求，售前估算人天，交付负责返工，服务负责复用旧脚本。"


@pytest.mark.parametrize(
    "role, expected",
    [("销售", "scope"), ("售前", "estimate"), ("交付", "rework"), ("服务", "reuse")],
)
def test_explicit_role_overrides_viewer(role, expected):
    text = TEAMS + f"只看{role}的任务。"
    assert_consistent(text, answer(text, "销售"), expected)


@pytest.mark.parametrize("role", ["销售", "售前", "交付", "服务"])
def test_viewer_alone_does_not_filter(role):
    text = TEAMS + "交班还有哪些事项？"
    baseline = advance(text, seed(text), role)
    assert (
        apply_responsibility(text, deepcopy(baseline), role)["routes"]
        == baseline["routes"]
    )


@pytest.mark.parametrize(
    "suffix,expected",
    [
        ("售前还要跟进哪些工作？", ""),
        ("只看交付的工作。", "estimate"),
        ("只看销售手里的任务。", "scope"),
        ("现在还有哪些任务？", "scope estimate"),
        ("人天又转给服务。只看交付的任务。", ""),
        ("人天又转给服务。只看服务的任务。", "estimate"),
        ("如果人天转给服务，就由服务负责。只看交付。", "estimate"),
        ("人天没有转给服务。只看交付。", "estimate"),
    ],
)
def test_team_transfer(suffix, expected):
    text = "销售负责合同外培训，售前估算人天。估算转给交付。" + suffix
    assert_consistent(text, answer(text), expected)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("客户要求免费加合同外报表，客户撤回了，后来又要做。交接要保留什么？", "scope"),
        ("客户提出合同外加项，客户撤回。如果恢复需求，就照做。交接有哪些任务？", ""),
        ("客户提出合同外加项，客户撤回。并未恢复需求。交接有哪些任务？", ""),
        ("售前想沿用旧手册。主管叫停复用，随后又同意照旧使用。还有哪些待办？", "reuse"),
        ("交付负责返修错字，售前估算人天。错字已修完。交接要留哪些事？", "estimate"),
        (
            "售前估算人天，服务负责返修故障。测算改由客户自行负责。还要交接什么？",
            "rework",
        ),
        ("销售等客户发账号，交付等厂家提供证书。账号到齐，只看销售这边。", ""),
        (
            "销售等客户发账号，交付等厂家提供证书。账号到齐，只看交付这边。",
            "dependency",
        ),
        (
            "客户没给账号，厂家没给证书。客户承诺明天给账号，证书已收到。交接还要跟什么？",
            "dependency",
        ),
        ("客户没给账号，厂家没给账号。厂家账号已收到。交接还要跟什么？", "dependency"),
        ("客户没给账号，厂家没给证书。已拿到账号，证书也已收到。交接还要跟什么？", ""),
    ],
)
def test_only_effective_events_remain(text, expected):
    assert_consistent(text, answer(text), expected)


@pytest.mark.parametrize("source", ["reviewed", "selected", "project"])
def test_human_scope_and_negative_decisions_survive(source):
    text = "银梧项目销售负责合同外新要求，售前估算人天。只看售前。"
    base = advance(text, seed(text), "交付")
    base["routes"]["scope"] = source
    base["routes"].pop("estimate", None)
    base["excluded"] = ["estimate"]
    result = apply_responsibility(text, base, "交付", {"estimate"})
    assert result["routes"]["scope"] == source
    assert "estimate" not in result["routes"]
    assert "estimate" in result["excluded"]
    assert "银梧" not in json.dumps(result, ensure_ascii=False)


def test_no_ledger_mutation():
    text = "客户想加合同外的工作。估算转给售前。预算三万元，已付两万元，还有尾款未结。"
    before = advance(text, seed(text), "售前")
    assert before["comparison"]["status"] != "absent"
    assert apply_responsibility(text, deepcopy(before), "售前") == before


@pytest.mark.parametrize(
    "suffix, expected",
    [
        ("我是服务组成员，我们组今天要办什么？", "estimate reuse"),
        ("我在交付组，单看本组，还有哪些事？", "rework"),
        ("站在销售组的角度，只列本组要跟进的事。", "scope"),
        ("我代表售前组问，本组还有哪些工作？", ""),
        ("作为售前，交付组有哪些任务？", "rework"),
        ("我组要处理哪几项？", "estimate reuse"),
    ],
)
def test_team_viewpoint_and_recipient_continuations(suffix, expected):
    text = (
        "销售组负责合同外加项，交付组负责返工。售前把联调准备交给服务组，要求用上期的操作指南，并预估投入人数。"
        + suffix
    )
    assert_consistent(text, answer(text, "服务"), expected)


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "客户取消合同外的上门培训，又把原需求提回来了。客户再次要求加做，同时要报出培训人数。销售组还有什么任务？",
            "scope estimate",
        ),
        (
            "客户放弃了合同外增设一线支持的提议，决定改回原合同内的安排。售前要估算上线人天。售前还要做什么？",
            "estimate",
        ),
        (
            "客户要求恢复原合同内的服务。现在需要给出驻场人员数量。服务有什么任务？",
            "estimate",
        ),
        ("运营故障要返修，后来关单，今天工单重开。服务这边还要处理什么？", "rework"),
        ("售前预估实施人数，主管刚刚明确免了。作为售前，我组要做什么？", ""),
        (
            "售前准备复用旧模板，后来取消了复用。现在项目重启，没有再批准复用。售前还有哪些事？",
            "",
        ),
        (
            "售前准备复用旧模板，后来取消了复用。现在项目重启，主管确认还用原有模板。售前还有哪些事？",
            "reuse",
        ),
        (
            "服务要用上次的演示脚本。客户还没交付登录口令。服务还要跟进哪些事？",
            "reuse dependency",
        ),
        (
            "销售去等园区的进场许可，实施组要等客户发来授权书。授权书已收到。我是交付组的，本组还要跟进哪些事？",
            "",
        ),
    ],
)
def test_current_duty_depends_on_confirmed_changes(text, expected):
    assert_consistent(text, answer(text), expected)


@pytest.mark.parametrize(
    "outcome,expected",
    [
        ("今天验收通过", ""),
        ("今天验收未通过", "reuse"),
        ("验收结果还没出来", ""),
        ("如果验收通过就通知客户", ""),
        ("预计验收通过", ""),
    ],
)
def test_exclusive_branches_need_a_confirmed_outcome(outcome, expected):
    text = (
        "约好新平台通过验收就停用旧方案，否则继续沿用旧方案。"
        + outcome
        + "。交付还负责哪些事？"
    )
    assert_consistent(text, answer(text), expected)


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "售前需要算出三个城市采用统一部署方式后的总工时。另一名同事要复用旧方案。两件事怎么跟？",
            "estimate reuse",
        ),
        (
            "现场技术员已经完成巡检人力测算。验收准备转给服务组，厂商还没交白名单。",
            "dependency",
        ),
        ("销售提交前发现人天漏了驻点培训，要重新核算。工时测算转给售前。", "estimate"),
        (
            "原来的工时漏了培训，需要重新估算。客户验收还发现有报表错列要求返工。",
            "estimate rework",
        ),
        ("售前收到了原先缺的资料。工期测算改由交付组负责。", "estimate"),
        (
            "售前收到了原先缺的资料，客户那边还有证书没给。交班还有什么事？",
            "dependency",
        ),
        (
            "售前还没收到此前缺的测试账号。工时估算还需继续。接班还要做什么？",
            "dependency estimate",
        ),
        ("旧版导出错误已修复。甲方又要求免费加合同外的批注功能。怎么答复？", "scope"),
        (
            "旧版导出错误已修复。复验时又报错了，必须返工。甲方又要求免费加合同外功能。",
            "scope rework",
        ),
    ],
)
def test_status_is_bound_to_the_correct_work(text, expected):
    assert_consistent(text, answer(text), expected)


@pytest.mark.parametrize(
    "source, expected",
    [("learned", False), ("project", True), ("selected", True), ("reviewed", True)],
)
def test_a_transfer_is_not_evidence_for_an_extra_deliverable(source, expected):
    text = "客户没给授权文件，预估联调人天的任务转给售前。还有什么待办？"
    result = advance(text, seed(text), "售前")
    result["routes"]["scope"] = source
    out = apply_responsibility(text, result, "售前")
    assert ("scope" in out["routes"]) is expected
    assert {"estimate", "dependency"} <= out["routes"].keys()


def test_fixed_but_pending_retest():
    from enterprise_structured import route

    pending = (
        "导出乱码已经修好了，可客户的测试环境还没恢复，复验只能等着，这个进度怎么报？"
    )
    assert_consistent(pending, route(pending), "dependency rework")


@pytest.mark.parametrize("speaker,done", [("周工", True), ("沈工", False)])
def test_only_estimator_can_settle_the_forecast(speaker, done):
    text = f"请周工估一下上线需要多少人天。{speaker}已经报了数，客户还没提供测试账号。"
    output = answer(text)
    assert ("estimate" in output["routes"]) != done
    assert "dependency" in output["routes"]


def test_new_script_is_not_reuse_without_prior_asset():
    text = "客户没给字段清单，接口对接受阻。请粗算一下转换脚本要写几个人日。"
    result = answer(text)
    assert "estimate" in result["routes"]
    assert "reuse" not in result["routes"]


def test_completion_and_verified_recurrence():
    text = "服务人员确认同步故障已经修好。工单可以关了。"
    assert "rework" not in answer(text)["routes"]
    text += "回归又发现老问题，需要修掉。"
    assert "rework" in answer(text)["routes"]


@pytest.mark.parametrize(
    "text",
    [
        "对账接口的漏单问题修完了，要等支付公司给回放数据才能复测，工单现在该放在哪个状态？",
        "对账差一分钱那个问题改完了，可银行没回传测试流水，财务这边还没法复验，谁去追？",
        "学生选课一到整点就闪退，这个故障修完了该拿什么场景回归？",
    ],
)
def test_retest_is_still_open(text):
    from enterprise_structured import route

    assert "rework" in route(text)["routes"]
