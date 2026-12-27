"""Offline R21 rehearsal. Run from the repository root as described in README.md.

The fixture migrates SQLite, seeds synthetic staff and signs them in. Every stage,
approval, contract, service record and learning outcome below is an API operation.
"""

import json
from datetime import UTC, datetime, timedelta

from test_commercial_r7_radar import capture, ok
from test_commercial_r15_field_receipts import approve as approve_local_card
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_lessons import submit as lesson
from test_r21_promises import contract, office  # noqa: F401


def source_ref(signal):
    passage = signal["spans"][0]
    return {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "span_id": passage["id"],
        "quote": passage["text"],
    }


def prepare_proposal(w, post):
    """Run stage gates using separate customer and technical evidence."""

    def proof(slug, text):
        return source_ref(capture(w["req"], w["src"], slug, slug, text))

    need = proof(
        "synthetic-discovery",
        "Operations authorised test records. The director needs to reduce manual verification this quarter.",
    )
    fit = proof(
        "synthetic-trial",
        "An independent test reproduced three matching receipts with the pilot interface.",
    )
    draft = post(
        "editor",
        "/api/commercial/drafts",
        space_id=w["ids"]["space"],
        kind="capability",
        title="Verification pilot",
        content={"evidence": fit},
        idempotency_key="pilot-fit",
    )
    review = post("admin", "/api/reviews", draft_id=draft["id"], expected_revision=1)
    decision = post(
        "admin",
        "/api/reviews/" + review["id"] + "/decision",
        expected_revision=1,
        expected_digest=draft["content_digest"],
        decision="approved",
        reason="Checked test receipts",
    )
    assert decision["effective"]
    facts = {
        key: {"value": "yes", "evidence": [need]}
        for key in ("pain_value", "timing", "stakeholder_path", "data_authorized")
    }
    facts["capability_fit"] = {"value": "yes", "evidence": [fit]}
    root = w["path"]
    deal = ok(w["req"]("editor", "GET", root))
    assert deal["stage"] == "lead"
    post(
        "editor",
        root + "/assessments",
        expected_revision=deal["revision"],
        idempotency_key="pilot-assessment",
        problem="Manual verification backlog",
        problem_type="process",
        facts=facts,
        capability_review_id=review["id"],
        memory_mode="none",
    )
    deal = ok(w["req"]("editor", "GET", root))
    stages = [deal["stage"]]
    for stage in ("discovery", "qualified", "solution", "proposal"):
        deal = post(
            "editor",
            root + "/stage",
            expected_revision=deal["revision"],
            stage=stage,
            reason="Synthetic project checkpoint",
            exit_evidence=[need, fit],
            idempotency_key="to-" + stage,
        )
        assert deal["stage"] == stage
        stages.append(deal["stage"])
    return stages


def freeze_service_scope(w, post):
    """Copy the reviewed scope explicitly into the native team's own handoff."""
    ids = w["ids"]
    root = w["path"] + "/delivery-projects"
    project = post(
        "editor", root, delivery_owner_id=ids["delivery"], title="Pilot delivery", idempotency_key="setup"
    )
    terms = w["read"]()["proposal"]
    entry = post(
        "admin",
        "/api/commercial/knowledge-entries",
        space_id=ids["space"],
        usage_scope="space",
        title="Verification checklist",
        body=terms["acceptance"],
        scenario="Acceptance",
        product_version="1",
        owner_id=ids["admin"],
        sources=[source_ref(w["signal"])],
        expires_at=(datetime.now(UTC) + timedelta(days=8)).isoformat(),
        expected_revision=0,
        idempotency_key="checklist",
    )
    verified = post(
        "editor",
        "/api/commercial/knowledge-entries/" + entry["id"] + "/review",
        space_id=ids["space"],
        decision="approve",
        reason="Compared with acceptance source",
        expected_revision=entry["revision"],
        idempotency_key="checklist-review",
    )
    root += "/" + project["id"]
    project = post(
        "editor",
        root + "/handoffs",
        title="Verification",
        deliverable=terms["objective"],
        owner_id=ids["delivery"],
        prerequisites=terms["customer_tasks"],
        exclusions=terms["exclusions"],
        acceptance_criteria=terms["acceptance"],
        source={"entry_id": entry["id"], "entry_revision": verified["revision"]},
        audience="internal",
        expected_revision=project["revision"],
        idempotency_key="handoff",
    )
    item = project["data"]["items"][0]["id"]
    project = post(
        "delivery",
        root + "/handoffs/" + item + "/review",
        decision="accept",
        reason="Scope verified",
        expected_revision=project["revision"],
        idempotency_key="receive",
    )
    assert project["data"]["items"][0]["status"] == "accepted"
    frozen = post(
        "delivery",
        root + "/freeze",
        purpose="service",
        reason="On-call team handoff",
        expected_revision=project["revision"],
        idempotency_key="freeze",
    )
    return {
        "delivery_id": project["id"],
        "delivery_revision": frozen["revision"],
        "purpose": "service",
        "item_id": item,
    }


