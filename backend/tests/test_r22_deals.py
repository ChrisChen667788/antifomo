"""End-to-end dealer rehearsal with fresh local credentials and synthetic evidence."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.services import commercial_dealroom as deals
from test_commercial_r7_radar import capture, ok, restrict
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_promises import office, win  # noqa: F401


def future(days=2):
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


@pytest.fixture
def room(office):  # noqa: F811
    w = office
    url = w["path"] + "/dealroom"

    def read(person="admin"):
        r = w["request"](person, "GET", url)
        assert "no-store" in r.headers.get("cache-control", ""), r.text
        return ok(r)

    def send(action, person="admin", status=200, **kw):
        current = read()
        cmd = {k: current[k] for k in ("opportunity_revision", "source_revision")}
        if action not in ("reschedule", "rebase") and not action.startswith("check_"):
            cmd["span_id"] = current["spans"][0]["id"]
        if action == "forecast":
            cmd["promise_revision"] = current["promise_revision"]
        cmd.update(
            expected_revision=current["revision"],
            idempotency_key=str(uuid4()),
            action=action,
            note="Verify objective",
        )
        cmd.update(kw)
        response = w["request"](person, "POST", url, cmd)
        assert response.status_code == status, (cmd, response.text)
        return response.json()

    def contact(seat="sponsor", alias="Ops", **kw):
        return send("seat", seat=seat, alias=alias, stance="backing", **kw)

    def metric(**kw):
        return send("target", unit="minutes", current=45, goal=15, sample=200, **kw)

    def plan(**kw):
        values = {"due": future(1), "seat": "sponsor", "customer_task": "Send a sample"}
        values.update(kw)
        return send("step", **values)

    def trial(**kw):
        return send("compare", alternative="internal", ours=16, theirs=13, limitation="Only one site", **kw)

    def ready():
        contact()
        contact("economic", "CFO")
        metric()
        plan()

    return locals()


def test_265_seat_reference_access_and_retry(room):
    send, contact, w = room["send"], room["contact"], room["w"]
    contact(span_id=str(uuid4()), status=422)
    contact(source_revision=str(uuid4()), status=409)
    contact(opportunity_revision=9, status=409)
    assert contact(idempotency_key="seat")["revision"] == 1
    assert contact(idempotency_key="seat", expected_revision=0)["revision"] == 1
    contact(alias="change", idempotency_key="seat", status=409)
    contact(expected_revision=0, status=409)
    assert w["request"]("delivery", "GET", room["url"]).status_code == 403
    send("seat", "delivery", 403, alias="Alias", seat="technical", stance="concern")
    restrict(w["req"], w["src"])
    assert w["request"]("editor", "GET", room["url"]).status_code in (403, 404, 409)


def test_266_route_cycles_and_single_thread(room):
    contact = room["contact"]
    contact()
    link = contact("economic", "CFO", via="sponsor")
    assert link["paths"]["economic"] == ["sponsor", "economic"] and "single" in link["blockers"]
    contact(via="economic", status=422)
    assert "single" in contact("economic", "ops")["blockers"]
    assert "single" not in contact("economic", "CFO")["blockers"]
    room["w"]["grant"]("admin", "sales", "deny")
    room["w"]["grant"]("admin", "sales")
    assert not room["read"]()["paths"]["economic"]


def test_267_units_and_goal_direction(room):
    assert room["metric"]()["ledger"]["target"]["delta"] == 30
    room["send"]("target", status=422, unit="cases", current=30, goal=10, sample=9)
    result = room["send"]("target", unit="cases", current=30, goal=80, sample=90)
    assert result["ledger"]["target"]["delta"] == 50


def test_268_dependency_window(room):
    plan = room["plan"]
    plan(status=422)
    room["contact"]()
    first = plan()["next_id"]
    plan(due=future(0.5), depends=first, status=422)
    rows = plan(due=future(2), depends=first)["ledger"]["steps"]
    assert rows[1]["state"] == "waiting"
    room["send"]("done", item=rows[1]["id"], status=409)
    assert room["send"]("done", item=first)["next_id"] == rows[1]["id"]


def test_269_customer_receipt_and_owner(room):
    room["contact"]()
    item = room["plan"]()["next_id"]
    send = room["send"]
    send("done", "editor", 403, item=item)
    assert send("block", item=item)["ledger"]["steps"][0]["state"] == "block"
    assert not send("done", item=item)["next_id"]
    send("done", item=item, status=409)


def test_270_replan_deadlines_and_next_action(room, monkeypatch):
    room["contact"]()
    item = room["plan"]()["next_id"]
    room["plan"](depends=item, due=future(3))
    send = room["send"]
    send("reschedule", item=item, due=future(4), reason="budget", status=422)
    x = send("reschedule", item=item, due=future(2), reason="budget")
    assert x["ledger"]["steps"][0]["moves"][0]["reason"] == "budget"
    monkeypatch.setattr(deals, "now", lambda: datetime.now(UTC) + timedelta(days=3))
    view = room["read"]()
    assert view["ledger"]["steps"][0]["state"] == "late" and view["next_id"] == item


def test_271_comparison_negative_result(room):
    room["trial"](status=409)
    room["metric"]()
    trial = room["trial"]()["ledger"]["trial"]
    assert trial["delta"] == -3 and not trial["met"] and not trial["accepted"]


def test_272_challenge_and_supersession(room):
    room["metric"]()
    room["trial"]()
    send = room["send"]
    send("check_trial", decision="accept", status=403)
    trial = send("check_trial", "editor", decision="accept")["ledger"]["trial"]
    assert trial["accepted"]
    assert "shortfall" in room["read"]()["blockers"]
    room["metric"](note="Sampling plan has changed")
    assert not room["read"]()["ledger"]["trial"]["current"]


def test_273_issued_terms_required_for_commit(room):
    send = room["send"]
    room["ready"]()
    assert room["read"]()["categories"] == ["pipeline", "best_case"]
    send("forecast", category="commit", closes=future(), status=409)
    room["w"]["issued"]()
    assert "stage" in room["read"]()["blockers"]
    from uuid import UUID

    from app.models.commercial_business import CommercialOpportunity
    from sqlalchemy.orm import Session

    with Session(room["w"]["engine"]) as db:
        opp = db.get(CommercialOpportunity, UUID(room["w"]["opp"]["id"]))
        opp.stage = "qualified"
        opp.revision += 1
        db.commit()
    send("forecast", category="commit", closes=future(8), status=422)
    send("forecast", category="commit", closes=future(), promise_revision=1, status=409)
    current = send("forecast", category="commit", closes=future())
    assert current["ledger"]["forecast"]["current"] and not current["external_action_authorized"]
    room["w"]["send"]("withdraw", "manager")
    assert not room["read"]()["ledger"]["forecast"]["current"]


def test_274_forecast_slip_and_role_revocation(room):
    send = room["send"]
    send("forecast", category="pipeline", closes=future())
    send("check_forecast", "manager", decision="return")
    result = send("forecast", category="pipeline", closes=future(3))
    prev = result["ledger"]["history"][0]
    assert prev["decision"] == "return" and prev["slipped"]
    assert send("check_forecast", "manager", decision="accept")["ledger"]["forecast"]["accepted"]
    room["w"]["grant"]("manager", "manager", "deny")
    room["w"]["grant"]("manager", "manager")
    assert not room["read"]()["ledger"]["forecast"]["accepted"]


def test_275_actual_outcome_and_source_replacement(room):
    send, w = room["send"], room["w"]
    args = {"reason": "timing", "correction": "Allocate earlier"}
    send("outcome", status=409, **args)
    win(w)
    assert send("outcome", **args)["ledger"]["outcome"]["stage"] == "won"
    send("forecast", category="pipeline", closes=future(), status=409)
    capture(w["req"], w["src"], "Validation service", "first", "Different requirements", "later")
    view = room["read"]()
    assert view["changed"] and not view["ledger"]
    send("rebase", status=403)
    assert not send("rebase", "manager")["changed"]


def test_276_redacted_reuse_with_current_review(room):
    w = room["w"]
    win(w)
    room["send"]("outcome", reason="fit", correction="CONFIDENTIAL")
    notice = capture(w["req"], w["src"], "Other", "another", "Fresh evaluation")
    other = ok(
        w["req"](
            "editor",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": w["ids"]["space"],
                "account_id": w["opp"]["account_id"],
                "signal_id": notice["id"],
                "title": "Other project",
                "owner_id": w["ids"]["editor"],
                "next_action": "Check dates",
                "reason": "New",
                "idempotency_key": "second-opp",
            },
        )
    )

    def view():
        return ok(
            w["request"]("admin", "GET", "/api/commercial/opportunities/" + other["id"] + "/dealroom")
        )

    assert not view()["patterns"]
    room["send"]("check_outcome", "manager", decision="accept")
    current = view()
    assert current["patterns"] == [{"stage": "won", "reason": "fit", "count": 1}]
    assert "CONFIDENTIAL" not in str(current)
    w["grant"]("manager", "manager", "deny")
    assert not view()["patterns"]


def test_269_replacing_contact_invalidates_receipt_and_dependents(room):
    room["contact"]()
    first = room["plan"]()["next_id"]
    second = room["plan"](due=future(2), depends=first)["ledger"]["steps"][1]["id"]
    room["send"]("done", item=first)
    room["send"]("done", item=second)
    after = room["contact"](alias="Replacement")
    assert [s["state"] for s in after["ledger"]["steps"]] == ["recheck", "waiting"]
    updated = room["send"]("done", item=first)
    assert updated["ledger"]["steps"][0]["state"] == "recheck"
    assert updated["next_id"] == second
