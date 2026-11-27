"""Original readback and source deadlines using normal team routes."""

from datetime import UTC, datetime, timedelta

from test_r5_commercial_journey import team


def test_original_is_readable_in_team_mode_by_its_owner(team):
    request, ids = team
    path = f"/api/commercial/migrations/originals/focus_reference/{ids['focus']}?space_id={ids['space']}"
    assert request("editor", "GET", path).json()["snapshot"]["content"] == "先确认现场业务发起人。"
    assert request("admin", "GET", path).status_code == 404
    assert request("external", "GET", path).status_code == 403


def test_source_deadlines_reach_unassigned_inbox_and_basic_bid_decision(team):
    request, ids = team
    space = ids["space"]
    source = request("admin", "POST", "/api/intelligence/sources", {
        "space_id": space, "idempotency_key": "clock-source", "name": "验收采购来源",
        "entry_url": "https://rfp.example/notices", "approved_domains": ["rfp.example"],
        "authorization_ref": "test", "kind": "procurement", "status": "active",
    }).json()
    def notice(key, body):
        result = request("admin", "POST", f"/api/intelligence/sources/{source['id']}/imports", {
            "url": f"https://rfp.example/{key}", "title": f"采购公告 {key}", "body": body,
            "authorization_ref": "test", "idempotency_key": key,
        })
        assert result.is_success, result.text
        return result.json()["signals"][0]["id"]
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    near = now + timedelta(days=2)
    fmt = "%Y-%m-%d %H:%M UTC"
    active = notice("active", f"投标截止时间：{near:{fmt}}\n答疑截止时间：{now + timedelta(days=1):{fmt}}")
    expired = notice("expired", f"投标截止时间：{now - timedelta(days=1):{fmt}}")
    ambiguous = notice("date", "投标截止时间：2020年3月3日")
    distant = notice("far", f"投标截止时间：{now + timedelta(days=30):{fmt}}")
    def inbox(view):
        result = request("editor", "GET", f"/api/commercial/signal-inbox?space_id={space}&view={view}")
        assert result.is_success, result.text
        return {item["signal_id"]: item for item in result.json()["items"]}
    assert request("editor", "GET", f"/api/intelligence/signals/{active}/attachments").json() == {
        "items": [], "attachments_authorized": False,
    }
    assert request("external", "GET", f"/api/intelligence/signals/{active}/attachments").status_code == 403
    assert set(inbox("due")) == {active}
    assert set(inbox("stopped")) == {expired}
    rows = inbox("all")
    assert rows[active]["due_at"] is None and datetime.fromisoformat(rows[active]["notice_submission_at"]) == near
    assert rows[ambiguous]["notice_submission_at"] is None and not rows[ambiguous]["notice_closed"]
    assert not rows[distant]["notice_closed"]
    account = request("editor", "POST", "/api/commercial/accounts", {
        "space_id": space, "name": "采购方", "signal_ids": [active], "idempotency_key": "buyer"
    }).json()
    def decision(sid):
        response = request("editor", "POST", "/api/commercial/opportunities", {
            "space_id": space, "account_id": account["id"], "signal_id": sid,
            "title": "投标核查", "owner_id": ids["editor"], "next_action": "确认开标安排",
            "reason": "正式采购公告", "idempotency_key": sid,
        })
        assert response.is_success, response.text
        return f"/api/commercial/opportunities/{response.json()['id']}/bid-decision"
    live = request("editor", "GET", decision(active)).json()
    assert live["procurement"]["deadline_status"] == "upcoming"
    assert {r["kind"] for r in live["procurement"]["notice_deadlines"]} == {"question", "submission"}
    assert all(item["requires_reschedule"] for item in live["schedule"])
    path = decision(expired)
    closed = request("editor", "GET", path).json()
    assert closed["procurement"]["deadline_status"] == "ended" and closed["schedule"] == []
    data = {"expected_revision": 0, "idempotency_key": "continue", "choice": "continue",
            "qualification": "met", "buyer_role": "采购人", "reason": "已查资格"}
    assert request("editor", "POST", path, data).status_code == 409
    assert request("editor", "POST", path, {**data, "choice": "defer", "idempotency_key": "stop"}).is_success
