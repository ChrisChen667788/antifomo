"""Exercise real legacy tables, batch retries, targeted consent and rollback on disposable SQLite."""

from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.models.commercial_migration import MigrationItem, MigrationManifest
from app.models.entities import KnowledgeEntry
from app.models.research_entities import ResearchReportVersion, ResearchTrackingTopic
from app.schemas.commercial_migration import ApplyRequest, GrantRequest, PreviewRequest
from app.services import commercial_migration as service
from test_commercial_workspace import context


@pytest.fixture
def batch_case(context):
    db, space, (owner, viewer, reviewer, outsider) = context
    topic = ResearchTrackingTopic(user_id=owner.user_id, name="旧跟踪", keyword="人工智能")
    card = KnowledgeEntry(
        user_id=owner.user_id,
        title="核实截止",
        content="正文",
        source_domain="research.action_card",
        is_focus_reference=True,
        metadata_payload={"card": {"action_type": "project_timing"}},
    )
    foreign = KnowledgeEntry(
        user_id=outsider.user_id, title="PRIVATE TITLE", content="PRIVATE BODY", is_focus_reference=True
    )
    db.add_all([topic, card, foreign])
    db.flush()
    report = ResearchReportVersion(
        topic_id=topic.id,
        knowledge_entry_id=card.id,
        report_title="申报研究",
        report_payload={"summary": "可追溯样本"},
        action_cards_payload=[{"title": "下一步"}],
    )
    db.add(report)
    db.commit()
    refs = [
        {"source_kind": "report", "source_id": report.id},
        {"source_kind": "focus_reference", "source_id": card.id},
        {"source_kind": "action_card", "source_id": card.id},
        {"source_kind": "focus_reference", "source_id": foreign.id},
    ]
    request = PreviewRequest(space_id=space, items=refs)
    grants = [service.authorize(db, owner, GrantRequest(space_id=space, **ref))["id"] for ref in refs[:3]]
    yield db, space, owner, viewer, outsider, report, card, foreign, request, grants


def test_manifest_replay_redaction_restore_and_rerun(batch_case):
    db, space, owner, viewer, outsider, report, card, foreign, request, grants = batch_case
    assert len(service.candidates(db, viewer, space)["items"]) == 3
    preview = service.preview(db, owner, request)
    assert preview["counts"] == {"ready": 3, "permission_required": 1}
    assert db.scalar(select(func.count()).select_from(MigrationManifest)) == 0
    assert "PRIVATE" not in str(preview)
    apply = ApplyRequest(
        **request.model_dump(), snapshot_digest=preview["snapshot_digest"], idempotency_key="first"
    )
    result = service.apply(db, owner, apply)
    assert service.apply(db, owner, apply) == result
    assert len(result["items"]) == 4
    assert service.preview(db, owner, request)["counts"] == {"already_imported": 3, "permission_required": 1}
    migrated = next(row for row in result["items"] if row["source_kind"] == "report")
    assert (
        service.read_item(db, viewer, UUID(migrated["id"]))["snapshot"]["report_payload"] == report.report_payload
    )
    with pytest.raises(HTTPException) as err:
        service.apply(db, owner, apply.model_copy(update={"snapshot_digest": "0" * 64}))
    assert err.value.status_code == 409
    with pytest.raises(HTTPException):
        service.read_item(db, outsider, UUID(migrated["id"]))
    with pytest.raises(HTTPException):
        service.withdraw(db, viewer, UUID(result["id"]))
    assert service.withdraw(db, owner, UUID(result["id"]))["status"] == "withdrawn"
    with pytest.raises(HTTPException):
        service.read_item(db, owner, UUID(migrated["id"]))
    assert db.get(KnowledgeEntry, card.id).content == "正文"
    assert service.preview(db, owner, request)["snapshot_digest"] == preview["snapshot_digest"]
    result2 = service.apply(db, owner, apply.model_copy(update={"idempotency_key": "rerun"}))
    assert result2["id"] != result["id"]
    assert (
        db.scalar(
            select(func.count()).select_from(MigrationItem).where(MigrationItem.active_grant_id.is_not(None))
        )
        == 3
    )


def test_revocation_snapshot_drift_and_source_owner_guards(batch_case):
    db, space, owner, viewer, outsider, report, card, foreign, request, grants = batch_case
    with pytest.raises(HTTPException):
        service.authorize(
            db, owner, GrantRequest(space_id=space, source_id=foreign.id, source_kind="focus_reference")
        )
    with pytest.raises(HTTPException):
        service.preview(db, viewer, request)
    preview = service.preview(db, owner, request)
    apply = ApplyRequest(
        **request.model_dump(), snapshot_digest=preview["snapshot_digest"], idempotency_key="before-change"
    )
    card.content = "修改过的正文"
    db.commit()
    with pytest.raises(HTTPException) as err:
        service.apply(db, owner, apply)
    assert err.value.status_code == 409
    assert not service.candidates(db, viewer, space)["items"]
    assert not service.candidates(db, viewer, space)["total"]
    for ref in request.items[:3]:
        service.authorize(db, owner, GrantRequest(space_id=space, **ref.model_dump()))
    preview = service.preview(db, owner, request)
    result = service.apply(db, owner, apply.model_copy(update={"snapshot_digest": preview["snapshot_digest"]}))
    imported = next(row for row in result["items"] if row["source_kind"] == "report")
    report_grant = next(
        row["grant_id"] for row in service.candidates(db, owner, space)["items"] if row["source_kind"] == "report"
    )
    service.revoke(db, owner, space, UUID(report_grant))
    service.authorize(db, owner, GrantRequest(space_id=space, **request.items[0].model_dump()))
    assert "申报研究" not in str(service.batch(db, viewer, UUID(result["id"])))
    with pytest.raises(HTTPException):
        service.read_item(db, viewer, UUID(imported["id"]))
    # A report cannot bridge the topic owner's consent to another person's knowledge entry.
    report.knowledge_entry_id = foreign.id
    db.commit()
    assert "申报研究" not in str(service.candidates(db, owner, space))


def test_adopt_precreated_migration_schema(tmp_path):
    from sqlalchemy import create_engine
    from app.db.base import Base
    from test_commercial_migrations import migrate

    url = f"sqlite:///{tmp_path / 'adopt.sqlite'}"
    migrate(url, "20261030_0045")
    engine = create_engine(url)
    for name in ("commercial_migration_grants", "commercial_migration_manifests", "commercial_migration_items"):
        Base.metadata.tables[name].create(engine)
    engine.dispose()
    migrate(url, "20261118_0046")
