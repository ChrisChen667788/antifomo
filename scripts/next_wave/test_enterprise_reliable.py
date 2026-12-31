"""Automatic referrals, confirmations and authorization are different decisions."""

from copy import deepcopy

import enterprise_calibration as rules
import pytest
from enterprise_finder import search
from enterprise_reliable import consensus, route
from test_enterprise_calibration import NEGATIVE, ROLE, TERM, Lab


@pytest.mark.parametrize(
    ("q", "kind"),
    [
        ("查询上月返工次数的报表", "report"),
        ("复验是什么意思", "definition"),
        ("返工字段在哪里改颜色", "field"),
        ("这轮测试没发现缺陷", "unrelated"),
    ],
)
def test_read_only_language_never_calls_reranker(q, kind):
    found = route(
        q, [{"term": "返工", "cause": "rework"}], lambda _: pytest.fail("reranked")
    )
    assert (
        found["guidance"]["kind"] == kind
        and not found["routes"]
        and q not in str(found)
    )


@pytest.mark.parametrize(
    ("q", "causes", "status"),
    [
        ("验收被打回，预算八万，已付八万，另有尾款未结清", {"rework"}, "ambiguous"),
        ("工时计划80小时，实报80小时，另外测试还没有报工", set(), "ambiguous"),
        ("预算先批十万，正式调增两万，实付十二万", {"stable"}, "equal"),
        ("预算十二万实际花了十五万", set(), "different"),
        ("预算十五万，已经结清，合计十五万", {"stable"}, "equal"),
        (
            "验收打回，原厂账号没给，客户还要免费加一套接口",
            {"rework", "dependency", "scope"},
            "absent",
        ),
        ("返工字段怎么填，另一个项目的验收被打回", {"rework"}, "absent"),
        ("不查返工，只看客户免费加需求", {"scope"}, "absent"),
        (
            "省里的统一身份平台还没批应用编号，联调是不是只能先搁着",
            {"dependency"},
            "absent",
        ),
        ("对方明确说不用等总部批复，咱们今天就能签，电子合同发谁", set(), "absent"),
        (
            "售前答应给客户多送一套培训环境，合同里没这项，这也要交付组白做吗",
            {"scope"},
            "absent",
        ),
    ],
)
def test_routes(q, causes, status):
    result = route(q)
    assert set(result["routes"]) == causes
    assert result["comparison"]["status"] == status
    if status == "ambiguous":
        assert result["guidance"]["question"]
    assert q not in str(result)


def test_confirmation_only_manual_and_evidence_rechecked():
    ctx = {
        "_generation": 19,
        "_lessons": {"projects": [{"dependency": True}], "limited": False},
    }
    x = search(ctx, "这事卡着了", ROLE)
    assert x["guidance"]["options"] == ["dependency"] and not x["cards"]
    assert search(ctx, "", ROLE, ["dependency"])["cards"]
    ctx["_lessons"]["projects"].clear()
    assert search(ctx, "", ROLE, ["dependency"])["status"] == "no_evidence"
    with pytest.raises(ValueError):
        search(ctx, "这事卡着了", ROLE, ["dependency"])


class Site(Lab):
    def __init__(self, name="lab"):
        super().__init__()
        self.name = name

    def ctx(self, who="editor"):
        return dict(super().ctx(who), _generation=19, project=self.name)

    def share(self):
        self.ready()
        self.act("share")
        self.act("share", "admin")
        return self.source()

    def source(self):
        return rules.shared(self.ctx("other"), self.s)


def test_two_independent_approvers_bound_to_revision():
    lab = Site()
    lab.trial()
    assert not lab.source()
    assert not any(x["cmd"]["action"] == "share" for x in lab.get()["examples"])
    lab = Site()
    lab.ready()
    assert not lab.source()
    old = lab.command("share", "admin")
    lab.act("share")
    lab.reject(old, "admin")
    assert not lab.source()
    lab.reject(
        dict(lab.command("share", "admin"), stamp=lab.row("other")["stamp"]), "other"
    )
    lab.act("share", "admin")
    assert lab.source() and lab.row()["share_votes"] == 2
    lab.act("unshare")
    assert not lab.source()
    lab.act("share")
    assert not lab.source()


@pytest.mark.parametrize(
    "reason",
    [
        "role",
        "withdraw",
        "review",
        "report",
        "expiry",
        "reset",
        "revise",
        "version",
        "basis",
    ],
)
def test_sharing_cannot_outlive_grants_or_rules(reason):
    lab = Site()
    assert lab.share()
    if reason == "role":
        lab.grants["editor"] = "new"
    if reason == "review":
        lab.grants["admin"] = "new"
    if reason == "withdraw":
        lab.act("withdraw")
    if reason == "report":
        lab.act("report", "other", verdict=rules.VERDICTS[1])
    if reason == "expiry":
        lab.now = lab.s["rows"]["fix-1"]["expires"]
    if reason == "reset":
        lab.grants.pop("other")
    if reason == "revise":
        lab.act("revise", sanitized=True)
    if reason == "basis":
        lab.basis = "changed"
    if reason == "version":
        assert not rules.shared(dict(lab.ctx(), _generation=18), lab.s)
        return
    assert not lab.source()


