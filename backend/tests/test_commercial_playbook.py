from pathlib import Path
from uuid import UUID
import json

import pytest
from fastapi import HTTPException
from app.models.research_entities import ResearchTrackingTopic, ResearchReportVersion
from app.schemas.commercial_migration import GrantRequest, PreviewRequest, ApplyRequest
from app.schemas.commercial_playbook import PlaybookSave, AssignmentCreate, AssignmentUpdate
from app.services import commercial_business, commercial_migration, commercial_playbook as plans
from test_commercial_business import ctx, opportunity

FIXTURES = Path(__file__).parent / "fixtures/commercial_legacy"


def imported(ctx, filename, *, batch_key=None):
    db, space, (owner, *_), *_ = ctx
    topic = ResearchTrackingTopic(user_id=owner.user_id, name="跟踪", keyword="方案")
    db.add(topic)
    db.flush()
    report = ResearchReportVersion(
        topic_id=topic.id, report_title="项目方案", report_payload=json.loads((FIXTURES / filename).read_text())
    )
    db.add(report)
    db.commit()
    ref = {"source_kind": "report", "source_id": report.id}
    commercial_migration.authorize(db, owner, GrantRequest(space_id=space, **ref))
    req = PreviewRequest(space_id=space, items=[ref])
    pre = commercial_migration.preview(db, owner, req)
    result = commercial_migration.apply(
        db,
        owner,
        ApplyRequest(**req.model_dump(), snapshot_digest=pre["snapshot_digest"], idempotency_key=batch_key or filename),
    )
    return UUID(result["id"]), UUID(result["items"][0]["id"])


def test_cards_project_assignments_and_revocation(ctx):
    db, space, (owner, sales, viewer, outsider), *_ = ctx
    opp, *_ = opportunity(ctx)
    oid = UUID(opp["id"])
    batch_id, source_id = imported(ctx, "formal-report.json")
    request = PlaybookSave(migration_item_id=source_id, expected_revision=0, idempotency_key="plan")
    generated = plans.preview(db, sales, oid, request)
    assert generated["mode"] == "formal" and len({c["action_type"] for c in generated["cards"]}) == 6
    assert plans.list_plans(db, sales, oid) == {"items": [], "current_revision": 0}
    plan = plans.save(db, sales, oid, request)
    assert plan == plans.save(db, sales, oid, request)
    assignment = AssignmentCreate(
        playbook_id=plan["id"], action_type="visit_sequence", in_focus=True, idempotency_key="assign"
    )
    row = plans.assign_card(db, sales, oid, assignment)
    assert plans.assign_card(db, sales, oid, assignment) == row
    aid = UUID(row["id"])
    assert plans.assignments(db, viewer, space_id=space, focus_only=True)["items"][0]["id"] == row["id"]
    assert commercial_business.today(db, sales, space)["assignments"][0]["id"] == row["id"]
    p = AssignmentUpdate(action="claim", expected_revision=1, idempotency_key="claim")
    claimed = plans.update_assignment(db, sales, aid, p)
    assert claimed["owner_id"] == str(sales.user_id)
    assert plans.update_assignment(db, sales, aid, p) == claimed
    with pytest.raises(HTTPException):
        plans.update_assignment(
            db, sales, aid, p.model_copy(update={"action": "edit", "idempotency_key": "wrong"})
        )
    for rev, act in enumerate(["return", "claim", "complete", "reopen"], start=2):
        changed = plans.update_assignment(
            db,
            sales,
            aid,
            AssignmentUpdate(action=act, expected_revision=rev, idempotency_key=str(rev), reason="拜访复盘"),
        )
        assert changed["revision"] == rev + 1
    changed = plans.update_assignment(
        db,
        sales,
        aid,
        AssignmentUpdate(action="edit", expected_revision=6, idempotency_key="edited", title="保留人工改稿"),
    )
    assert (
        plans.assign_card(db, sales, oid, assignment.model_copy(update={"idempotency_key": "again"}))["title"]
        == changed["title"]
    )
    with pytest.raises(HTTPException):
        plans.assign_card(db, viewer, oid, assignment)
    commercial_migration.withdraw(db, owner, batch_id)
    assert plans.list_plans(db, sales, oid)["items"] == []
    assert plans.assignments(db, sales, space_id=space, focus_only=True)["items"] == []
    assert commercial_business.today(db, sales, space)["assignments"] == []
    with pytest.raises(HTTPException):
        plans.update_assignment(
            db, sales, aid, AssignmentUpdate(action="edit", expected_revision=7, idempotency_key="x", title="继续")
        )


def test_recovery_and_plan_diffs(ctx):
    db, space, (owner, sales, *_), *_ = ctx
    opp, *_ = opportunity(ctx)
    oid = UUID(opp["id"])
    _, source1 = imported(ctx, "formal-report.json")
    _, source2 = imported(ctx, "recovery-report.json")
    plans.save(
        db, owner, oid, PlaybookSave(migration_item_id=source1, expected_revision=0, idempotency_key="first")
    )
    second = plans.save(
        db, owner, oid, PlaybookSave(migration_item_id=source2, expected_revision=1, idempotency_key="second")
    )
    assert second["mode"] == "recovery" and [c["action_type"] for c in second["cards"]] == ["evidence_recovery"]
    assert len(plans.compare(db, sales, oid, 2, 1)["changed_action_types"]) == 7
    assert commercial_business.get_opportunity(db, sales, oid)["stage"] == opp["stage"]


def test_withdrawn_plan_can_be_replaced_by_an_authorized_report(ctx):
    db, _space, (owner, sales, *_), *_ = ctx
    oid = UUID(opportunity(ctx)[0]["id"])
    batch, first = imported(ctx, "formal-report.json")
    _, second = imported(ctx, "formal-report.json", batch_key="replacement")
    original = plans.save(db, owner, oid, PlaybookSave(migration_item_id=first, expected_revision=0, idempotency_key="first"))
    first_task = plans.assign_card(db, sales, oid, AssignmentCreate(playbook_id=original["id"], action_type="visit_sequence", idempotency_key="assign-old"))
    commercial_migration.withdraw(db, owner, batch)
    listed = plans.list_plans(db, sales, oid)
    assert listed == {"items": [], "current_revision": 1}
    saved = plans.save(db, sales, oid, PlaybookSave(migration_item_id=second, expected_revision=listed["current_revision"], idempotency_key="second"))
    assert saved["revision"] == 2
    assert plans.list_plans(db, sales, oid)["items"] == [saved]
    second_task = plans.assign_card(db, sales, oid, AssignmentCreate(playbook_id=saved["id"], action_type="visit_sequence", idempotency_key="assign-new"))
    assert second_task["id"] != first_task["id"]
    assert plans.assignments(db, sales, oid=oid)["items"] == [second_task]
