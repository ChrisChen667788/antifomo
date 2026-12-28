"""Run against migrated disposable SQLite and actual bearer logins. No remote calls."""

import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import escalate_team as subject
import pytest
from app.db.session import get_db
from app.services.commercial_identity import bootstrap_identity
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from test_commercial_service_cases import service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401

from app import main


@pytest.fixture
def lab(service_basis, team, tmp_path, monkeypatch):  # noqa: F811
    call, ids, path, inp, _ = service_basis
    base = path.rsplit("/", 1)[0]
    route = base + "/review-lab/escalate-team"
    members = ("primary", "backup", "lead")
    password = secrets.token_urlsafe(24)
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        with Session(engine) as db:
            for name in members:
                user, _ = bootstrap_identity(
                    db,
                    username="cover." + name,
                    password=password,
                    name=name,
                    persona="sales" if name == "lead" else "service",
                    space_id=UUID(ids["space"]),
                    role="reviewer",
                )
                ids[name] = str(user.id)
    finally:
        engine.dispose()

    def grant(name, role, action="grant"):
        url = base + "/staffing"
        return call(
            "admin",
            "POST",
            url,
            {
                "action": action,
                "role": role,
                "user_id": ids[name],
                "expected_revision": call("admin", "GET", url)["revision"],
                "idempotency_key": uuid4().hex,
            },
        )

    grant("lead", "manager")
    case = call("admin", "POST", path, {**inp, "owner_id": ids["primary"]})
    detail = path + "/" + case["id"]
    headers = {
        name: {
            "Authorization": team[0](name, "GET", "/api/me").request.headers[
                "authorization"
            ]
        }
        for name in ("admin", "editor", "external")
    }
    app = FastAPI()
    app.include_router(subject.router)
    app.dependency_overrides[get_db] = main.app.dependency_overrides[get_db]
    with TestClient(main.app) as source, TestClient(app) as client:

        def login(name, alias=None):
            res = source.post(
                "/api/commercial/auth/login",
                json={"username": "cover." + name, "password": password},
            )
            assert res.status_code == 200
            headers[alias or name] = {
                "Authorization": "Bearer " + res.json()["access_token"]
            }

        for name in members:
            login(name)

        def logout(name):
            assert (
                source.post(
                    "/api/commercial/auth/logout", headers=headers[name]
                ).status_code
                == 204
            )

        def send(name, action, code=200, url=route, **body):
            cmd = {"action": action}
            if action != "inbox":
                cmd["case_id"] = case["id"]
            if action not in {"inbox", "status"}:
                cmd["idempotency_key"] = uuid4().hex
                if action == "configure":
                    cmd.update(
                        backup=ids["backup"],
                        lead=ids["lead"],
                        case_revision=case["revision"],
                        expected_revision=0,
                    )
                else:
                    cmd["roster_id"] = roster
            res = client.post(url, headers=headers.get(name, {}), json={**cmd, **body})
            assert res.status_code == code, (action, res.text)
            assert not any(
                key in res.text
                for key in (
                    "token",
                    "session",
                    "baseline",
                    inp["impact"],
                    "do-not-echo",
                )
            )
            return res.json()

        now = subject.clock()
        monkeypatch.setattr(subject, "clock", lambda: now)

        def advance(seconds):
            nonlocal now
            now += timedelta(seconds=seconds)

        roster = send("admin", "configure")["roster_id"]
        yield SimpleNamespace(
            send=send,
            login=login,
            logout=logout,
            ids=ids,
            grant=grant,
            route=route,
            detail=detail,
            call=call,
            advance=advance,
            roster=roster,
        )


def test_expired_both_issue_one_durable_task_and_only_lead_can_ack(lab):
    s = lab.send
    assert s("admin", "evaluate")["presence"] == {
        "primary": "unknown",
        "backup": "unknown",
    }
    key = uuid4().hex
    s("primary", "heartbeat", idempotency_key=key)
    lab.advance(90)
    assert not s("lead", "evaluate")["task"]
    s("backup", "heartbeat")
    lab.advance(89)
    state = s("primary", "heartbeat", idempotency_key=key)
    assert state["presence"] == {"primary": "offline", "backup": "online"}
    assert not s("admin", "evaluate")["task"]
    lab.advance(1)
    with ThreadPoolExecutor(max_workers=2) as pool:
        checks = list(pool.map(lambda who: s(who, "evaluate"), ("admin", "lead")))
    task = checks[0]["task"]
    assert task == checks[1]["task"] and task["owner_id"] == lab.ids["lead"]
    assert s("admin", "inbox")["pending"] == []
    lab.logout("lead")
    lab.login("lead")
    pending = s("lead", "inbox")["pending"]
    assert len(pending) == 1 and pending[0]["id"] == task["id"]
    s("admin", "configure", 409, expected_revision=s("admin", "status")["revision"])
    s("admin", "acknowledge", 403, task_id=task["id"])
    s("lead", "acknowledge", 409, task_id=str(uuid4()))
    ack = {"task_id": task["id"], "idempotency_key": uuid4().hex}
    after = s("lead", "acknowledge", **ack)
    assert after == s("lead", "acknowledge", **ack)
    assert after["task"]["status"] == "acknowledged"
    assert not s("lead", "inbox")["pending"]
    assert s("admin", "evaluate")["task"] == after["task"]
    assert s("primary", "heartbeat")["task"] is None
    lab.advance(90)
    assert s("lead", "evaluate")["task"]["id"] != task["id"]
    assert lab.call("admin", "GET", lab.detail)["revision"] == 1


