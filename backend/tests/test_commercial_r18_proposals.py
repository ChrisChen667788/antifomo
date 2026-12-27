from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.services import commercial_bid_strategy as strategy
from app.services.commercial_bid_quality import audit, difference, measures
from app.services.commercial_bid_compete import conflicting
from r18_proposal_fixture import scenario, claim
from test_r5_commercial_journey import team as team


def test_22051_permission_and_review_incomplete_requirements(team):
    w = scenario(team)
    path = w["url"]+"?brief=strategy"
    result = w["req"]("editor", "GET", path)
    assert result.status_code == 200, result.text[:200]
    plan = result.json()["plan"]
    assert plan["tasks"][0]["hard"] and plan["tasks"][0]["ready"]
    assert plan["covered"] == 0 and plan["ceiling"] == 2700, plan
    assert w["req"]("external", "GET", path).status_code in (403, 404)
    assert w["req"]("editor","GET",path+"&recovery=true").status_code == 422
    w["send"]("ask", target=w["targets"][0], question="请确认测试窗口？")
    report = w["req"]("editor","GET",path).json()
    assert report["plan"]["verdict"] == "等待外部依据"
    assert report["plan"]["projected"] is None


def test_22052_minutes_bounds_and_stale_simulation_never_writes(team):
    w = scenario(team)
    before = w["read"]()
    values = dict(budget=90, reserve=30)
    result = w["send"]("simulate_bid", **values)
    assert result["plan"]["capacity"] == 90
    w["send"]("simulate_bid", budget=True, reserve=40, expected=422)
    w["send"]("simulate_bid", **values, expected=409, expected_revision=before["revision"]-1)
    w["send"]("simulate_bid", **values, expected=409, effort=[dict(row_id=str(uuid4()), minutes=30)])
    assert w["read"]()["revision"] == before["revision"]


@pytest.mark.parametrize(("quote", "points"), [
    ("评分：本项满分 3.5 分",350), ("本项 ２０ 分",2000), ("处置时限 5 分钟", None),
    ("本项 8 分，每份证明扣 2 分",None), ("最高得分 12 分，分值 6 分",None), ("满分101分",None),
])
def test_22061_explicit_points_only(quote, points):
    assert strategy.point_value(quote) == points


def test_22062_exact_knapsack_and_exclusion_of_unverified_items(team):
    w = scenario(team)
    entries = [dict(row_id=row["id"],minutes=n) for row,n in zip(w["read"]()["rows"][1:],(60,30,30))]
    plan = w["send"]("simulate_bid",budget=60,reserve=30,effort=entries)["plan"]
    assert plan["picks"] == [entry["row_id"] for entry in entries[1:]]
    assert plan["extra"] == 60 and plan["projected"] == 1500
    w["send"]("simulate_bid", budget=60, reserve=0, effort=entries+entries[:1], expected=409)
    view = w["read"]()
    view["clock"] = datetime.now(UTC)+timedelta(minutes=10)
    view["rows"] = []
    assert strategy.scenario(view, [], datetime.now(UTC), reserve=11)["projected"] is None


@pytest.mark.parametrize(("expected","offered","message"),[
    ("P95不超过200毫秒","P95不超过0.2秒",None),
    ("P95不超过200毫秒","P95不超过0.25秒","可能未达标"),
    ("可用率不低于99.9%","可用率不低于99.5%","可能未达标"),
    ("交付不超过3天","交付不超过48小时","核实额外承诺"),
    ("延时小于1秒","延时不超过1000毫秒","可能未达标"),
    ("并发不少于99人","并发不超过99人","约束方向不一致"),
])
def test_22071_normalizes_numeric_constraints(expected,offered,message):
    rule = next(measures(expected)); item = next(measures(offered))
    assert rule[0] == item[0] and difference(rule[1], item[1]) == message


def test_22072_compare_cross_sections_only_when_bound_to_same_measurement():
    c = dict(id="a", ready=True, pin={"quote":"P95不超过200毫秒"})
    first = dict(id="s", criteria=["a"], wording="P95不超过0.2秒")
    second = dict(id="t", criteria=["a"], wording="P95不超过150毫秒")
    book = dict(criteria=[c],sections=[first,second])
    result = audit(book)
    assert len(result["disagreements"]) == 1
    assert result["findings"][0]["reason"] == "核实额外承诺"
    second["wording"]="P99不超过150毫秒"
    assert not audit(book)["disagreements"]
    assert audit(book)["findings"][0]["reason"] == "缺少同口径数值"


