"""Exercise the CRM protocol against a loopback HTTP ledger, independent of the team DB."""

import json
import os
import sqlite3
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.models.commercial_work_record import WorkRecordRevision
from app.services.commercial_service_sync import verified_lookup

from app.main import app
from test_commercial_service_cases import post, service_basis
from test_r5_commercial_journey import team


class Ledger:
    def __init__(self, filename):
        self.filename = filename
        with closing(sqlite3.connect(filename)) as db, db:
            db.executescript("""
                CREATE TABLE tickets (id TEXT PRIMARY KEY, revision INTEGER, status TEXT);
                CREATE TABLE requests (request TEXT PRIMARY KEY, receipt TEXT);
                INSERT INTO tickets VALUES ('test-ticket', 1, 'open');
            """)

    def invoke(self, action, payload):
        request = payload["request_id"]
        with closing(sqlite3.connect(self.filename)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT receipt FROM requests WHERE request=?", (request,)).fetchone()
            if previous:
                return json.loads(previous[0])
            if action == "lookup":
                return {}
            advanced = db.execute(
                "UPDATE tickets SET status=?, revision=revision+1 WHERE id=? AND revision=?",
                (payload["value"], payload["external_id"], payload["expected_revision"]),
            ).rowcount
            receipt = {
                key: payload[key] for key in ("request_id", "space_id", "external_id", "field", "value", "expected_revision")
            }
            if not advanced:
                current=db.execute("SELECT status,revision FROM tickets WHERE id=?", (payload["external_id"],)).fetchone()
                if current:
                    receipt.update(current_status=current[0],current_revision=str(current[1]))
            receipt.update(receipt_id="ledger-" + request * 5, status="applied" if advanced else "rejected")
            db.execute("INSERT INTO requests VALUES (?,?)", (request, json.dumps(receipt)))
            return receipt

    def externally_close(self):
        with closing(sqlite3.connect(self.filename)) as db, db:
            db.execute("UPDATE tickets SET status='closed',revision=revision+1")

    def state(self):
        with closing(sqlite3.connect(self.filename)) as db:
            status, revision = db.execute("SELECT status,revision FROM tickets").fetchone()
            return status, revision, db.execute("SELECT COUNT(*) FROM requests").fetchone()[0]


@contextmanager
def server(ledger, *, delay_first=False):
    calls = []
    release = Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            action = self.path.removeprefix("/")
            if action not in ("write", "lookup"):
                self.send_error(404)
                return
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            result = ledger.invoke(action, payload)
            calls.append((action, payload["request_id"]))
            if delay_first and action == "write" and len(calls) == 1:
                release.wait(8)  # TCP client times out after the transaction has committed.
            data = json.dumps(result).encode()
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                pass  # Client intentionally closed the timed-out connection.

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as httpd:
        worker = Thread(target=httpd.serve_forever, daemon=True)
        worker.start()
        try:
            yield httpd.server_port, calls
        finally:
            release.set()
            httpd.shutdown()
            worker.join()


class LoopbackAdapter:
    system="fixture"
    environment="loopback"
    conditional_update=True
    request_lookup=True
    def __init__(self, port, space):
        self.port = port
        self.space = space

    def allows(self, space, field):
        return space == self.space and field == "case_status"

    def request(self, action, payload):
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=0.5)) as connection:
            connection.request("POST", "/" + action, json.dumps(payload))
            reply = connection.getresponse()
            assert reply.status == 200
            return json.loads(reply.read())

    def write(self, **kwargs):
        return self.request("write", kwargs)

    def lookup(self, **kwargs):
        return self.request("lookup", kwargs)


