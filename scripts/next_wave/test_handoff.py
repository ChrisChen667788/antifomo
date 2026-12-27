"""Synthetic redacted, deterministic handoff and contact-audit trials."""

import json
import subprocess
import sys
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
from handoff import demo
from handoff_audit import Contacts, Journal, Rejected, Snapshot, replay, warnings
from pydantic import ValidationError


def uid(n):
    return str(UUID(int=n))


NOW = datetime(2026, 4, 15, 11, 30, tzinfo=UTC)
END = NOW.replace(hour=12, minute=0)
SPACE = UUID(int=1)
PROJECT = UUID(int=2)


def check(d, now=NOW):
    return replay(
        Snapshot.model_validate(d["snapshot"]),
        Journal.model_validate(d["journal"]),
        space=SPACE,
        project=PROJECT,
        now=now,
    )


def recent(d, now=NOW, hours=48):
    return warnings(
        Contacts.model_validate(d["contacts"]),
        space=SPACE,
        projects={PROJECT, UUID(int=12)},
        now=now,
        hours=hours,
    )


def command(n, action="progress", actor=4, revision=9, reason=None, at=END):
    return {
        "ticket": uid(22),
        "actor_id": uid(actor),
        "at": at.isoformat(),
        "expected_revision": revision,
        "idempotency_key": uid(n),
        "decision": action,
        "reason": reason,
    }


def test_partial_return_and_hand_back_keep_responsibility_visible():
    d = demo()
    result = check(d)
    assert [x["state"] for x in result["tickets"]] == [
        "handed_back",
        "returned",
        "accepted",
    ]
    assert [x["responsible"] for x in result["tickets"]] == [
        "original",
        "original",
        "recipient",
    ]
    assert not result["authorization"]
    assert result["entries"][1]["reason"] == "missing_evidence"
    assert "00000000-" not in json.dumps(result)


def test_no_silent_resume_on_expiry_or_silent_transfer():
    d = demo()
    d["journal"]["entries"].append(command(80))
    current = check(d, END)
    assert current["entries"][-1]["error"] == "expired"
    assert current["tickets"][2]["revision"] == 9
    assert current["tickets"][2]["recipient_continuation_blocked"]
    assert current["tickets"][2]["responsible"] == "recipient"
    # An additional permanent grant does not renew a pinned temporary assignment.
    d["snapshot"]["users"][uid(4)]["persona"] = "service"
    assert check(d, END)["tickets"][2]["blocker"] == "expired"
    d["journal"]["entries"].append(command(81, "reclaim", 3, reason="coverage_ended"))
    result = check(d, END)
    assert result["tickets"][2]["state"] == "reclaimed"
    assert result["tickets"][2]["responsible"] == "original"


@pytest.mark.parametrize(
    ("patch", "error"),
    [
        ({"reason": None}, "reason_required"),
        ({"actor_id": uid(3)}, "not_recipient"),
        ({"expected_revision": 7}, "stale_revision"),
        ({"decision": "progress", "reason": None}, "not_accepted"),
    ],
)
def test_invalid_decision_does_not_mutate_another_ticket(patch, error):
    d = demo()
    d["journal"]["entries"][1].update(patch)
    r = check(d)
    assert r["entries"][1]["error"] == error
    assert (
        r["tickets"][1]["state"] == "offered" and r["tickets"][2]["state"] == "accepted"
    )


