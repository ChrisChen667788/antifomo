"""Clause, evidence and privacy contracts for V17, with no network access."""

from copy import deepcopy

import enterprise_fieldcheck as audit
import enterprise_reasoning as engine
import pytest
from enterprise_finder import search
from enterprise_reasoning import rank, route
from test_enterprise_ops import WORKER, context, later


def scores(**kw):
    return {**dict.fromkeys(engine.SEEDS, 0.0), **kw}


def test_1700_validate_before_analysis():
    for bad in [None, "", " ", "问" * 161, "工\u200d时", "合\n同"]:
        with pytest.raises(ValueError):
            route(bad, model=lambda _: pytest.fail())


def test_1701_preserve_grouping_separator():
    q = "预算１２，０００元，实际花了12000元"
    assert engine.clauses(q) == ["预算12,000元", "实际花了12000元"]
    assert route(q)["routes"] == {"stable": "balance"}


def test_1702_compound_within_one_clause():
    r = route("这次验收打回还得等第三方开接口")
    assert len(r["segments"]) == 1
    assert r["segments"][0]["accepted"] == ["dependency", "rework"]


def test_1703_multiple_causes_with_provenance():
    r = route("验收打回，原厂账号没给，客户还要免费加一套接口")
    assert [s["accepted"] for s in r["segments"]] == [
        ["rework"],
        ["dependency"],
        ["scope"],
    ]
    assert set(r["routes"]) == {"dependency", "rework", "scope"}


def test_1704_scoped_negation():
    r = route("不查返工，只查合同外加项")
    assert list(r["routes"]) == ["scope"] and r["excluded"] == ["rework"]


def test_1705_later_positive_clause():
    r = route("不考虑返工，但是验收打回了")
    assert list(r["routes"]) == ["rework"] and not r["excluded"]


def test_1706_forecast_and_reuse():
    r = route("复用旧模块能省多少工时，还得再派几个人")
    assert set(r["routes"]) == {"reuse", "estimate"}


def test_1707_scope_by_implicit_gift():
    assert list(route("合同没写，客户想白送一个接口")["routes"]) == ["scope"]


def test_1708_provider_is_not_itself_a_blocker():
    assert not route("原厂发布新品新闻")["routes"]
    assert list(route("原厂账号没给")["routes"]) == ["dependency"]


def test_1709_elapsed_is_not_forecast():
    assert list(route("这次还要多少人天")["routes"]) == ["estimate"]
    assert "estimate" not in route("等原厂开通账号耽误了两天")["routes"]


def test_1710_no_equality_inference_from_upper_bound():
    r = route("我们没超预算", model=lambda _: pytest.fail())
    assert r["comparison"]["status"] == "ambiguous" and "stable" not in r["routes"]


def test_1711_amount_does_not_cancel_new_scope():
    assert set(route("预算十万，实际花了十万，还得免费给两家店开权限")["routes"]) == {
        "stable",
        "scope",
    }


def test_1712_explain_without_raw_values():
    result = search({"_generation": 17}, "乌桕项目预算987元，实际花了987元", "交付")
    assert (
        result["comparison"]["basis"]
        and "987" not in str(result)
        and "乌桕" not in str(result)
    )
    assert result["status"] == "no_evidence" and not result["cards"]


def test_1713_project_dictionary():
    q = "紫藤回转"
    assert not route(q)["routes"]
    assert route(q, [{"term": q, "cause": "rework"}])["routes"] == {"rework": "project"}


def test_1714_reviewed_rule_scoping():
    changes = [
        {
            "role": "交付",
            "phrase": "白鹭折返",
            "add": "rework",
            "remove": "",
            "exceptions": ["白鹭折返演练"],
        }
    ]
    assert route("白鹭折返", corrections=changes)["routes"] == {"rework": "reviewed"}
    assert not route("白鹭折返演练", corrections=changes)["routes"]
    assert not route("白鹭折返", role="售前", corrections=changes)["routes"]


def test_1715_skip_off_topic_before_model():
    r = route("上个月的销量是多少", model=lambda _: pytest.fail())
    assert r["fallback_blocked"] and not r["routes"]


def test_1716_one_local_call_for_missing_route():
    calls = []

    def model(text):
        calls.append(text)
        return scores(dependency=0.75)

    r = route("项目乌桕的情况如何", model=model)
    assert len(calls) == 1 and r["routes"] == {"dependency": "semantic"}


def test_1717_require_score_and_margin(monkeypatch):
    monkeypatch.setattr(engine, "sparse", lambda _: scores())
    for v in [
        scores(scope=0.204),
        scores(scope=0.215),
        scores(scope=0.5, rework=0.45),
        scores(scope=0.55, other=0.46),
    ]:
        assert rank("项目", lambda _, v=v: v) == (None, "abstained")


def test_1718_never_promote_other_or_infer_balance(monkeypatch):
    monkeypatch.setattr(engine, "sparse", lambda _: scores())
    for k in ["stable", "other"]:
        assert rank("项目", lambda _, k=k: scores(**{k: 0.92})) == (None, "abstained")


