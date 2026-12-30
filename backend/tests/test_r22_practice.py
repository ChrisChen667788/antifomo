"""Real team API exercise, all accounts and notices are synthetic."""

from datetime import timedelta
from uuid import uuid4

import pytest
from app.services import commercial_practice as practice
from test_commercial_r7_radar import ok, restrict
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_promises import office  # noqa: F401


@pytest.fixture
def practice_desk(office):  # noqa: F811 - shared project fixture from test_r21_promises
    return office


def get(w, who="admin"):
    return ok(w["request"](who, "GET", w["path"] + "/practice"))


def queue(w, who="admin", projects=None, status=200):
    path = "/api/commercial/spaces/" + w["ids"]["space"] + "/priorities"
    resp = w["request"](who, "POST", path, {"projects": projects or [w["opp"]["id"]]})
    assert resp.status_code == status, resp.text
    if status == 200:
        return resp.json()["rows"]


def send(w, action, who="admin", code=200, **kwargs):
    data = get(w, who)
    fields = {
        "basis": data["basis"],
        "expected_revision": data["revision"],
        "idempotency_key": str(uuid4()),
        "action": action,
    }
    if action == "attempt":
        fields.update(
            job="sales",
            decision="verify",
            span_id=data["spans"][0]["id"],
            quote="Acceptance",
            rationale="Check with the customer who approves acceptance.",
        )
    elif action in ("approve", "return"):
        fields.update(advice="Confirm who signs the acceptance record.")
    resp = w["request"](who, "POST", w["path"] + "/practice", dict(fields, **kwargs))
    assert resp.status_code == code, resp.text
    return resp.json()


def test_290_queue_scoped_deduplicated(practice_desk):
    w = practice_desk
    projects = [str(uuid4()), w["opp"]["id"], w["opp"]["id"]]
    assert [r["id"] for r in queue(w, projects=projects)] == [w["opp"]["id"]]
    queue(w, projects=projects * 5, status=422)
    assert w["request"]("external", "GET", w["path"] + "/practice").status_code in [
        403,
        404,
    ]
    restrict(w["req"], w["src"])
    assert queue(w, "editor") == []


def test_291_responsibility_and_escalation(practice_desk):
    w = practice_desk
    w["send"]("submit")
    row = queue(w, "legal")[0]
    assert "opinion" in row["flags"] and row["tool"] == "terms"
    w["send"]("review", "legal", department="legal", decision="return")
    assert queue(w)[0]["rank"] == 0
    send(w, "later", code=409, expected_revision=0)


def test_292_personal_focus_clock_replay_and_privacy(practice_desk, monkeypatch):
    w = practice_desk
    start = practice.clock()
    monkeypatch.setattr(practice, "clock", lambda: start)
    opts = {"idempotency_key": "my-later", "expected_revision": 0}
    assert send(w, "later", **opts)["focus"] == "later"
    assert send(w, "later", **opts)["revision"] == 1
    assert queue(w, "legal")[0]["focus"] == "resume"
    send(w, "pin", code=409, **opts)
    monkeypatch.setattr(practice, "clock", lambda: start + timedelta(hours=4))
    assert queue(w)[0]["focus"] == "resume"
    assert send(w, "pin", expected_revision=1)["focus"] == "pin"
    w["send"]("submit")
    assert queue(w)[0]["focus"] == "resume"


def test_293_progress_and_readiness(practice_desk):
    w = practice_desk
    before = get(w)
    w["send"]("submit")
    send(w, "attempt", code=409, basis=before["basis"])
    w["approve"]()
    assert "release" in queue(w, "manager")[0]["flags"]
    w["send"]("issue", "manager")
    w["send"]("offer")
    assert "receive" in queue(w, "delivery")[0]["flags"]
    assert get(w)["progress"]["handoff"] == "offered"


@pytest.mark.parametrize(
    "stage,state,accepted,expected",
    [
        ("lead", "empty", False, "verify"),
        ("lost", "issued", True, "retire"),
        ("proposal", "review", False, "review"),
        ("proposal", "issued", False, "handover"),
        ("proposal", "blocked", False, "correct"),
        ("won", "issued", True, "collect"),
    ],
)
def test_294_live_branching(stage, state, accepted, expected):
    s = {
        "stage": stage,
        "state": state,
        "handoff": {"status": "accepted"} if accepted else None,
        "ticket": None,
        "linked_cases": [],
        "signed": False,
        "paid": False,
    }
    assert practice.intent(s) == expected
    if stage == "won":
        s["linked_cases"] = [{"state": "active"}]
        assert practice.intent(s) == "respond"
        s.update(linked_cases=[], signed=True, paid=True)
        assert practice.intent(s) == "retire"


