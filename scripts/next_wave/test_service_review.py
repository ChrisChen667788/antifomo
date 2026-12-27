"""Synthetic calendar and customer projection regression."""

import json
from copy import deepcopy
from hashlib import sha256

import pytest
from forecast_io import instant
from service_review import analyse, demo, main, native, publish, uid


def restamp(row):
    row["clocks"] = native(row["data"], instant(row["clocks"]["as_of"]))


def test_weekend_handoff_preserves_approved_pauses_and_charges_internal_wait():
    queue, plan = demo()
    original = deepcopy(queue)
    report = analyse(queue, plan)
    active, closed = report["cases"]
    assert active["seconds"] == {
        "processing": 3600,
        "customer_wait": 3600,
        "internal_wait": 1800,
        "verification": 0,
        "closed": 0,
        "off_shift": 226800,
        "paused": 3600,
        "pause_disputed": 0,
        "charged": 5400,
    }
    assert active["by_owner_seconds"][uid(20)]["customer_wait"] == 2700
    assert active["by_owner_seconds"][uid(21)]["customer_wait"] == 900
    assert (
        closed["seconds"]["verification"] == 900
        and closed["seconds"]["charged"] == 2700
    )
    assert report["renewal"]["blockers"] == [
        {
            "id": uid(10),
            "revision": 7,
            "state": "open",
            "reasons": ["unclosed", "complaint"],
        }
    ]
    assert queue == original


@pytest.mark.parametrize(
    ("states", "role"),
    [
        ([True, True, True], "primary"),
        ([False, True, True], "backup"),
        ([False, False, True], "lead"),
        ([False, False, False], "manual"),
    ],
)
def test_complaint_fallback_is_suggested_not_assigned(states, role):
    q, p = demo()
    for slot, online in zip(p["roster"], states, strict=True):
        slot["online"] = online
    result = analyse(q, p)["cases"][0]["complaint"]
    assert result["suggested_role"] == role and not result["assignment_changed"]


def test_end_of_shift_is_exclusive_and_unknown_not_treated_as_online():
    q, p = demo()
    p["roster"][2]["end"] = p["observed_at"]
    result = analyse(q, p)["cases"][0]["complaint"]
    assert (
        result["suggested_role"] == "manual"
        and result["availability"]["lead"] == "unknown"
    )


def test_pending_customer_pause_is_not_deducted():
    q, p = demo()
    row = q["items"][0]
    row["data"]["contract_terms"] = {"pause_rule": "approval"}
    restamp(row)
    case = analyse(q, p)["cases"][0]
    assert case["pause_review"] and case["seconds"]["pause_disputed"] == 3600
    assert case["seconds"]["charged"] == 9000


def test_partial_backdated_approval_only_excludes_the_authorised_window():
    q, p = demo()
    row = q["items"][0]
    data = row["data"]
    data["contract_terms"] = {"pause_rule": "approval"}
    event = {
        **data["events"][2],
        "action": "approve_pause",
        "at": "2027-01-11T09:20:00+08:00",
        "pause_window": {
            "approved_at": "2027-01-11T09:00:00+08:00",
            "until": "2027-01-11T09:25:00+08:00",
        },
    }
    data["events"].insert(3, event)
    restamp(row)
    result = analyse(q, p)["cases"][0]
    assert result["seconds"]["paused"] == 1500 and result["seconds"]["charged"] == 7500


@pytest.mark.parametrize(
    "failure",
    [
        "project",
        "space",
        "revision",
        "truncated",
        "events",
        "segments",
        "stale",
        "overlap",
        "same_backup",
        "missing",
        "partial",
        "naive",
        "wrong_owner",
    ],
)
def test_fail_closed_for_scope_and_continuity(failure):
    q, p = demo()
    row = q["items"][0]
    match failure:
        case "project":
            row["opportunity_id"] = uid(99)
        case "space":
            row["space_id"] = uid(99)
        case "revision":
            row["revision"] += 1
        case "truncated":
            q["next_cursor"] = "next"
        case "events":
            row["data"]["events"].pop(1)
        case "segments":
            row["clocks"]["segments"][0]["charged_seconds"] = 0
        case "stale":
            p["observed_at"] = "2027-01-12T10:30:00+08:00"
        case "overlap":
            p["roster"].append(p["roster"][0])
        case "same_backup":
            p["cases"][0]["backup_id"] = uid(21)
        case "missing":
            p["cases"].pop()
        case "partial":
            q["items"].pop()
        case "naive":
            p["observed_at"] = "2027-01-11T10:30:00"
        case "wrong_owner":
            row["data"]["owner_id"] = uid(99)
    with pytest.raises(ValueError):
        analyse(q, p)