@pytest.mark.parametrize(
    "case",
    [
        "pin",
        "from_pin",
        "role_epoch",
        "scope_epoch",
        "deny",
        "revision",
        "future",
        "closed",
        "delegation",
        "chain",
        "window",
        "deadline",
    ],
)
def test_no_grant_via_stale_delegates(case):
    d = demo()
    s = d["snapshot"]
    assignment = s["project"]["roles"][uid(4)]["service"]
    if case in ("pin", "from_pin"):
        assignment[case] = uid(11)
    if case == "role_epoch":
        s["organization"]["job_updates"] = {uid(3): {"service": uid(9)}}
    if case == "scope_epoch":
        s["project"]["scope_updates"] = {"service": uid(9)}
    if case == "deny":
        s["organization"]["roles"] = {
            uid(4): {"service": {"action": "deny", "pin": uid(6)}}
        }
    if case == "revision":
        s["tickets"][0]["revision"] = 9
    if case == "future":
        assignment["start"] = "2026-04-15T10:00:01Z"
    if case == "closed":
        s["tickets"][0]["closed"] = True
    if case == "delegation":
        s["project"]["job_updates"][uid(4)]["service"] = uid(99)
    if case == "chain":
        assignment["from_id"] = uid(4)
    if case == "window":
        assignment["end"] = "2026-08-15T10:00:00Z"
    if case == "deadline":
        s["tickets"][0]["offer"]["due"] = "2026-04-15T10:00:00Z"
    result = check(d)
    assert result["tickets"][0]["state"] == "offered"
    assert result["entries"][0]["error"] and result["needs_review"]


def test_project_only_denies_org_delegation():
    d = demo()
    s = d["snapshot"]
    s["organization"] = s["project"]
    s["organization"]["roles"][uid(4)]["service"]["project"] = False
    s["project"] = {}
    for t in s["tickets"]:
        t["via"] = "organization"
    assert not check(d)["needs_review"]
    s["project"]["members_only"] = ["service"]
    assert check(d)["entries"][0]["error"] == "project_only"


def test_duplicate_idempotency_and_collision():
    d = demo()
    events = d["journal"]["entries"]
    events.append(deepcopy(events[0]))
    assert check(d)["duplicates"] == 1
    events[-1]["decision"] = "return"
    with pytest.raises(Rejected, match="conflicting_replay"):
        check(d)


@pytest.mark.parametrize(
    ("key", "value"),
    [("space_id", uid(4)), ("opportunity_id", uid(4)), ("revision", 6)],
)
def test_cross_scope_or_stale_journal(key, value):
    d = demo()
    d["journal"][key] = value
    with pytest.raises(Rejected):
        check(d)


def test_planned_cross_project_warning_does_not_count_internal_events():
    d = demo()
    d["contacts"]["rows"][1]["opportunity_id"] = uid(12)
    report = recent(d)
    assert report["alerts"] == [
        {"kind": "recent_overlap", "last_rows": [1, 2]},
        {"kind": "check_before_contact", "plan_row": 1, "last_rows": [1, 2]},
    ]
    assert report["skipped"] == {"internal_or_service": 1}
    assert "00000000-" not in json.dumps(report)
    d["contacts"]["rows"][1]["opportunity_id"] = uid(13)
    with pytest.raises(Rejected, match="scope"):
        recent(d)


@pytest.mark.parametrize(
    "patch",
    [
        {"state": "pending_verification"},
        {"state": "draft"},
        {"state": "returned"},
        {"state": "failed"},
        {"state": "revoked"},
        {"audience": "service"},
        {"channel": "internal"},
        {"current_revision": 5},
        {"verified_by": uid(4)},
        {"verified_by": None},
        {"verified_at": "2026-04-15T11:31:00Z"},
        {"confirmed_at": "2026-04-13T11:29:59Z"},
        {"verified_at": "2026-04-15T09:59:59Z"},
    ],
)
def test_noncontacts_do_not_create_warnings(patch):
    d = demo()
    d["contacts"]["rows"][1].update(patch)
    d["contacts"]["plans"][0]["role"] = "sales"
    report = recent(d)
    assert report["valid_evidence"] == 1 and not report["alerts"]


@pytest.mark.parametrize(
    "patch", [{"role": "sales"}, {"customer_id": uid(19)}, {"topic_id": uid(19)}]
)
def test_separate_customers_topics_and_same_role(patch):
    d = demo()
    d["contacts"]["rows"][1].update(patch)
    d["contacts"]["plans"][0]["audience"] = "internal"
    assert not recent(d)["alerts"]