def test_295_evidence_and_actor_binding(practice_desk):
    w = practice_desk
    send(w, "attempt", code=422, quote="Made up excerpt")
    send(w, "attempt", code=422, author=w["ids"]["legal"])
    send(w, "attempt", code=403, job="legal")
    send(w, "attempt")
    send(w, "attempt", code=409)
    assert get(w, "legal")["items"] == []
    assert "rationale" not in str(queue(w, "manager"))


def test_296_local_experience_is_role_filtered(practice_desk):
    w = practice_desk
    assert get(w, "legal")["patterns"] == {}
    assert "legal" in get(w, "legal")["jobs"]
    assert "legal" not in get(w)["jobs"]
    assert "patterns" not in queue(w)[0]


def test_297_manager_separation_and_review_inbox(practice_desk):
    w = practice_desk
    w["grant"]("admin", "manager")
    row = send(w, "attempt")["items"][0]
    send(w, "approve", code=403, entry=row["id"])
    send(w, "return", "manager", code=422, entry=row["id"])
    assert queue(w, "manager")[0]["counts"]["review"] == 1
    assert queue(w, "manager")[0]["tool"] == "practice"
    assert get(w, "manager")["items"][0]["can_review"]


def test_298_revision_chain(practice_desk):
    w = practice_desk
    row = send(w, "attempt", decision="retire")["items"][0]
    assert row["expected"] == "verify" and row["status"] == "revise"
    assert "rewrite" in queue(w)[0]["flags"]
    send(w, "attempt", code=409, correction=row["id"])
    new = send(
        w, "attempt", correction=row["id"], rationale="Use the current proof instead."
    )["items"][0]
    send(w, "return", "manager", entry=new["id"], reason="timing")
    assert get(w)["items"][0]["reason"] == "timing"
    send(w, "attempt", code=409, correction=row["id"])
    fix = send(
        w,
        "attempt",
        correction=new["id"],
        rationale="Ask for the expected sign-off date.",
    )["items"][0]
    assert fix["round"] == 3
    send(w, "approve", "manager", entry=fix["id"])
    assert queue(w)[0]["counts"]["corrected"] == 1


def test_299_due_and_early_guard(practice_desk, monkeypatch):
    w = practice_desk
    now = practice.clock()
    monkeypatch.setattr(practice, "clock", lambda: now)
    key = send(w, "attempt")["items"][0]["id"]
    send(w, "approve", "manager", entry=key)
    send(w, "followup", code=409, entry=key, outcome="not_used")
    now += timedelta(hours=72)
    assert "revisit" in queue(w)[0]["flags"]
    send(w, "followup", code=409, entry=key, outcome="applied")
    send(w, "followup", entry=key, outcome="inconclusive")
    assert queue(w)[0]["counts"]["changed"] == 0


def test_300_revoked_authority_does_not_revive(practice_desk):
    w = practice_desk
    key = send(w, "attempt")["items"][0]["id"]
    send(w, "approve", "manager", entry=key)
    w["grant"]("manager", "manager", "deny")
    w["grant"]("manager", "manager")
    assert not get(w)["items"]
    assert queue(w)[0]["counts"]["approved"] == 0
    send(w, "followup", code=409, entry=key, outcome="inconclusive")


def test_301_verify_recorded_delta(practice_desk):
    w = practice_desk
    key = send(w, "attempt")["items"][0]["id"]
    send(w, "approve", "manager", entry=key)
    w["send"]("submit")
    send(w, "followup", "manager", code=403, entry=key, outcome="applied")
    out = send(w, "followup", entry=key, outcome="applied")
    assert out["items"][0]["followup"]["changed"] == ["state"]
    send(w, "followup", code=409, entry=key, outcome="not_used")


