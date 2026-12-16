"""Real competing sessions and a failed transaction in a temporary team space."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, UTC
from secrets import token_urlsafe
from threading import Barrier
from uuid import UUID

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.main import app
from app.models.commercial_business import CommercialOpportunity
from app.models.commercial_playbook import ActionAssignment
from app.models.commercial_triage import CommercialSignalTriage
from app.services import commercial_claim_pair as pair
from app.services.commercial_identity import bootstrap_identity
from test_commercial_r7_radar import ok
from test_r5_commercial_journey import team as team
from test_r12_radar import db_factory
from test_r15_claim_match import match, setup


def user(ids, role="sales"):
    secret = token_urlsafe(24)
    with db_factory()() as db:
        person, _ = bootstrap_identity(
            db, username="r15." + role, password=secret, name="增补岗位", persona=role, space_id=UUID(ids["space"])
        )
        uid = str(person.id)
    client = TestClient(app)
    token = ok(client.post("/api/commercial/auth/login", json={"username": "r15." + role, "password": secret}))
    client.headers.update({"Authorization": "Bearer " + token["access_token"]})
    return uid, client


def issue(ids, lot="A", version=0):
    return {
        "action": "dispatch", "lot_id": lot, "role": "sales", "expected_revision": 0,
        "owner_revision": version, "match_revision": 1, "assignee_id": ids["editor"],
        "purpose": "明确选型依据", "customer_todo": "提供授权样本", "next_contact": "周三对齐确认",
        "hypothesis": "高峰期响应满足约定", "deliverable": "样本验证报告",
        "due_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(), "idempotency_key": "pair-" + lot,
    }


def tally():
    with db_factory()() as db:
        return [db.scalar(select(func.count()).select_from(model)) for model in (
            CommercialOpportunity, ActionAssignment, CommercialSignalTriage
        )]


def test_race_two_sales_and_retry_five_times(team):
    req, ids, _, path, _, account = setup(team)
    ok(match(req, path, account))
    who, other = user(ids)
    command = issue(ids)
    barrier = Barrier(2)
    endpoint = path + "/assignments"
    def submit(index, data):
        return req("admin", "POST", endpoint, data) if index == 0 else other.post(endpoint, json=data)

    def compete(index):
        barrier.wait(timeout=10)
        return submit(index, command)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(compete, [0, 1]))
        assert sorted(r.status_code for r in results) == [200, 409], [r.text for r in results]
        winner = next(i for i, result in enumerate(results) if result.is_success)
        first = ok(results[winner])
        for _ in range(5):
            assert ok(submit(winner, command)) == first
        assert submit(winner, {**command, "purpose": "换内容"}).status_code == 409
        assert tally() == [1, 2, 1]
        assert first["data"]["owner_id"] == [ids["admin"], who][winner]
        inbox = f"/api/commercial/signal-inbox?space_id={ids['space']}&view=mine"
        assert [len(ok(resp)["items"]) for resp in [req("admin", "GET", inbox), other.get(inbox)]] == (
            [1, 0] if winner == 0 else [0, 1]
        )
    finally:
        other.close()


def test_independent_receivers_and_reassignment(team):
    req, ids, _, path, _, account = setup(team)
    for index, lot in enumerate(["A", "B"]):
        ok(match(req, path, account, lot=lot, key="choose-" + lot))
        ok(req("admin", "POST", path + "/assignments", issue(ids, lot, index)))
    assert tally() == [1, 4, 1]

    def summary():
        return ok(req("admin", "GET", path))["dispatch"]

    def call(actor, lot, role, action, **changes):
        current = summary()
        row = next(item for item in current["items"] if item["lot_id"] == lot)
        payload = {
            "action": action, "lot_id": lot, "role": role, "expected_revision": row["revision"],
            "owner_revision": current["owner_revision"], "idempotency_key": token_urlsafe(12), **changes,
        }
        return req(actor, "POST", path + "/assignments", payload)

    for lot in ("A", "B"):
        ok(call("admin", lot, "sales", "accept"))
    assert call("editor", "B", "presales", "accept", owner_revision=0).status_code == 409
    ok(call("editor", "B", "presales", "accept"))
    assert call("editor", "A", "presales", "return").status_code == 422
    old = ok(call("editor", "A", "presales", "return", note="缺样本", assignee_id=ids["admin"]))
    partner, client = user(ids, "sa")
    try:
        new = ok(call("admin", "A", "presales", "reassign", assignee_id=partner,
                      note="改派联合核实", due_at=issue(ids)["due_at"]))
        assert new["data"]["tasks"]["presales"]["assignment_id"] == old["data"]["tasks"]["presales"]["assignment_id"]
        assert call("editor", "A", "presales", "accept", expected_revision=old["revision"]).status_code == 409
        assert call("editor", "A", "presales", "accept").status_code == 409
        a,b = summary()["items"]
        assert a["tasks"]["sales"]["status"] == b["tasks"]["sales"]["status"] == b["tasks"]["presales"]["status"] == "accepted"
        assert a["tasks"]["presales"]["status"] == "pending"
        assert a["events"][-1]["previous_assignee_id"] == ids["editor"]
        assert a["events"][-1]["assignee_name"] == "增补岗位"
        assert a["events"][-2]["supplement_name"] == a["owner_name"]
        assert a["customer_confirmation"] == b["customer_confirmation"] == "unknown"
        assert call("admin", "A", "sales", "confirm_customer").status_code == 422
        ok(call("admin", "A", "sales", "confirm_customer", note="合成确认回执已登记"))
        assert summary()["items"][0]["customer_confirmation"] == "confirmed"
        assert call("admin", "A", "sales", "defer", note="待核").status_code == 422
        ok(call("admin", "A", "sales", "defer", note="等待资料", due_at=(datetime.now(UTC)+timedelta(days=4)).isoformat()))
        ok(call("admin", "A", "presales", "withdraw", note="方案变更"))
        assert summary()["items"][0]["events"][-1]["notify_id"] == partner
        board = path.split("/signals/")[0] + "/board"
        notices = ok(client.get(board))["assignment_notices"]
        assert [(n["lot_id"], n["status"]) for n in notices] == [("A", "withdrawn")]
        pre = summary()
        ok(client.post(path + "/assignments", json={
            "action": "reclaim", "lot_id":"A", "role":"presales",
            "expected_revision":pre["items"][0]["revision"], "owner_revision":pre["owner_revision"],
            "due_at":issue(ids)["due_at"], "note":"已取得授权资料", "idempotency_key":"reclaim",
        }))
        assert not ok(client.get(board))["assignment_notices"]
        assert summary()["items"][0]["tasks"]["presales"]["assignee_id"] == partner
        assert req("admin", "POST", path+"/actions", {
            "action":"return","expected_revision":0,"note":"绕过派工","idempotency_key":"legacy-return",
        }).status_code == 409
        assert tally() == [1,4,1]
        sid = ids["space"]
        sig = path.split("/")[-1]
        old_inbox = req("admin", "POST", f"/api/commercial/signal-inbox/{sig}/triage", {
            "expected_revision":summary()["owner_revision"], "status":"stopped",
            "reason":"试图绕过原派工单", "idempotency_key":"old-inbox",
        })
        assert old_inbox.status_code == 409 and "按包" in old_inbox.text
        aid = a["tasks"]["presales"]["assignment_id"]
        review = ok(req("admin","GET",f"/api/commercial/spaces/{sid}/portfolio/weekly?plan=true&include_all=true"))
        assert len(review["items"])==4 and review["totals"]["accepted"]==3
        assert next(x["package_receipt"]["accepted_at"] for x in review["items"] if x["id"]==aid)
        old_week = req("admin", "POST", f"/api/commercial/spaces/{sid}/portfolio/weekly/{aid}", {
            "expected_revision":1,"assignee_id":ids["admin"], "reason":"试图直接覆盖", "follow_up_on":"2030-01-01",
            "idempotency_key":"old-week",
        })
        assert old_week.status_code == 409 and "标包" in old_week.text
    finally:
        client.close()


def test_abort_before_tasks_then_retry_same_meeting_ids(team, monkeypatch):
    req, ids, _, path, _, account = setup(team)
    ok(match(req, path, account))
    cmd = issue(ids)
    def fault(*args, **kwargs):
        raise HTTPException(409, "simulated interruption")
    with monkeypatch.context() as patched:
        patched.setattr(pair.playbook, "add_assignment", fault)
        assert req("admin", "POST", path + "/assignments", cmd).status_code == 409
    assert tally() == [0, 0, 0]
    result = ok(req("admin", "POST", path + "/assignments", cmd))["data"]
    assert tally() == [1, 2, 1]
    root = "/api/commercial/opportunities/" + result["opportunity_id"]
    meeting = ok(req("editor", "GET", root + "/meetings"))["items"][0]
    assert meeting["id"] == result["meeting_id"] and meeting["data"]["status"] == "planned"
    assert meeting["data"]["assignment_id"] == result["tasks"]["sales"]["assignment_id"]
    assert meeting["data"]["partner_assignment_id"] == result["tasks"]["presales"]["assignment_id"]
    assert result["customer_confirmation"] == "unknown"
