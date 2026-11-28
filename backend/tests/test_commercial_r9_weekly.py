from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.api.commercial_r9_weekly import Coordinate, ZONE, blocker, coordinate, weekly
from app.models.commercial_playbook import AssignmentEvent
from app.schemas.commercial_playbook import AssignmentUpdate
from app.services import commercial_playbook as task
from test_commercial_business import ctx, opportunity  # noqa: F401


def put(ctx, age=-2, key="coordination", named=True):
    db, _, (_, sales, *_), *_ = ctx
    opp, ref, _ = opportunity(ctx, key=key)
    row = task.add_assignment(
        db,
        sales,
        UUID(opp["id"]),
        origin_key=key,
        title="核对采购交接边界",
        owner_id=sales.user_id if named else None,
        due_at=datetime.now(UTC) + timedelta(days=age),
    )
    db.commit()
    return row, ref


def test_weekly_queue_reassignment_roundtrip_and_dedup(ctx):
    db, space, (owner, sales, viewer, foreign), *_ = ctx
    row, _ = put(ctx)
    undated, _ = put(ctx, 4, "unassigned", False)
    later, _ = put(ctx, 4, "scheduled")
    completed, _ = put(ctx, -2, "completed")
    completed.status = "completed"
    db.commit()
    before = weekly(space, db, owner)
    assert [(item["id"], item["blocker"]) for item in before["items"]] == [
        (str(row.id), "overdue"),
        (str(undated.id), "unassigned"),
    ]
    for principal in (sales, viewer, foreign):
        with pytest.raises(HTTPException) as denied:
            weekly(space, db, principal)
        assert denied.value.status_code == 403
    second = weekly(space, db, owner, offset=1, limit=1)
    assert second["total"] == 2 and [i["id"] for i in second["items"]] == [
        str(undated.id)
    ]
    day = before["day"] + timedelta(days=2)
    cmd = Coordinate(
        expected_revision=1,
        idempotency_key="coord",
        assignee_id=owner.user_id,
        follow_up_on=day,
        reason="安排双方现场核对",
    )
    for invalid, code in [
        (cmd.model_copy(update={"assignee_id": viewer.user_id}), 422),
        (cmd.model_copy(update={"follow_up_on": day - timedelta(days=5)}), 422),
        (cmd.model_copy(update={"expected_revision": 7}), 409),
    ]:
        with pytest.raises(HTTPException) as caught:
            coordinate(space, row.id, invalid, db, owner)
        assert caught.value.status_code == code
        db.rollback()
    saved = coordinate(space, row.id, cmd, db, owner)
    assert saved == coordinate(space, row.id, cmd, db, owner)
    assert (
        saved["revision"] == 2
        and saved["in_focus"]
        and saved["owner_id"] == str(owner.user_id)
    )
    assert datetime.fromisoformat(saved["due_at"]).astimezone(ZONE).hour == 18
    assert len(weekly(space, db, owner)["items"]) == 2
    assert (
        next(
            i
            for i in task.assignments(db, owner, space_id=space, only_mine=True)[
                "items"
            ]
            if i["id"] == str(row.id)
        )["weekly_decision"]
        == cmd.reason
    )
    assert (
        db.scalar(
            select(func.count())
            .select_from(AssignmentEvent)
            .where(AssignmentEvent.action == "weekly_coordination")
        )
        == 1
    )
    with pytest.raises(HTTPException) as conflict:
        coordinate(
            space, row.id, cmd.model_copy(update={"reason": "不同决议"}), db, owner
        )
    assert conflict.value.status_code == 409
    done = task.update_assignment(
        db,
        owner,
        row.id,
        AssignmentUpdate(
            action="complete", expected_revision=2, idempotency_key="done"
        ),
    )
    assert done["status"] == "completed"
    recent = next(
        i for i in weekly(space, db, owner)["items"] if i["id"] == str(row.id)
    )
    assert (
        recent["blocker"] is None
        and recent["decision"] == cmd.reason
        and recent["status"] == "completed"
    )
    assert blocker(later, before["day"]) is None


def test_weekly_origin_revocation_and_recipient_scope(ctx):
    db, space, (owner, sales, *_), _, _, revoked = ctx
    row, ref = put(ctx)
    revoked.add(ref.signal_id)
    assert weekly(space, db, owner)["items"] == []
    cmd = Coordinate(
        expected_revision=1,
        idempotency_key="blocked",
        assignee_id=sales.user_id,
        follow_up_on=datetime.now(ZONE).date(),
        reason="重新核实",
    )
    with pytest.raises(HTTPException) as denied:
        coordinate(space, row.id, cmd, db, owner)
    assert denied.value.status_code == 403
    assert row.revision == 1
    revoked.clear()
    with pytest.raises(HTTPException) as missing:
        coordinate(space, uuid4(), cmd, db, owner)
    assert missing.value.status_code == 404


def test_weekly_respects_beijing_day_boundary_and_recipient_visibility(ctx, monkeypatch):
    db, space, (owner, seller, *_), *_ = ctx
    row, ref = put(ctx)
    local_day = datetime.now(ZONE).date()
    # 16:00 UTC on the previous calendar date is local midnight.
    row.due_at = datetime.combine(local_day, datetime.min.time(), ZONE).astimezone(UTC)
    db.commit()
    assert not weekly(space, db, owner)["items"]
    row.due_at -= timedelta(seconds=1)
    db.commit()
    assert weekly(space, db, owner)["items"][0]["blocker"] == "overdue"

    from app.services import commercial_business
    check = commercial_business._require_signal

    def recipient_grant(db, actor, signal_id, space_id):
        if actor.user_id == seller.user_id and signal_id == ref.signal_id:
            raise HTTPException(403, "Recipient does not have the project source")
        return check(db, actor, signal_id, space_id)

    monkeypatch.setattr(commercial_business, "_require_signal", recipient_grant)
    cmd = Coordinate(expected_revision=1, idempotency_key="recipient", assignee_id=seller.user_id,
                     follow_up_on=local_day, reason="请核对原始招采责任")
    with pytest.raises(HTTPException) as denied:
        coordinate(space, row.id, cmd, db, owner)
    assert denied.value.status_code == 422 and row.revision == 1