def test_302_metrics_follow_withdrawal(practice_desk):
    w = practice_desk
    key = send(w, "attempt")["items"][0]["id"]
    send(w, "approve", "manager", entry=key)
    w["send"]("submit")
    send(w, "followup", entry=key, outcome="inconclusive")
    counts = queue(w)[0]["counts"]
    assert counts["approved"] == counts["checked"] == counts["changed"] == 1
    assert not queue(w, "legal")[0]["counts"]["approved"]
    send(w, "withdraw", entry=key)
    assert sum(queue(w)[0]["counts"].values()) == 0


def test_291_real_sales_room_flags(practice_desk):
    w = practice_desk
    base = w["path"] + "/dealroom"
    cur = ok(w["request"]("admin", "GET", base))
    cmd = {
        "action": "seat",
        "alias": "Operations",
        "seat": "sponsor",
        "stance": "backing",
        "expected_revision": 0,
        "opportunity_revision": cur["opportunity_revision"],
        "source_revision": cur["source_revision"],
        "span_id": cur["spans"][0]["id"],
        "idempotency_key": str(uuid4()),
        "note": "Sponsor verified",
    }
    ok(w["request"]("admin", "POST", base, cmd))
    row = queue(w)[0]
    assert row["tool"] == "dealroom" and "single" in row["flags"]
    assert "single" not in queue(w, "delivery")[0]["flags"]
    assert "Operations" not in str(row)


def test_291_bidroom_summary_and_permission(practice_desk):
    from test_r22_bids import Desk

    w = practice_desk
    b = Desk({"req": w["request"], "url": w["path"] + "/channels"})
    b.edition(deadline=(practice.clock() + timedelta(days=10)).isoformat())
    r = queue(w)[0]
    assert r["tool"] == "bidroom" and "lot_fill" in r["flags"]
    assert "lot_fill" not in queue(w, "service")[0]["flags"]


def test_291_escalation_enters_worklist(practice_desk):
    from test_r22_service import Board, establish

    w = practice_desk
    establish(w)
    b = Board(w)
    b.send("open")
    b.send("escalate")
    row = queue(w, "manager")[0]
    assert "escalation" in row["flags"] and row["rank"] == 0
    b.send("take", "manager")
    assert "escalation" not in queue(w, "manager")[0]["flags"]


def test_291_independence_respected_by_inbox(practice_desk):
    w = practice_desk
    w["grant"]("admin", "finance")
    w["grant"]("admin", "manager")
    w["grant"]("legal", "manager")
    w["send"]("submit")
    assert "opinion" not in queue(w)[0]["flags"]
    w["approve"]()
    assert "release" not in queue(w)[0]["flags"]
    assert "release" not in queue(w, "legal")[0]["flags"]
    assert "release" in queue(w, "manager")[0]["flags"]


def _ranked(w, ids, order="priority", who="admin", status=200, **kwargs):
    path = "/api/commercial/spaces/" + w["ids"]["space"] + "/priorities"
    response = w["request"](
        who, "POST", path, {"candidates": ids, "order": order, **kwargs}
    )
    assert response.status_code == status, response.text
    assert status != 200 or "no-store" in response.headers["cache-control"]
    return response.json()


def _roster(w, size):
    from uuid import UUID

    from app.models.commercial_business import CommercialAccount, CommercialOpportunity
    from sqlalchemy.orm import Session

    with Session(w["engine"]) as db:
        first = db.get(CommercialOpportunity, UUID(w["opp"]["id"]))
        ids = []
        for n in range(size):
            account = CommercialAccount(
                space_id=first.space_id,
                name=f"synthetic-{n}",
                signal_ids=[str(first.signal_id)],
                owner_id=first.owner_id,
                idempotency_key=f"account-{n}",
                request_digest="b" * 64,
            )
            db.add(account)
            db.flush()
            row = CommercialOpportunity(
                space_id=first.space_id,
                title=f"Test project {n}",
                stage="lead",
                account_id=account.id,
                signal_id=first.signal_id,
                owner_id=first.owner_id,
                next_action="Call customer",
                deadline=None,
                idempotency_key=f"deal-{n}",
                request_digest="a" * 64,
            )
            db.add(row)
            db.flush()
            ids.append(str(row.id))
        db.commit()
    return ids


