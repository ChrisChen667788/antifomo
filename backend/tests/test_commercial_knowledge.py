from datetime import UTC, datetime, timedelta
from uuid import UUID
import pytest
from fastapi import HTTPException
from app.schemas.commercial_knowledge import KnowledgeEdit, KnowledgeReview
from app.services import commercial_knowledge as kb, commercial_migration
from test_commercial_business import ctx, opportunity
from test_commercial_playbook import imported


def answer(space, source, **kw):
    defaults = dict(
        space_id=space,
        expected_revision=0,
        idempotency_key="answer",
        title="接线条件",
        body="需客户提供接口规范",
        scenario="售前选型",
        product_version="2.15",
        usage_scope="space",
        sources=[{"migration_item_id": source}],
        expires_at=datetime.now(UTC) + timedelta(days=25),
    )
    return KnowledgeEdit(**(defaults | kw))


def test_approved_version_private_scope_expiry_authorized_search(ctx):
    db, space, (owner, sales, viewer, outside), *_ = ctx
    opp, *_ = opportunity(ctx)
    batch, source = imported(ctx, "formal-report.json")
    cmd = answer(space, source)
    a = kb.edit(db, owner, cmd, kind=kb.ANSWER)
    eid = UUID(a["id"])
    assert a["review_state"] == "draft" and not a["usable"]
    review = KnowledgeReview(
        space_id=space,
        expected_revision=1,
        idempotency_key="review",
        decision="approve",
        reason="核查了绑定的版本",
    )
    with pytest.raises(HTTPException):
        kb.review(db, owner, eid, review)
    b = kb.review(db, sales, eid, review)
    assert kb.pinned(db, viewer, space, eid, 2)["usable"] and b["revision"] == 2
    assert kb.search(db, viewer, space, q="接口", limit=1)["total"] == 1
    with pytest.raises(HTTPException):
        kb.pinned(db, outside, space, eid, 2)
    assert kb.history(db, viewer, space, eid, None)["items"][1]["data"]["body"] == cmd.body
    edit = answer(
        space,
        source,
        expected_revision=2,
        idempotency_key="revision",
        body="新正文",
        usage_scope="project",
        opportunity_id=UUID(opp["id"]),
    )
    kb.edit(db, owner, edit, entry_id=eid)
    assert kb.search(db, viewer, space, q="接口")["total"] == 0
    assert kb.pinned(db, viewer, space, eid, 2, opportunity_id=UUID(opp["id"]))["data"]["body"] == cmd.body
    expired = answer(space, source, idempotency_key="expired", expires_at=datetime.now(UTC) - timedelta(hours=1))
    e = kb.edit(db, owner, expired, kind=kb.ANSWER)
    assert kb.search(db, viewer, space, queue=True)["items"][0]["review_state"] == "expired"
    with pytest.raises(HTTPException):
        kb.review(db, sales, UUID(e["id"]), review)
    commercial_migration.withdraw(db, owner, batch)
    assert kb.search(db, viewer, space, opportunity_id=UUID(opp["id"]))["total"] == 0
    with pytest.raises(HTTPException):
        kb.pinned(db, viewer, space, eid, 2, opportunity_id=UUID(opp["id"]))


def test_capability_unknowns_independent_approval_and_revoke(ctx):
    db, space, (owner, sales, viewer, _), *_ = ctx
    _, source = imported(ctx, "formal-report.json")
    cmd = answer(
        space,
        source,
        subject_name="候选伙伴",
        subject_type="partner",
        claim_type="unknown",
        sources=[],
        limitations="尚未测过接口",
        verification_step="向客户索取规范",
        partner_responsibility="设备侧接入",
    )
    a = kb.edit(db, owner, cmd, kind=kb.CLAIM)
    assert a["data"]["claim_type"] == "unknown"
    with pytest.raises(HTTPException):
        kb.edit(
            db, owner, cmd.model_copy(update={"idempotency_key": "bad", "claim_type": "tested"}), kind=kb.CLAIM
        )
    eid = UUID(a["id"])
    b = kb.review(
        db,
        sales,
        eid,
        KnowledgeReview(
            space_id=space,
            expected_revision=1,
            idempotency_key="review",
            decision="approve",
            reason="已核对待验证事项",
        ),
    )
    assert b["data"]["claim_type"] == "unknown"
    kb.review(
        db,
        owner,
        eid,
        KnowledgeReview(
            space_id=space, expected_revision=2, idempotency_key="withdraw", decision="revoke", reason="已撤回"
        ),
    )
    assert kb.search(db, viewer, space, kind=kb.CLAIM)["total"] == 0
    with pytest.raises(HTTPException):
        kb.pinned(db, viewer, space, eid, 2)


def test_thirty_frozen_questions_and_use_permissions(ctx):
    from pathlib import Path
    import json

    db, space, (owner, reviewer, viewer, _), *_ = ctx
    _, source = imported(ctx, "formal-report.json")
    benchmark = json.loads(
        (Path(__file__).parent / "fixtures/commercial_knowledge/retrieval-cases.json").read_text()
    )
    ids, states = {}, {}
    for key, title, body, state in benchmark["answers"]:
        changes = {"usage_scope": "owner"} if state == "private" else {}
        if state == "expired":
            changes["expires_at"] = datetime.now(UTC) - timedelta(days=1)
        cmd = answer(space, source, title=title, body=body, idempotency_key=key, **changes)
        item = kb.edit(db, owner, cmd, kind=kb.ANSWER)
        if state == "approved":
            kb.review(
                db,
                reviewer,
                UUID(item["id"]),
                KnowledgeReview(
                    space_id=space,
                    expected_revision=1,
                    idempotency_key="approve",
                    decision="approve",
                    reason="已按固定来源核对",
                ),
            )
        ids[key], states[key] = item["id"], state
    assert len(benchmark["cases"]) == 30
    for question, key in benchmark["cases"]:
        rows = kb.search(db, viewer, space, q=question, limit=10)["items"]
        if not key:
            assert rows == [], question
        else:
            assert rows and rows[0]["id"] == ids[key], question
            assert rows[0]["usable"] == (states[key] == "approved"), question


from test_commercial_intelligence import ctx as intel_context, source as create_source, import_doc, GOLD


def test_changed_signal_retains_original_reference_and_enters_review(intel_context):
    context = intel_context
    src = create_source(context)
    notice = import_doc(context, src)["signals"][0]
    span = notice["spans"][0]
    ref = {
        "signal_id": notice["id"],
        "revision_id": notice["revision_id"],
        "span_id": span["id"],
        "quote": span["text"],
    }
    space, owner, editor = context["space"], context["owner"], context["editor"]
    cmd = answer(space, UUID(notice["id"]), sources=[ref])
    with context["factory"]() as db:
        a = kb.edit(db, owner, cmd, kind=kb.ANSWER)
        eid = UUID(a["id"])
        review = KnowledgeReview(
            space_id=space, expected_revision=1, idempotency_key="confirm", decision="approve", reason="原公告"
        )
        kb.review(db, editor, eid, review)
    import_doc(context, src, idempotency_key="corrected", body=GOLD[15]["body"] + "\n文件已更正")
    with context["factory"]() as db:
        a = kb.pinned(db, owner, space, eid, 2, for_use=False)
        assert a["data"]["sources"][0] == ref and a["review_state"] == "source_changed" and not a["usable"]
        assert kb.search(db, editor, space, queue=True)["items"][0]["id"] == str(eid)
        with pytest.raises(HTTPException) as exc:
            kb.pinned(db, editor, space, eid, 2)
        assert exc.value.status_code == 409
