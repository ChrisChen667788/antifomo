"""One synthetic project spanning all four R22 modules. Run with trial.sh."""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import test_r21_promises
from test_commercial_r7_radar import capture, ok, ref
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_promises import office  # noqa: F401
from test_r22_bids import Desk
from test_r22_deals import room  # noqa: F401
from test_r22_practice import queue, send
from test_r22_service import Board, establish


def advance(w, trail):
    req = w["request"]
    path = w["path"]
    customer = ref(
        capture(
            w["req"],
            w["src"],
            "Project charter",
            "charter",
            "Budget owner authorizes 200 synthetic tickets for a 45 to 15 minute processing trial this quarter.",
        ),
        "Budget",
    )
    fit = ref(
        capture(
            w["req"],
            w["src"],
            "Test record",
            "evaluation",
            "Verified a repeatable response against an independent test set.",
        ),
        "Verified",
    )
    draft = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/drafts",
            {
                "space_id": w["ids"]["space"],
                "title": "Capability evidence",
                "kind": "capability",
                "content": {"evidence": fit},
                "idempotency_key": "capability-evidence",
            },
        )
    )
    review = ok(
        req(
            "admin",
            "POST",
            "/api/reviews",
            {"draft_id": draft["id"], "expected_revision": 1},
        )
    )
    ok(
        req(
            "admin",
            "POST",
            f"/api/reviews/{review['id']}/decision",
            {
                "expected_revision": 1,
                "expected_digest": draft["content_digest"],
                "decision": "approved",
                "reason": "Reviewed synthetic test record",
            },
        )
    )
    trail.append("capability_review_separate_from_customer_evidence")
    facts = {
        k: {"value": "yes", "evidence": [customer]}
        for k in ("pain_value", "data_authorized", "stakeholder_path", "timing")
    }
    facts["capability_fit"] = {"value": "yes", "evidence": [fit]}
    stages = ["discovery", "qualified", "solution", "proposal", "won"]
    closing = ref(
        capture(
            w["req"],
            w["src"],
            "Award confirmation",
            "award",
            "Award confirmed by the authorized decision maker for this synthetic project.",
        ),
        "Award",
    )
    for stage in stages:
        opp = ok(req("editor", "GET", path))
        assert opp["id"] == w["opp"]["id"]
        if stage != "won":
            ok(
                req(
                    "editor",
                    "POST",
                    path + "/assessments",
                    {
                        "expected_revision": opp["revision"],
                        "idempotency_key": "assess-" + stage,
                        "problem": "Verify service scope",
                        "problem_type": "process",
                        "facts": facts,
                        "capability_review_id": review["id"],
                    },
                )
            )
            opp = ok(req("editor", "GET", path))
        result = ok(
            req(
                "editor",
                "POST",
                path + "/stage",
                {
                    "expected_revision": opp["revision"],
                    "stage": stage,
                    "reason": "Reviewed project milestones",
                    "exit_evidence": [closing if stage == "won" else customer],
                    "idempotency_key": "stage-" + stage,
                },
            )
        )
        assert result["stage"] == stage and result["id"] == w["opp"]["id"]
        trail.append("stage_" + stage)


def test_one_project(room, monkeypatch):  # noqa: F811
    w = room["w"]
    trail = []
    now = datetime.now(UTC)

    def date(days):
        return (now + timedelta(days=days)).isoformat()

    # Start with a single source and shared opportunity. No external tender requests.
    lot = Desk({"req": w["request"], "ids": w["ids"], "url": w["path"] + "/channels"})
    lot.edition(deadline=date(10))
    assert "lot_fill" in queue(w)[0]["flags"]
    assert "lot_fill" not in queue(w, "service")[0]["flags"]
    trail.append("lot_visible_to_responsible_role")
    lot.assign(due=date(2))
    lot.answer(valid_to=date(12))
    lot.approve(code=403)
    lot.send("review", "manager", allow=True, reason="Checked proof")
    lot.send("decide", "manager", proceed=True, reason="Prepare a response")
    trail.append("sales_cannot_review_evidence_as_manager")
    checksum = lot.book["checksum"]
    assert checksum and not lot.data["external_action_authorized"]
    lot.send("verify", "manager", checksum=checksum, code=403)
    lot.send("verify", "editor", checksum=checksum)
    assert lot.book["receipt"]["checksum"] == checksum
    trail.append("second_person_received_bid_checklist")

    room["contact"]()
    assert "single" in queue(w)[0]["flags"]
    room["contact"]("economic", "Budget lead")
    assert "single" not in queue(w)[0]["flags"]
    trail.append("independent_budget_contact_added")
    room["metric"]()
    room["plan"]()
    room["send"]("forecast", category="pipeline", closes=date(3))
    result = room["send"]("check_forecast", "manager", decision="accept")
    assert result["ledger"]["forecast"]["accepted"]
    trail.append("pipeline_forecast_checked")

    attempt = send(w, "attempt")["items"][0]["id"]
    send(w, "approve", code=403, entry=attempt)
    assert "approve" in queue(w, "manager")[0]["flags"]
    send(w, "approve", "manager", entry=attempt)
    send(w, "followup", entry=attempt, outcome="applied", code=409)
    trail.append("self_review_and_unchanged_followup_blocked")

    # Replace only the R21 test data shortcut. Execute every transition via the application.
    monkeypatch.setattr(test_r21_promises, "win", lambda data: advance(data, trail))
    establish(w)
    changes = send(w, "followup", entry=attempt, outcome="inconclusive")["items"][0][
        "followup"
    ]["changed"]
    assert {"stage", "signed", "paid", "handoff"} <= set(changes)
    assert queue(w)[0]["counts"]["checked"] == 1
    trail.append("handover_and_payment_observed_no_causal_claim")
    assert not room["read"]()["ledger"]["forecast"]["current"]
    trail.append("old_forecast_invalid_after_stage_change")

    board = Board(w)
    board.send("open")
    board.send("escalate")
    assert "escalation" in queue(w, "manager")[0]["flags"]
    board.send("take", "manager")
    assert "escalation" not in queue(w, "manager")[0]["flags"]
    trail.append("service_escalation_taken")
    board.send("respond")
    board.close()
    board.receipt()
    board.value()
    board.send("receive", "admin", 409)
    board.send("review", "manager")
    assert board.send("receive", "admin")["received"]
    trail.append("sales_handoff_required_review")
    assert not board.send("reopen")["received"]
    trail.append("reopen_invalidated_renewal_handoff")
    report = {
        "time_utc": datetime.now(UTC).isoformat(),
        "one_project": True,
        "roles": [
            "sales",
            "presales",
            "manager",
            "legal",
            "finance",
            "delivery",
            "service",
        ],
        "synthetic": True,
        "won_stage": "HTTP stage transitions with synthetic evidence",
        "external_action": False,
        "changed_fields": changes,
        "checkpoints": trail,
    }
    Path(os.environ["TRIAL_REPORT"]).write_text(json.dumps(report, indent=2) + "\n")
