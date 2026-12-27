from datetime import datetime, timedelta, UTC
from uuid import uuid4

from test_commercial_service_cases import service_basis, post  # noqa: F401
from test_commercial_service_shift import contract
from test_r5_commercial_journey import team  # noqa: F401


def at(minutes):
    return (datetime.now(UTC) + timedelta(minutes=minutes)).isoformat()


def request(ids):
    return dict(
        action="request",
        receiver_id=ids["admin"],
        due_at=at(30),
        focus="retest",
        note="请按交付清单核实回执",
    )


def test_211_latest_and_effective(service_basis):
    call, ids, path, body, _ = service_basis
    pin = contract(call, path)
    row = call("editor", "POST", path, {**body, "contract": pin})
    assert row["handover"]["can_promise"]
    ver = call(
        "editor",
        "POST",
        path.replace("service-cases", "service-contracts"),
        dict(
            contract_ref="支持协议甲",
            calendar="24x7",
            sla_minutes=55,
            expected_revision=1,
            idempotency_key="c2",
            effective_at=at(120),
        ),
    )
    past = call("editor", "GET", path + "/" + row["id"])
    assert not past["handover"]["can_promise"] and "合同版本待核" in past["handover"]["missing"]
    future = call(
        "editor",
        "POST",
        path,
        {**body, "idempotency_key": "future", "contract": dict(id=ver["id"], revision=2)},
    )
    assert not future["handover"]["can_promise"]
    assert "登记合同尚未生效" in future["handover"]["missing"]


def test_212_validate_and_213_recipient_only(service_basis):
    call, ids, path, body, _ = service_basis
    row = call("editor", "POST", path, body)
    url = path + "/" + row["id"] + "/coordination"
    req = request(ids)
    for delta in (
        dict(note="  "),
        dict(due_at=at(-1)),
        dict(due_at="2027-12-25T01:00:00"),
        dict(receiver_id=ids["editor"]),
        dict(receiver_id=str(uuid4())),
        dict(focus=None),
    ):
        post(call, "editor", url, row, {**req, **delta}, 422)
    sent = post(call, "editor", url, row, {**req, "idempotency_key": "send"})
    assert "coordination" not in sent["data"] and sent["coordination"]["state"] == "request"
    assert "basis" not in sent["coordination"]["history"][0]
    post(call, "editor", url, sent, req, 409)
    answer = dict(action="confirm", request_revision=2, note="回执缺一页")
    post(call, "editor", url, sent, answer, 403)
    post(call, "admin", url, sent, {**answer, "request_revision": 6}, 409)
    post(call, "admin", url, sent, {**answer, "due_at": at(6)}, 422)
    replied = post(call, "admin", url, sent, answer)
    assert replied["clocks"]["first_response_minutes"] is None
    assert replied["data"]["events"] == row["data"]["events"]
    assert replied["handover"] == row["handover"] and replied["data"]["owner_id"] == ids["editor"]
    assert replied["coordination"]["state"] == "confirm"
    replay = post(call, "editor", url, row, {**req, "idempotency_key": "send"})
    assert replay["revision"] == replied["revision"]
    post(call, "admin", url, sent, answer, 409)


def test_213_recall_resubmit_and_214_queues(service_basis):
    call, ids, path, body, _ = service_basis
    row = call("editor", "POST", path, body)
    base = path + "/" + row["id"]
    url = base + "/coordination"
    queue = "/api/commercial/spaces/" + ids["space"] + "/service-cases?limit=1&view="

    def items(view, actor="admin"):
        return call(actor, "GET", queue + view)["items"]

    sent = post(call, "editor", url, row, request(ids))
    call("editor", "POST", path, {**body, "idempotency_key": "other"})
    assert items("coordination")[0]["id"] == row["id"]
    assert not items("coordination", "editor") and not items("escalate")
    returned = post(call, "admin", url, sent, dict(action="return", request_revision=2, note="请补附件"))
    assert not items("coordination") and items("redo", "editor")[0]["id"] == row["id"]
    again = post(call, "editor", url, returned, request(ids))
    assert not items("redo", "editor")
    recalled = post(call, "editor", url, again, dict(action="withdraw", request_revision=4, note="重排"))
    assert not items("coordination") and len(recalled["coordination"]["history"]) == 4
    sent = post(call, "editor", url, recalled, request(ids))
    changed = post(call, "editor", base + "/events", sent, dict(action="note", note="复验条件变更"))
    assert changed["coordination"]["state"] == "stale" and not items("coordination")
    assert items("redo", "editor")[0]["id"] == row["id"]
    post(call, "admin", url, changed, dict(action="confirm", request_revision=6, note="过期"), 409)


