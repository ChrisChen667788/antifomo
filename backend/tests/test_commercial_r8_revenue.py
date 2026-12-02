from uuid import UUID, uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.main import app
from app.models.commercial_work_record import WorkRecord
from app.schemas.commercial_playbook import PlaybookSave
from app.schemas.commercial_r8_revenue import Agenda, Debrief
from app.services import (
    commercial_migration,
    commercial_playbook as plans,
    commercial_r8_revenue as service,
)
from app.services.commercial_identity import bootstrap_identity
from test_commercial_business import ctx, opportunity
from test_commercial_playbook import imported
from test_commercial_service_cases import service_basis
from test_r5_commercial_journey import team


def test_agenda_card_selection_and_revocation(ctx):
    db, _, (admin, sales, viewer, outsider), *_ = ctx
    oid = UUID(opportunity(ctx)[0]["id"])
    batch, item_id = imported(ctx, "formal-report.json")
    plan = plans.save(
        db,
        admin,
        oid,
        PlaybookSave(
            migration_item_id=item_id, expected_revision=0, idempotency_key="cards"
        ),
    )
    cmd = Agenda(
        role="sales",
        plan_id=plan["id"],
        cards=["visit_sequence"],
        expected_revision=0,
        idempotency_key="agenda",
    )
    for replacement in (
        {"cards": ["unknown"]},
        {"cards": ["visit_sequence", "visit_sequence"]},
        {"role": "sa"},
    ):
        with pytest.raises(HTTPException):
            service.create(db, sales, oid, "agenda", cmd.model_copy(update=replacement))
    row = service.create(db, sales, oid, "agenda", cmd)
    assert row["basis"]["source_id"] == str(item_id)
    assert service.create(db, sales, oid, "agenda", cmd)["id"] == row["id"]
    with pytest.raises(HTTPException):
        service.listing(db, outsider, oid, "agenda")
    with pytest.raises(HTTPException):
        service.create(db, viewer, oid, "agenda", cmd)
    result = Debrief(
        expected_revision=1,
        idempotency_key="result",
        topic="visit_sequence",
        disposition="investigate",
        note="核实预算和决策顺序",
        owner_id=sales.user_id,
        due_on="2030-01-11",
    )
    rid = UUID(row["id"])
    with pytest.raises(HTTPException):
        service.update(db, admin, oid, "agenda", rid, result)
    updated = service.update(db, sales, oid, "agenda", rid, result)
    assert service.update(db, sales, oid, "agenda", rid, result) == updated
    assert plans.assignments(db, sales, oid=oid)["items"][0]["due_at"].startswith(
        "2030-01-11T15:59"
    )
    assert len(service.listing(db, sales, oid, "agenda")["items"]) == 1
    record = db.get(WorkRecord, rid)
    assert service.archive_item(db, sales, record.space_id, record, row)["revision"] == 1
    commercial_migration.withdraw(db, admin, batch)
    with pytest.raises(HTTPException):
        service.archive_item(db, sales, record.space_id, record, row)
    assert service.listing(db, sales, oid, "agenda")["items"] == []
    assert plans.assignments(db, sales, oid=oid)["items"] == []


@pytest.fixture
def roles(service_basis, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        yield from signed_service_roles(service_basis, engine)
    finally:
        engine.dispose()


def signed_service_roles(service_basis, engine):
    call, ids, path, inp, source = service_basis
    password = str(uuid4())
    with Session(engine) as db:
        for name in ("service", "delivery"):
            user, _ = bootstrap_identity(
                db,
                username="r8." + name,
                password=password,
                persona=name,
                role="reviewer",
                space_id=UUID(ids["space"]),
                name="岗位" + name,
            )
            ids[name] = str(user.id)
    with TestClient(app) as client:
        headers = {}
        for name in ("service", "delivery"):
            token = client.post(
                "/api/commercial/auth/login",
                json={"username": "r8." + name, "password": password},
            )
            assert token.is_success
            headers[name] = {"Authorization": "Bearer " + token.json()["access_token"]}

        def request(actor, method, url, body=None, code=200):
            if actor not in headers:
                return call(actor, method, url, body, code)
            res = client.request(method, url, json=body, headers=headers[actor])
            assert res.status_code == code, res.text
            return res.json()

        yield request, ids, path, inp, source


def test_handoff_independent_return_amend_history(roles):
    call, _, path, inp, _ = roles
    url = path.replace("service-cases", "team-work/handoff")
    basis = {
        "delivery_id": inp["delivery_id"],
        "revision": inp["delivery_revision"],
        "purpose": inp["purpose"],
        "item_id": inp["item_id"],
    }
    cmd = dict(
        scope=basis,
        materials=["配置清单"],
        conditions=["接口待核"],
        expected_revision=0,
        idempotency_key="manifest",
    )
    call("admin", "POST", url, cmd, 403)
    frozen = call("editor", "POST", url, cmd)
    assert call("editor", "POST", url, cmd) == frozen
    call("external", "GET", url, code=403)
    target = url + "/" + frozen["id"]
    dec = dict(
        decision="return",
        note="需补测试样本",
        expected_revision=1,
        idempotency_key="return",
    )
    call("editor", "POST", target, dec, 403)
    returned = call("delivery", "POST", target, dec)
    assert returned["data"]["state"] == "returned"
    amend = dict(
        decision="resubmit",
        materials=["配置清单", "样本"],
        conditions=[],
        note="已补清",
        expected_revision=2,
        idempotency_key="fix",
    )
    call("editor", "POST", target, {**amend, "expected_revision": 1}, 409)
    updated = call("editor", "POST", target, amend)
    assert updated["revision"] == 3
    done = call(
        "delivery",
        "POST",
        target,
        {
            **dec,
            "decision": "accept",
            "expected_revision": 3,
            "idempotency_key": "accept",
        },
    )
    assert done["basis"]["digest"] == frozen["basis"]["digest"]
    assert [h["action"] for h in done["data"]["history"]] == [
        "submitted",
        "return",
        "resubmit",
        "accept",
    ]


def test_renewal_checks_pinned_two_owners(roles):
    call, ids, path, inp, _ = roles
    case = call("editor", "POST", path, inp)
    url = path.replace("service-cases", "team-work/renewal")
    cmd = dict(
        case_id=case["id"],
        case_revision=1,
        due_on="2030-01-15",
        sales_owner_id=ids["admin"],
        service_owner_id=ids["service"],
        expected_revision=0,
        idempotency_key="renew",
    )
    call("editor", "POST", url, cmd, 403)
    call("service", "POST", url, {**cmd, "sales_owner_id": ids["editor"]}, 422)
    call("admin", "POST", url, {**cmd, "case_revision": 2}, 409)
    row = call("service", "POST", url, cmd)
    assert [r["ready"] for r in row["basis"]["checks"]] == [False, False, False]
    target = url + "/" + row["id"]
    entry = dict(
        role="sales",
        state="done",
        result="已预约预算复核",
        expected_revision=1,
        idempotency_key="sales",
    )
    call("service", "POST", target, entry, 403)
    saved = call("admin", "POST", target, entry)
    assert call("admin", "POST", target, entry) == saved
    call(
        "admin",
        "POST",
        target,
        {**entry, "expected_revision": 2, "idempotency_key": "redo"},
        409,
    )
    closed = call(
        "service",
        "POST",
        target,
        {
            **entry,
            "role": "service",
            "expected_revision": 2,
            "idempotency_key": "service",
        },
    )
    assert [task["state"] for task in closed["data"]["tasks"].values()] == [
        "done",
        "done",
    ]
    assert call("service", "GET", url)["items"][0]["data"]["case_id"] == case["id"]