def test_session_logout_is_immediate_but_other_real_login_survives(lab):
    s = lab.send
    lab.login("primary", "phone")
    for who in ("primary", "phone", "backup"):
        s(who, "heartbeat")
    lab.logout("primary")
    lab.logout("backup")
    s("primary", "heartbeat", 401)
    state = s("lead", "evaluate")
    assert state["presence"] == {"primary": "online", "backup": "offline"}
    assert state["task"] is None
    lab.logout("phone")
    assert s("lead", "evaluate")["task"]["status"] == "pending"


def test_identity_case_and_roster_cannot_be_forged(lab):
    s = lab.send
    s("anonymous", "status", 401)
    s("external", "status", 403)
    s("editor", "status", 403)
    s("editor", "configure", 403)
    s("primary", "evaluate", 403)
    s("lead", "heartbeat", 403)
    s("admin", "heartbeat", 403)
    s("primary", "heartbeat", 422, at="do-not-echo", online=True)
    s("primary", "heartbeat", 422, user_id=lab.ids["backup"])
    s("primary", "heartbeat", 409, roster_id=str(uuid4()))
    s("admin", "configure", 422, backup=lab.ids["primary"])
    s("admin", "configure", 403, lead=lab.ids["editor"])
    s("admin", "status", 404, case_id=str(uuid4()))
    s(
        "admin",
        "status",
        404,
        url=lab.route.replace(lab.route.split("/")[4], str(uuid4())),
    )
    assert s("admin", "status")["revision"] == 1


def test_regrant_cannot_restore_task_or_prior_presence(lab):
    s = lab.send
    for name in ("primary", "backup"):
        s(name, "heartbeat")
    lab.advance(90)
    task = s("lead", "evaluate")["task"]
    lab.grant("lead", "manager", "deny")
    s("lead", "status", 403)
    lab.grant("lead", "manager")
    assert not s("lead", "inbox")["pending"]
    s("lead", "acknowledge", 403, task_id=task["id"])
    stale = s("admin", "status")
    assert stale["reconfigure"]
    new = s("admin", "configure", expected_revision=stale["revision"])
    assert not new["task"] and new["roster_id"] != lab.roster
    assert new["presence"] == {"primary": "unknown", "backup": "unknown"}
    s("primary", "heartbeat", 409)


def test_case_event_invalidates_old_authorization(lab):
    s = lab.send
    s("primary", "heartbeat")
    s("backup", "heartbeat")
    lab.advance(90)
    assert s("lead", "evaluate")["task"]
    lab.call(
        "admin",
        "POST",
        lab.detail + "/events",
        {
            "expected_revision": 1,
            "idempotency_key": "respond",
            "action": "respond",
            "note": "首响",
        },
    )
    s("primary", "heartbeat", 409)
    assert not s("lead", "inbox")["pending"]
    assert s("admin", "status")["reconfigure"]


def test_wrong_project_denied_even_for_valid_space_owner(lab, team):  # noqa: F811
    from test_commercial_r7_radar import capture, project, source

    other = project(
        team,
        capture(
            team[0],
            source(team, "procurement"),
            "Another project",
            "separate",
            "Different scope of service.",
        ),
    )
    target = lab.route.replace(lab.route.split("/")[4], other["id"])
    lab.send("admin", "configure", 404, url=target)
    lab.send("primary", "heartbeat", 404, url=target)
    assert lab.send("admin", "status")["revision"] == 1


def test_recovery_before_acknowledgement_can_rearm_coverage(lab):
    s = lab.send
    s("primary", "heartbeat")
    s("backup", "heartbeat")
    lab.advance(90)
    prior = s("lead", "evaluate")["task"]
    assert s("backup", "heartbeat")["task"]["recovered_at"]
    assert s("lead", "inbox")["pending"][0]["id"] == prior["id"]
    s("lead", "acknowledge", task_id=prior["id"])
    assert s("admin", "evaluate")["task"]["status"] == "acknowledged"
    lab.advance(90)
    assert s("admin", "evaluate")["task"]["id"] != prior["id"]
