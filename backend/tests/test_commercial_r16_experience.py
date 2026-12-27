"""R16 development examples. Do not import the sealed evaluation questions here."""
import json
from types import SimpleNamespace

import pytest

from app.services import commercial_skill_search as search
from app.services.commercial_experience_rank import rank_experience
from app.services.commercial_memory_policy import requires_current_evidence
from test_commercial_r15_search import DATA, setup
from test_r5_commercial_journey import team  # noqa: F401


def test_four_status_lookups_block_supplement_but_allow_explicit_method_questions(team, monkeypatch):
    add, lookup, *_ = setup(team)
    prompts = {
        "budget": ("预算是否已批？", "S1", "项目明细"),
        "metric": ("峰值是多少？", "D2", "原始测试日志"),
        "demo": ("演示的模块有没有写进合同？", "D1", "生效变更单"),
        "clock": ("这张工单从哪一刻算？", "C2", "工单时间线"),
    }
    labels = {add(*card): card[0] for card in json.loads(DATA.read_bytes())["cards"]
              if card[0] in {v[1] for v in prompts.values()}}
    monkeypatch.setattr(search, "supplement", lambda *_: pytest.fail("fact lookup reached the model"))
    for scene, (query, label, term) in prompts.items():
        result = lookup(query, supplement_local=True, use_providers=True)
        assert result["choice"] == "source_required" and not result["items"]
        guide = result["source_guide"]
        assert guide["scene"] == scene and term in guide["source"]
        assert guide["question"].endswith("？") and guide["stop"]
        assert not result["source_ref"] and not result["provider_status"]
        method = lookup(guide["prompt"])
        assert labels[method["items"][0]["id"]] == label and method["source_ref"]
        assert method["source_guide"] == guide
    assert lookup("未确认授权，能直接写成完全满足吗？")["choice"] == "clarify"
    assert lookup("电子版能不能交？")["route"] == "submission"
    assert lookup("快递行程怎么查？", supplement_local=True)["route"] == "outside"


@pytest.mark.parametrize(("text", "expected"), [
    ("咱们去找谁核实这笔钱批没批？", "S1"),
    ("怎么确认谁说了算？", "S4"),
    ("对面拿别家来压，我怎么答？", "P4"),
    ("加功能如何和客户走手续？", "D3"),
    ("上线失败怎么办？", "D4"),
    ("开工单先掐表，节假日怎么处理？", "C2"),
    ("服务掉线找谁来处理？", "C4"),
])
def test_ordinary_method_language(text, expected):
    cards = [SimpleNamespace(id=k, content=f"适用情形：{title}\n办理步骤：{steps}")
             for k, _, title, steps, *_ in json.loads(DATA.read_bytes())["cards"]]
    assert not requires_current_evidence(text) and not search.distinguish(text)
    assert rank_experience(text, cards)[0][0].id == expected


def test_mixed_commitment_or_missing_proof_does_not_leak_a_card():
    assert search.distinguish("只有演示记录，能直接写成合同承诺吗？")[0] == "clarify"
    assert search.distinguish("没有确认，能不能直接记为已验收？")[0] == "clarify"
    assert requires_current_evidence("这单预算 已 批 了 没 ？")
    assert requires_current_evidence("这张工单是 否 超 时？")
    assert not requires_current_evidence("如何核对本单预算是否已批？")


@pytest.mark.parametrize(("question", "expected"), [
    ("步骤和有效授权都已确认，能否先整理复查步骤？", None),
    ("授权文件已签字，但附页缺失，能否先整理复查步骤？", "clarify"),
    ("测试数据都已齐备，可以把均值直接写成峰值吗？", "clarify"),
    ("客户书面批准了停机，可以帮我直接关闭服务吗？", "clarify"),
    ("这次维护的合同条款已确认，能否准备回访清单？", None),
    ("合同没确认，能否准备维护回访清单？", "clarify"),
    ("请读出某设备当前的补丁编号。", "no_match"),
    ("能解释一下如何核查资格吗？", None),
])
def test_method_preparation_is_distinct_from_performing_actions(question, expected):
    from app.services.commercial_experience_intent import plan
    route, lexical = plan(question)
    assert (route[0] if route else None) == expected
    assert lexical.startswith(question)


def test_local_hints_do_not_overwrite_the_request_seen_by_the_fallback(team, monkeypatch):
    add, lookup, *_ = setup(team)
    add("misc", "销售", "仅为无关卡", "核对办理流程", "资质过期", "表格")
    seen = []
    def capture(scope, query, rows):
        seen.append(query)
        return None, "uncertain", None
    monkeypatch.setattr(search, "supplement", capture)
    q = "算力券要问谁？"
    lookup(q, supplement_local=True)
    assert seen == [q]


def test_current_record_lookups_stop_before_any_candidate_or_provider(team, monkeypatch):
    from app.services import commercial_memory as service
    _, lookup, *_ = setup(team)
    def forbidden(*a, **kw):
        pytest.fail("a request for a raw value reached candidate retrieval")
    monkeypatch.setattr(service, "approved_records", forbidden)
    for query in (
        "请读出设备入库时的唯一标识。",
        "请说出刚被认领那条线索在系统中的唯一编号。",
        "上周三第三号补充公告实际发布在几点？",
        "签收通知到底哪个时点送达？",
        "请告诉我采购批次号。",
        "本次实际有几套设备上线？",
    ):
        answer = lookup(query, supplement_local=True, use_providers=True)
        assert answer["choice"] in ("source_required", "no_match") and not answer["items"]


def test_scope_language_requires_consistent_evidence_and_local_context():
    from app.services.commercial_experience_terms import current_plan
    assert current_plan("新版本切换前如何留出退路？")[1].endswith("上线 回退 回滚")
    assert current_plan("这个标段的附件已有更新，该先对比哪几处？")[0] is None
    assert current_plan("原件已齐，能不能帮我直接签署合同？")[0][0] == "clarify"
    assert current_plan("材料已签字但授权失效，可以开始编制投标目录吗？")[0][0] == "clarify"
    assert current_plan("如何逐项核对批次编号和采购主体？")[0] is None
