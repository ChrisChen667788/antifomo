"""2.187 — authorised queue, before pagination, including technical closure."""

from datetime import UTC, datetime, timedelta

from app.services.commercial_service_clocks import response_status
from app.services.commercial_service_queue import visit_due
from test_commercial_service_cases import post, service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401


def test_response_windows_and_calendar_rollover():
    at = datetime(2026, 12, 17, 16, tzinfo=UTC)
    data = {"contract": {"revision": 1}, "state": "open"}
    assert response_status(data, at, 0, at, False) == "responded"
    assert response_status({}, at, None, at, False) == "unverified"
    assert response_status(data, at, None, at, True) == "unverified"
    assert response_status(data, at, None, at - timedelta(seconds=1), False) == "late"
    assert response_status(data, at, None, at, False) == "due"
    assert response_status(data, at, None, at + timedelta(hours=1), False) == "due"
    assert response_status(data, at, None, at + timedelta(minutes=61), False) == "waiting"
    data.update(state="closed", r7_followup={"status": "pending", "due_on": "2026-12-18"})
    assert response_status(data, at, None, at, False) == "closed"
    assert visit_due(data, {"as_of": at.isoformat()})
    assert not visit_due(data, {"as_of": (at - timedelta(seconds=1)).isoformat()})
    data["r7_followup"]["status"] = "completed"
    assert not visit_due(data, {"as_of": at.isoformat()})


def test_team_response_queue_before_paging(service_basis):  # noqa: F811
    call, ids, path, inp, _ = service_basis
    root = "/api/commercial/spaces/" + ids["space"] + "/service-cases?limit=1&view="
    rows = [
        call("editor", "POST", path, {**inp, "title": f"合成服务 {i}", "idempotency_key": f"r17-{i}"})
        for i in range(3)
    ]
    for row in rows:
        assert row["clocks"]["response_status"] == "unverified"
    answered = rows[-1]
    post(call, "editor", path + "/" + answered["id"] + "/events", answered,
         {"action": "respond", "note": "已响应"})
    call("external", "GET", root + "response_due", code=403)
    page = call("admin", "GET", root + "response_due")
    more = call("admin", "GET", root + "response_due&cursor=" + page["next_cursor"])
    assert more["next_cursor"] is None
    assert {r["id"] for r in page["items"] + more["items"]} == {r["id"] for r in rows[:2]}
    assert not call("admin", "GET", root + "first_hour")["items"]
    assert not call("admin", "GET", root + "visit_due")["items"]
