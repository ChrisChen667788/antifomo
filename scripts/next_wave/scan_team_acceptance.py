"""Opt-in candidate app tests, synthetic data and authenticated local ASGI calls."""

# ruff: noqa: F811
import json
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

import pytest
from app.db.session import get_db
from app.services import commercial_bidroom as bids
from fastapi.testclient import TestClient
from test_commercial_v3_volumes import Reader
from test_commercial_v3_volumes_access import policy
from test_commercial_v5_org import lab, office, team  # noqa: F401
from test_commercial_wave_scan import bundle
from test_r21_channels import STAMP
from test_r22_bids import Desk

from app import main


@pytest.fixture
def work(lab, monkeypatch):
    from team_candidate import create_app

    monkeypatch.setattr(bids, "clock", lambda: STAMP)
    w = lab.w
    w["grant"]("admin", "manager")
    people = ("manager", "editor", "legal", "finance")
    raw = lab.directory(*(lab.row(user, "reviewer") for user in people))
    members = {
        m["display"]: key for key, m in raw["members"].items() if key != lab.admin
    }
    members["admin"] = lab.admin
    for name, key in members.items():
        lab.send(
            "verify",
            "editor" if name == "admin" else "admin",
            member=key,
            natural=name,
            evidence="Synthetic directory",
        )
    lab.send("project", project=lab.oid)
    access = {}
    for who in (*people, "admin"):
        response = w["request"](who, "GET", "/api/me")
        assert response.status_code == 200
        access[who] = {"Authorization": response.request.headers["authorization"]}
    base = f"/api/commercial/opportunities/{lab.oid}"
    desk = Desk({"req": w["request"], "ids": w["ids"], "url": base + "/channels"})
    reader = Reader(desk)
    reader.new("Price and terms", "Service and notes")
    route = base + "/review-lab/scan-team"
    app = create_app(4)
    app.dependency_overrides[get_db] = main.app.dependency_overrides[get_db]
    with TestClient(app) as client:

        def call(who="admin", expected_status=200, **cmd):
            response = client.post(route, headers=access.get(who, {}), json=cmd)
            assert response.status_code == expected_status, response.text[:130]
            if expected_status == 200:
                assert "no-store" in response.headers["cache-control"]
                assert response.json()["approval_allowed"] is False
            else:
                assert "Q-O1" not in response.text
            return response.json()

        def submission():
            visible = call()
            files, manifest, _ = bundle()
            return {
                "action": "submit",
                "organization": lab.a,
                "idempotency_key": uuid4().hex,
                "command": {
                    "action": "inspect",
                    "stamp": visible["stamp"],
                    "lot": "A",
                    "start": 1,
                    "manifest": json.dumps(manifest),
                    "files": files,
                },
            }

        def vote(current, role, choice="accept", code=200, i=0, **changes):
            return call(
                role,
                code,
                **{
                    "action": "vote",
                    "batch": current["batch"],
                    "target": current["blocks"][i]["target"],
                    "expected": current["revision"],
                    "choice": choice,
                    "idempotency_key": uuid4().hex,
                    **changes,
                },
            )

        def grant(*names):
            policy(
                reader,
                *[
                    {
                        "user_id": w["ids"][name],
                        "lots": ["A"],
                        "expires": (STAMP + timedelta(hours=1)).isoformat(),
                    }
                    for name in names
                ],
            )

        yield type("Workspace", (), locals())


def test_authoritative_batch_separate_notes_and_no_imported_votes(work):
    p = work
    p.call("anonymous", 401)
    args = p.submission()
    altered = deepcopy(args)
    forged = json.loads(altered["command"]["manifest"])
    forged["pages"][0]["blocks"][0]["votes"] = [
        {"reviewer": "not-a-principal", "choice": "accept", "target_sha256": "0" * 64}
    ]
    altered["command"]["manifest"] = json.dumps(forged)
    p.call("admin", 422, **altered)
    report = p.call(**args)
    assert p.call(**args) == report
    assert p.call("editor")["batches"][0]["batch"] == report["batch"]
    assert [b["kind"] for b in report["blocks"]] == ["code", "body", "note"]
    assert not any(b["can_vote"] or b["commitment"] for b in report["blocks"])
    find = {"action": "search", "term": "PROMISE", "batch": report["batch"]}
    assert p.call("legal", **find)["blocks"] == []
    note = p.call("legal", channel="note", **find)["blocks"]
    assert len(note) == 1 and note[0]["raw"] == "not a promise"
    assert (
        p.call("manager", action="search", term="ｑ-ｏ１", batch=report["batch"])[
            "blocks"
        ][0]["kind"]
        == "code"
    )
    p.vote(report, "admin", code=403)
    p.vote(report, "editor", code=422, reviewer="legal")
    p.vote(report, "editor", code=409, target="0" * 64)


