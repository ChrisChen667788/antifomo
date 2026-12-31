"""V19 invitation isolation and source-side consent, through real team sessions."""

import os

import pytest

if os.getenv("AF_ENTERPRISE_TEST") != "1":
    pytest.skip("isolated team opt-in", allow_module_level=True)

from test_enterprise_assurance_extra import _project
from test_enterprise_assurance_team import Desk
from test_enterprise_calibration import TERM, integration
from test_enterprise_semantic_team import ask
from test_enterprise_team import new_client, session, team  # noqa: F401
from test_r5_commercial_journey import sample_opportunity


def test_two_projects_and_recall(team):  # noqa: F811
    url, auth = session(team)
    with new_client("LAB", team[1]["space"], 19) as client:
        desk = Desk(client, url, auth)
        for name in ("lake", "island"):
            signal, _ = sample_opportunity(team)
            peer = Desk(client, _project(*team, signal, name), auth)
            peer.run("calibration", integration)
            peer.act("calibration", "admin", "share")
            assert ask(desk, TERM)["guidance"]["origin"] != "peers"
            peer.act("calibration", "editor", "share")
        x = ask(desk, TERM)
        assert x["guidance"]["origin"] == "peers" and not x["routes"]
        assert x["guidance"]["options"] == ["rework"] and TERM not in str(x)
        assert ask(desk, TERM, "销售")["guidance"]["origin"] != "peers"
        assert not desk.get("finder", "editor")["state"]["filters"]
        peer.act("calibration", "admin", "unshare")
        assert ask(desk, TERM)["guidance"]["origin"] != "peers"
        assert client.get(url + "finder", headers=auth["external"]).status_code in (
            403,
            404,
        )
        snap = desk.act("ops", "admin", "export")["result"]["package"]
        assert snap["schema"] == "af.partition.14" and "practicum" not in str(snap)
        assert not desk.act(
            "ops", "admin", "restore", package=snap, expected=snap["digest"]
        )["result"]["differences"]


def test_separate_experiment_arms(team):  # noqa: F811
    url, auth = session(team)
    with new_client("LAB", team[1]["space"], 19) as client:
        d = Desk(client, url, auth)
        d.act("practicum", "admin", "invite")
        assert d.get("practicum")["ctx"]["rev"] == 1
        with new_client("LAB", team[1]["space"], 18) as old:
            olddesk = Desk(old, url, auth)
            assert olddesk.get("practicum")["ctx"]["rev"] == 0
            olddesk.act("practicum", "admin", "invite")
        assert d.get("practicum")["ctx"]["rev"] == 1
