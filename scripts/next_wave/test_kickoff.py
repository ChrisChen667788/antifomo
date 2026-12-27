"""No production payloads. CLI and deterministic end-to-end reviews."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from kickoff import review
from kickoff_demo import example, uid
from release_archive import seal


def evaluate(case):
    release, data, scope = example(case)
    return review(release, data, **scope)


def test_does_not_auto_receive_when_manual_work_completed():
    for case in (
        "blocked",
        "exception",
        "cycle",
        "failed",
        "corrected",
        "changed",
        "rechecked",
    ):
        result = evaluate(case)
        assert not result["automatic_acceptance"] and not result["delivery_allowed"]
        assert result["retest_handoff_reviewable"] == (
            case in ("corrected", "rechecked")
        )
        assert result["kickoff_reviewable"] == (
            case in ("failed", "corrected", "changed", "rechecked")
        )
    assert set(evaluate("blocked")["blockers"]) == {
        "name_acceptor",
        "prerequisites_incomplete",
        "resolve_exceptions",
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("state", "pending"),
        ("state", "revoked"),
        ("verified_at", "2026-05-01T00:00:00Z"),
        ("proof", None),
        ("by", None),
    ],
)
def test_each_prerequisite_needs_a_verified_record(field, value):
    release, data, scope = example("corrected")
    data["prerequisites"][0][field] = value
    result = review(release, data, **scope)
    assert not result["kickoff_reviewable"]
    assert result["prerequisites"]["unverified_rows"] == [1]


@pytest.mark.parametrize(
    "field,value",
    [
        ("space", uid(99)),
        ("project", uid(88)),
        ("lot", "B"),
        ("expected", seal("other")),
    ],
)
def test_scope_guard(field, value):
    release, data, scope = example("corrected")
    with pytest.raises(ValueError):
        review(release, data, **{**scope, field: value})


def test_changed_terms_not_released():
    release, data, scope = example("corrected")
    release["scope"]["terms"]["acceptance"][0]["wording_digest"] = seal("changed")
    with pytest.raises(ValueError):
        review(release, data, **scope)


def test_exceptions_separate_zero_unknown_and_change():
    assert evaluate("blocked")["exceptions"]["all_requested_minutes"] is None
    release, data, scope = example("corrected")
    data["exceptions"][0]["minutes"] = 0
    result = review(release, data, **scope)
    assert result["exceptions"]["all_requested_minutes"] == 0
    assert result["exceptions"]["items"][0]["status"] == "reconfirm"
    assert not result["kickoff_reviewable"]
    assert result["schedule"]["scheduled_effort_minutes"] == 165


@pytest.mark.parametrize(
    "patch,expected",
    [
        ({"decision": "amend"}, "new_contract_snapshot_required"),
        ({"by": uid(12)}, "invalid_confirmation"),
        ({"at": "2026-05-01T00:00:00Z"}, "invalid_confirmation"),
    ],
)
def test_no_unauthorized_scope_change(patch, expected):
    release, data, scope = example("corrected")
    data["exceptions"][0]["confirmation"].update(patch)
    result = review(release, data, **scope)
    assert result["exceptions"]["items"][0]["status"] == expected
    assert not result["kickoff_reviewable"]


def test_minute_precision_dag_last_start_and_parallel_effort():
    network = evaluate("corrected")["schedule"]
    assert network["elapsed_minutes"] == 120
    assert network["scheduled_effort_minutes"] == 165
    assert [t["slack_minutes"] for t in network["tasks"]] == [15, 0, 0]
    assert network["tasks"][0]["latest_start"] == "2026-04-10T09:15:00+08:00"
    assert network["tasks"][2]["after_rows"] == [1, 2]


def test_dst_and_infeasible_deadline():
    release, data, scope = example("corrected")
    data.update(
        zone="Europe/London",
        start="2026-03-29T00:30:00Z",
        deadline="2026-03-29T03:29:00+01:00",
    )
    report = review(release, data, **scope)
    assert report["schedule"]["earliest_finish"] == "2026-03-29T03:30:00+01:00"
    assert report["schedule"]["tasks"][-1]["slack_minutes"] == -1
    assert not report["kickoff_reviewable"]


def test_cycle_identifies_real_loop_and_no_fake_dates():
    result = evaluate("cycle")["schedule"]
    cycle = result["cycle_rows"]
    assert cycle[0] == cycle[-1] and set(cycle) == {1, 3}
    assert "tasks" not in result


@pytest.mark.parametrize("bad", [["bad"], ["b", "b"]])
def test_invalid_predecessors(bad):
    release, data, scope = example("corrected")
    data["tasks"][2]["after"] = bad
    with pytest.raises(ValueError):
        review(release, data, **scope)


def test_failure_retest_and_changed_evidence():
    expected = {
        "failed": (["verified", "failed"], [2]),
        "corrected": (["carried", "verified"], []),
        "changed": (["proof_changed", "verified"], [1]),
        "rechecked": (["verified", "carried"], []),
    }
    for case, (states, pending) in expected.items():
        result = evaluate(case)["acceptance"]["cards"][0]
        assert [row["state"] for row in result["steps"]] == states
        assert result["retest_rows"] == pending


@pytest.mark.parametrize("field", ["procedure", "expected", "environment"])
def test_card_version_drift_invalidates_passed_steps(field):
    release, data, scope = example("corrected")
    card = data["cards"][0]
    target = card if field == "environment" else card["steps"][0]
    target[field] = seal("sensitive")
    result = review(release, data, **scope)["acceptance"]["cards"][0]
    assert result["retest_rows"] == [1, 2]
    assert all(s["state"] == "version_changed" for s in result["steps"])


@pytest.mark.parametrize(
    "bad",
    [
        {"number": 1},
        {"previous": seal("old")},
        {"checked_by": uid(12)},
        {"tested_by": uid(13)},
        {"at": "2026-04-18T00:00:00Z"},
        {"at": "2026-04-11T12:00:00Z"},
    ],
)
def test_attempt_chain_validation(bad):
    release, data, scope = example("corrected")
    data["attempts"][-1].update(bad)
    with pytest.raises(ValueError):
        review(release, data, **scope)


def test_no_recycled_failure_proof_or_silent_delete():
    release, data, scope = example("corrected")
    data["attempts"][-1]["results"][0]["proof"] = data["attempts"][0]["results"][1][
        "proof"
    ]
    with pytest.raises(ValueError):
        review(release, data, **scope)
    data["attempts"].pop(0)
    with pytest.raises(ValueError):
        review(release, data, **scope)


def test_redacted_cli_fixture_replay(tmp_path):
    cmd = [sys.executable, str(Path(__file__).with_name("kickoff.py"))]

    def get(part):
        return json.loads(
            subprocess.check_output(cmd + ["example", "rechecked", "--part", part])
        )

    scope = get("scope")
    a, b = tmp_path / "release", tmp_path / "plan"
    a.write_text(json.dumps(get("release")))
    b.write_text(json.dumps(get("plan")))
    args = [arg for key, value in scope.items() for arg in ["--" + key, value]]
    result = subprocess.check_output(
        cmd + ["review", "--release", str(a), "--plan", str(b), *args]
    )
    assert json.loads(result) == evaluate("rechecked")
    assert uid(12).encode() not in result
    bad = subprocess.run(
        cmd + ["review", "--token", "sensitive"], capture_output=True, check=False
    )
    assert bad.returncode == 2 and b"sensitive" not in bad.stdout + bad.stderr


def test_pinned_chain_requires_retest_after_proof_drift():
    failed = evaluate("failed")
    release, data, scope = example("corrected")
    passed = review(release, data, previous=failed, **scope)
    assert passed["retest_handoff_reviewable"]
    release, changed, scope = example("changed")
    drift = review(release, changed, previous=passed, **scope)
    reverted = review(release, data, previous=drift, **scope)
    assert (
        reverted["acceptance"]["cards"][0]["steps"][0]["state"] == "fresh_run_required"
    )
    release, fresh, scope = example("rechecked")
    assert review(release, fresh, previous=reverted, **scope)[
        "retest_handoff_reviewable"
    ]
    with pytest.raises(ValueError):
        review(release, data, previous=evaluate("rechecked"), **scope)
    with pytest.raises(ValueError):
        review(
            release, data, previous={**failed, "handoff_digest": seal("other")}, **scope
        )


def test_pinned_handoff_rejects_disappearing_cards():
    release, data, scope = example("corrected")
    data.update(cards=[], attempts=[])
    with pytest.raises(ValueError):
        review(release, data, previous=evaluate("failed"), **scope)


def test_no_unaudited_evidence_recycling_across_cards():
    release, data, scope = example("corrected")
    data["cards"].append({**data["cards"][0], "id": "c2"})
    data["attempts"].append({**data["attempts"][0], "card": "c2"})
    with pytest.raises(ValueError):
        review(release, data, **scope)
