"""Temporary ASGI application, migrated synthetic team and authentic sessions."""

from datetime import timedelta
from uuid import uuid4

import pytest
from app.main import app
from app.services import commercial_bidroom as bids
from fastapi import FastAPI
from fastapi.testclient import TestClient
from proof_inbox import router
from test_commercial_v3_volumes import channel, desk, reader, team  # noqa: F401
from test_commercial_v3_volumes_access import member, policy
from test_r21_channels import STAMP, restrict

DATES = {"deadline": "2026-12-02", "opening": "2026-12-12", "performance": "2027-01-16"}


@pytest.fixture
def lab(reader):  # noqa: F811
    reader.new("Certificate required")
    reader.proof("Sensitive serial", end="2027-01-15")
    reader.respond(rule={"kind": "licence"}, proofs=[reader.data["proofs"][0]["id"]])
    reader.review()
    project = reader.desk.url.removesuffix("/bidroom")
    isolated = FastAPI()
    isolated.dependency_overrides.update(app.dependency_overrides)
    isolated.include_router(router)
    auth = {
        name: reader.desk.req(name, "GET", reader.url).request.headers["authorization"]
        for name in ("admin", "editor", "external")
    }
    with TestClient(isolated) as client:

        def send(who="admin", action="list", code=200, path=project, **kwargs):
            headers = {"Authorization": auth[who]} if who else {}
            result = client.post(
                path + "/review-lab/proof-inbox",
                headers=headers,
                json={"action": action, "lot": "A", **kwargs},
            )
            assert result.status_code == code, result.text[:230]
            if code == 200:
                assert "no-store" in result.headers["cache-control"]
            assert (
                "Sensitive serial" not in result.text
                and "Certificate required" not in result.text
            )
            return result.json()

        def notify(view=None, who="admin", code=200, **changes):
            view = view or send(who)
            return send(
                who,
                "notify",
                code,
                **{
                    "stamp": view["stamp"],
                    "revision": view["revision"],
                    "idempotency_key": uuid4().hex,
                    "confirmed": True,
                    "dates": DATES,
                    **changes,
                },
            )

        yield reader, send, notify


def acknowledge(view):
    return {
        "notice": view["items"][0]["notice"],
        "stamp": view["stamp"],
        "revision": view["revision"],
        "idempotency_key": uuid4().hex,
        "confirmed": True,
    }


def test_lot_owner_inbox_and_duplicate_receipt(lab):
    source, send, notify = lab
    untouched = source.data["revision"]
    initial = send()
    key = uuid4().hex
    delivered = notify(initial, idempotency_key=key)
    assert delivered == notify(initial, idempotency_key=key)
    assert (
        delivered["items"][0]["owner"] == source.member
        and not delivered["external_delivery"]
    )
    assert delivered["items"][0]["position"]["page"] == 1
    inbox = send("editor")
    assert inbox["items"][0]["mine"] and not inbox["can_notify"]
    assert "owner" not in inbox["items"][0]
    assert "履约 2027-01-16" in inbox["items"][0]["message"]
    assert {"performance", "gap"} == set(inbox["items"][0]["missing"])
    claim = acknowledge(inbox)
    send("admin", "ack", 403, **claim)
    send("editor", "ack", 403, **{**claim, "notice": uuid4().hex})
    signed = send("editor", "ack", **claim)
    assert signed == send("editor", "ack", **claim)
    assert (
        signed["items"][0]["acknowledged_at"] == send()["items"][0]["acknowledged_at"]
    )
    assert signed["items"][0]["acknowledged_at"]
    send("editor", "ack", 409, **acknowledge(signed))
    notify(code=409)
    assert source.read()["revision"] == untouched
    assert source.read()["volumes"][0]["deadline"].startswith("2026-12-01")