def test_contract_journey(office):  # noqa: F811
    w = office
    send = w["send"]
    ids = w["ids"]

    def post(person, path, **data):
        return ok(w["request"](person, "POST", path, data))

    stages = prepare_proposal(w, post)
    pin = contract(w, "24x7", 60)
    w["terms"]["contract"] = pin
    released = w["issued"]()
    assert released["usable"] and not released["external_action_authorized"]
    actors = {r["actor"] for r in released["reviews"].values()}
    assert actors == {ids["delivery"], ids["legal"], ids["finance"]}
    assert released["release"]["actor"] == ids["manager"] and released["proposal"]["author"] == ids["admin"]
    assert released["proposal"]["contract"] == pin
    send("offer")
    handoff = send("receive", "delivery")
    assert handoff["stage"] == "proposal" and handoff["handoff"]["owner"] == ids["delivery"]
    send("sign", "delivery", 409)
    send("pay", "finance", 409)

    award = capture(
        w["req"],
        w["src"],
        "Synthetic award",
        "award",
        "The test buyer signed the pilot order for two sites.",
    )
    deal = ok(w["req"]("editor", "GET", w["path"]))
    deal = post(
        "editor",
        w["path"] + "/stage",
        expected_revision=deal["revision"],
        stage="won",
        exit_evidence=[source_ref(award)],
        reason="Synthetic signed order",
        idempotency_key="to-won",
    )
    assert deal["stage"] == "won"
    stages.append(deal["stage"])
    basis = freeze_service_scope(w, post)
    signed = send("sign", "delivery", note="Synthetic acceptance receipt")
    assert signed["signed"] and not signed["paid"]
    assert send("pay", "finance", note="Synthetic remittance receipt")["paid"]

    path = w["path"] + "/service-cases"
    common = {**basis, "impact": "Synthetic pilot delay", "owner_id": ids["service"]}
    related = post("service", path, **common, title="Late receipt", contract=pin, idempotency_key="matched")
    assert related["baseline"]["acceptance"] == w["terms"]["acceptance"]
    control = post("service", path, **common, title="Separate enquiry", idempotency_key="unmatched")
    assert control["id"] != related["id"]
    summary = w["read"]()
    assert [c["id"] for c in summary["linked_cases"]] == [related["id"]]
    ticket = send("open", "service", contract=pin, note="First shift")["ticket"]
    assert ticket["id"] != related["id"]
    pending = send("shift", "service", owner_id=ids["backup"])["ticket"]
    assert pending["owner_id"] == ids["service"]
    taken = send("accept_shift", "backup")["ticket"]
    assert taken["owner_id"] == ids["backup"] and taken["events"][0] == ticket["events"][0]
    assert taken["contract"] == pin and taken["sla_minutes"] == 60
    assert taken["id"] == ticket["id"] and taken["calendar"] == "24x7"
    native = ok(w["request"]("service", "GET", path + "/" + related["id"]))
    assert native["revision"] == related["revision"] and native["data"]["owner_id"] == ids["service"]
    assert [c["id"] for c in w["read"]()["linked_cases"]] == [native["id"]]

    skill, route = approve_local_card(
        {"notice": w["signal"], "op": w["opp"], "people": ids, "req": w["req"]}
    )
    url = w["path"] + "/lessons"
    status = ok(w["req"]("admin", "GET", url))
    assert status["result"] == {
        "issued": True,
        "handoff": "accepted",
        "signed": True,
        "paid": True,
        "service": True,
    }
    another = capture(w["req"], w["src"], "Follow-up", "next", "Plan a new round of acceptance tests.")
    second = post(
        "editor",
        "/api/commercial/opportunities",
        space_id=ids["space"],
        account_id=w["opp"]["account_id"],
        signal_id=another["id"],
        title="Independent follow-up",
        owner_id=ids["editor"],
        reason="Fresh project",
        next_action="Confirm dates",
        idempotency_key="next-opp",
    )

    def patterns():
        response = w["req"]("admin", "GET", "/api/commercial/opportunities/" + second["id"] + "/lessons")
        for private in (
            skill["memory_id"],
            skill["content_digest"],
            w["opp"]["id"],
            w["terms"]["quote_ref"],
            "先核实输入",
        ):
            assert private not in response.text
        return ok(response)["patterns"]

    saved = lesson(
        w,
        "admin",
        action="observe",
        job="sales",
        impact="no_change",
        procedure=skill,
        expected_revision=status["revision"],
        proposal_revision=status["proposal_revision"],
        source_revision=status["source_revision"],
    )
    assert patterns() == {}
    result = lesson(
        w, "manager", action="approve", entry=saved["entries"][0]["id"], expected_revision=saved["revision"]
    )
    row = result["entries"][0]
    assert row["status"] == "approved" and row["valid"] and row["with_procedure"]
    after_approval = patterns()
    assert after_approval == {"sales": {"no_change": 1, "prevented_rework": 0, "needs_revision": 0}}
    post("admin", route("revoke"), reason="End of isolated rehearsal")
    old = ok(w["req"]("admin", "GET", url))["entries"][0]
    assert old["id"] == row["id"] and not old["valid"]
    after_revoke = patterns()
    assert after_revoke == {}
    receipt = {
        "mode": "synthetic API rehearsal on migrated SQLite",
        "stages": stages,
        "independent_reviews": sorted(released["reviews"]),
        "handoff_stage": handoff["stage"],
        "authorised_to_send": released["external_action_authorized"],
        "contract_revision": pin["revision"],
        "native_cases_created": 2,
        "linked_native_cases": len(summary["linked_cases"]),
        "original_case_revision_after_transfer": native["revision"],
        "transition_ticket_target_minutes": taken["sla_minutes"],
        "shift_preserved_start": taken["events"][0]["at"] == ticket["events"][0]["at"],
        "outcome_before_card_revocation": row["result"],
        "lesson_status": row["status"],
        "reported_effect": row["impact"],
        "lesson_valid_after_card_revocation": old["valid"],
        "next_project_after_approval": after_approval,
        "next_project_after_revocation": after_revoke,
    }
    print("R21_CONTRACT=" + json.dumps(receipt, sort_keys=True))