def test_split_requires_third_and_independent_history(work):
    p = work
    report = p.call(**p.submission())
    key = uuid4().hex
    first = p.vote(report, "editor", idempotency_key=key)
    assert first["revision"] == 2
    assert p.vote(report, "editor", idempotency_key=key) == first
    assert first["blocks"][0]["history"][0]["choice"] == "accept"
    other = p.call("legal", action="open", batch=report["batch"])
    assert other["blocks"][0]["history"][0]["choice"] is None
    p.vote(report, "legal", code=409)
    p.vote(first, "editor", code=403)
    second = p.vote(first, "legal", "reject")
    assert second["blocks"][0]["state"] == "needs_third"
    p.vote(second, "legal", code=403)
    third = p.vote(second, "manager", "reject")
    result = third["blocks"][0]
    assert result["state"] == "adjudicated" and result["decision"] == "reject"
    assert [r["choice"] for r in result["history"]] == ["accept", "reject", "reject"]
    assert result["history"][-1]["stage"] == "third"
    p.vote(third, "finance", code=403)
    note = p.vote(p.vote(third, "editor", i=2), "legal", i=2)["blocks"][2]
    assert note["state"] == "agreed" and not note["commitment"]


def test_lot_recheck_invalidates_history_and_replay(work):
    p = work
    p.grant("editor", "legal", "finance")
    first = p.call(**p.submission())
    key = uuid4().hex
    r = p.vote(first, "editor", idempotency_key=key)
    assert p.vote(r, "legal")["blocks"][0]["state"] == "agreed"
    p.grant("legal", "finance")
    assert not p.call("editor")["batches"]
    p.call("editor", 403, action="open", batch=r["batch"])
    p.vote(first, "editor", code=403, idempotency_key=key)
    current = p.call("finance", action="open", batch=r["batch"])
    assert current["blocks"][0]["state"] == "awaiting_pair"
    assert all(not vote["current"] for vote in current["blocks"][0]["history"])
    refreshed = p.vote(p.vote(current, "finance"), "manager")
    assert refreshed["blocks"][0]["state"] == "agreed"
    assert len(refreshed["blocks"][0]["history"]) == 4


def test_verified_person_deduplicates_multiple_logins(work):
    p = work
    p.lab.send(
        "verify", member=p.members["finance"], natural="editor", evidence="Same person"
    )
    batch = p.call(**p.submission())
    first = p.vote(batch, "editor")
    p.vote(first, "finance", code=403)
    assert p.vote(first, "manager")["blocks"][0]["state"] == "agreed"


def test_lot_refresh_does_not_reactivate_previous_votes(work):
    p = work
    p.grant("editor", "legal")
    current = p.call(**p.submission())
    result = p.vote(p.vote(current, "editor"), "legal")
    assert result["states"]["agreed"] == 1
    p.grant("legal")
    p.grant("editor", "legal")
    opened = p.call("editor", action="open", batch=current["batch"])
    assert opened["blocks"][0]["state"] == "awaiting_pair"
    assert opened["blocks"][0]["can_vote"]
    assert all(not h["current"] for h in opened["blocks"][0]["history"])
    repeat = p.vote(p.vote(opened, "editor"), "legal", "reject")
    assert repeat["states"]["needs_third"] == 1
    assert len(repeat["blocks"][0]["history"]) == 4


def test_permit_expiry_and_author_alias(work, monkeypatch):
    p = work
    p.lab.send(
        "verify",
        member=p.members["finance"],
        natural="admin",
        evidence="Linked account",
    )
    p.grant("editor", "legal", "finance")
    current = p.call(**p.submission())
    p.vote(current, "finance", code=403)
    assert p.call("editor", action="open", batch=current["batch"])["blocks"][0][
        "can_vote"
    ]
    monkeypatch.setattr(bids, "clock", lambda: STAMP + timedelta(hours=1))
    assert p.call("editor")["volumes"] == []
    p.call("editor", 403, action="search", batch=current["batch"], term="terms")
    assert p.call("manager", action="open", batch=current["batch"])["blocks"]


def test_original_scan_and_author_are_rechecked(work):
    p = work
    args = p.submission()
    bad = deepcopy(args)
    bad["command"]["files"]["original.png"] = "AA=="
    p.call("admin", 422, **bad)
    before = p.call("editor")
    assert before["batches"] == []
    args["command"]["stamp"] = before["stamp"]
    result = p.call("editor", **args)
    assert p.call("manager", action="open", batch=result["batch"])["blocks"]
    p.grant("legal")
    assert p.call("manager")["batches"] == []
    p.call("manager", 403, action="open", batch=result["batch"])


def test_no_manifest_signature_is_accepted_as_a_team_ballot(work):
    from app.services.commercial_wave_scan_images import Page
    from app.services.commercial_wave_scan_reading import target

    args = work.submission()
    manifest = json.loads(args["command"]["manifest"])
    page = Page.model_validate(manifest["pages"][0])
    manifest["pages"][0]["blocks"][0]["votes"] = [
        {
            "reviewer": "legal",
            "choice": "accept",
            "target_sha256": target(page, page.blocks[0]),
        }
    ]
    args["command"]["manifest"] = json.dumps(manifest)
    work.call("admin", 422, **args)
    assert work.call()["batches"] == []