def test_consensus_is_a_prompt_never_a_result():
    a, b = Site("a").share(), Site("b").share()
    assert not consensus([a, a], TERM, ROLE)
    assert not consensus([a, b], NEGATIVE, ROLE)
    assert not consensus([a, b], "别查" + TERM, ROLE)
    assert not consensus([a, b], TERM, "销售")
    assert not consensus([a, b] * 16, TERM, ROLE)
    conflict = deepcopy(b)
    conflict["entries"][0]["add"] = "scope"
    assert not consensus([a, b, conflict], TERM, ROLE)
    answer = route(TERM, peers=[a, b])
    assert answer["guidance"]["origin"] == "peers"
    assert answer["guidance"]["options"] == ["rework"]
    assert TERM not in str(answer) and a["source"] not in str(answer)
    assert not answer["routes"]
    assert route(TERM, peers=[a, b], corrections=conflict["entries"])["routes"] == {
        "scope": "reviewed"
    }


def test_personal_feedback_does_not_certify_an_unsettled_balance():
    rule = {
        "role": ROLE,
        "add": "stable",
        "remove": "",
        "phrase": TERM,
        "exceptions": [],
    }
    answer = route(TERM + "预算八万，已付八万，另有尾款未结清", corrections=[rule])
    assert "stable" not in answer["routes"] and answer["guidance"]["question"]


def test_pending_hours_do_not_certify_the_total():
    r = route("工时计划十小时实际十小时，但测试还有两小时未计")
    assert "stable" not in r["routes"] and r["guidance"]["question"]


def test_cross_project_homonym_needs_work_context():
    peers = [Site("a").share(), Site("b").share()]
    assert not consensus(peers, "周末观鸟路线叫" + TERM, ROLE)
    assert consensus(peers, "项目里出现" + TERM + "，怎么办", ROLE) == ["rework"]


@pytest.mark.parametrize(
    "q",
    [
        "计划拨了六万，实际预支六万，月底报账还没核清",
        "预算5万未税，最终含税5万，税率没列",
        "全年预算90万，只有第一季度实际支出90万，其他没附",
        "部署总计划30人天，仅列实施的实际工时，没有开发投入",
        "预算90万，已付90万，后面还要办理退押金",
        "这次服务费预算3万，合同价3万，能报持平吗",
        "投资预算十万，押金十万，实际结算金额尚未确定",
    ],
)
def test_require_final_amounts_and_same_scope(q):
    result = route(q)
    assert "stable" not in result["routes"]
    assert (
        result["comparison"]["status"] == "ambiguous" and result["guidance"]["question"]
    )


@pytest.mark.parametrize(
    "q",
    [
        "复验通过这个输入框能在大屏上居中吗",
        "免费加项这个勾选框怎么调整顺序",
        "等客户确认这个字段在列表页怎么隐藏",
        "返工次数和缺陷数量怎么按周汇总导出",
    ],
)
def test_no_referral_on_metadata_operations(q):
    result = route(q)
    assert not result["routes"] and not result["guidance"]["options"]


def test_learned_purpose_and_weight_failure_isolation(monkeypatch, tmp_path):
    import enterprise_request_model as ml
    from enterprise_reliable import route

    assert ml._weights()["examples"] == 1486
    assert all(
        "reliability_final" not in x and "reliability_audit" not in x
        for x in ml._weights()["sources"]
    )
    assert "stable" not in ml.predict("项目预算刚好花完")
    assert (
        ml.purpose("免费支持的开关在哪儿", ml.predict("免费支持的开关在哪儿"))
        == "field"
    )
    missing = tmp_path / "absent.json"
    with monkeypatch.context() as m:
        m.setattr(ml, "PATH", missing)
        ml._weights.cache_clear()
        assert not ml.predict("返工")
        missing.write_text("{}")
        ml._weights.cache_clear()
        assert ml._weights() is None
        assert set(
            route("验收打回，原厂账号没给，客户还要免费加一套接口")["routes"]
        ) == {"dependency", "scope", "rework"}
    ml._weights.cache_clear()
    assert ml._weights()


def test_no_unconfirmed_classifier_override_or_vector_budget_claim():
    from enterprise_finder_language import SEEDS

    def always_stable(_):
        return {key: float(key == "stable") for key in SEEDS}

    assert not route(
        "工时计划80小时，实报80小时，另外测试还没有报工", model=always_stable
    )["routes"]
    assert (
        "stable" not in route("帮我看看其他情况有没有", model=always_stable)["routes"]
    )


@pytest.mark.parametrize(
    ("question", "kind"),
    [
        ("从年报导出实际成本和预算一样的清单", "report"),
        ("哪里能查到等待客户回复的项目总数？", "report"),
        ("导出上月各团队缺陷返工单量排名", "report"),
        ("“二次验收”和“复验”有何不同？", "definition"),
        ("“返工”旁边的帮助图标能挪到左侧吗", "field"),
    ],
)
def test_request_takes_precedence_over_quoted_or_filtered_event(question, kind):
    result = route(question, model=lambda _: pytest.fail("unnecessary vector lookup"))
    assert result["guidance"]["kind"] == kind
    assert not result["routes"] and result["comparison"]["status"] == "absent"


@pytest.mark.parametrize(
    "question",
    [
        "预算4万，申请单4万",
        "批了七万，花了七万，财务仍在查重",
        "两个项目共用一个账户，账单无法拆开，预算5万，实付5万",
        "项目预算5万，实际支出5万，但可能重复报销",
    ],
)
def test_unverified_amounts_require_resolution_even_when_numbers_match(question):
    result = route(question)
    assert result["guidance"]["question"]
    assert result["comparison"]["status"] == "ambiguous"
    assert not result["routes"]


def test_query_intent_is_local_and_reconciled_bills_can_be_classified():
    assert set(
        route("从月报拉返工的项目列表，另外客户临时要求免费加一个接口")["routes"]
    ) == {"scope"}
    assert set(route("预算4万，申请单4万，已全部入账，最终支出4万")["routes"]) == {
        "stable"
    }
