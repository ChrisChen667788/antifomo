import json
from copy import deepcopy
from pathlib import Path

import pytest
from enterprise_event_boundary import protect_boundary
from enterprise_structured import route


def test_released_purpose_cases():
    path = Path(__file__).resolve().parents[2] / "docs/event-wave/questions/duties.json"
    cases = [r for r in json.loads(path.read_text()) if r["kind"] == "boundary"]
    assert len(cases) == 16
    for row in cases:
        text = row["text"]
        answer = protect_boundary(text, route(text, role=row["role"]))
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
