"""R20 pooled presales. Synthetic identities with separate bearer sessions."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from app.main import app
from app.models.commercial_business import CommercialAccount, CommercialOpportunity
from app.models.commercial_identity import CommercialCredential
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_pursuit as pursuit
from app.services.commercial_identity import bootstrap_identity
from fastapi.testclient import TestClient
from r19_sales_fixture import FEEDBACK, scenario, when
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session
from test_commercial_r7_radar import capture, ok, restrict, source
from test_r5_commercial_journey import team  # noqa: F401


@pytest.fixture
def group(team, tmp_path):  # noqa: F811
    req, ids = team
    db_engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        password = str(uuid4())
        with Session(db_engine) as db:
            for name, persona, role in (
                ("peer", "sa", "reviewer"),
                ("engineer", "delivery", "editor"),
                ("reader", "sa", "viewer"),
            ):
                user, _ = bootstrap_identity(
                    db,
                    username="r20." + name,
                    password=password,
                    name=name,
                    space_id=UUID(ids["space"]),
                    persona=persona,
                    role=role,
                )
                ids[name] = str(user.id)
        with TestClient(app) as client:
            auth = {}
            for person in ("peer", "engineer", "reader"):
                result = ok(
                    client.post(
                        "/api/commercial/auth/login",
                        json={"username": "r20." + person, "password": password},
                    )
                )
                auth[person] = {"Authorization": "Bearer " + result["access_token"]}

            def request(actor, method, url, body=None):
                if actor not in auth:
                    return req(actor, method, url, body)
                return client.request(method, url, json=body, headers=auth[actor])

            w = scenario((request, ids))
            w["facts"]()
            w["pool"] = {k: v for k, v in w["slot"].items() if k != "assignee"}
            w["queue"] = f"/api/commercial/spaces/{ids['space']}/pursuit-requests"
            w["db"] = db_engine
            yield w
    finally:
        db_engine.dispose()


def test_duty_authority_claim_retry_and_launch(group):
    w = group
    send, ids, req = w["send"], w["ids"], w["req"]
    send("pool", **w["slot"], expected=422)
    for uid in ("reader", "engineer"):
        send("request", **dict(w["slot"], assignee=ids[uid]), expected=422)
    first = send("pool", **w["pool"])
    assert not first["slot"]["assignee"]
    assert not first["duty"]["eligible"]
    assert ok(req("admin", "GET", w["queue"]))["items"][0]["kind"] == "mine"
    for a in ("external", "reader"):
        assert req(a, "GET", w["queue"]).status_code == 403
    assert ok(req("engineer", "GET", w["queue"]))["items"] == []
    queue = req("peer", "GET", w["queue"])
    assert "no-store" in queue.headers["Cache-Control"]
    row = ok(queue)["items"][0]
    assert row["kind"] == "pool" and row["opportunity_id"] == w["deal"]["id"]
    assert "deliverable" not in row and "basis" not in row
    for a in ("admin", "engineer"):
        send("accept", a, reason="代为接单", expected=403)
    send("return", "peer", reason="代全组退回", expected=403)
    send("withdraw", "editor", reason="代全组撤回", expected=403)
    args = {
        "reason": "接手核查",
        "expected_revision": first["revision"],
        "idempotency_key": "pickup",
    }
    accepted = send("accept", "peer", **args)
    assert accepted["slot"]["assignee"] == ids["peer"]
    assert accepted["slot"]["pooled"]
    assert send("accept", "peer", **args)["revision"] == accepted["revision"]
    assert ok(req("editor", "GET", w["queue"]))["items"] == []
    send(
        "accept",
        "editor",
        reason="另一人",
        expected=409,
        expected_revision=first["revision"],
    )
    plan = send("launch", **w["plan"])
    assert plan["plan"]["actions"][1]["owner_id"] == ids["peer"]
    send("release", "peer", reason="已建单不能转出", expected=409)


def test_duty_named_release_and_history(group):
    w = group
    send, ids, req = w["send"], w["ids"], w["req"]
    sent = send("request", **w["slot"])
    assert ok(req("editor", "GET", w["queue"]))["items"][0]["kind"] == "named"
    assert not ok(req("peer", "GET", w["queue"]))["items"]
    send("accept", "peer", reason="不能越过点名", expected=403)
    send("release", "peer", reason="越权转池", expected=403)
    open_slot = send("release", reason="原同事出差")
    assert not open_slot["slot"]["assignee"]
    for key in ("start", "end", "basis", "requester", "deliverable"):
        assert sent["slot"][key] == open_slot["slot"][key]
    send("accept", "peer", reason="我来接手")
    send("release", reason="不得代替已接单人", expected=409)
    send("release", "peer", reason="临时请假")
    send("accept", "editor", reason="结束出差")
    updated = send("withdraw", reason="客户改期")
    assert updated["slot"]["state"] == "withdraw"
    assert [r["action"] for r in updated["duty"]["recent"]] == [
        "request",
        "release",
        "accept",
        "release",
        "accept",
        "withdraw",
    ]
    assert updated["duty"]["recent"][1]["previous"] == ids["editor"]
    assert not ok(req("editor", "GET", w["queue"]))["items"]
    assert send("pool", **w["pool"])["slot"]["state"] == "request"


def test_duty_stale_and_inaccessible_sources(group):
    w = group
    send, req = w["send"], w["req"]
    send("pool", **w["pool"])
    send("fact", meeting_id=w["second"], quote=FEEDBACK, topic="metric")
    assert ok(req("peer", "GET", w["queue"]))["items"] == []
    assert ok(req("admin", "GET", w["queue"]))["items"][0]["stale"]
    send("accept", "peer", reason="版本变化", expected=409)
    send("withdraw", reason="重新核对")
    send("pool", **w["pool"])
    assert ok(req("peer", "GET", w["queue"]))["items"]
    restrict(req, w["tender"])
    assert ok(req("peer", "GET", w["queue"])) == {"items": [], "more": False}
    assert req("peer", "GET", w["url"]).status_code in (403, 404)


def test_duty_expiry_and_persona_revocation(group, monkeypatch):
    w = group
    send, req = w["send"], w["req"]
    send("pool", **w["pool"])

    class Future(datetime):
        @classmethod
        def now(cls, tz=UTC):
            return datetime.now(tz) + timedelta(hours=4)

    monkeypatch.setattr(pursuit, "datetime", Future)
    assert ok(req("editor", "GET", w["queue"]))["items"] == []
    assert ok(req("admin", "GET", w["queue"]))["items"][0]["expired"]
    send("accept", "editor", reason="预约时间已过", expected=409)
    send("pool", **dict(w["pool"], start=when(360)))
    send("accept", "peer", reason="已改期确认")
    with w["db"].begin() as db:
        db.execute(
            update(CommercialCredential)
            .where(CommercialCredential.user_id == UUID(w["ids"]["peer"]))
            .values(persona="product")
        )
    send("launch", **dict(w["plan"], due_at=when(510)), expected=409)


def test_duty_simultaneous_pickup(group):
    w = group
    initial = w["send"]("pool", **w["pool"])
    sync = Barrier(2)

    def claim(actor):
        payload = {
            "action": "accept",
            "expected_revision": initial["revision"],
            "signal_revision": initial["signal_revision"],
            "reason": "认领协作",
            "idempotency_key": str(uuid4()),
        }
        sync.wait(timeout=10)
        return actor, w["req"](actor, "POST", w["url"], payload).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = dict(pool.map(claim, ("peer", "editor")))
    assert sorted(codes.values()) == [200, 409]
    current = w["read"]()
    assert current["revision"] == initial["revision"] + 1
    assert (
        current["slot"]["assignee"]
        == w["ids"][next(k for k in codes if codes[k] == 200)]
    )


def test_owner_only_signal_blocks_dispatch_and_release(group):
    w = group
    send, req = w["send"], w["req"]
    named = send("request", **w["slot"])
    restrict(req, w["tender"])
    duty = w["read"]()["duty"]
    assert not duty["available"] and not duty["can_release"]
    assert duty["assigned_unavailable"]
    assert ok(req("admin", "GET", w["queue"]))["items"][0]["stale"]
    send("release", reason="试转池", expected=409)
    assert w["read"]()["revision"] == named["revision"]
    send("withdraw", reason="暂停联访")
    send("request", **w["slot"], expected=409)
    send("pool", **w["pool"], expected=409)


def test_account_only_signal_rechecked_even_after_claim(group):
    w = group
    send, req = w["send"], w["req"]
    extra = source((req, w["ids"]), "company")
    signal = capture(req, extra, "采购人动态", "account", "示例单位更新验收负责人。")
    with w["db"].begin() as db:
        db.execute(
            update(CommercialAccount)
            .where(CommercialAccount.id == UUID(w["deal"]["account_id"]))
            .values(signal_ids=[w["notice"]["id"], signal["id"]])
        )
    send("pool", **w["pool"])
    accepted = send("accept", "peer", reason="接手联访")
    restrict(req, extra)
    assert req("peer", "GET", w["url"]).status_code in (403, 404)
    send("launch", **w["plan"], expected=409)
    current = w["read"]()
    assert not current["plan"] and current["revision"] == accepted["revision"]
    send("withdraw", reason="停止合作")
    send("pool", **w["pool"], expected=409)


def test_visible_sa_cannot_claim_if_requester_lost_project_read_access(group):
    w = group
    send, req = w["send"], w["req"]
    # The source owner remains a reader after restriction. The requester does not.
    with w["db"].begin() as db:
        db.execute(
            update(CommercialCredential)
            .where(CommercialCredential.user_id == UUID(w["ids"]["admin"]))
            .values(persona="sa")
        )
    send("pool", "editor", **w["pool"])
    restrict(req, w["tender"])
    assert ok(req("admin", "GET", w["queue"])) == {"items": [], "more": False}
    send("accept", reason="不能代申请人恢复权限", expected=409)


def test_visible_paging_prioritizes_live_work_before_old_requests(group):
    w = group
    live = w["send"]("pool", **w["pool"])
    sid, uid = UUID(w["ids"]["space"]), UUID(w["ids"]["admin"])
    with Session(w["db"]) as db:
        for i in range(21):
            account_id, oid, rid = uuid4(), uuid4(), uuid4()
            key = str(oid)
            db.add(
                CommercialAccount(
                    id=account_id,
                    space_id=sid,
                    owner_id=uid,
                    name="历史单位",
                    idempotency_key=key,
                    request_digest=key,
                )
            )
            db.flush()
            db.add(
                CommercialOpportunity(
                    id=oid,
                    title=f"旧联访{i}",
                    space_id=sid,
                    account_id=account_id,
                    signal_id=UUID(w["notice"]["id"]),
                    owner_id=uid,
                    idempotency_key=key,
                    next_action="核对会议记录",
                    deadline=datetime.now(UTC),
                    request_digest=key,
                )
            )
            db.flush()
            db.add(
                WorkRecord(
                    id=rid,
                    space_id=sid,
                    opportunity_id=oid,
                    kind=pursuit.KIND,
                    object_key=key,
                    revision=1,
                )
            )
            db.flush()
            slot = dict(live["slot"], start=when(-200 + i), end=when(-140 + i))
            db.add(
                WorkRecordRevision(
                    record_id=rid,
                    actor_id=uid,
                    revision=1,
                    request_key=key,
                    request_digest=key,
                    data={"slot": slot, "facts": slot["basis"]},
                )
            )
        db.commit()
    req, url = w["req"], w["queue"]
    assert req("admin", "GET", url + "?page=0").status_code == 422
    first = ok(req("admin", "GET", url))
    assert len(first["items"]) == 20 and first["more"]
    assert first["items"][0]["opportunity_id"] == w["deal"]["id"]
    second = ok(req("admin", "GET", url + "?page=2"))
    assert [r["title"] for r in second["items"]] == ["旧联访19", "旧联访20"]
    assert not second["more"]
    assert not ok(req("peer", "GET", url))["more"]


def test_repeat_owner_revalidated_before_return(group, monkeypatch):
    from fastapi import HTTPException

    w = group
    w["send"]("pool", **w["pool"])
    original = pursuit.business._owner
    calls = []

    def revoked_after_read(db, actor, sid, uid):
        calls.append(uid)
        if len(calls) == 2:
            raise HTTPException(422, "requester left")
        return original(db, actor, sid, uid)

    monkeypatch.setattr(pursuit.business, "_owner", revoked_after_read)
    result = w["req"]("peer", "GET", w["queue"])
    assert len(calls) == 2 and result.status_code == 409
    assert w["deal"]["id"] not in result.text and w["deal"]["title"] not in result.text


def test_inbox_basis_falls_back_for_incomplete_project_join(group, monkeypatch):
    w = group
    w["send"]("pool", **w["pool"])
    from app.services.commercial_list_scope import ListScope

    fallback = pursuit.shared_sources
    seen = []

    def check(db, opp):
        seen.append(opp.id)
        return fallback(db, opp)

    # No edition join. Both live source checks still run through _require_signal.
    monkeypatch.setattr(ListScope, "preload", lambda self, ids: None)
    monkeypatch.setattr(pursuit, "shared_sources", check)
    rows = ok(w["req"]("peer", "GET", w["queue"]))["items"]
    assert len(seen) == len(rows) == 1 and not rows[0]["stale"]