def test_no_send_on_unverified_or_covered_and_no_forgery(lab):
    source, send, notify = lab
    send(None, code=401)
    send("external", code=403)
    send(path=f"/api/commercial/opportunities/{uuid4()}", code=404)
    notify(who="editor", code=403)
    notify(code=403, confirmed=False)
    notify(code=403, lot="B")
    notify(code=422, owner=source.member)
    notify(code=422, dates={**DATES, "deadline": "2026-12-01"})
    assert send()["revision"] == 0
    covered = notify(dates={**DATES, "performance": "2027-01-15"})
    assert not covered["items"] and covered["manual"] == 0
    source.send("assign", start=1, end=1, owner=source.member, arbitration="reassign")
    assert send()["stale"]
    assert notify()["manual"] == 1
    assert not send("editor")["items"]


def test_new_schedule_replaces_old_receipts_and_denies_cross_lot(lab):
    source, send, notify = lab
    source.new("Second lot", lot="B")
    first = notify()
    claim = acknowledge(first)
    current = notify(dates={**DATES, "performance": "2027-01-17"})
    assert current["items"][0]["notice"] != claim["notice"]
    send("editor", "ack", 409, **claim)
    send("editor", "ack", 403, **{**claim, "revision": current["revision"]})
    other = send("editor", lot="B")
    send(
        "editor",
        "ack",
        403,
        **{**claim, "lot": "B", "stamp": other["stamp"], "revision": other["revision"]},
    )
    assert not other["items"]
    policy(source, member(source, "B"))
    send("editor", code=403)
    send("editor", "ack", 403, **acknowledge(current))
    assert send()["stale"]
    notify(code=403)


def test_grant_expiry_hides_old_item(lab, monkeypatch):
    source, send, notify = lab
    policy(source, member(source, "A"))
    claim = acknowledge(notify())
    assert send("editor")["items"]
    monkeypatch.setattr(bids, "clock", lambda: STAMP + timedelta(hours=3))
    send("editor", code=403)
    send("editor", "ack", 403, **claim)
    assert send()["stale"] and not send()["items"]


def test_invisible_cross_lot_evidence_and_stale_source(lab):
    source, send, notify = lab
    stale = send()
    source.new("Another clause", lot="B")
    notify(stale, code=409)
    source.proof("Dual", lots=["A", "B"], end="2027-01-15")
    source.send(
        "respond",
        "editor",
        volume=source.data["volumes"][0]["id"],
        ref=source.data["volumes"][0]["rows"][0]["ref"],
        note="Update",
        rule={"kind": "licence"},
        proofs=[source.data["proofs"][-1]["id"]],
    )
    source.send(
        "review",
        volume=source.data["volumes"][0]["id"],
        ref=source.data["volumes"][0]["rows"][0]["ref"],
        approve=True,
        reason="Second review",
    )
    policy(source, member(source, "A"))
    notify(code=403)
    assert send("editor")["items"] == []


def test_revoked_proof_locks_receipt_even_on_replay(lab):
    source, send, notify = lab
    claim = acknowledge(notify())
    send("editor", "ack", **claim)
    source.send(
        "revoke", proof=source.data["proofs"][0]["id"], reason="Revoked by issuer"
    )
    send("editor", "ack", 409, **claim)
    assert not send("editor")["items"] and send()["stale"]
    replacement = notify()
    assert replacement["manual"] == 1 and not replacement["items"]


def test_lot_revocation_precedes_record_conflict_or_replay(lab):
    source, send, notify = lab
    source.new("Second document", lot="B")
    policy(source, member(source, "A"))
    claim = acknowledge(notify())
    send("editor", "ack", **claim)
    policy(source, member(source, "B"))
    send("editor", "ack", 403, **claim)
    send(
        "editor",
        "ack",
        403,
        **{**claim, "revision": 999, "idempotency_key": uuid4().hex},
    )


def test_source_restriction_stops_delivery_and_receipt(lab):
    source, send, notify = lab
    item = notify()
    restrict(source.desk.req, source.desk.c["source"])
    send("editor", code=403)
    send("editor", "ack", 403, **acknowledge(item))
    assert send()["stale"] and not send()["items"]
    notify(dates={**DATES, "performance": "2027-01-17"}, code=403)
