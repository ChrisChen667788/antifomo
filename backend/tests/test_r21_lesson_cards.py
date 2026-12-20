"""A real, reviewed local procedure drives only a role-level count until revocation."""

from test_commercial_r7_radar import capture, ok
from test_commercial_r15_field_receipts import approve
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_lessons import observe, submit
from test_r21_promises import office  # noqa: F401


def test_251_local_procedure_revocation_invalidates_project_and_downstream_count(office):  # noqa: F811
    w = office
    fields = observe(w)
    req = w["req"]
    pin, route = approve({"notice": w["signal"], "op": w["opp"], "people": w["ids"], "req": req})
    # Same card, different revision is not an acceptable source.
    submit(w, "admin", 409, **fields, procedure={**pin, "card_revision": pin["card_revision"] + 1})
    observed = submit(w, "admin", **fields, procedure=pin)["entries"][0]
    assert observed["with_procedure"] and observed["valid"]
    result = submit(w, "manager", entry=observed["id"], action="approve", expected_revision=1)
    assert result["entries"][0]["status"] == "approved" and result["entries"][0]["valid"]

    next_signal = capture(req, w["src"], "Follow-on project", "next", "Confirm acceptance with delivery.")
    next_project = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": w["ids"]["space"],
                "account_id": w["opp"]["account_id"],
                "signal_id": next_signal["id"],
                "title": "Second opportunity",
                "owner_id": w["ids"]["editor"],
                "reason": "New project",
                "next_action": "Check handoff",
                "idempotency_key": "local-next",
            },
        )
    )
    url = "/api/commercial/opportunities/" + next_project["id"] + "/lessons"
    response = req("admin", "GET", url)
    assert ok(response)["patterns"] == {
        "sales": {"prevented_rework": 1, "no_change": 0, "needs_revision": 0}
    }
    for marker in (pin["memory_id"], pin["content_digest"], "先核实输入", w["opp"]["id"]):
        assert marker not in response.text

    revoked = ok(req("admin", "POST", route("revoke"), {"reason": "Withdraw obsolete steps"}))
    assert revoked["status"] == "revoked"
    previous = ok(req("admin", "GET", w["path"] + "/lessons"))["entries"][0]
    assert previous["id"] == observed["id"] and previous["with_procedure"] and not previous["valid"]
    assert not ok(req("admin", "GET", url))["patterns"]
