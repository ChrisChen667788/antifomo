"""Organisation isolation, statement matching, offline CRM and time economics."""

import sqlite3
from copy import deepcopy
from uuid import uuid4

import pytest
from app.services import commercial_v5_assurance as audit
from app.services import commercial_v5_exchange as exchange
from app.services.commercial_portfolio_metrics import CATEGORIES, paired
from test_commercial_portfolio import Portfolio, when
from test_commercial_v5_org import lab  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_promises import office  # noqa: F401


def test_other_company_and_payment_controls(lab):  # noqa: F811
    h = Portfolio(lab)
    h.verify()
    original = {"currency": "SGD", "phase": 1, "amount": 300000, "receipt": "A1"}
    reverse = {
        "currency": "SGD",
        "phase": 1,
        "amount": 100000,
        "receipt": "A2",
        "reverse": "A1",
    }
    for row in (original, reverse):
        h.send("receipt", **row)
    assert h.latest["contracts"]["A"]["balances"][0] == 100000
    lab.send("init", org_id=lab.b, name="South")
    h.read("finance", 403)
    limited = h.read("editor")
    c = limited["contracts"]["A"]
    assert not c["receipts"] and not c["balances"] and "schedule" not in c
    assert {"cost", "reconcile", "receipt"}.isdisjoint(limited["actions"])
    body = {
        "organization": lab.b,
        "action": "receipt",
        "contract": "A",
        "expected_revision": h.latest["revision"],
        "idempotency_key": uuid4().hex,
        "fields": original,
        "basis": h.latest["basis"],
    }
    response = lab.request("admin", "POST", h.url, body)
    assert response.status_code == 403 and "portfolio_not_linked" in response.text
    payment = dict(
        **original, bank_reference="bank-1", booked=when(-4), evidence="c" * 64
    )
    refund = dict(
        **reverse, bank_reference="bank-2", booked=when(-3), evidence="c" * 64
    )
    h.send("reconcile", status=403, **payment)
    h.send("reconcile", "editor", status=403, **payment)
    lab.w["grant"]("editor", "finance")
    h.send("reconcile", "editor", status=409, **refund)
    for changes in (
        {"amount": 300001},
        {"phase": 2},
        {"currency": "USD"},
        {"booked": when(3)},
    ):
        h.send("reconcile", "editor", status=409, **{**payment, **changes})
    h.send("reconcile", "editor", **payment)
    for changes in ({"bank_reference": "bank-1"}, {"booked": when(-5)}):
        h.send("reconcile", "editor", status=409, **{**refund, **changes})
    h.send("reconcile", "editor", **refund)
    c = h.latest["contracts"]["A"]
    assert c["balances"][0] == 100000
    assert {r["bank"]["bank_reference"] for r in c["receipts"].values()} == {
        "bank-1",
        "bank-2",
    }
    lab.w["grant"]("editor", "finance", "revoke")
    assert "bank-1" not in str(h.read("editor"))


def test_no_expired_exchange_mappings():
    org = {
        "mappings": {"m": {"until": when(-2), "project": "a", "reference": "r"}},
        "outbox": {"job": {"mapping": "m"}},
        "receipts": {"job": {"receipt": "r"}},
    }
    assert not any(exchange.view(None, None, org, {"a": "r"}).values())


def test_scoped_crm_snapshot(tmp_path):
    path = tmp_path / "test.db"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE crm_deal(ticket, department_id, stage_id, currency_id, amount);
        CREATE TABLE crm_stage(id, department_id, name);
        CREATE TABLE crm_currency(id, name);
        INSERT INTO crm_stage VALUES(1,1,'Review');
        INSERT INTO crm_currency VALUES(1,'SGD');
        INSERT INTO crm_deal VALUES('T1',1,1,1,154.10),('T2',2,1,1,154.10);
    """)
    db.close()
    before = path.read_bytes()
    org, instance = uuid4(), uuid4()
    plan = audit.CRM(
        organization=org,
        instance=instance,
        department_id=1,
        stages={"Review": "proposal"},
        deals=[
            {
                "project": uuid4(),
                "external": t,
                "until": when(2),
                "expected": {
                    "stage": "proposal",
                    "amount": "154.10",
                    "currency": "SGD",
                },
            }
            for t in ("T1", "T2")
        ],
    )
    result = audit.compare_crm(path, plan, org, instance)
    assert result["matched"] == 1 and result["issues"] == [
        {"row": 2, "fields": ["missing_or_out_of_scope"]}
    ]
    assert path.read_bytes() == before
    with pytest.raises(ValueError, match="scope"):
        audit.compare_crm(path, plan, uuid4(), instance)
    path.with_name(path.name + "-wal").touch()
    with pytest.raises(ValueError, match="detached"):
        audit.compare_crm(path, plan, org, instance)


def sample(org, key, role):
    def run(sec):
        return {
            "origin": "instrumented",
            "configuration": "one",
            "rating": 5,
            "outcome": "independent",
            "segments": [
                {
                    "start": "2026-06-01T00:00:00+00:00",
                    "end": f"2026-06-01T00:00:{sec:02d}+00:00",
                    "stage": "active",
                }
            ],
        }

    p = {
        "reference": key,
        "metric": "Time",
        "period": "June",
        "direction": "lower",
        "unit": "seconds",
        "population": "synthetic",
        "denominator": "all",
        "exclude": "none",
        "target": 80,
        "min_tasks": 3,
        "by": "owner",
        "approved": "reviewer",
        "tasks": {
            key + str(i): {
                "role": role,
                "difficulty": "basic",
                "entry": "new",
                "runs": {"native": run(50), "local": run(20)},
            }
            for i in range(3)
        },
        "costs": {
            k: {
                "category": k,
                "equipment": key + "-" + k,
                "amount": 30,
                "currency": "SGD",
                "split": {"native": 10, "local": 20, "memory": 0},
            }
            for k in CATEGORIES
        },
    }
    p["published"] = {"result": paired(p), "by": "reviewer"}
    return audit.FrozenBook(organization=org, project=uuid4(), protocol=p)


def test_verified_scope_and_synthetic_economics():
    org = uuid4()
    study = audit.OrganizationStudy(
        currency="SGD",
        rate_card="sim",
        hourly_minor={"sales": 3600, "sa": 7200},
        books=[sample(org, "a", "sales"), sample(org, "b", "sa")],
    )
    result = audit.organization_roi(study, org)
    assert result["currency"] == "SGD" and result["seconds_saved"] == 180
    assert result["modelled_roi_percent"] == "125.00" and result["cash_roi"] is None
    assert not result["automatic_rollout"]
    with pytest.raises(ValueError, match="scope"):
        audit.organization_roi(study, uuid4())
    study.books[1].protocol["published"]["result"]["tasks"] = 9
    with pytest.raises(ValueError, match="drift"):
        audit.organization_roi(study, org)
    study.books[1].protocol = deepcopy(study.books[0].protocol)
    with pytest.raises(ValueError, match="duplicate_task"):
        audit.organization_roi(study, org)
