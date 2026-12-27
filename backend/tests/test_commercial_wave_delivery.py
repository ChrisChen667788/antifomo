"""Run the real project ACL, frozen service basis and independent team review."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from app.services.commercial_service_clocks import clocks
from app.services.commercial_wave_delivery_plan import Schedule, network
from app.services.commercial_wave_delivery_support import (
    Complaint,
    durations,
    escalation,
)
from fastapi import HTTPException
from test_commercial_service_cases import post, service_basis  # noqa: F401
from test_r5_commercial_journey import sample_opportunity, team  # noqa: F401


def lab(path):
    return path.rsplit("/", 1)[0] + "/review-lab/delivery"


def plan(keys, after, finish="11:30"):
    return {
        "start": "2027-01-02T09:00:00+08:00",
        "deadline": f"2027-01-02T{finish}:00+08:00",
        "tasks": [
            {"item": item, "minutes": n, "after": prereq}
            for item, n, prereq in zip(keys, [45, 60, 60], after, strict=True)
        ],
    }


def test_initial_and_observer_boundaries(team):  # noqa: F811
    req, _ = team
    _, opp = sample_opportunity(team)
    url = f"/api/commercial/opportunities/{opp['id']}/review-lab/delivery"
    view = req("admin", "POST", url, {})
    assert view.status_code == 200
    assert "no-store" in view.headers["cache-control"]
    body = view.json()
    assert body["items"] == body["cases"] == [] and body["read_only"]
    assert not body["kickoff"]["automatic_acceptance"]
    assert "scope" in body["kickoff"]["blocked_by"]
    assert req("external", "POST", url, {}).status_code == 403
    for bad in [{"force": "PRIVATE"}, ["PRIVATE"], {"snapshot": "PRIVATE"}]:
        res = req("admin", "POST", url, bad)
        assert res.status_code == 422 and "PRIVATE" not in res.text


def test_kickoff_current_scope_and_change(service_basis):  # noqa: F811
    call, ids, path, inp, source = service_basis
    url = lab(path)
    current = call("admin", "POST", url, {})
    item = current["items"][0]
    assert item["retest"] and item["id"] == inp["item_id"]
    assert set(current["kickoff"]["blocked_by"]) == {"acceptor", "prerequisites"}
    body = {
        "snapshot": current["snapshot"],
        "acceptor": ids["editor"],
        "checked": [item["id"]],
    }
    trial = call("admin", "POST", url, body)
    assert trial["kickoff"] == {
        "blocked_by": [],
        "automatic_acceptance": False,
        "network": None,
    }
    assert call("admin", "POST", url, {**body, "acceptor": ids["admin"]})["kickoff"][
        "blocked_by"
    ] == ["independent"]
    call("admin", "POST", url, {**body, "checked": [str(uuid4())]}, 409)
    call("editor", "POST", url, body, 409)
    call("admin", "POST", url, {"acceptor": ids["editor"]}, 409)
    dp = path.rsplit("/", 1)[0] + "/delivery-projects/" + inp["delivery_id"]
    revision = inp["delivery_revision"]
    for status in ["fail", "pass", "fail"]:
        span = source["spans"][0]
        test = post(
            call,
            "admin",
            dp + "/acceptance/" + item["id"] + "/tests",
            {"revision": revision},
            {
                "environment": "lab A",
                "observed": "synthetic",
                "outcome": status,
                "evidence": {
                    "signal_id": source["id"],
                    "revision_id": source["revision_id"],
                    "span_id": span["id"],
                    "quote": span["text"],
                },
            },
        )
        revision = test["revision"]
        report = call("admin", "POST", url, {})
        updated = report["items"][0]
        assert (
            updated["basis"] == item["basis"]
            and updated["test"]["environment"] == "lab A"
        )
        assert updated["test"]["result"] == status and updated["retest"] == (
            status == "fail"
        )
        call("admin", "POST", url, body, 409)
    post(
        call,
        "editor",
        dp + "/changes",
        {"revision": revision},
        {
            "item_id": item["id"],
            "field": "deliverable",
            "new_value": "增加离线环境",
            "effort_days": 2.5,
            "impact": "新增工作",
        },
    )
    changed = call("admin", "POST", url, {})
    assert (
        changed["exceptions"][0]["effort_days"] == 2.5
        and "change" in changed["kickoff"]["blocked_by"]
    )


def test_service_customer_release_is_narrow_and_rechecked(service_basis):  # noqa: F811
    call, ids, path, inp, _ = service_basis
    url = lab(path)
    row = call("editor", "POST", path, inp)
    view = call("admin", "POST", url, {})
    assert view["renewal_blockers"] == 1
    assert view["cases"][0]["reasons"] == ["unclosed"]
    call(
        "admin", "POST", url, {"snapshot": view["snapshot"], "share": [row["id"]]}, 409
    )
    path += "/" + row["id"]
    for action in ["resolve", "verify"]:
        row = post(
            call,
            "editor",
            path + "/events",
            row,
            {"action": action, "note": "内部说明 PRIVATE"},
        )
    status = {
        "action": "submit",
        "scope": "team",
        "reviewer_id": ids["admin"],
        "cause": "根因",
        "measure": "改正",
        "verification": "检查",
        "remaining": "观察",
        "conditions": "假设价格 2280 元",
    }
    row = post(call, "editor", path + "/reviews", row, status)
    assert call("admin", "POST", url, {})["cases"][0]["share_date"] is None
    row = post(
        call,
        "admin",
        path + "/reviews",
        row,
        {
            "action": "approve",
            "reason": "已检查",
            "review_id": row["data"]["reviews"][-1]["id"],
        },
    )
    snapshot = call("admin", "POST", url, {})
    assert snapshot["renewal_blockers"] == 0 and snapshot["cases"][0]["share_date"]
    editor = call("editor", "POST", url, {})
    assert not editor["can_export"] and editor["cases"][0]["share_date"] is None
    call(
        "editor",
        "POST",
        url,
        {"snapshot": editor["snapshot"], "share": [row["id"]]},
        403,
    )
    options = {"snapshot": snapshot["snapshot"], "share": [row["id"]]}
    first = call("admin", "POST", url, options)["customer"]
    assert not first["csv"]
    call("admin", "POST", url, {**options, "confirm": "0" * 64}, 409)
    double = {**options, "confirm": first["confirmation"]}
    result = call("admin", "POST", url, double)["customer"]
    date = (
        datetime.fromisoformat(row["clocks"]["last_verified_at"])
        .astimezone(UTC)
        .date()
        .isoformat()
    )
    assert result["csv"] == "verified_utc_date,case_count\r\n" + date + ",1\r\n"
    post(call, "editor", path + "/events", row, {"action": "reopen", "note": "复发"})
    call("admin", "POST", url, double, 409)
    assert call("admin", "POST", url, {})["renewal_blockers"] == 1


def test_parallel_schedule_reports_latest_and_cycle():
    keys = list("abc")

    def schedule(predecessors, end="11:30"):
        return network(
            Schedule.model_validate(plan(keys, predecessors, end)), set(keys)
        )

    output = schedule([[], [], ["a", "b"]])
    assert (
        output["elapsed"] == 120 and output["effort"] == 165 and not output["blocked"]
    )
    assert (
        output["tasks"][0]["slack"] == 45
        and output["tasks"][-1]["latest"] == "2027-01-02T02:30:00+00:00"
    )
    assert schedule([[], [], ["a", "b"]], "10:00")["blocked"]
    loop = schedule([["c"], [], ["a", "b"]])
    assert loop["cycle"] == ["a", "c", "a"] and not loop["tasks"]
    with pytest.raises(ValueError):
        schedule([[], ["hidden"], []])
    with pytest.raises(HTTPException):
        network(Schedule.model_validate(plan(keys, [[], [], []])), set("ab"))


def test_active_shift_reassigns_waiting_time_without_double_counting():
    def entry(at, action, state, owner, **extra):
        return {
            "at": f"2027-01-11T{at}:00+08:00",
            "action": action,
            "state": state,
            "owner_id": owner,
            **extra,
        }

    data = {
        "calendar": "24x7",
        "pause_while_waiting": True,
        "events": [
            entry("09:00", "open", "open", "A"),
            entry("09:10", "wait", "waiting", "A", wait_target="customer"),
            entry("09:30", "assign", "waiting", "B"),
            entry("09:45", "resume", "open", "B"),
            entry("09:50", "wait", "waiting", "B", wait_target="internal"),
        ],
        "state": "waiting",
    }
    row = {
        "data": data,
        "clocks": clocks(data, datetime.fromisoformat("2027-01-11T10:00:00+08:00")),
    }
    counts = durations(row)
    assert (
        counts["owners"]["A"]["customer_wait"] == 1200
        and counts["owners"]["B"]["customer_wait"] == 900
    )
    assert (
        counts["seconds"]["paused"] == 2100
        and counts["seconds"]["internal_wait"] == 600
    )
    assert counts["seconds"]["charged"] == 1500


@pytest.mark.parametrize(
    ("status", "expected"),
    [("online", "lead"), ("unknown", "manual"), ("offline", "manual")],
)
def test_backup_requires_explicit_status_and_active_member(status, expected):
    choice = Complaint(
        case="1",
        backup="b",
        lead="c",
        primary_state="offline",
        backup_state="offline",
        lead_state=status,
    )
    data = {"owner_id": "a", "state": "open"}
    route = escalation(data, choice, set("abc"))
    assert route["role"] == expected and not route["assigned"]
    with pytest.raises(ValueError):
        escalation(data, choice, set("ab"))
    with pytest.raises(ValueError):
        escalation(data, choice.model_copy(update={"lead": "a"}), set("abc"))