def test_ranked_priority_finds_late_page_risk_and_deadlines(practice_desk, monkeypatch):
    from uuid import UUID

    from app.models.commercial_business import CommercialOpportunity
    from sqlalchemy.orm import Session

    w = practice_desk
    ids = _roster(w, 28)
    ids.append(w["opp"]["id"])
    now = practice.clock()
    monkeypatch.setattr(practice, "clock", lambda: now)
    with Session(w["engine"]) as db:
        for key, hours in zip(ids[-5:-1], [-1, -2, 24, -3], strict=True):
            row = db.get(CommercialOpportunity, UUID(key))
            row.deadline = now + timedelta(hours=hours)
            if hours == -3:
                row.stage = "lost"
        db.commit()
    w["send"]("submit")
    w["send"]("review", "legal", department="legal", decision="return")
    calls = []
    evaluate = practice.priority

    def spy(db, actor, oid, sid, **kwargs):
        calls.append(oid)
        return evaluate(db, actor, oid, sid, **kwargs)

    monkeypatch.setattr(practice, "priority", spy)
    results = _ranked(w, ids + [ids[-1], str(uuid4())])
    page = results["rows"]
    assert [row["id"] for row in page[:4]] == [ids[-4], ids[-5], ids[-1], ids[-3]]
    assert len(page) == len(calls) == 12
    assert page[2]["flags"] == ["blocked"]
    assert page[2]["alert_tools"] == {"blocked": "terms"}
    assert not results["partial"] and results["more"]
    seen = {row["id"] for row in page}
    while results["more"]:
        results = _ranked(w, [oid for oid in ids if oid not in seen])
        assert results["rows"]
        for row in results["rows"]:
            assert row["id"] not in seen
            seen.add(row["id"])
    assert seen == set(ids)
    due = _ranked(w, ids, order="due")
    assert [r["id"] for r in due["rows"]] == [ids[-4], ids[-5], ids[-3]]
    assert not due["more"]
    assert not _ranked(w, ids, mine=True)["rows"]
    assert (
        _ranked(w, ids, order="deadline", mine=True, who="editor")["rows"][0]["id"]
        == ids[-4]
    )


def test_ranked_rechecks_access_and_rejects_unbounded_inputs(practice_desk):
    w = practice_desk
    key = w["opp"]["id"]
    _ranked(w, [], status=422)
    _ranked(w, [key] * 769, status=422)
    _ranked(w, [key], order="fake", status=422)
    _ranked(w, [key], projects=[key], status=422)
    _ranked(w, [key], mine="false", status=422)
    assert _ranked(w, [key, key], who="editor")["rows"][0]["id"] == key
    restrict(w["req"], w["src"])
    blocked = _ranked(w, [key], who="editor")
    assert blocked["rows"] == [] and not blocked["more"]
    assert key not in str(blocked)


def test_ranked_coaching_pin_and_personal_snooze_cross_pages(practice_desk):
    w = practice_desk
    ids = _roster(w, 13) + [w["opp"]["id"]]
    send(w, "pin", expected_revision=0)
    assert _ranked(w, ids)["rows"][0]["focus"] == "pin"
    send(w, "later", expected_revision=1)
    assert ids[-1] not in [row["id"] for row in _ranked(w, ids)["rows"]]
    assert _ranked(w, [ids[-1]], who="manager")["rows"][0]["focus"] == "resume"
    send(w, "attempt")
    lead = _ranked(w, ids, who="manager")["rows"][0]
    assert lead["flags"] == ["approve"] and lead["tool"] == "practice"


