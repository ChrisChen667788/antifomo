"""Weekly plan rehearsal with synthetic assignments and independent SQLite sessions."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.commercial_r9_weekly import Coordinate, ZONE, coordinate, weekly
from app.models.commercial_playbook import ActionAssignment, AssignmentEvent
from app.models.decision_studio_entities import KnowledgeSpaceMembership
from app.schemas.commercial_playbook import AssignmentUpdate
from app.services import commercial_business as business, commercial_playbook as tasks
from app.services.commercial_weekly_plan import Decision
from test_commercial_business import ctx, opportunity  # noqa: F401


def create(ctx):
    db, _, (_, sales, *_), *_ = ctx
    opp, ref, _ = opportunity(ctx)
    rows = []
    for index, title in enumerate(["甲环境", "乙联调", "丙回放", "丁用例"]):
        row = tasks.add_assignment(
            db,
            sales,
            UUID(opp["id"]),
            origin_key="step-" + str(index),
            title=title,
            owner_id=sales.user_id,
            due_at=datetime.now(UTC) + timedelta(days=2),
        )
        rows.append(row)
    db.commit()
    return rows, ref


def day(n=6):
    return datetime.now(ZONE).date() + timedelta(days=n)


def command(row, action, **kwargs):
    return Decision(
        action=action,
        expected_revision=row.revision,
        idempotency_key=uuid4().hex,
        reason="合成协调决定",
        **kwargs,
    )


def act(ctx, row, action, **kwargs):
    db, sid, (owner, *_), *_ = ctx
    return coordinate(sid, row.id, command(row, action, **kwargs), db, owner)


def link(ctx, source, target):
    return act(
        ctx,
        target,
        "depend",
        predecessor_id=source.id,
        predecessor_revision=source.revision,
    )


def entries(ctx):
    db, sid, (owner, *_), *_ = ctx
    return weekly(sid, db, owner, plan=True, include_all=True)


def test_blocking_graph_dedup_and_independent_work(ctx):
    db, sid, (owner, sales, *_), *_ = ctx
    (a, b, c, d), _ = create(ctx)
    original = a.due_at
    independent = d.due_at
    link(ctx, a, b)
    link(ctx, b, c)
    delayed = command(a, "postpone", follow_up_on=day())
    result = coordinate(sid, a.id, delayed, db, owner)
    for _ in range(2):
        assert coordinate(sid, a.id, delayed, db, owner) == result
    queue = weekly(sid, db, owner, plan=True)
    assert queue["notifications"] == 1
    assert {r["title"] for r in queue["items"]} == {"乙联调", "丙回放"}
    assert all("丁用例" in r["parallel"] for r in queue["items"])
    assert d.due_at == independent
    assert (
        datetime.fromisoformat(result["coordination"]["initial"]["due_at"]).replace(
            tzinfo=None
        )
        == original
    )
    with pytest.raises(HTTPException):
        tasks.update_assignment(
            db,
            sales,
            b.id,
            AssignmentUpdate(
                action="complete",
                expected_revision=b.revision,
                idempotency_key="no-jump",
            ),
        )
    db.rollback()
    with pytest.raises(HTTPException):
        act(ctx, a, "finish")
    db.rollback()
    act(ctx, a, "finish", proof="测试环境已核实，清单 A-001")
    remaining = weekly(sid, db, owner, plan=True)
    assert [(r["title"], r["blocked_by"]) for r in remaining["items"]] == [
        ("丙回放", ["乙联调"])
    ]
    assert d.due_at == independent
    assert business._opportunity(db, owner, a.opportunity_id).deadline is None
    act(ctx, b, "abandon")
    assert (
        entries(ctx)["totals"]["abandoned"] == 1
        and entries(ctx)["totals"]["blocked"] == 1
    )
    export = weekly(sid, db, owner, plan=True, export=True)
    assert (
        export["attention"] == 2
        and len({item["id"] for item in export["register"]}) == 4
    )


def test_two_managers_pending_revision_seven_protects_legacy_and_return(ctx):
    db, sid, (owner, seller, manager, *_), *_ = ctx
    (a, *_), _ = create(ctx)
    member = db.scalar(
        select(KnowledgeSpaceMembership).where(
            KnowledgeSpaceMembership.member_id == str(manager.user_id)
        )
    )
    member.role = "owner"
    a.revision = 7
    a.due_at = datetime.now(UTC) - timedelta(days=2)
    db.commit()
    aid = a.id
    due = a.due_at
    commands = [
        command(a, "propose", assignee_id=p.user_id, follow_up_on=day())
        for p in (owner, manager)
    ]
    gate = Barrier(2)
    engine = db.get_bind()
    db.rollback()

    def compete(i):
        with Session(engine) as session:
            gate.wait(timeout=10)
            try:
                coordinate(sid, aid, commands[i], session, (owner, manager)[1 - i])
                return 200
            except HTTPException as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(compete, [0, 1]))
    assert sorted(results) == [200, 409]
    recipient = (owner, manager)[results.index(200)]
    db.refresh(a)
    assert a.revision == 8 and a.owner_id == seller.user_id and a.due_at == due
    assert entries(ctx)["totals"]["pending"] == 1
    with pytest.raises(HTTPException) as caught:
        coordinate(
            sid,
            aid,
            Coordinate(
                expected_revision=8,
                idempotency_key="old",
                assignee_id=manager.user_id,
                follow_up_on=day(),
                reason="老客户端直接换人",
            ),
            db,
            owner,
        )
    assert caught.value.status_code == 409
    db.rollback()
    with pytest.raises(HTTPException):
        tasks.update_assignment(
            db,
            seller,
            aid,
            AssignmentUpdate(
                action="edit",
                expected_revision=8,
                idempotency_key="legacy",
                owner_id=recipient.user_id,
            ),
        )
    db.rollback()
    receipt = tasks.assignments(db, recipient, space_id=sid, only_mine=True)["items"]
    assert len(receipt) == 1 and receipt[0]["weekly_receipt"]["can_respond"]
    coordinate(sid, aid, command(a, "return"), db, recipient)
    assert a.owner_id == seller.user_id and a.due_at == due
    assert entries(ctx)["totals"]["returned"] == 1
    act(ctx, a, "propose", assignee_id=recipient.user_id, follow_up_on=day())
    accept = command(a, "accept")
    for _ in range(2):
        coordinate(sid, aid, accept, db, recipient)
    assert a.owner_id == recipient.user_id and a.due_at != due
    assert entries(ctx)["totals"]["accepted"] == 1
    assert (
        len(
            list(
                db.scalars(
                    select(AssignmentEvent).where(
                        AssignmentEvent.assignment_id == aid,
                        AssignmentEvent.action == "weekly_plan",
                    )
                )
            )
        )
        == 4
    )


def test_cycle_and_target_authority_before_appointment(ctx, monkeypatch):
    db, sid, (owner, seller, *_), *_ = ctx
    (a, b, c, d), ref = create(ctx)
    a.owner_id = owner.user_id
    d.owner_id = None
    db.commit()
    link(ctx, a, b)
    with pytest.raises(HTTPException) as cycle:
        link(ctx, b, a)
    assert cycle.value.status_code == 409
    db.rollback()
    check = business._require_signal

    def limited(db, actor, signal_id, space_id):
        if actor.user_id == seller.user_id and signal_id == ref.signal_id:
            raise HTTPException(403, "临时撤销原件许可")
        return check(db, actor, signal_id, space_id)

    with monkeypatch.context() as patch:
        patch.setattr(business, "_require_signal", limited)
        with pytest.raises(HTTPException) as target:
            act(ctx, a, "propose", assignee_id=seller.user_id, follow_up_on=day())
        assert target.value.status_code == 422
        db.rollback()
        assert (
            tasks.assignments(db, seller, space_id=sid, only_mine=True)["items"] == []
        )
    queue = entries(ctx)
    assert sum(len(i["parents"]) for i in queue["items"]) == 1
    assert queue["totals"]["pending"] == 0 and a.revision == 1
    assert any(item["blocker"] == "unassigned" for item in queue["items"])
    act(ctx, d, "propose", assignee_id=seller.user_id, follow_up_on=day())
    assert d.owner_id == owner.user_id
    with monkeypatch.context() as patch:
        patch.setattr(business, "_require_signal", limited)
        with pytest.raises(HTTPException):
            coordinate(sid, d.id, command(d, "accept"), db, seller)
        db.rollback()
    assert d.owner_id == owner.user_id
    act(ctx, d, "cancel")
    assert entries(ctx)["totals"]["pending"] == 0
