"""V17–18 integration using isolated authenticated users and no third-party API."""

import os

import pytest

if os.getenv("AF_ENTERPRISE_TEST") != "1":
    pytest.skip("isolated team opt-in", allow_module_level=True)
from app.main import app
from enterprise_app import create_app
from fastapi.testclient import TestClient
from test_enterprise_assurance_team import Desk
from test_enterprise_calibration import integration as calibrate
from test_enterprise_practicum import integration as practice
from test_enterprise_retrieval_team import setup_peer
from test_enterprise_team import new_client, session, team  # noqa: F401

CASE = "验收打回，原厂账号没给，客户还要免费加一套接口"
GOLD = ["dependency", "rework", "scope"]


def start(d):
    a = d.act("fieldcheck", "admin", "open")
    assert a["state"]["phase"] == "pending"
    b = d.act("fieldcheck", "editor", "confirm", consent=True)
    assert b["state"]["phase"] == "open"
    return b


def ask(d, q, role="交付"):
    return d.act("finder", "editor", "query", role=role, question=q)["result"]


def exercise(team, url, auth, *, preview=False):  # noqa: F811
    generation = int(os.environ["AF_BROWSER_GENERATION"]) if preview else 18
    space = team[1]["space"]
    with new_client("LAB", space, generation) as client:
        d = Desk(client, url, auth)
        setup_peer(team, client, auth)
        start(d)
        if generation == 17:
            return
        d.run("calibration", calibrate)
        assert ask(d, "白鹭折返")["routes"] == {"rework": "reviewed"}
        assert ask(d, "白鹭折返")["cards"][0]["projects"] == 1
        assert not ask(d, "白鹭折返", "销售")["routes"]
        found = ask(d, CASE)
        assert (
            sorted(found["routes"]) == GOLD and found["cards"][0]["cause"] == "rework"
        )
        if preview:
            return
        d.run("practicum", practice)
        snap = d.act("ops", "admin", "export")["result"]["package"]
        assert snap["schema"] == "af.partition.14" and "practicum" not in str(snap)
        assert not d.act(
            "ops", "admin", "restore", package=snap, expected=snap["digest"]
        )["result"]["differences"]
        with new_client("LAB", space, 17) as older:
            Desk(older, url, auth).send(
                "ops", "admin", {"action": "export"}, expect=409
            )
            assert (
                older.get(url + "practicum", headers=auth["admin"]).status_code == 404
            )
        d.act("calibration", "admin", "withdraw", reason="口径变化")
        assert not ask(d, "白鹭折返")["routes"]
        for module in ("fieldcheck", "calibration", "practicum"):
            assert client.get(url + module, headers=auth["external"]).status_code in (
                403,
                404,
            )


def test_1844_read_only_comparison_two_sessions(team):  # noqa: F811
    url, auth = session(team)
    space = team[1]["space"]
    with new_client("LAB", space, 17) as client:
        d = Desk(client, url, auth)
        b = start(d)
        submitted = d.act(
            "fieldcheck",
            "editor",
            "compare",
            expected=GOLD,
            redacted=True,
            question=CASE,
        )
        assert submitted["ctx"]["rev"] == b["ctx"]["rev"]
        assert submitted["result"]["comparison"]["candidate"]["exact"]
        assert CASE not in str(submitted)
        assert CASE not in str(d.act("ops", "admin", "export"))
        d.act("fieldcheck", "editor", "close")
        assert d.get("fieldcheck")["state"]["phase"] == "closed"
        with new_client("LAB", space, 16) as old:
            assert old.get(url + "fieldcheck", headers=auth["admin"]).status_code == 404
            Desk(old, url, auth).send("ops", "admin", {"action": "export"}, expect=409)


def test_1845_withdraw_while_vector_pending(team):  # noqa: F811
    url, auth = session(team)
    space = team[1]["space"]
    calls = []

    def delay(q):
        calls.append(q)
        with new_client("LAB", space, 18) as peer:
            Desk(peer, url, auth).act(
                "calibration", "admin", "withdraw", reason="口径变化"
            )

    server = create_app("LAB", generation=18, spaces=[space], finder_model=delay)
    server.dependency_overrides.update(app.dependency_overrides)
    with TestClient(server) as client:
        d = Desk(client, url, auth)
        d.run("calibration", calibrate)
        d.send(
            "finder",
            "editor",
            {
                "action": "query",
                "role": "交付",
                "question": "项目乌桕的情况如何",
                "selected": [],
                "outcome": "全部结果",
            },
            expect=409,
        )
        assert len(calls) == 1 and not d.get("calibration")["state"]["enabled"]


def test_1848_feedback_to_trial_and_restore(team):  # noqa: F811
    exercise(team, *session(team))