def test_214_overdue_filter(service_basis, monkeypatch):
    from app.services import commercial_coordination as coordination

    call, ids, path, body, _ = service_basis
    row = call("editor", "POST", path, body)
    url = path + "/" + row["id"] + "/coordination"
    with monkeypatch.context() as scoped:
        scoped.setattr(coordination, "now", lambda: datetime.now(UTC) - timedelta(minutes=10))
        post(call, "editor", url, row, {**request(ids), "due_at": at(-2)})
    queue = "/api/commercial/spaces/" + ids["space"] + "/service-cases?view=escalate"
    late = call("editor", "GET", queue)["items"][0]
    assert late["coordination"]["overdue"] and not late["clocks"]["overdue"]
    post(call, "admin", url, late, dict(action="return", request_revision=2, note="补件"))
    assert not call("editor", "GET", queue)["items"]


def test_211_handover_owner_and_superseded_shift(monkeypatch):
    from fastapi import HTTPException
    from types import SimpleNamespace
    from app.services import commercial_service_shift as shift

    owner = str(uuid4())
    data = {
        "owner_id": owner,
        "contract": {"revision": 2},
        "shift": {"readback": {"contract": {"revision": 1}}, "received": True, "receiver_id": str(uuid4())},
    }
    monkeypatch.setattr(shift, "terms", lambda *args, **kwargs: {})

    def revoked(*args):
        raise HTTPException(422, "revoked")

    monkeypatch.setattr(shift.business, "_owner", revoked)
    status = shift.status(None, None, SimpleNamespace(space_id=uuid4()), data, datetime.now(UTC))
    assert status["state"] == "pending" and not status["on_duty"]
    assert "登记合同已变化，请重新核对接班" in status["missing"]
    assert "当班人已变化，请重新核对" in status["missing"]


def test_213_loss_of_authority_closes_inbox_and_blocks_reply(service_basis):
    call, ids, path, body, source = service_basis
    row = call("editor", "POST", path, body)
    url = path + "/" + row["id"] + "/coordination"
    sent = post(call, "editor", url, row, request(ids))
    info = call("admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"])[0]
    call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + source["source_id"],
        {**info["config"], "expected_revision": info["revision"], "access_revoked": True},
    )
    queue = call(
        "admin", "GET", "/api/commercial/spaces/" + ids["space"] + "/service-cases?view=coordination"
    )
    assert queue["items"] == []
    blocked = post(call, "admin", url, sent, dict(action="confirm", request_revision=2, note="未提交"), 403)
    assert "请按交付清单核实回执" not in str(blocked)


def test_213_revoked_pause_invalidates_during_reply(service_basis, monkeypatch):
    from app.services import commercial_service_amendments as amendments

    call, ids, path, body, _ = service_basis
    row = call("editor", "POST", path, body)
    base = path + "/" + row["id"]
    url = base + "/coordination"
    sent = post(call, "editor", url, row, request(ids))

    # Isolate a change in effective approval with no new event or work record.
    def revoked(db, actor, opp, data):
        return {**data, "events": [dict(e, approval_invalid=True) for e in data["events"]]}

    monkeypatch.setattr(amendments, "authorised", revoked)
    assert call("admin", "GET", base)["coordination"]["state"] == "stale"
    post(call, "admin", url, sent, dict(action="confirm", request_revision=2, note="已变更"), 409)