def test_committed_timeout_restart_duplicate_receipt_and_external_edit(service_basis, monkeypatch, tmp_path):
    call, ids, base, create, _ = service_basis
    row = call("editor", "POST", base, create)
    case = base + "/" + row["id"]
    crm = case + "/crm"
    ledger = Ledger(tmp_path / "separate-crm.sqlite")
    fields = {
        "external_id": "test-ticket", "external_revision": "1",
        "remote_status": "open", "remote_impact": create["impact"],
    }
    row = post(call, "editor", crm, row, fields)
    row = post(call, "editor", case + "/events", row, {"action": "wait", "note": "等待核查接口"})

    def command(actor, action, row):
        return post(call, actor, crm, row, {"action": action, "note": "隔离对账"})

    send = {"action": "send", "note": "合成工单", "idempotency_key": "send-lost-reply"}
    with server(ledger, delay_first=True) as (port, first_calls):
        adapter = LoopbackAdapter(port, ids["space"])
        monkeypatch.setattr(app.state, "service_crm_adapter", adapter, raising=False)
        row = command("editor", "propose", row)
        approved = command("admin", "approve", row)
        row = post(call, "admin", crm, approved, send)
        request = row["data"]["crm"]["intent"]["request_id"]
        assert row["data"]["crm"]["intent"]["status"] == "unknown"
        assert ledger.state() == ("waiting", 2, 1)
        post(call, "admin", crm, approved, send)
        post(call, "admin", crm, row, {**send, "idempotency_key": "send-again"}, 409)
        assert first_calls == [("write", request)]

    # The old port is offline. Persist the unresolved original request across recovery.
    row = command("admin", "reconcile", row)
    assert row["data"]["crm"]["intent"]["status"] == "unknown"
    monkeypatch.delattr(app.state, "service_crm_adapter")
    post(call, "admin", crm, row, {"action": "reconcile", "note": "暂未接入"}, 409)
    assert call("admin", "GET", case)["data"]["crm"]["intent"]["request_id"] == request

    with server(ledger) as (port, recovered_calls):
        adapter = LoopbackAdapter(port, ids["space"])
        monkeypatch.setattr(app.state, "service_crm_adapter", adapter, raising=False)
        # A connector could return a receipt from another external record. Keep it pending.
        real_lookup = adapter.lookup
        monkeypatch.setattr(adapter, "lookup", lambda **args: {**real_lookup(**args), "external_id": "wrong"})
        row = command("admin", "reconcile", row)
        assert row["data"]["crm"]["intent"]["status"] == "unknown"
        monkeypatch.setattr(adapter, "lookup", real_lookup)
        reconciled = command("admin", "reconcile", row)
        intent = reconciled["data"]["crm"]["intent"]
        assert (intent["request_id"], intent["status"], intent["settled_via"]) == (request, "applied", "lookup")
        assert intent["receipt_id"] == "ledger-" + request * 5
        assert recovered_calls == [("lookup", request), ("lookup", request)]
        assert ledger.state() == ("waiting", 2, 1)

        # Another writer advances the remote revision between approval and dispatch.
        fields.update(external_revision="2", remote_status="waiting")
        row = post(call, "editor", crm, reconciled, fields)
        row = post(call, "editor", case + "/events", row, {"action": "resume", "note": "继续处理"})
        row = command("editor", "propose", row)
        row = command("admin", "approve", row)
        ledger.externally_close()
        row = command("admin", "send", row)
        conflict = row["data"]["crm"]["intent"]
        assert conflict["status"] == "rejected" and conflict["request_id"] != request
        assert ledger.state() == ("closed", 3, 2)
        row = post(call, "editor", crm, row, {**fields, "external_revision": "3", "remote_status": "closed"})
        assert row["data"]["crm"]["conflict"] and row["data"]["state"] != "closed"
        post(call, "editor", crm, row, {"action": "propose", "note": "双方均有变更"}, 409)

        # Repeating the first request at the remote endpoint also returns the stored receipt.
        duplicate = adapter.write(
            request_id=request, space_id=ids["space"], external_id=fields["external_id"],
            field="case_status", value="waiting", expected_revision="1",
        )
        assert duplicate["receipt_id"] == intent["receipt_id"] and ledger.state() == ("closed", 3, 2)
        summary = {
            "environment": "local synthetic team API; independent loopback HTTP with separate SQLite ledger",
            "remote_product_or_tenant": None,
            "writes_before_recovery": len(first_calls),
            "local_status_after_timeout": "unknown",
            "local_duplicate_and_new_send_remote_writes": len(first_calls)-1,
            "new_listener_same_ledger": True, "original_request_lookups_after_restart": 2,
            "full_receipt_identifier_characters": len(intent["receipt_id"]),
            "mismatched_record_receipt_status": "unknown", "settled_via": intent["settled_via"],
            "stale_external_revision_result": conflict["status"], "external_status_retained": ledger.state()[0],
            "unique_receipts": ledger.state()[2], "replayed_remote_request_new_receipts": 0,
            "manual_conflict_after_new_snapshot": row["data"]["crm"]["conflict"],
            "live_customer_records": 0,
        }
        if output := os.environ.get("R6_CRM_TEST_RECEIPT"):
            Path(output).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")


