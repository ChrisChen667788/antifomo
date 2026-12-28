"""In-process candidate, real synthetic identities, isolated migrated SQLite."""

# ruff: noqa: F811
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import issue_snapshot as api
import pytest
from app.db.session import get_db
from app.services import commercial_pdf_queue as queue
from fastapi import FastAPI
from fastapi.testclient import TestClient
from r15_bid_fixture import offers
from test_commercial_bid_publication import conversion
from test_commercial_response_collaboration import Joint
from test_commercial_v3_volumes import pdf
from test_r5_commercial_journey import team  # noqa: F401

from app import main


@pytest.fixture
def work(team):
    w, _ = offers(team, 3)
    send = w["send"]
    send(
        "review_many",
        "admin",
        targets=w["ids"],
        decision="accept",
        reason="逐项核验材料",
    )
    for i, cid in enumerate(w["ids"]):
        doc = send(
            "paragraph",
            heading=f"技术条款第{i + 1}项",
            criteria=[cid],
            wording=f"第{i + 1}项提供审计报告。",
        )
    assert not doc["blockers"], doc["blockers"]
    j = Joint(w)
    base = {"bid_id": w["url"].split("/")[-1], "lot": j.view["lot"]}
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[get_db] = main.app.dependency_overrides[get_db]
    headers = {
        name: {
            "Authorization": w["req"](name, "GET", "/api/me").request.headers[
                "authorization"
            ]
        }
        for name in ("admin", "editor")
    }
    with TestClient(app) as client:

        def post(data=None, status=200, who="admin"):
            res = client.post(
                j.base + "/review-lab/issue-snapshot",
                headers=headers.get(who, {}),
                json=data or {},
            )
            assert res.status_code == status, res.text[:160]
            if status == 200:
                assert "no-store" in res.headers["cache-control"]
                assert res.json()["sent"] is False
            assert "内部笔记哨兵" not in res.text
            return res.json()

        def prepare():
            return post({**base, "action": "prepare"})

        post(status=401, who=None)
        assert base["bid_id"] in {r["bid_id"] for r in post()["books"]}
        state = prepare()
        ids = [s["id"] for s in state["sections"]]
        terms = {"scope": [ids[0]], "exclusions": [ids[1]], "acceptance": [ids[2]]}
        cmd = {
            **base,
            "action": "sign",
            "confirmed": True,
            "terms": terms,
            "idempotency_key": str(uuid4()),
            **{
                k: state[k]
                for k in ("expected_sha256", "expected_revision", "bid_revision")
            },
        }
        yield w, post, prepare, cmd


def test_atomic_sign_and_recall(work):
    w, post, prepare, cmd = work
    post(cmd, 403, "editor")
    post({**cmd, "confirmed": False}, 422)
    post({**cmd, "lot": "B"}, 404)
    post({**cmd, "expected_sha256": "0" * 64}, 409)
    post({**cmd, "terms": {**cmd["terms"], "exclusions": []}}, 422)
    post({**cmd, "terms": {**cmd["terms"], "exclusions": cmd["terms"]["scope"]}}, 422)
    assert not w["read"]()["receipts"]
    signed = post(cmd)
    assert signed["replayed"] is False
    assert post(cmd) == {**signed, "replayed": True}
    receipt = w["read"]()["receipts"][-1]
    assert (
        receipt["valid"] and receipt["id"] == signed["frozen"]["source"]["receipt_id"]
    )
    assert "审计报告" not in str(signed)
    assert prepare()["signed"]["snapshot"] == signed["snapshot"]
    swapped = {
        **cmd["terms"],
        "scope": cmd["terms"]["acceptance"],
        "acceptance": cmd["terms"]["scope"],
    }
    post({**cmd, "terms": swapped}, 409)
    post({**cmd, "idempotency_key": str(uuid4())}, 409)
    w["send"]("recall", "admin", reason="修订验收条款")
    assert prepare()["signed"] is None
    post(cmd, 409)
    updated = prepare()
    again = post(
        {
            **cmd,
            "expected_revision": updated["expected_revision"],
            "terms": swapped,
            "idempotency_key": str(uuid4()),
        }
    )
    assert again["snapshot"] != signed["snapshot"]
    receipts = w["read"]()["receipts"]
    assert len(receipts) == 2 and not receipts[0]["valid"] and receipts[1]["valid"]


