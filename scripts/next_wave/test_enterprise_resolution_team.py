"""Two users, reversible snapshots and live authorization on synthetic opportunities."""

import os

import pytest

if os.getenv("AF_ENTERPRISE_TEST") != "1":
    pytest.skip("isolated team opt-in", allow_module_level=True)

from test_enterprise_assurance_extra import _project
from test_enterprise_assurance_team import Desk
from test_enterprise_estimate import integration as price
from test_enterprise_mutual import integration as plan
from test_enterprise_pilot import integration as pilot
from test_enterprise_rollout import integration as rollout
from test_enterprise_scope import integration as scope
from test_enterprise_signoff import integration as sign
from test_enterprise_team import new_client, session, team  # noqa: F401
from test_r5_commercial_journey import sample_opportunity
from test_r20_pursuit_duty import group  # noqa: F401


def seed(desk, gen=14, linked=False):
    if linked:
        desk.run("mutual", plan)
        desk.run("pilot", pilot)
        desk.run("rollout", rollout)
    desk.run("scope", lambda send, get: scope(send, get, linked=linked))
    desk.run("estimate", price)
    if gen == 14:
        desk.run("signoff", sign)


def finish(desk):
    def act(action, **kw):
        return desk.act("variance", "editor", action, **kw)

    state = act("open")["state"]
    assert state["available"]["cost"] == 200000
    act(
        "allocate",
        cause="rework" if state["gap"] else "stable",
        proof="返工工时记录单 P-04",
    )
    act("assign", remedy="按共同确认的样本复测门店")
    act("measure", before=80, after=45, evidence="门店工单重测 S-09")
    final = desk.act(
        "variance",
        "admin",
        "review",
        approve=True,
        share=True,
        reason="逐条复查改造证据",
    )
    assert final["state"]["phase"] == "closed"
    return final["state"]["current"]["lines"][0]["cause"]


def exercise(team, url, auth, *, preview=False):  # noqa: F811
    generation = int(os.environ["AF_BROWSER_GENERATION"]) if preview else 14
    space = team[1]["space"]
    with new_client("LAB", space, generation) as client:
        desk = Desk(client, url, auth)
        seed(desk, generation, linked=not preview)
        if preview:
            return
        finish(desk)
        modules = {"scope", "estimate", "signoff", "variance"}

        def ready():
            return {
                row["module"]
                for row in desk.get("actions")["ctx"]["journey"]
                if row["ready"]
            }

        assert modules | {"mutual", "pilot", "rollout"} <= ready()
        for name in modules:
            assert client.get(url + name, headers=auth["external"]).status_code in (
                403,
                404,
            )
        snapshot = desk.act("ops", "admin", "export")["result"]["package"]
        assert snapshot["schema"] == "af.partition.10"
        assert all(
            snapshot["projects"][0]["modules"][k]["revision"] > 1 for k in modules
        )
        assert not desk.act(
            "ops", "admin", "restore", package=snapshot, expected=snapshot["digest"]
        )["result"]["differences"]
        with new_client("LAB", space, 13) as prior:
            assert prior.get(url + "signoff", headers=auth["admin"]).status_code == 404
            assert (
                Desk(prior, url, auth).get("estimate")["state"]["phase"] == "accepted"
            )
            Desk(prior, url, auth).send(
                "ops", "admin", {"action": "export"}, expect=409
            )
        desk.send(
            "mutual", "admin", {"action": "withdraw", "reason": "客户变更采购路径"}
        )
        assert not ready() & (modules | {"mutual", "pilot", "rollout"})
        assert desk.get("variance")["state"]["phase"] == "stale"
        desk.send("estimate", "editor", {"action": "brief"}, expect=422)


def test_1444_peer_only_authorized_lessons(team, group):  # noqa: F811
    url, auth = session(team)
    request, ids = team
    signal, _ = sample_opportunity(team)
    auth["engineer"] = {
        "authorization": group["req"](
            "engineer", "GET", "/api/commercial/spaces"
        ).request.headers["authorization"]
    }
    space = ids["space"]
    with (
        new_client("LAB", space, 14) as client,
        new_client("OTHER", space, 14) as other,
    ):
        primary = Desk(client, url, auth)
        peer = Desk(client, _project(request, ids, signal, "variance"), auth)
        seed(peer)
        cause = finish(peer)

        def search(desk, who="editor"):
            return desk.act(
                "variance", who, "learn", question="返工还是持平", role="交付"
            )["result"]

        assert search(peer)["cards"] == []
        result = search(primary)
        assert [x["cause"] for x in result["cards"]] == [cause] and "门店" not in str(
            result
        )
        assert "200000" not in str(result) and "工单重测" not in str(result)
        assert search(Desk(other, url, auth))["cards"] == []
        restricted = peer.get("variance", "engineer")["state"]
        assert restricted["phase"] == "restricted" and "current" not in restricted
        assert search(primary, "engineer") == result
        peer.send(
            "signoff", "admin", {"action": "withdraw", "reason": "门店需重新验收"}
        )
        assert not search(primary)["cards"]


def test_1445_stage_delegation(team):  # noqa: F811
    url, auth = session(team)
    space = team[1]["space"]
    with new_client("LAB", space, 14) as client, new_client("LAB", space, 12) as prior:
        d = Desk(client, url, auth)
        seed(d)
        finish(d)
        stage = next(
            row
            for row in d.get("actions")["state"]["stages"]
            if row["module"] == "variance"
        )
        pending = d.act(
            "actions",
            "admin",
            "delegate",
            stage="variance",
            stamp=stage["stamp"],
            title="复查门店整改",
        )
        assert pending["state"]["items"][0]["phase"] == "new"
        assert not Desk(prior, url, auth).get("actions")["state"]["items"]
        d.send("scope", "admin", {"action": "withdraw", "reason": "新增范围变更"})
        assert d.get("actions")["state"]["items"][0]["phase"] == "stale"


def test_1448_scope_to_margin_revocation(team):  # noqa: F811
    exercise(team, *session(team))