def test_1719_malformed_or_timeout_falls_back(monkeypatch):
    monkeypatch.setattr(engine, "sparse", lambda _: scores(rework=0.6))

    def timeout(_):
        raise TimeoutError

    for model in [
        timeout,
        lambda _: scores(scope=float("nan")),
        lambda _: {},
        lambda _: scores(reuse=True),
    ]:
        assert rank("项目", model) == ("rework", "unavailable")


def test_1720_disagreement_is_visible(monkeypatch):
    monkeypatch.setattr(engine, "sparse", lambda _: scores(rework=0.6))
    assert rank("项目", lambda _: scores(reuse=0.7)) == (None, "disagreement")


def test_1721_manual_filter_does_not_send_draft():
    c = {"_generation": 17, "_finder_model": lambda _: pytest.fail()}
    assert search(c, "", "售前", ["estimate"])["routes"] == {"estimate": "selected"}
    with pytest.raises(ValueError):
        search(c, "内部草稿", "售前", ["estimate"])


def window():
    c = context()
    s = {}
    audit.run(
        c, s, {"action": "open", "reviewer": WORKER, "kind": audit.KINDS[0], "hours": 2}
    )
    return c, dict(c, actor=WORKER), s


def agree(peer, s):
    return {
        "action": "confirm",
        "stamp": audit.visible(peer, s)["stamp"],
        "consent": True,
    }


def test_1722_bound_to_two_people_and_time():
    c, p, s = window()
    assert not audit.visible(c, s)["can_compare"]
    with pytest.raises(ValueError):
        audit.run(c, s, agree(p, s))
    audit.run(p, s, agree(p, s))
    assert audit.visible(later(c, 7199), s)["can_compare"]
    assert not audit.visible(later(c, 7200), s)["can_compare"]


def test_1723_consent_and_revocation():
    c, p, s = window()
    with pytest.raises(ValueError):
        audit.run(p, s, dict(agree(p, s), consent=False))
    audit.run(p, s, agree(p, s))
    updated = deepcopy(c)
    updated["_tickets"][WORKER] = "4" * 64
    assert audit.phase(updated, s) == "stale"
    audit.run(p, s, {"action": "close", "stamp": audit.visible(p, s)["stamp"]})
    assert not audit.visible(c, s)["can_compare"]


def test_1724_read_only_discrepancy():
    c, p, s = window()
    audit.run(p, s, agree(p, s))
    original = deepcopy(s)
    c["_practice_search"] = lambda arm, q, role: {
        "routes": ["rework", "scope" if arm == "candidate" else "reuse"],
        "model": "off",
    }
    cmd = {
        "action": "compare",
        "stamp": audit.visible(c, s)["stamp"],
        "redacted": True,
        "role": "服务",
        "expected": ["scope", "rework"],
        "question": "紫藤整改后客户还要加功能",
    }
    for bad in [dict(cmd, redacted=False), dict(cmd, expected=["scope"] * 2)]:
        with pytest.raises(ValueError):
            audit.run(c, s, bad)
    out = audit.run(c, s, cmd)
    assert "紫藤" not in str(out) and s == original
    old = out["comparison"]["baseline"]
    assert old["extra"] == ["reuse"] and old["missed"] == ["scope"]
    assert out["comparison"]["candidate"]["exact"]


@pytest.mark.parametrize(
    "query",
    [
        "工程质量看板的返工率能按车间导出吗",
        "客户数据禁止跨客户复用，能打印保密条款吗",
        "工时系统里只报了七个小时，能补报吗",
        "管理界面里的等待审批字段显示什么颜色",
        "年会抽奖送免费会员码，谁能领取",
    ],
)
def test_administrative_discussion_does_not_trigger_retrieval(query):
    assert not route(query, model=lambda _: pytest.fail())["routes"]


def test_report_language_does_not_erase_followup():
    q = "想看缺陷率统计表，顺便问原厂账号没给，还得再派几个人"
    assert set(route(q)["routes"]) == {"dependency", "estimate"}


@pytest.mark.parametrize(
    "text",
    [
        "研发这季一共用了十五人天，已登记完毕",
        "客户没提加项，只是想查订单编号",
        "这是软件依赖包的版本号，怎么查看",
        "实际花了多少还没核对完，能写执行率百分之百吗",
        "免费试用期结束后数据能保留多久",
        "老方案不用了，谁能发我最新的会议纪要",
        "报表里的连接复用率是什么意思",
    ],
)
def test_distinguish_subject_from_wording(text):
    assert not route(text)["routes"]


def test_total_is_not_reuse():
    assert route("这次一共用了3小时，复用旧代码省了时间")["routes"].get("reuse")


def test_recovery_is_not_a_vendor_blocker():
    assert set(route("客户反馈升级后文档打不开了，修复后怎么复验")["routes"]) == {
        "rework"
    }
