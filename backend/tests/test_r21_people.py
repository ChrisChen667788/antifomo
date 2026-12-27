"""R21 team responsibilities. HTTP requests use a migrated SQLite workspace and real session tokens."""

# ruff: noqa: F811
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode
from uuid import uuid4

from app.services import commercial_people as people
from app.services import commercial_people_schedule as schedule
from r19_sales_fixture import scenario, when
from test_commercial_r7_radar import ok, restrict
from test_r5_commercial_journey import team  # noqa:F401
from test_r20_pursuit_duty import group  # noqa:F401


def setup(team):
    w = scenario(team)
    req, ids = team
    w["org"] = f"/api/commercial/spaces/{ids['space']}/people"
    w["staff"] = w["path"] + "/staffing"
    w["queue"] = f"/api/commercial/spaces/{ids['space']}/pursuit-requests"

    def edit(scope, action, *, actor="admin", status=200, **fields):
        url = w[scope]
        body = {
            "expected_revision": ok(req("admin", "GET", url))["revision"],
            "idempotency_key": str(uuid4()),
            "action": action,
            **fields,
        }
        response = req(actor, "POST", url, body)
        assert response.status_code == status, response.text[:320]
        return response.json()

    w["edit"] = edit
    return w


def test_team_tree_reparent_duplicate_stale_and_remove(team):
    w = setup(team)
    edit, req, ids = w["edit"], w["req"], w["ids"]
    assert req("external", "GET", w["org"]).status_code == 403
    edit("org", "unit", actor="editor", status=403, name="Market")
    first = edit("org", "unit", name="Market", idempotency_key="once")
    root = next(iter(first["units"]))
    assert (
        edit("org", "unit", name="Market", idempotency_key="once", expected_revision=0)[
            "revision"
        ]
        == 1
    )
    edit("org", "unit", name="Stale", expected_revision=0, status=409)
    edit("org", "unit", name="MARKET", status=409)
    branch = edit("org", "unit", name="Delivery", parent_id=root)
    child = next(i for i in branch["units"] if i != root)
    edit("org", "unit", name="Market", parent_id=child, unit_id=root, status=422)
    edit("org", "move", user_id=ids["editor"], unit_id=str(uuid4()), status=422)
    assert any(
        m["unit_id"] == child
        for m in edit("org", "move", user_id=ids["editor"], unit_id=child)["members"]
    )
    edit("org", "delete_unit", unit_id=root, status=409)
    edit("org", "delete_unit", unit_id=child, status=409)
    edit("org", "move", user_id=ids["editor"])
    assert child not in edit("org", "delete_unit", unit_id=child)["units"]
    assert ok(req("editor", "GET", w["org"]))["history"] == []


def test_workspace_roles_project_deny_membership_generation(team):
    w = setup(team)
    edit, req, ids = w["edit"], w["req"], w["ids"]
    target = {"user_id": ids["editor"], "role": "finance"}
    edit("org", "grant", **target)
    edit("staff", "grant", **dict(target, role="delivery"))

    def mine():
        return ok(req("editor", "GET", w["staff"]))["my_roles"]

    assert mine() == ["delivery", "finance", "sa"]
    edit("org", "deny", **dict(target, role="delivery"))
    assert mine() == ["finance", "sa"]
    edit("staff", "deny", **target)
    assert mine() == ["sa"]
    edit("staff", "revoke", **target)
    assert mine() == ["finance", "sa"]
    membership = f"/api/commercial/spaces/{ids['space']}/members/{ids['editor']}"
    assert req("admin", "DELETE", membership).status_code == 204
    assert req("editor", "GET", w["staff"]).status_code == 403
    ok(req("admin", "PUT", membership, {"role": "editor"}))
    assert mine() == ["sa"]


