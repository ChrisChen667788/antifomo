"""Recall batches must never reuse a permission decision across a provider call."""
from __future__ import annotations

from uuid import UUID

import pytest
import test_commercial_memory_bridge as bridge_tests
from app.models.commercial_intelligence import SourceRegistration
from app.models.decision_studio_entities import KnowledgeReviewThread
from app.schemas.commercial_intelligence import ManualImport, SourceCreate
from app.schemas.commercial_memory import MemoryCandidateCreate, MemorySourceRef
from app.services import commercial_intelligence as intel
from app.services import commercial_memory_access as access
from app.services.commercial_memory_bridge import (
    CommercialMemoryRuntime,
    submit_memory_review,
    visible_records,
)
from sqlalchemy import event
from sqlalchemy.orm import Session
from test_commercial_memory import FakeProvider
from test_commercial_memory_bridge import accept_review

ctx = bridge_tests.ctx


def _source(db, owner, scope, key):
    data = intel.create_source(db, owner, SourceCreate(
        space_id=scope.space_id, idempotency_key=key, name=key, entry_url="https://fixture.example/start",
        kind="policy", approved_domains=["fixture.example"], authorization_ref="synthetic-only", status="active",
    ))
    return UUID(data["id"])


def _ref(db, owner, source, key):
    row = intel.manual_import(db, owner, source, ManualImport(
        idempotency_key=key, url=f"https://fixture.example/{key}", title=f"合成政策 {key}",
        body=f"数字化转型支持流程。核对申报资格和资金归口。{key}", authorization_ref="synthetic-only",
    ))["signals"][0]
    return MemorySourceRef(resource_type="evidence", resource_id=row["revision_id"],
                           revision=row["version"], content_digest=row["content_sha256"])


def _approve(db, service, scope, owner, key, refs, destination="local"):
    row = service.propose(db, scope=scope, principal=owner, request=MemoryCandidateCreate(
        idempotency_key=key, content=f"申报资格复核流程 {key}", source_refs=refs, destination=destination,
    ))
    review = submit_memory_review(db, service, scope, owner, row.id)
    accept_review(db, review, owner, intel.source_guard)
    return service.approve(db, scope=scope, principal=owner, memory_id=row.id,
                           expected_digest=row.content_digest, expected_revision=row.revision, review_ref=review["id"])


def _service(scope):
    return CommercialMemoryRuntime(source_guard=intel.source_guard,
                                   source_subject_allowed=intel.source_subject_allowed).service(scope)


def test_distinct_sources_and_reviews_are_batch_loaded_and_still_scope_sensitive(ctx, monkeypatch):
    engine, _, scope, owner, _, _ = ctx
    service = _service(scope)
    with Session(engine) as db:
        src = _source(db, owner, scope, "common")
        private = _source(db, owner, scope, "restricted")
        shared = _ref(db, owner, private, "extra")
        ids = []
        for i in range(16):
            ref = _ref(db, owner, src, f"row-{i}")
            refs = (ref, shared) if i % 2 else (ref,)
            ids.append(_approve(db, service, scope, owner, f"case-{i}", refs).id)

        statements = []

        def observe(conn, cursor, statement, *args):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine, "before_cursor_execute", observe)
        try:
            result = service.recall(db, scope=scope, principal=owner, query="申报资格", limit=50)
        finally:
            event.remove(engine, "before_cursor_execute", observe)
        assert {row.id for row in result.items} == set(ids)
        assert sum("commercial_review_bindings" in stmt for stmt in statements) == 1
        assert sum("collector_document_revisions" in stmt for stmt in statements) == 1
        assert len(statements) <= 6, len(statements)

        statements.clear()
        event.listen(engine, "before_cursor_execute", observe)
        try:
            visible = visible_records(db, service, scope, owner)
        finally:
            event.remove(engine, "before_cursor_execute", observe)
        assert {UUID(item["id"]) for item in visible} == set(ids)
        assert sum("collector_document_revisions" in stmt for stmt in statements) == 1
        assert len(statements) <= 5, len(statements)

        # Multiple partitions must all check their own approvals. Shared evidence is
        # checked once per pass, and a fresh request must observe a narrowed grant.
        monkeypatch.setattr(access, "_BATCH", 3)
        with Session(engine) as other:
            source = other.get(SourceRegistration, private)
            source.config = {**source.config, "path_prefixes": ["/different/"]}
            other.commit()
        result = service.recall(db, scope=scope, principal=owner, query="申报资格", limit=50)
        assert {row.id for row in result.items} == set(ids[::2])
        visible = visible_records(db, service, scope, owner)
        assert {UUID(item["id"]) for item in visible} == set(ids[::2])
        assert visible_records(db, service, scope, owner, offset=2, limit=3) == visible[2:5]


@pytest.mark.parametrize("change", ["source", "review", "new-card"])
def test_second_pass_reads_fresh_evidence_and_reviews_without_importing_new_cards(ctx, change):
    engine, _, scope, owner, _, _ = ctx
    service = _service(scope)
    provider = FakeProvider()
    service.providers = {"memmy": provider}
    service.provider_guard = lambda *args: True
    with Session(engine) as db:
        src = _source(db, owner, scope, "initial")
        refs = (_ref(db, owner, src, "evidence"),)
        row = _approve(db, service, scope, owner, "old", refs, "memmy")
        memory_id, review_id = row.id, UUID(row.review_ref)
        service.publish(db, scope=scope, principal=owner, memory_id=memory_id)

        def search(*args):
            with Session(engine) as other:
                if change == "source":
                    other.get(SourceRegistration, src).access_revoked = True
                elif change == "review":
                    other.get(KnowledgeReviewThread, review_id).decision = "rejected"
                else:
                    _approve(other, service, scope, owner, "new", refs)
                other.commit()
            return ["remote-1"]

        provider.search_ids = search
        output = service.recall(db, scope=scope, principal=owner, query="申报资格", use_providers=True)
        assert output.provider_status["memmy"] == "ranked_registered_ids_only"
        assert [r.id for r in output.items] == ([memory_id] if change == "new-card" else [])
        if change == "new-card":
            assert len(service.recall(db, scope=scope, principal=owner, query="申报资格").items) == 2


