"""Targeted candidate selection must not become a new authorization decision."""
from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.commercial_identity import CommercialCredential
from app.models.commercial_intelligence import SourceRegistration
from app.models.commercial_memory_entities import CommercialMemoryRecord
from app.models.decision_studio_entities import KnowledgeReviewThread
from app.services import commercial_memory as memory
from app.services import commercial_memory_access as access
from test_commercial_memory import approved, candidate, context
from test_commercial_memory_access import _approve, _ref, _service, _source, ctx


def test_explicit_stage_keeps_cross_role_and_unrestricted_cards(context, monkeypatch):
    db, service, scope, actor, _ = context
    scope = scope.model_copy(update={"project_id": uuid4()})
    project = db, service, scope, actor, {}
    records = {}
    for role, stage in (("售前", "proposal"), ("交付", "won"), ("服务", ""), ("销售", "future")):
        tag = "【仅限阶段=" + stage + "】" if stage else ""
        content = (f"适用岗位：{role}\n适用情形：{tag}RFP_X\n停止或转人工的条件：未获授权\n"
                   "办理步骤：请负责人签字\n交给下一岗的产物：记录")
        records[role] = approved(project, candidate(
            key=stage or "generic", kind="procedure", content=content, audience="project")).id
    # A different opportunity with a matching title must never join the result.
    other = approved(context, candidate(key="elsewhere", content="RFP_X")).id

    def ids(stage):
        result = service.recall(db, scope=scope, principal=actor, query="rfp_x", task_stage=stage)
        assert other not in {item.id for item in result.items}
        return {item.id for item in result.items}

    assert ids("proposal") == set(records.values()) - {records["交付"]}
    assert ids("won") == set(records.values()) - {records["售前"]}
    assert ids("unknown") == ids(None) == set(records.values())
    monkeypatch.setenv("ANTIFOMO_MEMORY_FULL_SCAN", "1")
    assert ids("proposal") == set(records.values())


def test_filter_preserves_rank_and_unicode_variants(context, monkeypatch):
    monkeypatch.setattr(access, "_BATCH", 1)
    db, service, scope, actor, _ = context
    for i, body in enumerate(["RFP_X 稿", "ＲＦＰ＿Ｘ", "rfp_x1", "暂离", "移交", "资格复核",
                              "旧版 ſop", "SOP", "ﬃ", "2026年", "过期 ＲＦＰ＿Ｘ"]):
        approved(context, candidate(key=f"key-{i}", content=body))

    def lookup(q):
        result = service.recall(db, scope=scope, principal=actor, query=q)
        return result.choice, [(row.id, row.content_digest) for row in result.items]

    for q in ("rfp_x", "ＲＦＰ＿Ｘ", "暂离", "SOP", "ffi", "2026", "移交", "资格复核", "完全无关"):
        monkeypatch.delenv("ANTIFOMO_MEMORY_FULL_SCAN", raising=False)
        filtered = lookup(q)
        monkeypatch.setenv("ANTIFOMO_MEMORY_FULL_SCAN", "1")
        assert lookup(q) == filtered
    assert len(lookup("rfp_x")[1]) == 3


@pytest.mark.parametrize("query, providers, semantic", [
    ("移交", False, False), ("项目", False, False), ("RFP_X 资格", False, False),
    ("RFP_X", True, False), ("RFP_X", False, True),
])
def test_no_narrowing_for_topic_noise_multiterm_or_other_engines(context, query, providers, semantic, monkeypatch):
    db, service, scope, actor, _ = context
    old = approved(context, candidate(key="unrelated", content="雨天")).id
    approved(context, candidate(key="hit", content="RFP_X 资格移交"))
    rank = memory.rank_experience
    observed = []

    def collect(text, rows, *args, **kwargs):
        observed.extend(r.id for r in rows)
        return rank(text, rows, *args, **kwargs)

    monkeypatch.setattr(memory, "rank_experience", collect)
    service.recall(db, scope=scope, principal=actor, query=query,
                   use_providers=providers, supplement_local=semantic)
    assert old in observed


@pytest.mark.parametrize("change", ["evidence", "review", "record", "digest", "identity", "keep"])
def test_inflight_single_result_rechecks_original(ctx, change, monkeypatch):
    engine, _, scope, owner, _, _ = ctx
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA journal_mode=WAL").scalar() == "wal"
    service = _service(scope)
    monkeypatch.setattr(access, "_BATCH", 1)
    with Session(engine) as db:
        source = _source(db, owner, scope, "crossing")
        refs = (_ref(db, owner, source, "reference"),)
        row = _approve(db, service, scope, owner, "narrow_42", refs)
        key, review = row.id, UUID(row.review_ref)
        _approve(db, service, scope, owner, "other", refs)
        rank = memory.rank_experience

        def revoke(text, records, *args, **kwargs):
            assert [r.id for r in records] == [key]
            result = rank(text, records, *args, **kwargs)
            with Session(engine) as writer:
                if change == "evidence":
                    writer.get(SourceRegistration, source).access_revoked = True
                elif change == "review":
                    writer.get(KnowledgeReviewThread, review).decision = "rejected"
                elif change == "record":
                    writer.get(CommercialMemoryRecord, key).status = "revoked"
                elif change == "digest":
                    writer.get(CommercialMemoryRecord, key).content_digest = "d" * 64
                elif change == "identity":
                    writer.get(CommercialCredential, owner.user_id).is_active = False
                writer.commit()
            return result

        monkeypatch.setattr(memory, "rank_experience", revoke)
        if change == "identity":
            with pytest.raises(HTTPException) as error:
                service.recall(db, scope=scope, principal=owner, query="narrow_42")
            assert error.value.status_code == 403
        else:
            result = service.recall(db, scope=scope, principal=owner, query="narrow_42")
            assert [item.id for item in result.items] == ([key] if change == "keep" else [])
            if change != "keep":
                assert not result.source_ref and result.card_revision is None


def test_one_small_scope_stays_on_original_authorization_path(context, monkeypatch):
    db, service, scope, actor, _ = context
    for i in range(3):
        approved(context, candidate(key=f"simple-{i}", content=f"code_{i}"))
    seen = []
    original = memory.approved_records

    def trace(*args, **kw):
        rows = list(original(*args, **kw))
        seen.append((kw["scan"].narrowed, len(rows)))
        yield from rows

    monkeypatch.setattr(memory, "approved_records", trace)
    result = service.recall(db, scope=scope, principal=actor, query="code_1")
    assert seen == [(False, 3)] and [r.content for r in result.items] == ["code_1"]

    # A one-card page forces narrowing. SQL must not read the unrelated cards
    # for proof checks, or treat a literal underscore as a wildcard.
    monkeypatch.setattr(access, "_BATCH", 1)
    approved(context, candidate(key="non-match", content="codea1"))
    result = service.recall(db, scope=scope, principal=actor, query="code_1")
    assert seen[-1] == (True, 1) and [r.content for r in result.items] == ["code_1"]