def test_substitute_scope_expiry_no_chain_and_no_source_bypass(team, monkeypatch):
    w = setup(team)
    edit, req, ids = w["edit"], w["req"], w["ids"]
    edit("staff", "grant", user_id=ids["admin"], role="legal")
    args = {
        "user_id": ids["editor"],
        "from_id": ids["admin"],
        "role": "legal",
        "start": when(-30),
        "end": when(90),
    }
    edit("staff", "delegate", status=422, **dict(args, end=when(-2)))
    edit("staff", "delegate", status=422, **dict(args, role="finance"))
    edit("staff", "delegate", **args)

    def roles(scope):
        return ok(req("editor", "GET", w[scope]))["my_roles"]

    assert roles("staff") == ["legal", "sa"] and roles("org") == ["sa"]
    edit(
        "staff",
        "delegate",
        status=422,
        **dict(args, user_id=ids["admin"], from_id=ids["editor"]),
    )
    with monkeypatch.context() as patch:
        patch.setattr(people, "clock", lambda: datetime.fromisoformat(args["end"]))
        assert roles("staff") == ["sa"]
    edit("staff", "revoke", user_id=ids["admin"], role="legal")
    assert roles("staff") == ["sa"]
    edit("staff", "grant", user_id=ids["admin"], role="legal")
    assert roles("staff") == [
        "sa"
    ]  # Reappointing the donor does not revive an old delegation.
    restrict(req, w["tender"])
    assert req("editor", "GET", w["staff"]).status_code in (403, 404)


def test_revoke_during_duty_blocks_inbox_claim_and_launch(team):
    w = setup(team)
    edit, req, ids = w["edit"], w["req"], w["ids"]
    w["facts"]()
    w["send"]("request", **w["slot"])
    target = {"user_id": ids["editor"], "role": "sa"}
    assert ok(req("editor", "GET", w["queue"]))["items"]
    edit("staff", "deny", **target)
    assert not ok(req("editor", "GET", w["queue"]))["items"]
    assert w["read"]()["duty"]["assigned_unavailable"]
    w["send"]("accept", "editor", expected=403, reason="接手核查")
    edit("staff", "revoke", **target)
    w["send"]("accept", "editor", reason="接手核查")
    edit("org", "deny", **target)
    w["send"]("launch", expected=409, **w["plan"])


def test_limit_job_to_project_members(team):
    w = setup(team)
    edit, req, ids = w["edit"], w["req"], w["ids"]
    edit("staff", "scope", role="sa", members_only=True)
    assert not ok(req("editor", "GET", w["staff"]))["my_roles"]
    assert "sa" in ok(req("editor", "GET", w["org"]))["my_roles"]
    assert not w["read"]()["duty"]["available"]
    edit("staff", "grant", user_id=ids["editor"], role="sa")
    assert w["read"]()["duty"]["available"]
    edit("staff", "revoke", user_id=ids["editor"], role="sa")
    assert not w["read"]()["duty"]["available"]
    edit("staff", "scope", role="sa", members_only=False)
    assert w["read"]()["duty"]["available"]