@pytest.mark.parametrize(
    "failure",
    [
        "reopen",
        "private",
        "reviewer",
        "submitted",
        "superseded",
        "unreleased",
        "internal",
        "duplicate",
        "future",
    ],
)
def test_internal_approval_is_insufficient_for_customer_export(tmp_path, failure):
    q, p = demo()
    row = q["items"][1]
    data = row["data"]
    review = data["reviews"][0]
    match failure:
        case "reopen":
            data["state"] = "open"
            data["events"].append(
                {
                    **data["events"][-1],
                    "action": "reopen",
                    "state": "open",
                    "at": "2027-01-11T10:25:00+08:00",
                }
            )
            restamp(row)
        case "private":
            review["scope"] = "private"
        case "reviewer":
            review["reviewer_id"] = review["author_id"]
        case "submitted":
            review["status"] = "submitted"
        case "superseded":
            review["submitted_verification"] = "2027-01-10T10:30:00+08:00"
        case "unreleased":
            p["cases"][1].pop("release")
        case "internal":
            data["purpose"] = "internal"
        case "duplicate":
            data["reviews"].append(review)
        case "future":
            review["updated_at"] = "2027-01-12T09:30:00+08:00"
    report = analyse(q, p)
    if failure == "reopen":
        assert len(report["renewal"]["blockers"]) == 2
    assert report["export_confirmation"] is None
    with pytest.raises(ValueError):
        publish(report, None, tmp_path / "report.html")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("suffix", [".csv", ".html"])
def test_artifact_is_only_the_explicit_projection(tmp_path, suffix):
    q, p = demo()
    expected = analyse(q, p)
    token = expected["export_confirmation"]
    row = q["items"][1]
    row["data"]["reviews"][0]["measure"] = "=HYPERLINK('private')"
    row["data"]["internal_price"] = "CN¥ 12345678.50"
    row["data"]["title"] = "<script>alert(99)</script>"
    row["internal"] = {"unpublished": "Never visible"}
    current = analyse(q, p)
    dest = tmp_path / ("out" + suffix)
    with pytest.raises(ValueError):
        publish(current, token, dest)
    receipt = publish(current, current["export_confirmation"], dest)
    contents = dest.read_text()
    assert "2027-01-11" in contents
    assert not any(
        bad in contents
        for bad in [
            "<script",
            "HYPERLINK",
            "12345678",
            "Never visible",
            "CNY",
            "PRIVATE",
            "NEVER",
            uid(20),
            "INTERNAL_ONLY",
            "99123",
        ]
    )
    assert receipt["sha256"] == sha256(dest.read_bytes()).hexdigest()
    assert not any(k in receipt for k in ("cases", "renewal"))
    with pytest.raises(FileExistsError):
        publish(current, current["export_confirmation"], dest)


def test_cli_fails_without_disclosing_private_source(tmp_path, capsys):
    path = tmp_path / "input"
    path.write_text(json.dumps({"title": "internal_price_secret"}))
    assert main(["check", "--queue", str(path), "--plan", str(path)]) == 1
    output = capsys.readouterr()
    assert not output.out and "secret" not in output.err


def test_withdrawn_source_visibility_invalidates_existing_customer_confirmation(
    tmp_path,
):
    queue, plan = demo()
    prior = analyse(queue, plan)
    queue["items"][1]["data"]["reviews"] = []
    current = analyse(queue, plan)
    assert current["export_confirmation"] is None
    with pytest.raises(ValueError):
        publish(current, prior["export_confirmation"], tmp_path / "old.html")
    assert not list(tmp_path.iterdir())


def test_closed_service_still_keeps_followup_risk_and_aggregates_only_public_dates(
    tmp_path,
):
    queue, plan = demo()
    closed = queue["items"][1]
    closed["next_visit_status"] = "overdue"
    second = deepcopy(closed)
    second["id"] = uid(13)
    second["data"]["reviews"][0]["id"] = uid(81)
    queue["items"].append(second)
    rule = deepcopy(plan["cases"][1])
    rule["id"] = uid(13)
    rule["release"]["review_id"] = uid(81)
    plan["cases"].append(rule)
    out = analyse(queue, plan)
    assert out["renewal"]["blockers"][-1]["reasons"] == ["follow_up"]
    path = tmp_path / "review.csv"
    publish(out, out["export_confirmation"], path)
    assert path.read_text().splitlines() == [
        "verified_day_utc,approved_closures",
        "2027-01-11,2",
    ]
