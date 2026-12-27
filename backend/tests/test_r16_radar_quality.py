"""Regression for bounded public directories and observed review costs."""
import json
from pathlib import Path

import pytest
from app.services.commercial_rule_trial import non_lead, screening_metrics
from app.services.commercial_source_parsers import parse_site_page
from app.services.commercial_track_subscriptions import Definition
from app.services.commercial_track_reasons import classify, terms
from test_r15_reasons import AT, original
from test_r15_trial import Trial
from test_r5_commercial_journey import team as team

ROOT = Path(__file__).resolve().parents[2]
ENTRY = "https://www.ccgp.gov.cn/cggg/zygg/gkzb/"


def page(current=0, count=3, extra="", path="", prefix="index"):
    html = f"""<div class="c_list_bid">
    <a href="202612/t20261216_100.htm">企业智能系统采购公告</a></div>
    <p class="pager"><script>Pager({{size:{count}, current:{current}, prefix:'{prefix}',suffix:'htm'}});</script>
    {extra}</p>"""
    return parse_site_page(html, ENTRY + path, "ccgp", expected="listing")


def test_pager_is_a_literal_in_same_approved_directory():
    assert page()["next"] == ENTRY + "index_1.htm"
    assert page(1, path="index_1.htm")["next"] == ENTRY + "index_2.htm"
    assert page(2, path="index_2.htm")["next"] is None
    assert len(page()["links"]) == 1
    assert page(extra='<a rel="next" href="index_1.htm">下一页</a>')["next"] == ENTRY + "index_1.htm"


@pytest.mark.parametrize("options", [
    {"current": 2}, {"count": 0}, {"prefix": "https://external.example/"},
    {"extra": '<a rel="next" href="index_2.htm">下一页</a>'},
    {"extra": "<script>Pager({size:3,current:0,prefix:'index',suffix:'htm'});</script>"},
])
def test_ambiguous_or_untrusted_navigation_does_not_expand_scope(options):
    with pytest.raises(ValueError, match="pagination"):
        page(**options)


def test_trial_eligible_counts_and_null_denominators(team):
    t = Trial(team)
    totals = t.review(valid=True)
    assert totals["eligible"] == 4
    for k in ("old", "new"):
        assert totals[k + "_precision"] == 1
        assert totals[k + "_false_discovery_rate"] == 0
        assert totals[k + "_false_positive_rate"] is None
        assert totals[k + "_miss_rate"] == .5
        assert totals[k + "_minutes_per_valid"] == 4
    assert all(v is None for v in screening_metrics({}, "new").values())
    scores = screening_metrics(dict(new_true_negative=8, new_valid=3, new_false_positive=2,
                                    new_false_negative=1, new_minutes=7), "new")
    assert scores == dict(new_precision=.6, new_false_discovery_rate=.4, new_false_positive_rate=.2,
                          new_miss_rate=.25, new_minutes_per_valid=2.333333)


def test_software_pack_one_click_and_mixed_pack_review():
    rules = json.loads((ROOT / "src/components/commercial/ai-software-track.json").read_bytes())
    cfg = Definition(name="售前", terms=rules["terms"], synonym_groups=rules["groups"],
                     title_exclusions=rules["skipTitles"], subject_exclusions=[rules["omit"]],
                     source_ids=["9082882b-d646-4f6c-ab38-807c6d0ec59d"], idempotency_key="synthetic").model_dump()
    assert len(terms(cfg)) <= 24
    for name in ("教学软件系统", "人工智能平台建设", "知识图谱", "虚拟仿真", "数据治理", "信息发布平台改造", "一体机与管理平台软件"):
        hit = original("a", "公开招标公告", "采购标的：" + name + "\n投标截止时间：2028年1月1日")
        item, = classify([hit], cfg, 1, AT)
        assert item["matched_terms"] and item["reasons"]
        if "一体机" in name:
            assert item["disposition"] == "manual_review"
    assert not classify([original("b", "AI平台监理服务", "采购标的：监理")], cfg, 1, AT)
    assert not classify([original("c", "培训", "采购标的：TRAIL")], cfg, 1, AT)


def test_expired_generic_title_and_non_lead_stages():
    hit = original("x", "采购中心", "采购需求：知识库\n四、提交投标文件截止时间、开标时间和地点\n2026年10月10日09点00分")
    assert non_lead(hit, "unknown", AT) == "expired"
    for kind in ("termination", "result", "intention", "correction"):
        assert non_lead(hit, kind, AT) == "follow_up"
    assert non_lead(original("p","意见","入选条件：企业","policy"), "unknown", AT) == "policy"
    for date in ("2028年10月10日", "2026年12月11日"):
        pending = original("y", "采购中心", "投标截止时间：" + date)
        assert non_lead(pending, "unknown", AT) is None


def test_ai_opening_venue_is_not_a_purchase_scope():
    cfg = dict(terms=["AI"], aliases=[], regions=[], exclude_terms=[])
    venue = "2.地点：AI机器人开标虚拟 三 厅。"
    assert not classify([original("v", "物业招标公告", "绿植养护\n" + venue)], cfg, 1, AT)
    assert classify([original("v", "设备招标公告", "采购标的：AI开标辅助系统\n" + venue)], cfg, 1, AT)
    assert classify([original("v", "AI开标辅助系统招标公告", venue)], cfg, 1, AT)


def test_reference_to_bidding_site_is_not_software_but_upgrade_is():
    cfg = dict(terms=["管理系统"], aliases=[], regions=[], exclude_terms=[])
    portal = "请登录采购与招投标管理系统（以下简称电子采购平台）获取文件"
    assert not classify([original("v","采购公告", portal)],cfg,1,AT)
    assert classify([original("v","采购公告","采购需求：采购与招投标管理系统升级\n"+portal)],cfg,1,AT)


def test_separate_infrastructure_track_reviews_bundled_software():
    rules = json.loads((ROOT / "src/components/commercial/infrastructure-track.json").read_bytes())
    config = Definition(name=rules["name"], terms=rules["terms"], synonym_groups=rules["groups"],
                        title_exclusions=rules["skipTitles"], subject_exclusions=[rules["omit"]],
                        source_ids=["9082882b-d646-4f6c-ab38-807c6d0ec59d"], idempotency_key="infra").model_dump()
    assert len(terms(config)) <= 24
    for name in ("数字档案馆数字化建设", "服务器及虚拟化软件", "数据中台开发"):
        doc = original("a", "公开招标公告", "采购标的：" + name + "\n投标截止时间：2028年1月1日")
        row, = classify([doc], config, 1, AT)
        assert row["matched_terms"] and row["reasons"]
        if "服务器" in name:
            assert row["disposition"] == "manual_review"
    assert not classify([original("b", "服务器", "采购标的：服务器")], config, 1, AT)