def test_ranked_budget_reports_incomplete_when_unseen_risk_can_outrank(
    practice_desk, monkeypatch
):
    from uuid import UUID

    from app.services import commercial_worklist as queue_service
    from sqlalchemy import event

    # Use real projects so the final access check runs even when ranking is stubbed.
    calls, costs = [], []
    original_pins = queue_service._page_pins

    def measure(db, actor, sid, keys):
        statements = []
        connection = db.connection()

        def counted(conn, cursor, statement, parameters, context, multiple):
            statements.append(statement)

        event.listen(connection, "before_cursor_execute", counted)
        try:
            return original_pins(db, actor, sid, keys)
        finally:
            event.remove(connection, "before_cursor_execute", counted)
            costs.append((len(keys), len(statements)))

    monkeypatch.setattr(queue_service, "_page_pins", measure)
    ids = sorted(_roster(practice_desk, 50))
    reads = [(UUID(oid), 0, None, 1) for oid in ids[:25]]
    monkeypatch.setattr(queue_service, "_shortlist", lambda *_: reads)

    def evaluate(db, actor, oid, sid, **kwargs):
        calls.append(oid)
        return {"id": str(oid), "rank": 4, "deadline": None}

    monkeypatch.setattr(practice, "priority", evaluate)
    page = _ranked(practice_desk, ids)
    assert len(calls) == 24 and len(page["rows"]) == 12
    assert page["partial"] and page["more"]
    # The fixture fits one directory and one source batch. A future optimisation
    # can reduce query count, but must not regress into per-row reads.
    assert [size for size, _ in costs] == [24, 24]
    assert all(0 < count <= 8 for _, count in costs), costs
    print("worklist permission checks (projects, SQL statements):", costs)


def test_ranked_drift_is_a_conflict_not_a_mixed_page(practice_desk, monkeypatch):
    from app.services import commercial_worklist as queue_service

    w = practice_desk
    shortlist = queue_service._shortlist
    reads = []

    def racing(*args):
        result = shortlist(*args)
        reads.append(1)
        return result if len(reads) == 1 else []

    monkeypatch.setattr(queue_service, "_shortlist", racing)
    failed = _ranked(w, [w["opp"]["id"]], status=409)
    assert "practice_refresh" in str(failed)
    assert "rows" not in failed


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("change", ["source", "project"])
def test_queue_rechecks_earlier_row_when_access_changes_during_next(
    practice_desk, monkeypatch, legacy, change
):
    """A second, authorised writer changes ACLs after the first project's last read."""
    w = practice_desk
    w["send"]("submit")
    first = w["opp"]["id"]
    ids = [first, *_roster(w, 1)]
    original = practice.priority
    checked = []

    def race(db, actor, oid, sid, **kwargs):
        if checked == [first]:
            if change == "source":
                restrict(w["req"], w["src"])
            else:
                w["grant"]("manager", "manager", "deny")
        checked.append(str(oid))
        return original(db, actor, oid, sid, **kwargs)

    monkeypatch.setattr(practice, "priority", race)
    who = "editor" if change == "source" else "manager"
    cmd = {"projects": ids} if legacy else {"candidates": ids, "order": "priority"}
    path = "/api/commercial/spaces/" + w["ids"]["space"] + "/priorities"
    response = w["request"](who, "POST", path, cmd)
    assert checked == ids
    assert response.status_code == 409, response.text
    assert "practice_refresh" in response.text
    assert first not in response.text and "rows" not in response.json()


def test_checkpoint_guards_whole_walk_and_scope(practice_desk, monkeypatch):
    from uuid import UUID

    from app.models.commercial_business import CommercialOpportunity
    from sqlalchemy.orm import Session

    w = practice_desk
    ids = _roster(w, 27)
    now = practice.clock()
    monkeypatch.setattr(practice, "clock", lambda: now)
    first = _ranked(w, ids)
    reviewed = [r["id"] for r in first["rows"]]
    mark = {**first["checkpoint"], "reviewed": reviewed}
    remaining = [x for x in ids if x not in reviewed]
    assert set(first["checkpoint"]) == {"stamp", "issued_at"}
    second = _ranked(w, remaining[::-1], checkpoint=mark)
    assert len(second["rows"]) == 12
    for items, kw in [
        (remaining, {"order": "deadline"}),
        (remaining, {"who": "editor"}),
        (ids, {}),
        (remaining[:-1], {}),
    ]:
        failed = _ranked(w, items, checkpoint=mark, status=409, **kw)
        assert "practice_refresh" in str(failed) and not any(
            i in str(failed) for i in ids
        )
    reviewed += [r["id"] for r in second["rows"]]
    mark = {**second["checkpoint"], "reviewed": reviewed}
    tail = [x for x in ids if x not in reviewed]
    assert len(_ranked(w, tail, checkpoint=mark)["rows"]) == 3
    with Session(w["engine"]) as db:
        db.get(CommercialOpportunity, UUID(reviewed[0])).revision += 1
        db.commit()
    _ranked(w, tail, checkpoint=mark, status=409)


