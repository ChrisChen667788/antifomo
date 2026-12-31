"""No holdout or project observations in these development tests."""

from copy import deepcopy

import pytest
from enterprise_context_transfer import suggest
from enterprise_context_trial import SOURCES, Source, compare, peers


def test_transfer_trial():
    report = compare()
    for row in report.values():
        assert row["V20"] == {"correct": 5, "wrong": 0, "missing": 0}
    for name in ("alias", "paraphrase"):
        assert report[name]["V19"]["missing"] == 5


@pytest.mark.parametrize(("role", "phrase", "cause"), SOURCES)
def test_exact_and_spacing(role, phrase, cause):
    data = peers()
    assert suggest(data, phrase, role) == [cause]
    assert suggest(data, "项目" + " ".join(phrase), role) == [cause]
    assert not suggest(data, "项目别查" + phrase, role)
    assert not suggest(data, phrase + "演练", role)
    assert not suggest(data, phrase, "售前" if role == "交付" else "交付")
    assert data == peers()


def test_no_majority_override_or_stable():
    a, b = peers()
    q = "项目要回炉"
    assert suggest([a, b], q, "交付") == ["rework"]
    third = deepcopy(a)
    third["source"] = "third"
    third["entries"][0]["add"] = "scope"
    for data in ([a], [a, a], [a, b] * 16, [a, b, third], [a, None]):
        assert not suggest(data, q, "交付")
    b["entries"][0]["exceptions"].append("白鹭折返样板房")
    assert not suggest([a, b], "项目样板房要回炉", "交付")
    assert not suggest([a, b], "项目回炉后等闸", "交付")
    for row in (a, b):
        row["entries"][0]["add"] = "stable"
    assert not suggest([a, b], q, "交付")


@pytest.mark.parametrize(
    "change", ["unshare", "role", "region", "basis", "expiry", "withdraw"]
)
def test_rebuild_after_grant_or_scope_change(change):
    source = Source("third")
    source.release(*SOURCES[0])
    other = peers()[0]
    q = "交付需要重走流程"
    assert suggest([other, source.snapshot()], q, "交付") == ["rework"]
    if change == "role":
        source.grants.pop("other")
    elif change == "region":
        from enterprise_calibration import shared

        assert not shared(dict(source.ctx("other"), region="south"), source.s)
        return
    elif change == "basis":
        source.basis = "v2"
    elif change == "expiry":
        source.now = source.row()["expires"]
    else:
        source.act(change)
    assert not source.snapshot()
    assert not suggest([other], q, "交付")


def test_negative_outside_anchor_prevents_expansion_without_copying_sample():
    from enterprise_calibration import _shared_entry

    role, term, _ = SOURCES[0]
    src = Source("demo")
    key = src.release(*SOURCES[0])
    row = deepcopy(src.s["rows"][key])
    row["samples"]["extra"] = {"positive": False, "phrase": "交付回炉冷却"}
    older = _shared_entry(dict(src.ctx(), _generation=19), row)
    entry = _shared_entry(src.ctx(), row)
    assert entry == dict(older, literal_only=True)
    assert "冷却" not in str(entry)
    data = peers()
    data[0]["entries"][0] = entry
    assert not suggest(data, "交付回炉冷却", role)
    assert suggest(data, term, role) == ["rework"]


@pytest.mark.parametrize(
    ("role", "question", "cause"),
    [
        ("交付", "竣工验收被拒收，钢梁得重新焊过", "rework"),
        ("交付", "发版流程还得等法务审完才能动", "dependency"),
        ("销售", "客户原先只买包装，现在让顺便拍短视频", "scope"),
        ("售前", "投标前测算下驻场人数和天数", "estimate"),
        ("服务", "服务部把去年那份培训资料改了两段就发给新员工", "reuse"),
    ],
)
def test_condition_and_subsequent_action(role, question, cause):
    from enterprise_context_transfer import blocked

    assert not blocked(question)
    assert suggest(peers(), question, role) == [cause]
    assert not suggest(peers(), "我们来场演习。" + question, role)


@pytest.mark.parametrize(
    "q",
    [
        "做下角色扮演，客户要求顺手再加个发票功能",
        "假期和朋友骑车走回头路怎么选路线",
        "销售人员下班后顺路搭车去旅行",
        "交付同事只写了“沙海”，能看出什么吗",
    ],
)
def test_obvious_non_work_is_blocked_before_matching(q):
    from enterprise_context_transfer import blocked

    assert blocked(q)


@pytest.mark.parametrize(
    ("role", "q"),
    [
        ("交付", "项目要等批复的说法已撤销"),
        ("售前", "项目只核对实际耗时，未曾估工"),
        ("销售", "顺带做安装这项原本就在合同里"),
        ("服务", "项目从零起草服务手册，未曾借旧底子"),
    ],
)
def test_negative_status_is_not_a_private_activity(role, q):
    from enterprise_context_transfer import blocked

    assert not blocked(q)
    assert not suggest(peers(), q, role)


@pytest.mark.parametrize(
    ("q", "role"),
    [
        ("这家餐馆叫回炉，交付组几点见？", "交付"),
        ("给客户签字之前想问问，走路到新大楼脚程几分钟？", "售前"),
        ("开发同事定了聚餐地址，店名叫借旧底子，怎么走？", "服务"),
        ("公司沙盘教学让同事分别扮甲方和销售，谈顺带开发的事", "销售"),
    ],
)
def test_real_world_names_and_distances_cannot_be_inferred_from_role(q, role):
    from enterprise_context_transfer import blocked

    assert blocked(q)
    assert not suggest(peers(), q, role)


@pytest.mark.parametrize("phrase", ["不用从头写", "不必重新编", "无需再做一套"])
def test_only_negating_new_work_can_support_reuse(phrase):
    message = "巡检发现上次做的课件改两页就能用，" + phrase
    assert suggest(peers(), message, "服务") == ["reuse"]
    for negative in ["不用旧版", "没有照搬", "这类事不用查", "不要推送"]:
        assert not suggest(peers(), message + "，" + negative, "服务")


@pytest.mark.parametrize(
    ("q", "role", "cause"),
    [
        ("交来的宣传片被要求下架重新剪，送审批次怎么填", "交付", "rework"),
        ("对方没发材料，我们接不进生产网，会上怎么汇报进度", "交付", "dependency"),
        ("报价前预估现场要投多少工时", "售前", "estimate"),
        ("谈判时又要买断全部组件却要求价格不变", "销售", "scope"),
        ("巡检发现有新要求，把老版的说明复制过来改几行就能发", "服务", "reuse"),
    ],
)
def test_evidence_without_explicit_job_title(q, role, cause):
    assert suggest(peers(), q, role) == [cause]
    assert not suggest(peers()[:1], q, role)
