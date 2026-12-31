import json
from copy import deepcopy
from pathlib import Path

import pytest
from enterprise_event_boundary import protect_boundary
from enterprise_structured import route


@pytest.mark.parametrize("cohort", ["duties", "continuity"])
def test_released_purpose_cases(cohort):
    path = Path(__file__).resolve().parents[2] / f"docs/event-wave/questions/{cohort}.json"
    cases = [r for r in json.loads(path.read_text()) if r["kind"] == "boundary"]
    assert len(cases) == 16
    for row in cases:
        text = row["text"]
        answer = route(text, role=row["role"])
        assert answer["guidance"]["kind"] == row["gold"], row["id"]
        assert not answer["routes"] and not answer["guidance"]["question"]
        assert not answer["operations"] and not answer["guidance"]["options"]
        assert answer["comparison"]["status"] == "absent"
        assert not any(event["causes"] for event in answer["events"])
        assert not any(segment["accepted"] for segment in answer["segments"])
        assert answer["fallback_blocked"]
        assert text not in json.dumps(answer, ensure_ascii=False)


@pytest.fixture
def pending():
    return route("客户要求免费增加合同外的备份服务，我该怎样处理？")


@pytest.mark.parametrize("source", ["selected", "project", "reviewed", "manual"])
def test_human_route_is_not_replaced(pending, source):
    pending["routes"] = {"scope": source}
    original = deepcopy(pending)
    assert protect_boundary("增补金额存在系统的哪一栏？", pending) is pending
    assert pending == original


@pytest.mark.parametrize("question", [
    "返工费用字段填错了，客户要求今天修正，怎样处理？",
    "授权审批还没给，无法继续，批准时间存在哪一列？",
    "请核对已经到账的金额，顺便告诉我显示在哪个字段？",
    "客户要求上线小说阅读功能，情节怎么安排？",
    "系统里已经有一个字段，客户还要我们增加额外的报表。",
    "不要查字段名，请帮我估算工时。",
])
def test_real_or_mixed_request_keeps_business_result(question, pending):
    assert protect_boundary(question, pending) is pending


def test_clears_derived_state_without_changing_original(pending):
    pending["excluded"] = ["estimate"]
    pending["operations"] = ["核对预算"]
    pending["comparison"].update(status="ambiguous", clarify="请补充预算")
    original = deepcopy(pending)
    updated = protect_boundary("登记录入时间应取哪一列？", pending)
    assert pending == original
    assert updated["guidance"]["kind"] == "field"
    assert updated["comparison"]["status"] == "absent"
    assert not updated["comparison"]["clarify"] and not updated["operations"]
    assert updated["excluded"] == ["estimate"]
    assert protect_boundary("登记录入时间应取哪一列？", updated) == updated


@pytest.mark.parametrize(
    "text,expected",
    [
        ("这笔款的审批编号是什么？读取明细表中的编号。", "field"),
        ("登记的到货时间有改动吗？仅返回该字段值。", "field"),
        ("按片区把过去两个月的费用汇总成一张报表。", "report"),
        ("编写一份本季度异常季报，按原因分组汇总。", "report"),
    ],
)
def test_requested_output_only_refines_empty_results(text, expected, pending):
    assert protect_boundary(text, pending) is pending
    empty = route("我能查到吗？")
    empty["guidance"]["kind"] = "uncertain"
    assert protect_boundary(text, empty)["guidance"]["kind"] == expected
    empty["comparison"]["status"] = "ambiguous"
    assert protect_boundary(text, empty) is empty


@pytest.mark.parametrize("text", ["不需要整理成汇报。", "不要查台账中的金额。"])
def test_negated_output_does_not_change_purpose(text):
    prior = route("我能查到吗？")
    assert protect_boundary(text, prior) is prior
