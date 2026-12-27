"""Exercise opt-in live migration with an actual SQLite restore, never a client flag."""

import sqlite3
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.core.config import get_settings
from app.models.commercial_work_record import WorkRecordRevision
from sqlalchemy import select
from test_commercial_r12_bid import signed, workflow  # noqa: F401
from test_commercial_reference_inventory import request
from test_r5_commercial_journey import team  # noqa: F401
from test_r12_radar import db_factory
from test_r21_channels import ok


@pytest.fixture
def control(workflow, monkeypatch, tmp_path):  # noqa: F811
    w = workflow
    monkeypatch.setattr(get_settings(), "commercial_reference_rehearsal", True)
    monkeypatch.setattr(
        get_settings(), "commercial_reference_backup_dir", str(tmp_path)
    )
    base = w["url"].split("/response-book/")[0]
    d = SimpleNamespace(url=base + "/bidroom", req=w["req"])
    url = base + "/reference-control"

    def run(action=None, rev=0, actor="admin", key=None):
        if not action:
            return w["req"](actor, "GET", url)
        return w["req"](
            actor,
            "POST",
            url,
            {
                "action": action,
                "expected_revision": rev,
                "idempotency_key": key or str(uuid4()),
            },
        )

    def prepare():
        for source in ("notice", "formal"):
            p = ok(request(d, source))
            result = ok(request(d, source, p))
            assert result["mapped"] > 0 and not result["blocked"]

    def backup():
        path = tmp_path / (base.split("/")[-1] + ".sqlite")
        with db_factory()() as db:
            dest = sqlite3.connect(path)
            try:
                db.connection().connection.driver_connection.backup(dest)
            finally:
                dest.close()
        return path

    return SimpleNamespace(w=w, run=run, prepare=prepare, backup=backup)


def test_real_switch(control):
    w = control.w
    target = w["send"]("split", **w["clause"])["criteria"][0]["id"]
    v = w["send"]("assess", target=target, result="full", note="ok", use_row_proof=True)
    assert control.run(actor="editor").status_code == 403
    assert ok(control.run())["mode"] == "legacy"
    control.prepare()
    key = str(uuid4())
    state = ok(control.run("freeze", key=key))
    assert state["mode"] == "frozen" and not state["ready"]
    assert ok(control.run("freeze", key=key)) == state
    assert control.run("activate", 1).status_code == 409
    payload = {
        "action": "review",
        "target": target,
        "decision": "accept",
        "reason": "核对一致",
    }
    w["send"](actor="admin", expected=409, **payload)
    path = control.backup()
    assert ok(control.run())["ready"]
    wal = path.with_name(path.name + "-wal")
    wal.touch()
    assert control.run("activate", 1).status_code == 409
    wal.unlink()
    assert ok(control.run("activate", 1))["mode"] == "bound"
    assert w["read"]()["reference_mode"] == "bound"
    w["send"](actor="admin", expected=409, **payload)

    def post(fields, suffix="bound-review"):
        return w["req"]("admin", "POST", w["url"] + "/" + suffix, fields)

    options = ok(
        post(
            {"targets": [target], "expected_revision": v["revision"]},
            "reference-options",
        )
    )
    assert len(options["reference_ids"]) == 2
    body = {
        **payload,
        **options,
        "idempotency_key": str(uuid4()),
        "expected_revision": v["revision"],
        "bid_revision": v["bid_revision"],
    }
    assert post(dict(body, page=4)).status_code == 422
    assert post(dict(body, reference_ids=["a" * 64])).status_code == 409
    assert post(dict(body, epoch=1)).status_code == 409
    accepted = ok(post(body))
    assert accepted["revision"] == v["revision"] + 1
    assert ok(post(body))["revision"] == accepted["revision"]
    assert control.run("rollback", 2).status_code == 409
    assert ok(control.run("freeze", 2))["ready"] is False
    assert ok(control.run("rollback", 3))["mode"] == "legacy"
    assert post(body).status_code == 409
    assert w["read"]()["revision"] == accepted["revision"]
    with db_factory()() as db:
        events = [
            r.data["last_bound_review"]
            for r in db.scalars(select(WorkRecordRevision))
            if "last_bound_review" in r.data
        ]
        assert (
            len(events) == 1 and events[0]["reference_ids"] == options["reference_ids"]
        )


def test_restored_history_and_legacy_receipt(control, monkeypatch):
    w = control.w
    _, receipt = signed(w)
    control.prepare()
    control.backup()
    ok(control.run("freeze"))
    assert not ok(control.run())["backup_verified"]
    path = control.backup()
    path.write_bytes(b"damaged copy")
    assert control.run("activate", 1).status_code == 409
    path.unlink()
    control.backup()
    ok(control.run("activate", 1))
    monkeypatch.setattr(get_settings(), "commercial_reference_rehearsal", False)
    assert w["read"]()["receipts"][-1] == receipt
    ok(control.run("freeze", 2))
    ok(control.run("rollback", 3))
    assert w["read"]()["receipts"][-1] == receipt


def test_withdrawal_blocks_old_downloads_and_future_registration(control):
    from test_commercial_reference_ledger import paths

    w = control.w
    _, receipt = signed(w)
    control.prepare()
    d = SimpleNamespace(
        req=w["req"], url=w["url"].split("/response-book/")[0] + "/bidroom"
    )
    view, update, locate = paths(d)
    plan = view()
    row = next(r for r in plan["entries"] if r["kind"] == "formal_proof")
    assert ok(locate(row, 0, 2))["selection"] == row["text"][:2]
    endpoint = w["url"] + "/download?receipt_id=" + receipt["id"]
    assert w["req"]("admin", "GET", endpoint).status_code == 200
    ok(update(plan, "withdraw", row["ref"], sequence=1))
    assert w["req"]("admin", "GET", endpoint).status_code == 409
    assert locate(row, 0, 2).status_code == 409
    assert w["read"]()["receipts"][-1]["sha256"] == receipt["sha256"]


def test_dual_package_revocation_is_scoped(team, monkeypatch):  # noqa: F811
    from r15_bid_fixture import finalize, offers
    from test_commercial_reference_ledger import paths

    monkeypatch.setattr(get_settings(), "commercial_reference_rehearsal", True)
    a, b = offers(team, 1)
    a_receipt = finalize(a)
    b_receipt = finalize(b)
    desk = SimpleNamespace(
        req=a["req"], url=a["url"].split("/response-book/")[0] + "/bidroom"
    )
    ok(request(desk, "formal", ok(request(desk, "formal"))))
    view, update, _ = paths(desk)
    plan = view()
    aid = a["url"].split("/")[-1]
    proof = next(
        r for r in plan["entries"] if r["kind"] == "formal_proof" and r["lot"] == aid
    )
    ok(update(plan, "withdraw", proof["ref"], sequence=2))
    assert not a["read"]()["receipts"][-1]["valid"]
    assert b["read"]()["receipts"][-1]["valid"]
    for w, receipt, status in ((a, a_receipt, 409), (b, b_receipt, 200)):
        assert (
            w["req"](
                "admin", "GET", w["url"] + "/download?receipt_id=" + receipt["id"]
            ).status_code
            == status
        )