def test_snapshot_failure_rolls_back_native_sign(work, monkeypatch):
    w, post, prepare, cmd = work
    original = api.store_snapshot

    def fail(*args):
        original(*args)
        raise ValueError("storage failed")

    with monkeypatch.context() as patch:
        patch.setattr(api, "store_snapshot", fail)
        post(cmd, 422)
    assert w["read"]()["revision"] == cmd["expected_revision"]
    assert not w["read"]()["receipts"] and not prepare()["signed"]
    assert not post(cmd)["replayed"]


def test_existing_sign_cannot_be_reclassified(work):
    w, post, prepare, cmd = work
    w["send"](
        "sign",
        "admin",
        expected_sha256=cmd["expected_sha256"],
        idempotency_key=cmd["idempotency_key"],
    )
    state = prepare()
    assert state["has_receipt"] and not state["signed"]
    post(cmd, 409)
    post({**cmd, "expected_revision": state["expected_revision"]}, 409)
    assert prepare()["signed"] is None


def test_release_uses_frozen_terms_and_exact_seven_files(work, monkeypatch):
    monkeypatch.setattr(
        queue, "render_pdf", lambda word: pdf("Issued body", "Second page")
    )
    w, post, prepare, cmd = work
    signed = post(cmd)
    receipt = w["read"]()["receipts"][-1]
    formats = ["bid_summary", "bid_technical", "bid_sources"]
    for doc in formats:
        conversion(w, receipt, doc)
    j = Joint(w)
    base = {"files": [receipt["sha256"]], "recipient": "buyer", "reason": "reviewed"}
    item = j.send(
        "propose_release",
        "editor",
        **base,
        formats=formats,
        expires=(datetime.now(UTC) + timedelta(days=1)).isoformat(),
    )
    approved = {
        **base,
        "bid_id": cmd["bid_id"],
        "lot": cmd["lot"],
        "action": "approve_release",
        "confirmed": True,
        "idempotency_key": str(uuid4()),
        "expected_revision": item["revision"],
        "bid_revision": item["bid_revision"],
        "dispatch_revision": item["dispatch_revision"],
        "snapshot": signed["snapshot"],
        "files": item["release"]["files"],
    }
    assert len(approved["files"]) == 7
    post(approved, 403, "editor")
    post({**approved, "terms": cmd["terms"]}, 422)
    post({**approved, "snapshot": "0" * 64}, 409)
    post({**approved, "files": list(reversed(approved["files"]))}, 409)
    with monkeypatch.context() as patch:

        def fail(*args):
            raise ValueError("cannot reproduce package")

        patch.setattr(api.storage, "reconstruct", fail)
        post(approved, 422)
    assert not j.read()["release"].get("approved") and not prepare()["approved"]
    data = post(approved)
    assert post(approved) == {**data, "replayed": True}
    assert data["frozen"]["signed_snapshot"] == signed["snapshot"]
    assert data["frozen"]["terms"] == signed["frozen"]["terms"]
    assert data["frozen"]["dispatch_revision"] == item["dispatch_revision"] + 1
    assert "buyer" not in str(data) and "reviewed" not in str(data)
    assert prepare()["approved"]["snapshot"] == data["snapshot"]
    j.view = j.read()
    record = {**base, "files": approved["files"], "number": "R-01"}
    j.send(
        "register_receipt", "editor", submitted=datetime.now(UTC).isoformat(), **record
    )
    j.send("match_receipt", **record)
    assert prepare()["approved"]["snapshot"] == data["snapshot"]
    post(approved, 409)
    j.send("revoke_release", **base)
    state = prepare()
    assert not state["approved"] and state["signed"]["snapshot"] == signed["snapshot"]
    post(approved, 409)
