"""A Singapore project and a separate next deal. All actors and events are synthetic."""

from uuid import uuid4

from test_commercial_r7_radar import capture, ok, restrict
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_promises import office  # noqa: F401


def submit(w, actor, status=200, **fields):
    url = w["path"] + "/lessons"
    response = w["request"](actor, "POST", url, {"idempotency_key": str(uuid4()), **fields})
    assert response.status_code == status, response.text
    return response.json()


def observe(w):
    w["issued"]()
    w["send"]("offer")
    w["send"]("receive", "delivery")
    lessons = ok(w["request"]("admin", "GET", w["path"] + "/lessons"))
    assert lessons["can_record"] and lessons["result"]["handoff"] == "accepted"
    assert not lessons["result"]["signed"] and not lessons["result"]["paid"]
    return dict(
        action="observe",
        job="sales",
        impact="prevented_rework",
        expected_revision=0,
        proposal_revision=lessons["proposal_revision"],
        source_revision=lessons["source_revision"],
    )


def test_251_review_uses_live_roles_and_evidence(office):
    w = office
    fields = observe(w)
    submit(w, "admin", 422, **fields, author=w["ids"]["manager"])
    submit(w, "editor", 403, **fields)
    submit(w, "admin", 409, **dict(fields, source_revision=str(uuid4())))
    submit(
        w,
        "admin",
        409,
        **fields,
        procedure=dict(memory_id=str(uuid4()), card_revision=1, content_digest="a" * 64),
    )
    entry = submit(w, "admin", **fields)["entries"][0]
    w["grant"]("admin", "manager")
    review = dict(action="approve", entry=entry["id"], expected_revision=1)
    submit(w, "admin", 403, **review)
    submit(w, "manager", **review)
    w["grant"]("manager", "manager", "deny")
    w["grant"]("manager", "manager")
    url = w["path"] + "/lessons"
    assert not ok(w["req"]("admin", "GET", url))["entries"][0]["valid"]
    assert w["req"]("external", "GET", url).status_code in (403, 404)
    restrict(w["req"], w["src"])
    assert w["req"]("editor", "GET", url).status_code in (403, 404, 409)


def test_251_next_project_only_receives_current_approved_role_totals(office):
    w = office
    fields = observe(w)
    row = submit(w, "admin", **fields)["entries"][0]
    req = w["req"]
    ids = w["ids"]
    notice = capture(req, w["src"], "Training service", "second", "Confirm the training timetable.")
    other = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            dict(
                space_id=ids["space"],
                account_id=w["opp"]["account_id"],
                signal_id=notice["id"],
                title="Second project",
                owner_id=ids["editor"],
                next_action="Check dates",
                reason="Different notice",
                idempotency_key="second-opp",
            ),
        )
    )
    url = "/api/commercial/opportunities/" + other["id"] + "/lessons"

    def hints(person="admin"):
        return ok(req(person, "GET", url))["patterns"]

    assert not hints()
    submit(w, "manager", entry=row["id"], action="approve", expected_revision=1)
    assert hints() == {"sales": {"prevented_rework": 1, "no_change": 0, "needs_revision": 0}}
    assert not hints("editor")
    submit(w, "admin", entry=row["id"], action="withdraw", expected_revision=2)
    assert not hints()
