"""Disposable, multi-role API exercises across promises, delivery and formal service."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.services import commercial_fulfilment as service
from test_commercial_r7_radar import capture, ok, restrict
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_promises import contract, office, transferred  # noqa: F401


def moment(minutes=0):
    return (datetime.now(UTC) + timedelta(minutes=minutes)).isoformat()


def establish(w):
    def post(person, endpoint, **body):
        return ok(w["request"](person, "POST", endpoint, {"idempotency_key": str(uuid4()), **body}))

    link = contract(w, "24x7")
    w["terms"]["contract"] = link
    transferred(w)
    w["send"]("sign", "delivery", note="Contract SVC-1 / signed copy")
    w["send"]("pay", "finance", note="Invoice 110")
    signal = w["signal"]
    ref = {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "span_id": signal["spans"][0]["id"],
        "quote": signal["spans"][0]["text"],
    }
    path = w["path"] + "/delivery-projects"
    project = post("admin", path, delivery_owner_id=w["ids"]["delivery"], title="Synthetic service")
    scope = path + "/" + project["id"]
    kb = "/api/commercial/knowledge-entries"
    entry = post(
        "admin",
        kb,
        space_id=w["ids"]["space"],
        usage_scope="space",
        title="Implementation",
        body="Prove clean responses",
        scenario="Test",
        product_version="1",
        owner_id=w["ids"]["admin"],
        sources=[ref],
        expires_at=moment(480),
        expected_revision=0,
    )
    approved = post(
        "editor",
        kb + "/" + entry["id"] + "/review",
        space_id=w["ids"]["space"],
        decision="approve",
        reason="Evidence",
        expected_revision=1,
    )
    handoff = post(
        "editor",
        scope + "/handoffs",
        title="REST",
        deliverable="API",
        owner_id=w["ids"]["delivery"],
        prerequisites="Key",
        exclusions="Live data",
        acceptance_criteria="Three clean responses",
        audience="internal",
        source={"entry_id": entry["id"], "entry_revision": approved["revision"]},
        expected_revision=project["revision"],
    )
    item = handoff["data"]["items"][0]["id"]
    accepted = post(
        "delivery",
        scope + "/handoffs/" + item + "/review",
        decision="accept",
        reason="Ready",
        expected_revision=handoff["revision"],
    )
    frozen = post(
        "delivery",
        scope + "/freeze",
        purpose="service",
        reason="Shift",
        expected_revision=accepted["revision"],
    )
    w.update(item=item, scope=scope, frozen=frozen, post=post, link=link)


class Board:
    def __init__(self, w):
        self.w, self.path = w, w["path"] + "/fulfilment"
        self.refresh()

    def refresh(self, actor="service"):
        self.data = ok(self.w["request"](actor, "GET", self.path))
        return self.data

    def send(self, action, person="service", status=200, **fields):
        body = {
            "action": action,
            "idempotency_key": str(uuid4()),
            "basis": self.data["basis"],
            "expected_revision": 0,
            "note": "Team observation " + action,
        }
        if action == "open":
            body.update(item_id=self.w["item"], title="Slow response")
        else:
            row = self.data["cases"][0]
            body.update(
                case_id=row["id"], case_revision=row["case_revision"], expected_revision=row["revision"]
            )
        self.last = {**body, **fields}
        resp = self.w["request"](person, "POST", self.path, self.last)
        assert resp.status_code == status, (action, resp.text[:350])
        if status == 200:
            self.data = resp.json()
            return self.data["cases"][0]

    def close(self):
        self.send("resolve")
        return self.send("verify")

    def plan(self, **kw):
        return self.send(
            "plan",
            "delivery",
            **{
                "risk": "high",
                "rollback_plan": "restore v1",
                "test": "replay requests",
                "start": moment(-20),
                "end": moment(80),
                **kw,
            },
        )

    def receipt(self):
        return self.send("receipt", "delivery", reference="Customer M-22", received_at=moment())

    def value(self, **kw):
        return self.send(
            "value",
            "delivery",
            **{
                "metric": "Latency",
                "unit": "ms",
                "direction": "lower",
                "before": "200",
                "after": "100",
                "start": moment(-60),
                "end": moment(),
                **kw,
            },
        )


@pytest.fixture
def active(office):  # noqa: F811
    establish(office)
    board = Board(office)
    board.send("open")
    return board


def test_277_requires_signed_release_won_and_current_freeze(office):  # noqa: F811
    board = Board(office)
    assert set(board.data["missing"]) == {"won", "release", "signature", "contract", "handoff", "freeze"}
    establish(office)
    assert not board.refresh()["missing"]
    assert board.data["choices"][0]["criteria"] == "Three clean responses"
    board.send("open", "delivery", 403)
    board.send("open", status=409, item_id=str(uuid4()))
    old = board.data["basis"]
    contract(office, "24x7", 240, 1)
    board.send("open", status=409, basis=old)
    assert "release" in board.refresh()["missing"]
    board.send("open", status=409)


def test_278_native_case_revocation_and_retry(active):
    b = active
    first = b.data["selected"]
    w = b.w
    retry = ok(w["request"]("service", "POST", b.path, b.last))
    assert len(retry["cases"]) == 1 and retry["selected"] == first
    case = ok(w["request"]("service", "GET", w["path"] + "/service-cases/" + first))
    assert case["data"]["contract"] == w["link"] and case["data"]["item_id"] == w["item"]
    assert case["data"]["release_revision"] == retry["release_revision"]
    assert retry["cases"][0]["linked"] and not retry["external_action_authorized"]
    assert w["request"]("external", "GET", b.path).status_code in (403, 404)
    restrict(w["req"], w["src"])
    assert w["request"]("service", "GET", b.path).status_code in (403, 404)
    assert w["request"]("service", "POST", b.path, b.last).status_code in (403, 404)


def test_279_native_clocks_and_owner(active):
    b = active
    base = b.data["cases"][0]
    assert base["clocks"]["response_due_at"] and base["clocks"]["due_at"]
    b.send("respond", "backup", 409)
    response = b.send("respond")
    assert response["clocks"]["first_response_minutes"] is not None
    assert b.send("wait")["state"] == "waiting"
    assert b.send("resume")["state"] == "open"
    b.send("respond", status=409)
    assert b.close()["state"] == "closed"
    assert b.send("reopen")["clocks"]["reopen_count"] == 1


def test_280_escalation_and_separation(active):
    b = active
    assert b.send("escalate")["escalation"] == "pending"
    b.send("take", "delivery", 403)
    assert b.send("take", "manager")["escalation"] == "taken"
    b.w["grant"]("manager", "manager", "deny")
    assert b.refresh()["cases"][0]["escalation"] == "pending"


def test_281_change_plan_does_not_mutate_frozen_criteria(active):
    b = active
    b.plan(start=moment(50), end=moment(5), status=422)
    row = b.plan()
    assert row["change"] == "pending" and row["criteria"] == "Three clean responses"
    assert row["history"][0]["rollback_plan"] == "restore v1"
    b.send("resolve", status=409)
    b.send("approve", "manager", 409, expected_revision=0)
    assert b.send("reject", "manager")["change"] == "rejected"


def test_282_no_self_approval_or_revival(active):
    b = active
    b.w["grant"]("delivery", "manager")
    b.plan()
    b.send("approve", "delivery", 409)
    b.send("approve", "manager")
    b.w["grant"]("manager", "manager", "deny")
    b.w["grant"]("manager", "manager")
    b.send("apply", "delivery", 409)
    assert "release" in b.refresh()["missing"]


def test_283_window_and_rollback(active, monkeypatch):
    b = active
    b.plan(start=moment(15))
    assert b.send("approve", "manager")["change"] == "scheduled"
    b.send("apply", "delivery", 409)
    now = datetime.now(UTC)
    monkeypatch.setattr(service, "clock", lambda: now + timedelta(minutes=20))
    assert b.send("apply", "delivery")["change"] == "testing"
    monkeypatch.setattr(service, "clock", lambda: now + timedelta(hours=2))
    assert b.send("rollback")["change"] == "rolled_back"


def test_284_failed_test_requires_rollback_then_success(active):
    b = active
    b.plan()
    b.send("approve", "manager")
    b.send("apply", "delivery")
    b.send("pass", "delivery", 403)
    assert b.send("fail")["change"] == "rollback_due"
    b.send("resolve", status=409)
    b.send("rollback")
    b.plan()
    b.send("approve", "manager")
    b.send("apply", "delivery")
    assert b.send("pass")["change"] == "tested"
    assert b.close()["state"] == "closed"


def test_285_receipt_timing_dispute_and_reopen(active):
    b = active
    b.close()
    b.send("receipt", "delivery", 422, reference="copy", received_at=moment(-2))
    assert b.receipt()["accepted"]
    assert not b.send("dispute", "delivery", reference="Appeal", received_at=moment())["accepted"]
    b.receipt()
    assert not b.send("reopen")["accepted"]
    assert not b.close()["accepted"]


def test_286_prevention_cycle_and_verification(active, monkeypatch):
    b = active
    b.close()
    assert "recurrence" in b.send("reopen")["risk"]
    b.send("prevent", countermeasure="Check cache", due=moment(40))
    b.send("confirm_fix", "manager", 409)
    now = datetime.now(UTC)
    monkeypatch.setattr(service, "clock", lambda: now + timedelta(minutes=41))
    assert b.close()["prevention_late"]
    assert "recurrence" not in b.send("confirm_fix", "manager")["risk"]
    assert "recurrence" in b.send("reopen")["risk"]


def test_287_value_measure_and_negative_outcome(active):
    b = active
    b.close()
    b.value(status=409)
    b.receipt()
    b.value(status=422, end=moment(20))
    row = b.value(before="0")
    assert row["history"][0]["improvement_pct"] is None and "flat" in row["risk"]
    assert b.value()["history"][0]["improvement_pct"] == "50.00"


def test_288_independent_review_and_stale_basis(active):
    b = active
    b.close()
    b.receipt()
    b.value(after="230")
    b.send("review", "manager", 409)
    assert b.value()["risk"] == []
    assert b.send("review", "manager")["reviewed"]
    capture(b.w["req"], b.w["src"], "Validation service", "first", "New service terms", "new")
    row = b.refresh()["cases"][0]
    assert "basis" in row["risk"] and not row["reviewed"]


def test_289_sales_receipt_and_replay(active):
    b = active
    b.close()
    b.receipt()
    b.value()
    b.send("receive", "admin", 409)
    b.send("review", "manager")
    assert b.send("receive", "admin")["received"]
    replay = ok(b.w["request"]("admin", "POST", b.path, b.last))
    assert replay["cases"][0]["revision"] == 4
    assert b.w["request"]("admin", "POST", b.path, {**b.last, "note": "changed"}).status_code == 409
    assert not b.send("reopen")["received"]


def test_278_prior_case_needs_explicit_link(active):
    b = active
    w = b.w
    existing = w["post"](
        "service",
        w["path"] + "/service-cases",
        contract=w["link"],
        owner_id=w["ids"]["service"],
        title="Earlier case",
        impact="Partial exposure",
        delivery_id=w["frozen"]["id"],
        delivery_revision=w["frozen"]["revision"],
        item_id=w["item"],
        purpose="service",
    )
    view = b.refresh("manager")
    row = next(r for r in view["cases"] if r["id"] == existing["id"])
    assert not row["linked"] and "link" in row["actions"] and "basis" in row["risk"]
    reply = w["post"](
        "manager",
        b.path,
        action="link",
        note="Checked acceptance criteria",
        case_id=row["id"],
        case_revision=row["case_revision"],
        basis=view["basis"],
        expected_revision=0,
    )
    assert next(r for r in reply["cases"] if r["id"] == existing["id"])["linked"]


def test_288_breach_still_visible_after_resolution(active, monkeypatch):
    b = active
    # Move the native response forward and use the same instant for the clock calculation.
    late = datetime.now(UTC) + timedelta(hours=3)
    monkeypatch.setattr(service.cases, "now", lambda: late.isoformat())
    from app.services.commercial_service_clocks import clocks

    monkeypatch.setattr(service.queue, "clocks", lambda data: clocks(data, late))
    b.send("respond")
    row = b.close()
    assert row["breach"] and "breach" in row["risk"]
    row = b.send("breach", "manager")
    assert row["breach"] and "breach" not in row["risk"]


def test_283_cancel_closed_window_and_reverify_delivery_revision(active, monkeypatch):
    b = active
    b.plan()
    now = datetime.now(UTC)
    monkeypatch.setattr(service, "clock", lambda: now + timedelta(hours=3))
    assert b.refresh()["cases"][0]["change"] == "expired"
    assert b.send("cancel", "manager")["change"] == "cancelled"
    b.plan(end=moment(600))
    assert b.send("approve", "manager")["change"] == "ready"
    b.send("apply", "delivery")
    b.send("cancel", "manager", 409)
    b.w["post"](
        "delivery",
        b.w["scope"] + "/freeze",
        purpose="service",
        reason="New scope",
        expected_revision=b.w["frozen"]["revision"],
    )
    b.send("pass", status=409)
    stale = b.refresh()["cases"][0]
    assert not stale["current"] and "basis" in stale["risk"]
    assert b.send("rollback")["change"] == "rolled_back"