def test_22081_section_revision_is_a_hard_gate_and_never_renders_internal_notes(team):
    w = scenario(team)
    first = w["read"]()["sections"][0]
    changes = dict(target=first["id"], wording="按约定复测 P95 响应时间不超过 200 毫秒。",reason="内部整改说明哨兵")
    changed = w["send"]("revise_section", **changes)
    assert changed["sections"][0]["redline_state"] == "pending"
    assert any(b["code"]=="section_review" for b in changed["blockers"])
    assert "内部整改说明哨兵" not in changed["document"]
    outstanding = w["req"]("editor", "GET", w["url"]+"?brief=strategy").json()["plan"]
    assert outstanding["tasks"][0]["stage"] == "复核修订"
    assert outstanding["tasks"][0]["section"] == first["id"] and outstanding["required"] == 15
    w["send"]("revise_section", expected=422, **changes)
    w["send"]("review_section", target=first["id"], decision="accept", reason="本人不得通过", expected=403)
    returned = w["send"]("review_section","admin", target=first["id"], decision="return", reason="补齐环境")
    assert returned["sections"][0]["redline_state"] == "return"


def test_22082_reapproval_needed_after_ordinary_edit(team):
    w = scenario(team)
    first = w["read"]()["sections"][0]
    w["send"]("revise_section",target=first["id"],wording="P95不超过200毫秒",reason="按原句调整")
    view = w["send"]("review_section","admin", target=first["id"],decision="accept",reason="已核对")
    assert view["sections"][0]["redline_state"] == "accept"
    view = w["send"]("paragraph","admin",target=first["id"],heading=first["heading"],wording="P95不超过200毫秒",criteria=first["criteria"])
    assert view["sections"][0]["redline_state"] == "stale"
    view = w["send"]("paragraph",target=first["id"],heading=first["heading"],wording="更换措辞",criteria=first["criteria"])
    assert view["sections"][0]["redline_state"] == "stale"
    assert any(b["code"]=="section_review" for b in view["blockers"])


def test_22091_compete_candidates_target_scope_and_ttl(team):
    w = scenario(team)
    approved = claim(w)
    claim(w,"待审材料","支持离线检索并有更多内容。",approved=False)
    target = w["targets"][1]
    path = w["url"]+"?brief=compete&criterion_id="+target
    result = w["req"]("editor","GET",path)
    assert result.status_code == 200, result.text[:180]
    assert [row["id"] for row in result.json()["items"]] == [approved]
    row = result.json()["items"][0]
    assert row["expires_soon"] and row["quotes"] == ["实验环境：支持离线检索。"]
    assert w["req"]("external","GET",path).status_code in (403,404)
    assert w["req"]("editor","GET",w["url"]+"?brief=compete").status_code == 422


def test_22092_compare_same_subject_version_and_scope_only():
    a = dict(subject="厂商", scope="离线", product_version="1.1",body="支持离线检索。P95不超过1秒。")
    b = dict(a, body="不支持离线检索。P95不超过2秒。")
    assert len(conflicting(a,b)) == 2
    for replacement in [dict(subject="其他"),dict(product_version="1.2"),dict(scope="在线")]:
        assert not conflicting(a,{**b,**replacement})


def test_22101_each_role_has_an_independent_coaching_action():
    from app.services.commercial_bid_compete import ROLES, relevant
    assert set(ROLES) == {"sales","sa","delivery"}
    assert len({question for _,question,_ in ROLES.values()}) == 3
    assert relevant(dict(check="采购",pin={"quote":"必须提供平台服务"}),dict(title="必须提供服务",body="",scope=""))[0] == 0


def test_22102_objection_loses_visibility_when_bid_or_source_changes(team):
    w = scenario(team)
    evidence = claim(w)
    target = w["targets"][1]
    path = w["url"]+"?brief=compete&criterion_id="+target
    info = w["req"]("editor","GET",path).json()
    url = "/api/commercial/opportunities/"+w["deal"]["id"]+"/sales-development/objections"
    data = dict(entry_id=evidence, entry_revision=2,objection="仅项目内核验哨兵",unresolved="等待同条件报告",
                idempotency_key="first",bid_focus=dict(target=target,bid_id=info["bid_id"],stamp=info["stamp"],role="sa"))
    for _ in range(2):
        result=w["req"]("editor","POST",url,data)
        assert result.status_code==200,result.text[:150]
        assert result.json()["data"]["state"] == "supported"
    assert len(w["req"]("admin","GET",url).json()["items"]) == 1
    w["send"]("assess",target=target,result="gap",note="需要重新核对")
    rejected=w["req"]("editor","POST",url,dict(data,idempotency_key="second"))
    assert rejected.status_code==409
    listing=w["req"]("admin","GET",url)
    assert "核验哨兵" not in listing.text and listing.json()["items"][0]["data"]["state"]=="needs_review"