def test_shared_batch_does_not_mask_identity_loss_on_last_page(ctx, monkeypatch):
    """A page with no new source IDs must still observe a just-disabled reader."""
    from app.models.commercial_identity import CommercialCredential
    from fastapi import HTTPException

    engine, _, scope, owner, _, _ = ctx
    service = _service(scope)
    monkeypatch.setattr(access, "_BATCH", 1)
    # This disposable SQLite fixture otherwise locks the writer behind the open
    # cursor. WAL lets a separate session commit while the next batch is pending.
    with engine.connect() as con:
        assert con.exec_driver_sql("PRAGMA journal_mode=WAL").scalar() == "wal"
    with Session(engine) as db:
        src = _source(db, owner, scope, "same-page")
        refs = (_ref(db, owner, src, "reused"),)
        for i in range(2):
            _approve(db, service, scope, owner, f"repeat-{i}", refs)

        original = access.checked_batches

        def interleave(*args, **kwargs):
            for index, page in enumerate(original(*args, **kwargs)):
                yield page
                if index == 0:
                    with Session(engine) as other:
                        other.get(CommercialCredential, owner.user_id).is_active = False
                        other.commit()

        monkeypatch.setattr(access, "checked_batches", interleave)
        with pytest.raises(HTTPException) as failure:
            service.recall(db, scope=scope, principal=owner, query="申报资格")
        assert failure.value.status_code == 403


def test_recheck_keeps_only_original_digests_and_omits_review_comments(ctx, monkeypatch):
    engine, _, scope, owner, _, _ = ctx
    service = _service(scope)
    monkeypatch.setattr(access, "_BATCH", 1)
    with Session(engine) as db:
        src = _source(db, owner, scope, "different-revisions")
        refs = (_ref(db, owner, src, "revision-key"),)
        left, right, new = [_approve(db, service, scope, owner, f"revision-{i}", refs) for i in range(3)]
        original = {left.id: left.content_digest, right.id: "0" * 64}
        statements = []

        def observe(conn, cursor, statement, *args):
            if "commercial_review_bindings" in statement:
                statements.append(statement)

        service._authorize(db, scope, owner)
        event.listen(engine, "before_cursor_execute", observe)
        try:
            allowed = list(access.approved_records(
                service, db, scope, owner, {"local"}, {"personal"}, original
            ))
        finally:
            event.remove(engine, "before_cursor_execute", observe)
        assert [row.id for row in allowed] == [left.id]
        assert new.id not in original
        assert len(statements) == 1 and "comments_payload" not in statements[0]


@pytest.mark.parametrize("change", ["source", "review", "card", "keep"])
@pytest.mark.parametrize("surface", ["recall", "list"])
def test_local_multipage_rechecks_displayed_cards_after_concurrent_revoke(ctx, monkeypatch, change, surface):
    """A long local read must not return an early card withdrawn before its last page."""
    from app.models.commercial_memory_entities import CommercialMemoryRecord

    engine, _, scope, owner, _, _ = ctx
    service = _service(scope)
    monkeypatch.setattr(access, "_BATCH", 1)
    with engine.connect() as con:
        assert con.exec_driver_sql("PRAGMA journal_mode=WAL").scalar() == "wal"
    with Session(engine) as db:
        src = _source(db, owner, scope, "local-pages")
        refs = (_ref(db, owner, src, "local-only"),)
        ids = [_approve(db, service, scope, owner, f"local-{i}", refs).id for i in range(3)]
        previous = access.checked_batches
        withdrawn, rechecked = [], []

        def interleave(*args, **kwargs):
            for page in previous(*args, **kwargs):
                check, rows = page
                if kwargs.get("original") is not None:
                    rechecked.extend(row.id for row in rows)
                yield check, rows
                if not withdrawn:
                    row = rows[0]
                    withdrawn.append(row.id)
                    with Session(engine) as writer:
                        if change == "source":
                            writer.get(SourceRegistration, src).access_revoked = True
                        elif change == "review":
                            writer.get(KnowledgeReviewThread, UUID(row.review_ref)).decision = "rejected"
                        elif change == "card":
                            writer.get(CommercialMemoryRecord, row.id).status = "revoked"
                        writer.commit()

        monkeypatch.setattr(access, "checked_batches", interleave)
        if surface == "list":
            from app.services import commercial_memory_bridge as bridge

            monkeypatch.setattr(bridge, "checked_batches", interleave)
            listed = visible_records(db, service, scope, owner, limit=3)
            got = {UUID(item["id"]) for item in listed}
            assert got == (set() if change == "source" else set(ids) - (set(withdrawn) if change != "keep" else set()))
            if change == "keep":
                rechecked.clear()
                listed = visible_records(db, service, scope, owner, offset=1, limit=1)
                assert rechecked == [UUID(listed[0]["id"])]
            return
        result = service.recall(db, scope=scope, principal=owner, query="申报资格", limit=3)
        got = {item.id for item in result.items}
        assert got == (set() if change == "source" else set(ids) - (set(withdrawn) if change != "keep" else set()))
        assert result.choice == ("matched" if got else "no_match")
        if change == "source":
            assert not result.source_ref and result.card_revision is None
        if change == "keep":
            rechecked.clear()
            result = service.recall(db, scope=scope, principal=owner, query="申报资格", limit=1)
            assert rechecked == [result.items[0].id]
