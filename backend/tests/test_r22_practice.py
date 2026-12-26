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
