"""Authenticated HTTP requests against migrated synthetic team records only."""

import os
import sys
from base64 import b64encode
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

if os.getenv("AF_PARTNER_FILES_TEST") != "1":
    pytest.skip("requires isolated backend fixtures", allow_module_level=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/tests"))
from app.main import app
from app.services import commercial_v5_org as org
from fastapi import HTTPException
from fastapi.testclient import TestClient
from partner_files import LIMIT, pdf_bytes
from team_candidate import create_app
from test_bid_documents import pdf
from test_commercial_wave_partner import lab, office, partner, team  # noqa: F401


def encoded(data):
    return b64encode(data).decode("ascii")


def target(view):
    return {k: view["file"][k] for k in ("link", "version", "sha256")}


@pytest.fixture
def files(partner):  # noqa: F811
    p = partner
    isolated = create_app(5)
    host = create_app(5, audience="host")
    isolated.dependency_overrides.update(app.dependency_overrides)
    host.dependency_overrides.update(app.dependency_overrides)
    first, second = pdf("Partner lot A v1"), pdf("Partner lot A v2")
    pins = {
        (p.lab.oid, p.iid, "A"): frozenset(
            sha256(b).hexdigest() for b in (first, second)
        )
    }
    path = f"/api/commercial/opportunities/{p.lab.oid}/review-lab"
    # Borrow only the synthetic session created by the native login API.
    auth = {
        name: p.lab.request(name, "GET", path + "/partner").request.headers[
            "authorization"
        ]
        for name in ("admin", "legal", "finance", "external", "editor")
    }
    with TestClient(isolated) as client, TestClient(host) as issuer:

        def send(action, who="legal", code=200, invite=p.iid, host_area=None, **args):
            data = {"action": action, "lot": "A"}
            use_host = (
                host_area if host_area is not None else who in {"admin", "editor"}
            )
            if action not in ("status", "open"):
                data["idempotency_key"] = str(uuid4())
            headers = {"Authorization": auth[who]} if who else {}
            response = (issuer if use_host else client).post(
                f"{path}/partner-pdf/{invite}", json={**data, **args}, headers=headers
            )
            assert response.status_code == code
            assert response.headers["x-af-audience"] == (
                "host" if use_host else "partner"
            )
            if code == 200:
                assert "no-store" in response.headers["cache-control"]
            if action == "open" and code == 200:
                assert response.headers["content-type"] == "application/pdf"
                assert response.headers["content-disposition"].startswith("attachment;")
                assert response.headers["x-content-type-options"] == "nosniff"
                return response.content, response.headers["x-partner-receipt"]
            assert (
                "receipt" not in response.text and encoded(first) not in response.text
            )
            return response.json()

        def put(data=first, revision=0, who="admin", code=200, **kwargs):
            return send(
                "upload",
                who,
                code,
                revision=revision,
                reviewed=True,
                pdf=encoded(data),
                **kwargs,
            )

        def start():
            p.bind()
            p.accept()
            isolated.state.partner_pdf_pins = host.state.partner_pdf_pins = pins
            return target(put())

        yield type("PDFLab", (), locals())


def test_replacement_ack_withdraw_and_replay(files):
    f = files
    a = f.start()
    assert f.send("status")["file"]["acknowledged"] is False
    f.send("ack", code=403, revision=1, receipt="0" * 64, confirmed=True, **a)
    raw, receipt = f.send("open", **a)
    assert raw == f.first
    args = dict(
        revision=1, receipt=receipt, confirmed=True, idempotency_key=str(uuid4()), **a
    )
    f.send("ack", "admin", 403, **args)
    signed = f.send("ack", **args)
    assert signed["file"]["acknowledged"]
    assert f.send("ack", **args) == signed
    f.put(f.second, 1, code=409)
    replacement = f.put(f.second, 2)
    assert (
        replacement["file"]["version"] == 2 and not replacement["file"]["acknowledged"]
    )
    b = target(replacement)
    f.send("open", code=409, **a)
    f.send("ack", code=403, revision=3, receipt=receipt, confirmed=True, **b)
    assert f.send("ack", **args) == replacement
    raw, second_receipt = f.send("open", **b)
    assert raw == f.second and second_receipt != receipt
    f.send("withdraw", "legal", 403, revision=3, **b)
    assert f.send("withdraw", "admin", revision=3, **b)["file"] is None
    f.send("open", code=409, **b)
    f.send("ack", code=409, revision=4, receipt=second_receipt, confirmed=True, **b)


def test_deny_implicit_bindings_unauthorized_actors_and_unapproved_uploads(files):
    f = files
    f.send("status", None, 401)
    f.put(code=403)
    f.p.bind()
    f.put(code=403)
    f.p.accept()
    f.put(code=403)
    f.isolated.state.partner_pdf_pins = f.host.state.partner_pdf_pins = f.pins
    f.put(pdf("Unreviewed"), code=403)
    f.put(who="legal", code=403)
    f.put(who="editor", code=403)
    f.put(b"Not a PDF", code=422)
    f.send(
        "upload",
        "admin",
        422,
        revision=0,
        reviewed=True,
        pdf="private",
        filename="secret",
    )
    f.put(code=403, host_area=False)
    f.send("status", "legal", 403, host_area=True)
    a = target(f.put())
    for person in ("finance", "editor", "admin", "external"):
        f.send("open", person, 403, **a)
    f.send("open", code=403, lot="B", **a)
    f.send("open", code=403, invite=str(uuid4()), **a)
    f.isolated.state.partner_pdf_pins = f.host.state.partner_pdf_pins = {}
    f.send("open", code=403, **a)
    f.send("status", code=403)
    assert f.send("withdraw", "admin", revision=1, **a)["file"] is None


@pytest.mark.parametrize("event", ["offboard", "withdraw", "revoke", "expire"])
def test_native_recheck_blocks_reopen_and_sign(files, monkeypatch, event):
    f = files
    a = f.start()
    _, receipt = f.send("open", **a)
    p = f.p
    if event == "offboard":
        p.lab.directory(p.lab.row("legal", "partner", enabled=False), watermark=2)
    elif event == "withdraw":
        p.lab.send("withdraw", invite=p.iid)
    elif event == "revoke":
        p.send("revoke")
    else:
        expired = org.clock() + timedelta(hours=4)
        monkeypatch.setattr(org, "clock", lambda: expired)
    f.send("open", code=403, **a)
    f.send("ack", code=403, revision=1, receipt=receipt, confirmed=True, **a)


def test_reject_dangerous_pinned_documents():
    for raw in [
        pdf("Encrypted", encrypted=True),
        pdf("x /JavaScript"),
        pdf("x /J#53"),
        pdf("x" * LIMIT),
        pdf("bad") + b"data",
    ]:
        with pytest.raises(HTTPException) as error:
            pdf_bytes(encoded(raw), frozenset([sha256(raw).hexdigest()]))
        assert error.value.status_code == 422


@pytest.mark.parametrize("decision", ["retain", "replace"])
def test_509_frozen_review_and_resolution(files, decision):
    f = files
    a = f.start()
    _, receipt = f.send("open", **a)
    f.send("dispute", revision=1, reason="scope", **a)
    f.put(f.second, revision=2, code=409)
    f.send("ack", code=409, revision=2, receipt=receipt, confirmed=True, **a)
    d = dict(evidence="c" * 64, decision=decision, **a)
    f.send("respond", code=403, revision=2, **d)
    f.send("resolve", code=409, revision=2, **d)
    f.send("respond", "admin", revision=2, **d)
    f.send(
        "resolve",
        code=409,
        revision=3,
        **{**d, "decision": "replace" if decision == "retain" else "retain"},
    )
    done = f.send("resolve", revision=3, **d)
    case = done["cases"][0]
    assert case["stage"] == "resolved" and case["sha256"] == a["sha256"]
    assert case["opened_at"] <= case["reviewed_at"] <= case["closed_at"]
    f.send(
        "ack",
        code=409 if decision == "replace" else 200,
        revision=4,
        receipt=receipt,
        confirmed=True,
        **a,
    )
    assert f.put(f.second, revision=4 if decision == "replace" else 5)["cases"] == [
        case
    ]


def test_509_withdraw_while_frozen(files):
    a = files.start()
    files.send("dispute", revision=1, reason="incomplete", **a)
    files.send("withdraw", "admin", revision=2, **a)
    files.send("open", code=409, **a)
    assert files.put(files.second, revision=3)["cases"][0]["stage"] == "withdrawn"
