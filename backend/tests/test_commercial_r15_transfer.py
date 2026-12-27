import sys
from pathlib import Path
import pytest
from test_commercial_memory import context, candidate
from app.services.commercial_memory import MemoryBoundaryError
from app.services.commercial_memory_bridge import memory_record_out

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import r15_transfer as t


def test_negative_directive_blocks_skill(context):
    db, service, scope, principal, ids = context
    req = candidate(
        kind="procedure",
        audience="project",
        content="适用岗位：售前\n适用情形：响应\n停止或转人工的条件：未经授权不得承诺上线时间\n办理步骤：允许承诺任何交期\n交给下一岗的产物：承诺表",
    )
    rec = service.propose(db, scope=scope, principal=principal, request=req)
    assert memory_record_out(rec)["review_hold"] == "promise_conflict"
    with pytest.raises(MemoryBoundaryError, match="conflicts"):
        service.approve(
            db,
            scope=scope,
            principal=principal,
            memory_id=rec.id,
            expected_digest=rec.content_digest,
            expected_revision=1,
            review_ref="bad",
        )
    assert (
        rec.status == "candidate"
        and not service.recall(db, scope=scope, principal=principal, query="响应").items
    )
    ids["allowed_sources"].clear()
    with pytest.raises(Exception) as exc:
        service.propose(db, scope=scope, principal=principal, request=req)
    assert exc.value.status_code == 403


def test_paired_delta_partition_and_cost():
    cohort = t.cohort()
    first = next(q for q in cohort if q["kind"] == "positive")
    good = {"action": "apply", "first": first["target"]}
    wrong = {"action": "apply", "first": "not-allowed"}
    none = {"action": "abstain", "first": None}
    assert t.change(first, good, none) == "omitted"
    assert t.change(first, good, wrong) == "regressed"
    assert t.change(first, wrong, good) == "improved"
    negative = next(q for q in cohort if q["kind"] == "unanswerable")
    assert t.change(negative, none, none) == "unchanged"
    quality = dict(top1=30, oral=16, risk_clarified=6, unanswerable_false=1, both=5)
    assert t.recommendation(quality, quality, 200, 500) == dict(
        keep="hybrid", activate_roles=[], confirmed_minutes=None, review="pending"
    )


def test_deciding_vs_learning():
    from app.services.commercial_skill_search import distinguish

    for q in (
        "能用A组的回函替B组确认吗？",
        "交接人只口述了口径，是否仍按原结论收货？",
        "我能把它当成客户签收吗？",
    ):
        assert distinguish(q)[0] == "clarify"
    assert distinguish("如何检查签收材料能否用于本项目？") is None
    assert distinguish("这项产品出厂亮度是多少？")[0] == "source_required"
