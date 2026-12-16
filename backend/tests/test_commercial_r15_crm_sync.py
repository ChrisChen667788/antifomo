"""A synthetic HTTP CRM on isolated loopback, with a separate SQLite ledger."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
from threading import Barrier

import pytest
from app.main import app
from app.services.commercial_service_sync import eligible, verified_lookup
from test_commercial_crm_loopback import Ledger, LoopbackAdapter, server
from test_commercial_service_cases import post, service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401


@pytest.fixture
def trial(service_basis, tmp_path):
    call, ids, base, create, _ = service_basis
    row = call("editor", "POST", base, create)
    case = base + "/" + row["id"]
    url = case + "/crm"
    ledger = Ledger(tmp_path / "independent.sqlite")
    with closing(sqlite3.connect(ledger.filename)) as db, db:
        db.execute("UPDATE tickets SET revision=8 WHERE id='test-ticket'")
    row = post(
        call,
        "editor",
        url,
        row,
        {
            "external_id": "test-ticket",
            "external_revision": "8",
            "remote_status": "open",
            "remote_impact": create["impact"],
        },
    )
    row = post(call, "editor", case + "/events", row, {"action": "wait", "note": "等待用户"})
    row = post(call, "editor", case + "/events", row, {"action": "note", "note": "核实责任"})
    assert row["revision"] == 4
    return call, ids, case, url, row, ledger


def approve(trial):
    call, _, _, url, row, _ = trial
    row = post(
        call,
        "editor",
        url,
        row,
        {"action": "propose", "note": "仅工单状态", "entry_seconds": 100, "effort_seconds": 10},
    )
    return post(call, "admin", url, row, {"action": "approve", "note": "独立复核", "effort_seconds": 20})


def test_original_number_duplicate_concurrency_and_manual_time(trial, monkeypatch):
    call, ids, case, url, _, ledger = trial
    with server(ledger) as (port, requests):
        adapter = LoopbackAdapter(port, ids["space"])
        monkeypatch.setattr(app.state, "service_crm_adapter", adapter, raising=False)
        approved = approve(trial)
        barrier = Barrier(2)

        def send(_):
            barrier.wait(timeout=10)
            return post(
                call,
                "admin",
                url,
                approved,
                {
                    "action": "send",
                    "idempotency_key": "same-dispatch",
                    "note": "沙箱发送",
                    "effort_seconds": 5,
                },
            )

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(send, range(2)))
        row = call("admin", "GET", case)
        assert not verified_lookup(row["data"]["crm"])
        assert ledger.state() == ("waiting", 9, 1) and len(requests) == 1
        lookup = {
            "action": "reconcile",
            "note": "独立核实",
            "effort_seconds": 35,
            "correction_seconds": 40,
            "idempotency_key": "lookup",
        }
        first = post(call, "admin", url, row, lookup)
        second = post(call, "admin", url, row, lookup)
        assert verified_lookup(first["data"]["crm"]) and first["revision"] == second["revision"]
        assert first["data"]["crm"]["intent"]["costs"]["net_seconds"] == -10
        assert len(requests) == 2 and requests[0][1] == requests[1][1]
        assert ledger.state() == ("waiting", 9, 1)


def test_no_unsupported_self_approval_revoked_or_conflicting_writes(trial, monkeypatch):
    call, ids, _, url, row, ledger = trial
    with server(ledger) as (port, requests):
        adapter = LoopbackAdapter(port, ids["space"])
        monkeypatch.setattr(app.state, "service_crm_adapter", adapter, raising=False)
        from test_commercial_r15_crm_match import Reader

        reader = Reader(ids["space"])
        assert eligible(adapter, ids["space"], reader)
        reader.system = "wrong-system"
        assert not eligible(adapter, ids["space"], reader)
        adapter.request_lookup = False
        assert not eligible(adapter, ids["space"])
        post(call, "editor", url, row, {"action": "propose", "note": "未授权"}, 409)
        adapter.request_lookup = True
        adapter.conditional_update = False
        assert not eligible(adapter, ids["space"])
        adapter.conditional_update = True
        proposal = post(call, "admin", url, row, {"action": "propose", "note": "自审检查"})
        post(call, "admin", url, proposal, {"action": "approve", "note": "禁止自批"}, 409)
        row = post(call, "admin", url, proposal, {"action": "cancel", "note": "重新发起"})
        proposal = post(call, "editor", url, row, {"action": "propose", "note": "提交"})
        approved = post(call, "admin", url, proposal, {"action": "approve", "note": "批准"})
        adapter.space = "revoked"
        post(call, "admin", url, approved, {"action": "send", "note": "撤权"}, 409)
        assert requests == [] and ledger.state() == ("open", 8, 0)
        adapter.space = ids["space"]
        ledger.externally_close()
        row = post(call, "admin", url, approved, {"action": "send", "note": "比较版本"})
        crm = row["data"]["crm"]
        assert crm["intent"]["status"] == "rejected" and not verified_lookup(crm)
        assert crm["intent"]["remote_conflict"] == {"current_status": "closed", "current_revision": "9"}
        assert ledger.state() == ("closed", 9, 1)
        post(call, "editor", url, row, {"action": "propose", "note": "旧版不能重提"}, 409)


def test_committed_timeout_restarted_lookup_rejects_missing_identifier(trial, monkeypatch):
    call, ids, _, url, _, ledger = trial
    with server(ledger, delay_first=True) as (port, requests):
        monkeypatch.setattr(
            app.state, "service_crm_adapter", LoopbackAdapter(port, ids["space"]), raising=False
        )
        row = post(call, "admin", url, approve(trial), {"action": "send", "note": "超时"})
        assert ledger.state() == ("waiting", 9, 1) and len(requests) == 1
    with server(ledger) as (port, lookups):
        adapter = LoopbackAdapter(port, ids["space"])
        monkeypatch.setattr(app.state, "service_crm_adapter", adapter)
        original = adapter.lookup

        def short(**payload):
            receipt = original(**payload)
            receipt.pop("external_id")
            return receipt

        adapter.lookup = short
        row = post(call, "admin", url, row, {"action": "reconcile", "note": "缺少对象"})
        assert row["data"]["crm"]["intent"]["status"] == "unknown" and not verified_lookup(
            row["data"]["crm"]
        )
        adapter.lookup = original
        row = post(call, "admin", url, row, {"action": "reconcile", "note": "完整回执"})
        assert verified_lookup(row["data"]["crm"])
        assert lookups == [("lookup", requests[0][1])] * 2 and ledger.state() == ("waiting", 9, 1)


def test_revoke_between_reservation_and_dispatch(trial, monkeypatch):
    call, ids, _, url, _, ledger = trial
    with server(ledger) as (port, requests):
        adapter = LoopbackAdapter(port, ids["space"])
        monkeypatch.setattr(app.state, "service_crm_adapter", adapter, raising=False)
        approved = approve(trial)
        checks = iter([True, False])
        adapter.allows = lambda *_: next(checks, False)
        row = post(call, "admin", url, approved, {"action": "send", "note": "派发后撤权"})
        assert (
            requests == [] and ledger.state() == ("open", 8, 0) and not verified_lookup(row["data"]["crm"])
        )
