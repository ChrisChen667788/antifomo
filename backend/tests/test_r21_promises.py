"""Commercial exceptions and fulfilment on a migrated, disposable team database."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from app.main import app
from app.services import commercial_promises as promises
from app.services.commercial_identity import bootstrap_identity
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from test_commercial_r7_radar import capture, ok, project, restrict, source
from test_r5_commercial_journey import team  # noqa: F401


@pytest.fixture
def office(team, tmp_path):  # noqa: F811
    req, ids = team
    src = source(team, "procurement")
    signal = capture(
        req,
        src,
        "Validation service",
        "first",
        "Acceptance after independent verification. Payment within thirty days.",
    )
    opp = project(team, signal)
    path = "/api/commercial/opportunities/" + opp["id"]
    endpoint = path + "/promises"
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        identities = {
            "legal": "sales",
            "finance": "sales",
            "delivery": "delivery",
            "manager": "sales",
            "service": "service",
            "backup": "service",
        }
        pw = str(uuid4())
        with Session(engine) as db:
            for name, persona in identities.items():
                user, _ = bootstrap_identity(
                    db,
                    username="r21." + name,
                    password=pw,
                    name="Team " + name,
                    persona=persona,
                    space_id=UUID(ids["space"]),
                    role="reviewer",
                )
                ids[name] = str(user.id)
        with TestClient(app) as client:
            headers = {}
            for name in identities:
                resp = ok(
                    client.post(
                        "/api/commercial/auth/login", json={"username": "r21." + name, "password": pw}
                    )
                )
                headers[name] = {"Authorization": "Bearer " + resp["access_token"]}

            def request(person, method, url, payload=None):
                if person in headers:
                    return client.request(method, url, json=payload, headers=headers[person])
                return req(person, method, url, payload)

            def grant(person, role, action="grant"):
                url = path + "/staffing"
                revision = ok(req("admin", "GET", url))["revision"]
                return ok(
                    req(
                        "admin",
                        "POST",
                        url,
                        {
                            "action": action,
                            "role": role,
                            "user_id": ids[person],
                            "expected_revision": revision,
                            "idempotency_key": str(uuid4()),
                        },
                    )
                )

            for name in ("legal", "finance", "manager"):
                grant(name, name)

            def read(person="admin"):
                return ok(request(person, "GET", endpoint))

            def send(action, person="admin", expected=200, **kwargs):
                cmd = {
                    "action": action,
                    "expected_revision": read()["revision"],
                    "signal_revision": signal["revision_id"],
                    "idempotency_key": str(uuid4()),
                }
                if action == "submit":
                    cmd["terms"] = dict(terms)
                else:
                    cmd["note"] = "Checked with the project team"
                cmd.update(kwargs)
                response = request(person, "POST", endpoint, cmd)
                assert response.status_code == expected, (action, person, response.text)
                return response.json()

            def approve(*roles):
                for role in roles or ("legal", "finance", "delivery"):
                    send("review", role, department=role, decision="approve")

            terms = {
                "span_id": signal["spans"][0]["id"],
                "quote": signal["spans"][0]["text"],
                "quote_ref": "Q-101",
                "currency": "SGD",
                "amount": "15000.00",
                "payment": "30 days",
                "clause": "Liability cap",
                "schedule": "14 days",
                "objective": "Pilot",
                "exclusions": "No add-ons",
                "acceptance": "Independent verification",
                "customer_tasks": "Provide samples",
                "risk": "Sample quality",
                "scope": "Two test sites",
                "expiry": (datetime.now(UTC) + timedelta(days=5)).isoformat(),
            }

            def issued():
                send("submit")
                approve()
                return send("issue", "manager")

            yield locals()
    finally:
        engine.dispose()


def test_249_selective_reapproval_and_issue_scope(office):
    w = office
    result = w["issued"]()
    assert result["usable"] and not result["external_action_authorized"]
    assert result["release"]["scope"] == w["terms"]["scope"]
    w["terms"]["payment"] = "15 days"
    revised = w["send"]("submit")
    assert (
        set(revised["reviews"]) == {"legal", "delivery"}
        and not revised["usable"]
        and not revised["release"]
    )
    w["send"]("issue", "manager", 409)
    w["approve"]("finance")
    w["terms"]["schedule"] = "30 days"
    revised = w["send"]("submit")
    assert set(revised["reviews"]) == {"legal", "finance"}
    w["approve"]("delivery")
    assert w["send"]("issue", "manager")["usable"]
    assert not w["send"]("withdraw")["usable"]


def test_249_scoped_roles_and_false_evidence(office):
    w = office
    w["send"]("submit", expected=422, terms={**w["terms"], "quote": "invented"})
    w["send"]("submit", expected=422, terms={**w["terms"], "amount": "0"})
    w["send"]("submit")
    assert w["request"]("external", "GET", w["endpoint"]).status_code in (403, 404)
    for actor in ("admin", "editor"):
        w["send"]("review", actor, 403, department="finance", decision="approve")
    w["grant"]("admin", "finance")
    w["send"]("review", "admin", 403, department="finance", decision="approve")
    w["grant"]("legal", "finance")
    w["approve"]("legal")
    w["send"]("review", "legal", 403, department="finance", decision="approve")
    w["approve"]("finance", "delivery")
    w["grant"]("finance", "manager")
    w["send"]("issue", "finance", 403)
    w["send"]("issue", "manager")
    w["grant"]("legal", "legal", "deny")
    assert w["read"]()["state"] == "review"
    w["grant"]("legal", "legal")
    assert w["read"]()["state"] == "review"
    # Temporarily limit delivery to assignees. Restoring inheritance cannot revive its old opinion.
    staff = w["path"] + "/staffing"
    for setting in (True, False):
        revision = ok(w["req"]("admin", "GET", staff))["revision"]
        ok(
            w["req"](
                "admin",
                "POST",
                staff,
                {
                    "action": "scope",
                    "role": "delivery",
                    "members_only": setting,
                    "expected_revision": revision,
                    "idempotency_key": str(uuid4()),
                },
            )
        )
        assert set(w["read"]()["reviews"]) == {"finance"}
    restrict(w["req"], w["src"])
    result = w["request"]("editor", "GET", w["endpoint"])
    assert result.status_code in (403, 404) and "Liability cap" not in result.text


def test_249_retry_return_and_expiry(office, monkeypatch):
    w = office
    cmd = {"idempotency_key": "same", "expected_revision": 0}
    assert w["send"]("submit", **cmd)["revision"] == 1
    result = w["send"]("review", "finance", department="finance", decision="return")
    assert result["state"] == "blocked"
    w["send"]("review", "finance", 409, department="finance", decision="approve")
    assert w["send"]("submit", **cmd)["revision"] == 2
    w["terms"]["currency"] = "GBP"
    w["send"]("submit", expected=409, **cmd)
    w["send"]("submit", expected=409, expected_revision=1)
    assert w["issued"]()["usable"]
    monkeypatch.setattr(promises, "clock", lambda: datetime.now(UTC) + timedelta(days=6))
    assert w["read"]()["reason"] == "expiry"
    assert not w["read"]()["usable"]


def test_249_changes_to_source_block_release(office):
    w = office
    w["issued"]()
    capture(
        w["req"], w["src"], "Validation service", "first", "Revised terms after a change notice.", "updated"
    )
    latest = w["read"]()
    assert latest["reason"] == "evidence" and not latest["usable"] and not latest["reviews"]
    w["send"]("issue", "manager", 409)


def test_250_preflight_retains_owner_and_requires_targeted_repair(office):
    w = office
    w["issued"]()
    send = w["send"]
    initial = send("offer")
    assert initial["stage"] == "lead"
    send("receive", "finance", 403)
    result = send("reject", "delivery", field="acceptance", note="Name the verifier")
    assert result["handoff"]["owner"] == w["ids"]["admin"] and result["state"] == "blocked"
    assert "delivery" not in result["reviews"] and not result["usable"]
    w["terms"]["payment"] = "Net 60"
    send("submit", expected=409)
    w["terms"]["acceptance"] = "Written approval from the QA lead"
    w["issued"]()
    send("offer")
    accepted = send("receive", "delivery")
    assert accepted["handoff"]["owner"] == w["ids"]["delivery"]
    assert not accepted["signed"] and not accepted["paid"]
    send("pay", "finance", 409)
    send("sign", "delivery", 409)
    send("recall", "manager")
    assert not w["read"]()["usable"]


def contract(w, calendar="custom", minutes=120, revision=0):
    row = ok(
        w["req"](
            "admin",
            "POST",
            w["path"] + "/service-contracts",
            {
                "contract_ref": "SVC-1",
                "calendar": calendar,
                "sla_minutes": minutes,
                "idempotency_key": str(uuid4()),
                "expected_revision": revision,
            },
        )
    )
    return {"id": row["id"], "revision": row["revision"]}


def win(w):
    # Independently seed a won opportunity. A handoff must never change the sales stage.
    from app.models.commercial_business import CommercialOpportunity

    with Session(w["engine"]) as db:
        opp = db.get(CommercialOpportunity, UUID(w["opp"]["id"]))
        opp.stage = "won"
        opp.revision += 1
        db.commit()


def transferred(w):
    w["issued"]()
    send = w["send"]
    send("offer")
    send("receive", "delivery")
    win(w)


def test_250_shift_reopen_and_receipts_replay(office, monkeypatch):
    w = office
    send = w["send"]
    pin = contract(w)
    w["terms"]["contract"] = pin
    transferred(w)
    paid = send("pay", "finance", note="Remittance record P-8")
    assert paid["paid"] and not paid["signed"]
    send("sign", "service", 403)
    assert send("sign", "delivery", note="Signed acceptance A-1")["signed"]
    send("pay", "finance", 409)
    send("recall", "manager", 409)
    # Friday 17:30 local → Monday 09:45 local. 30 + 45 charged minutes.
    t = datetime(2027, 1, 8, 9, 30, tzinfo=UTC)
    monkeypatch.setattr(promises, "clock", lambda: t)
    start = send("open", "service", contract=pin)["ticket"]
    t += timedelta(minutes=20)
    send("shift", "service", owner_id=w["ids"]["backup"])
    send("accept_shift", "service", 403)
    returned = send("return_shift", "backup")["ticket"]
    assert returned["owner_id"] == w["ids"]["service"]
    send("shift", "service", owner_id=w["ids"]["backup"])
    t += timedelta(minutes=10)
    accepted = send("accept_shift", "backup")["ticket"]
    assert accepted["owner_id"] == w["ids"]["backup"] and accepted["clocks"]["charged_minutes"] == 30
    send("respond", "service", 403)
    send("wait", "backup")
    t = datetime(2027, 1, 11, 1, 45, tzinfo=UTC)
    current = send("resume", "backup")["ticket"]
    assert current["id"] == start["id"]
    assert current["clocks"]["charged_minutes"] == 75
    assert current["clocks"]["remaining_minutes"] == 45
    assert send("respond", "backup")["ticket"]["clocks"]["first_response_minutes"] == 75
    send("resolve", "backup")
    send("verify", "backup")
    t += timedelta(hours=1)
    reopened = send("reopen", "backup")["ticket"]
    assert reopened["clocks"]["reopen_count"] == 1
    t += timedelta(minutes=46)
    over = w["read"]()["ticket"]["clocks"]
    assert over["charged_minutes"] == 121 and over["overdue"]
    assert w["read"]()["ticket"]["clocks"] == over


def test_250_contract_amendment_is_not_retroactive(office, monkeypatch):
    w = office
    send = w["send"]
    pin = contract(w, "24x7", 60)
    w["terms"]["contract"] = pin
    transferred(w)
    t = datetime.now(UTC)
    monkeypatch.setattr(promises, "clock", lambda: t)
    send("open", "service", contract=pin)
    contract(w, "24x7", 120, 1)
    t += timedelta(minutes=62)
    result = w["read"]()
    assert result["reason"] == "contract" and not result["usable"]
    ticket = result["ticket"]
    assert ticket["contract"] == pin and ticket["current_revision"] == 2
    assert ticket["clocks"]["overdue"] and ticket["clocks"]["remaining_minutes"] == -2
    send("shift", "service", owner_id=w["ids"]["backup"])
    w["grant"]("backup", "service", "deny")
    send("accept_shift", "backup", 403)
    w["grant"]("backup", "service")
    send("accept_shift", "backup", 403)
    assert send("cancel_shift", "service")["ticket"]["owner_id"] == w["ids"]["service"]