@pytest.mark.parametrize("legacy", [False, True], ids=["immediate-write", "legacy-truncated-receipt"])
def test_independently_verify_fast_success(service_basis, monkeypatch, tmp_path, legacy):
    call, ids, base, create, _ = service_basis
    row = call("editor", "POST", base, create)
    case = base + "/" + row["id"]
    crm = case + "/crm"
    ledger = Ledger(tmp_path / "fast-crm.sqlite")
    row = post(call, "editor", crm, row, {
        "external_id": "test-ticket", "external_revision": "1",
        "remote_status": "open", "remote_impact": create["impact"],
    })
    with server(ledger) as (port, calls):
        adapter = LoopbackAdapter(port, ids["space"])
        monkeypatch.setattr(app.state, "service_crm_adapter", adapter, raising=False)
        for actor, action in [("editor", "propose"), ("admin", "approve")]:
            row = post(call, actor, crm, row, {"action": action, "note": "快速成功，无超时"})

        def historical_writer(db, *_):
            # Reproduce the old serialized format at INSERT without mutating append-only history.
            for revision in db.new:
                if not isinstance(revision, WorkRecordRevision) or str(revision.record_id) != row["id"]:
                    continue
                crm_state = revision.data.get("crm", {})
                old = dict(crm_state.get("intent") or {})
                if old.get("status") != "applied":
                    continue
                old.pop("receipt_id_complete", None)
                old["receipt_id"] = old["receipt_id"][:240]
                revision.data = {**revision.data, "crm": {**crm_state, "intent": old}}

        if legacy:
            event.listen(Session, "before_flush", historical_writer)
        try:
            row = post(call, "admin", crm, row, {"action": "send", "note": "快速成功，无超时"})
        finally:
            if legacy:
                event.remove(Session, "before_flush", historical_writer)
        row = call("admin", "GET", case)
        write = row["data"]["crm"]["intent"]
        request = write["request_id"]
        full_id = "ledger-" + request * 5
        assert write["status"] == "applied" and write["settled_via"] == "write"
        assert not verified_lookup(row["data"]["crm"])
        original = row["data"]["crm"]["intent"]["receipt_id"]
        real_lookup = adapter.lookup

        def offline(**payload):
            raise TimeoutError()

        variants = [
            offline,
            lambda **p: {**real_lookup(**p), "status": "rejected"},
            lambda **p: {**real_lookup(**p), "external_id": "wrong-ticket"},
            lambda **p: {**real_lookup(**p), "request_id": "wrong-original-request"},
            lambda **p: {**real_lookup(**p), "receipt_id": "different-receipt"},
        ]
        for failure in variants:
            monkeypatch.setattr(adapter, "lookup", failure)
            row = post(call, "admin", crm, row, {"action": "reconcile", "note": "独立查账"})
            state = row["data"]["crm"]
            intent = state["intent"]
            assert state["synced"] and not verified_lookup(state)
            assert (intent["status"], intent["receipt_id"], intent["settled_via"]) == ("applied", original, "write")
            assert intent["last_lookup"]["status"] == "unverified"
        monkeypatch.setattr(adapter, "lookup", real_lookup)
        previous = row
        lookup = {"action": "reconcile", "note": "原号复核", "idempotency_key": "same-confirmation"}
        row = post(call, "admin", crm, previous, lookup)
        state = row["data"]["crm"]
        assert verified_lookup(state)
        assert state["intent"]["receipt_id"] == full_id
        assert state["intent"]["receipt_id_complete"] and state["intent"]["last_lookup"]["status"] == "matched"
        reads = len(calls)
        repeated = post(call, "admin", crm, previous, lookup)
        assert repeated["data"]["crm"] == state and len(calls) == reads
        assert [op for op, _ in calls].count("write") == 1 and all(k == request for _, k in calls)

        monkeypatch.setattr(adapter, "lookup", offline)
        row = post(call, "admin", crm, row, {"action": "reconcile", "note": "再次确认"})
        assert row["data"]["crm"]["intent"]["receipt_id"] == full_id
        assert row["data"]["crm"]["intent"]["settled_via"] == "lookup"
        assert not verified_lookup(row["data"]["crm"])
        monkeypatch.setattr(adapter, "lookup", real_lookup)
        # A later read-only import supersedes the snapshot used for the write.
        row = post(call, "editor", crm, row, {
            "external_id": "test-ticket", "external_revision": "2",
            "remote_status": "closed", "remote_impact": create["impact"],
        })
        row = post(call, "admin", crm, row, {"action": "reconcile", "note": "复核历史回执"})
        assert not row["data"]["crm"]["synced"] and not verified_lookup(row["data"]["crm"])
        assert [op for op, _ in calls].count("write") == 1 and ledger.state() == ("open", 2, 1)
        if output := os.environ.get("R6_CRM_TEST_RECEIPT"):
            filepath = Path(output)
            data = json.loads(filepath.read_text()) if filepath.exists() else {}
            data["legacy_truncated_then_lookup" if legacy else "immediate_success_then_lookup"] = {
                "initial_receipt_length": len(original), "verified_receipt_length": len(full_id),
                "failed_lookup_variants_preserving_write": len(variants), "main_request_remote_write_count": 1,
                "idempotent_lookup_retry_additional_reads": 0, "stale_import_promoted": False,
            }
            filepath.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