def test_checkpoint_rechecks_focus_and_expires(practice_desk, monkeypatch):
    from datetime import timedelta

    w = practice_desk
    ids = _roster(w, 13) + [w["opp"]["id"]]
    send(w, "pin", expected_revision=0)
    now = practice.clock()
    monkeypatch.setattr(practice, "clock", lambda: now)
    first = _ranked(w, ids)
    reviewed = [r["id"] for r in first["rows"]]
    remaining = [x for x in ids if x not in reviewed]
    mark = {**first["checkpoint"], "reviewed": reviewed}
    assert ids[-1] in reviewed
    _ranked(w, remaining, checkpoint=mark)
    monkeypatch.setattr(practice, "clock", lambda: now + timedelta(minutes=5))
    _ranked(w, remaining, checkpoint=mark, status=409)
    monkeypatch.setattr(practice, "clock", lambda: now)
    send(w, "later", expected_revision=1)
    _ranked(w, remaining, checkpoint=mark, status=409)


def test_large_directory_checkpoint_is_bounded_and_binds_every_row():
    from types import SimpleNamespace
    from uuid import uuid4

    from app.services import commercial_worklist as queue

    reviewed = [uuid4() for _ in range(767)]
    actor = SimpleNamespace(user_id=uuid4())
    scope = uuid4()
    now = practice.clock()
    cmd = queue.RankedSelection(order="priority", candidates=[uuid4()])
    roles = {str(i): ("p" * 64, "sales", {"sales", "delivery"}) for i in range(45)}
    pins = {key: (1, roles) for key in reviewed}
    versions = {key: {} for key in reviewed}

    def make():
        return queue._receipt(actor, scope, cmd, reviewed, pins, versions, now)

    first = make()
    assert len(first["stamp"]) == 64
    pins[reviewed[0]] = (2, roles)
    assert first != make()


def test_deadline_walk_expires_when_private_snooze_ends(practice_desk, monkeypatch):
    from datetime import timedelta
    from uuid import UUID

    from app.models.commercial_business import CommercialOpportunity
    from sqlalchemy.orm import Session

    w = practice_desk
    now = practice.clock()
    monkeypatch.setattr(practice, "clock", lambda: now)
    send(w, "later", expected_revision=0)
    first_id = w["opp"]["id"]
    ids = _roster(w, 13) + [first_id]
    with Session(w["engine"]) as db:
        for key in ids:
            db.get(CommercialOpportunity, UUID(key)).deadline = now + timedelta(
                days=2 if key == first_id else 3
            )
        db.commit()
    monkeypatch.setattr(practice, "clock", lambda: now + timedelta(hours=3, minutes=59))
    first = _ranked(w, ids, order="deadline")
    reviewed = [r["id"] for r in first["rows"]]
    assert first_id in reviewed
    mark = {**first["checkpoint"], "reviewed": reviewed}
    monkeypatch.setattr(practice, "clock", lambda: now + timedelta(hours=4))
    _ranked(
        w,
        [r for r in ids if r not in reviewed],
        order="deadline",
        checkpoint=mark,
        status=409,
    )


def test_changed_displaced_candidate_cannot_hide_new_urgency(
    practice_desk, monkeypatch
):
    from uuid import UUID

    from app.services import commercial_worklist as queue

    w = practice_desk
    # Match the shortlist's UUID tie-break. Give the first candidate a
    # worse live rank so the thirteenth must be evaluated and evict it.
    ids = sorted(UUID(key) for key in _roster(w, 13))
    displaced = ids[0]
    monkeypatch.setattr(queue, "_shortlist", lambda *_: [(i, 0, None, 1) for i in ids])
    monkeypatch.setattr(
        practice,
        "priority",
        lambda db, actor, oid, sid, **kw: {
            "id": str(oid),
            "rank": 1 if oid == displaced else 0,
            "deadline": None,
        },
    )
    original = queue._versions
    attempts = []

    def race(*args):
        current = original(*args)
        attempts.append(1)
        if len(attempts) > 1 and displaced in current:
            current[displaced]["records"]["bid"] = 2
        return current

    monkeypatch.setattr(queue, "_versions", race)
    response = _ranked(w, [str(i) for i in ids], status=409)
    assert "practice_refresh" in str(response)