def test_no_duplicate_or_revoked_evidence():
    d = demo()
    rows = d["contacts"]["rows"]
    rows.append(deepcopy(rows[0]))
    assert recent(d)["skipped"]["duplicate"] == 1
    rows[-1]["role"] = "sa"
    with pytest.raises(Rejected, match="conflicting_evidence"):
        recent(d)
    rows[-1]["state"] = "revoked"
    assert recent(d)["skipped"]["revoked"] == 2


def test_bad_input_never_echoed_and_cli_no_write(tmp_path):
    path = Path(__file__).with_name("handoff.py")
    d = demo()
    for name, raw in d.items():
        (tmp_path / name).write_text(json.dumps(raw))
    base = ["--space", uid(1), "--project", uid(2), "--simulate-at", NOW.isoformat()]

    def cli(mode, *args):
        return subprocess.run(
            [sys.executable, "-B", str(path), mode, *base, *args],
            capture_output=True,
            timeout=12,
            check=False,
        )

    prior = {f: f.read_bytes() for f in tmp_path.iterdir()}
    ok = cli(
        "handoff",
        "--snapshot",
        tmp_path / "snapshot",
        "--journal",
        tmp_path / "journal",
    )
    assert ok.returncode == 0 and json.loads(ok.stdout)["simulation"]
    warning = cli("contacts", "--snapshot", tmp_path / "contacts", "--hours", "2")
    assert warning.returncode == 1 and json.loads(warning.stdout)["needs_review"]
    assert prior == {f: f.read_bytes() for f in tmp_path.iterdir()}
    d["contacts"]["rows"][0]["quote"] = "NeverExpose"
    (tmp_path / "contacts").write_text(json.dumps(d["contacts"]))
    invalid = cli("contacts", "--snapshot", tmp_path / "contacts", "--hours", "2")
    assert (
        invalid.returncode == 2
        and b"NeverExpose" not in invalid.stdout + invalid.stderr
    )


def test_no_raw_reason_or_person_fields():
    d = demo()
    d["journal"]["entries"][1]["reason"] = "NeverExpose"
    with pytest.raises(ValidationError):
        check(d)
    d = demo()
    d["snapshot"]["users"][uid(4)]["name"] = "NeverExpose"
    with pytest.raises(ValidationError):
        check(d)


@pytest.mark.parametrize("hours", [0, 721, True])
def test_explicit_contact_horizon(hours):
    with pytest.raises(Rejected, match="window"):
        recent(demo(), hours=hours)


def test_lookback_uses_actual_confirmation_not_verification_time():
    d = demo()
    d["contacts"]["rows"][0]["confirmed_at"] = "2026-04-13T19:30:00+08:00"
    assert recent(d)["valid_evidence"] == 2
    d["contacts"]["rows"][0]["confirmed_at"] = "2026-04-13T19:29:59+08:00"
    assert recent(d)["valid_evidence"] == 1


def test_time_order_and_future_rejected():
    d = demo()
    d["journal"]["entries"].append(command(80, at=END))
    with pytest.raises(Rejected, match="event_time"):
        check(d)
    d["journal"]["entries"][-1]["at"] = "2026-04-15T10:30:00Z"
    with pytest.raises(Rejected, match="event_time"):
        check(d)


def test_direct_grant_visible_until_denied():
    d = demo()
    s = d["snapshot"]
    s["project"] = {"roles": {uid(4): {"service": {"action": "grant", "pin": uid(6)}}}}
    for item in s["tickets"]:
        item.update(via="direct", delegation_revision=None)
    d["journal"]["entries"].append(command(80))
    assert not check(d, END)["needs_review"]
    s["organization"]["roles"] = {
        uid(4): {"service": {"action": "deny", "pin": uid(6)}}
    }
    assert check(d, END)["tickets"][2]["recipient_continuation_blocked"]


def test_only_original_can_reclaim_after_expiry():
    d = demo()
    d["journal"]["entries"].append(
        command(80, "reclaim", 3, reason="coverage_ended", at=NOW)
    )
    assert check(d)["entries"][-1]["error"] == "not_reclaimable"
    d["journal"]["entries"].append(command(81, "reclaim", 4, reason="coverage_ended"))
    assert check(d, END)["entries"][-1]["error"] == "not_original_owner"