def test_skill_zone_leave_capacity_rechecked_at_acceptance(team, monkeypatch):
    w = setup(team)
    w["facts"]()
    send, edit, uid = w["send"], w["edit"], w["ids"]["editor"]
    slot = {
        **w["slot"],
        "start": (datetime.now(UTC) + timedelta(days=1))
        .replace(hour=3, minute=0, second=0)
        .isoformat(),
        "skill": "ＡＩ",
        "language": "EN",
    }
    shift = {
        "user_id": uid,
        "timezone": "Asia/Singapore",
        "opens": "09:00",
        "closes": "17:00",
        "languages": ["en"],
        "skills": ["ai"],
        "days": list(range(1, 8)),
        "max_load": 1,
    }

    def matches():
        query = urlencode(
            {k: v for k, v in slot.items() if k not in ("assignee", "deliverable")}
        )
        data = ok(w["req"]("admin", "GET", w["staff"] + "/matches?" + query))
        assert data["ready"]
        return data["rows"][0]["reasons"]

    assert set(matches()) == {"skill", "language"}
    edit("org", "shift", **dict(shift, timezone="Invalid/City"), status=422)
    edit("org", "shift", **dict(shift, timezone="UTC"))
    assert matches() == ["hours"]
    send("offer", **slot, expected=409)
    edit("org", "shift", **shift)
    assert not matches()
    send("offer", **slot)
    edit(
        "org",
        "shift",
        **dict(shift, away=[{"start": when(0), "end": when(3 * 24 * 60)}]),
    )
    assert matches() == ["away"]
    send("accept", "editor", reason="Confirmed onsite", expected=409)
    edit("org", "shift", **shift)
    with monkeypatch.context() as m:
        m.setattr(
            schedule,
            "occupied",
            lambda *_: {uid: [dict(slot, state="accept", end=when(3 * 24 * 60))]},
        )
        assert set(matches()) == {"capacity", "conflict"}
        send("accept", "editor", reason="Accepted onsite", expected=409)
    send("accept", "editor", reason="Accepted onsite")
    edit("org", "shift", **dict(shift, timezone="UTC"))
    send("launch", expected=409, **w["plan"])


def test_timeout_visible_and_dispatch_does_not_sign_for_another(group):
    w = group
    req, ids, send = w["req"], w["ids"], w["send"]
    ok(
        req(
            "admin",
            "POST",
            f"/api/commercial/spaces/{ids['space']}/people",
            {
                "action": "escalation",
                "user_id": ids["peer"],
                "wait_minutes": 60,
                "expected_revision": 0,
                "idempotency_key": "cfg",
            },
        )
    )
    send("request", **dict(w["slot"], start=when(10)))
    url = w["path"] + "/staffing/matches"
    assert ok(req("peer", "GET", url))["escalation"]["active"]
    assert ok(req("peer", "GET", w["queue"]))["items"][0]["kind"] == "escalated"
    cmd = {"assignee": ids["peer"], "reason": "Escalated booking"}
    send("dispatch", **cmd, expected=403)
    send("dispatch", "peer", **cmd)
    assert ok(req("peer", "GET", url))["slot"]["state"] == "request"
    send("dispatch", "peer", **cmd, expected=409)
    send("accept", "peer", reason="Confirmed onsite")


def test_repeat_returns_reopen_and_escalate(team):
    w = setup(team)
    w["facts"]()
    for _ in range(2):
        w["send"]("request", **w["slot"])
        w["send"]("return", "editor", reason="Reschedule onsite")
    data = ok(w["req"]("admin", "GET", w["staff"] + "/matches"))
    assert data["escalation"]["active"] and data["escalation"]["repeated"]
    assert not data["slot"]["assignee"]
    w["send"]("dispatch", assignee=w["ids"]["editor"], reason="Find backup")
    w["send"]("accept", "editor", reason="Confirmed onsite")


def test_offers_in_duty_inbox_only_when_matched(group):
    w = group
    req, ids, send = w["req"], w["ids"], w["send"]
    slot = {
        **w["pool"],
        "start": (datetime.now(UTC) + timedelta(days=1)).replace(hour=2).isoformat(),
        "language": "en",
    }
    profile = {
        "action": "shift",
        "user_id": ids["peer"],
        "timezone": "Asia/Singapore",
        "days": list(range(1, 8)),
        "opens": "09:00",
        "closes": "17:00",
        "languages": ["en"],
        "max_load": 1,
        "expected_revision": 0,
        "idempotency_key": "shift",
    }
    ok(req("admin", "POST", f"/api/commercial/spaces/{ids['space']}/people", profile))
    send("offer", **slot)
    assert ok(req("editor", "GET", w["queue"]))["items"] == []
    assert ok(req("peer", "GET", w["queue"]))["items"][0]["kind"] == "pool"
    send("accept", "editor", reason="cannot claim", expected=409)
    send("accept", "peer", reason="able to claim")
