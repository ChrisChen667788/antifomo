"""End-to-end testing with authenticated sessions and temporary storage only."""

import os

import pytest

if os.getenv("AF_ENTERPRISE_TEST") != "1":
    pytest.skip("isolated team opt-in", allow_module_level=True)
from app.main import app
from enterprise_app import create_app
from fastapi.testclient import TestClient
from test_enterprise_assurance_extra import _project
from test_enterprise_assurance_team import Desk
from test_enterprise_briefing import integration as brief
from test_enterprise_resolution_team import finish, seed
from test_enterprise_team import new_client, session, team  # noqa: F401
from test_enterprise_trace import integration as trace
from test_enterprise_vocabulary import integration as terms
from test_r5_commercial_journey import sample_opportunity

FILTER = {"selected": ["rework"], "role": "交付", "outcome": "全部结果"}


def query(desk, q, who="editor"):
    return desk.act(
        "finder", who, "query", question=q, selected=[], role="服务", outcome="全部结果"
    )["result"]


def setup_peer(team, client, auth):  # noqa: F811
    signal, _ = sample_opportunity(team)
    peer = Desk(client, _project(*team, signal, "reference-site"), auth)
    seed(peer)
    assert finish(peer) == "rework"
    return peer


def exercise(team, url, auth, *, preview=False):  # noqa: F811
    generation = int(os.environ["AF_BROWSER_GENERATION"]) if preview else 16
    space = team[1]["space"]
    with new_client("LAB", space, generation) as client:
        d = Desk(client, url, auth)
        d.run("vocabulary", terms)
        if preview:
            setup_peer(team, client, auth)
        else:
            assert query(d, "银杏返场")["routes"] == {"rework": "project"}
            d.act("finder", "admin", "save", **FILTER)
        if generation == 15:
            return
        seed(d)
        finish(d)
        d.run("trace", trace)
        d.run("briefing", brief)
        if preview:
            return
        for module in ("finder", "vocabulary", "trace", "briefing"):
            assert client.get(url + module, headers=auth["external"]).status_code in (
                403,
                404,
            )
        ready = {a["module"] for a in d.get("actions")["ctx"]["journey"] if a["ready"]}
        assert {"trace", "vocabulary", "briefing"} <= ready
        data = d.act("ops", "admin", "export")["result"]["package"]
        assert data["schema"] == "af.partition.12"
        assert not d.act(
            "ops", "admin", "restore", package=data, expected=data["digest"]
        )["result"]["differences"]
        with new_client("LAB", space, 15) as legacy:
            assert (
                legacy.get(url + "briefing", headers=auth["admin"]).status_code == 404
            )
            Desk(legacy, url, auth).send(
                "ops", "admin", {"action": "export"}, expect=409
            )
        d.send("scope", "admin", {"action": "withdraw", "reason": "原依据撤回"})
        assert not {"trace", "briefing"} & {
            a["module"] for a in d.get("actions")["ctx"]["journey"] if a["ready"]
        }
        d.send("briefing", "editor", {"action": "receipt"}, expect=422)
        assert query(d, "银杏返场")["routes"] == {"rework": "project"}


def test_1644_search_rechecks_permission_and_excludes_current(team):  # noqa: F811
    url, auth = session(team)
    space = team[1]["space"]
    with (
        new_client("LAB", space, 15) as client,
        new_client("OTHER", space, 15) as other,
    ):
        peer = setup_peer(team, client, auth)
        d = Desk(client, url, auth)
        d.run("vocabulary", terms)
        q = "银杏返场"
        hit = query(d, q)
        assert hit["cards"][0]["projects"] == 1 and hit["routes"] == {
            "rework": "project"
        }
        assert "工时记录单" not in str(hit) and "200000" not in str(hit)
        assert not query(peer, "返工")["cards"]
        assert not query(Desk(other, url, auth), "返工")["cards"]
        # Existing variance entry receives the same upgraded search.
        assert (
            d.act("variance", "editor", "learn", question=q, role="服务")["result"]
            == hit
        )

        def stage():
            actions = d.get("actions", "admin")["state"]
            return next(m for m in actions["stages"] if m["module"] == "finder")

        before = stage()
        pins = d.act("finder", "editor", "save", **FILTER)["state"]["filters"]
        assert stage() == before
        assert not d.get("finder", "admin")["state"]["filters"]
        d.send(
            "vocabulary",
            "admin",
            {"action": "withdraw", "id": "term-1", "reason": "项目停用"},
        )
        assert "project" not in query(d, q)["routes"].values()
        assert d.act("finder", "editor", "replay", key=pins[0]["key"])["result"][
            "cards"
        ]
        peer.send("signoff", "admin", {"action": "withdraw", "reason": "现场复测"})
        assert not d.act("finder", "editor", "replay", key=pins[0]["key"])["result"][
            "cards"
        ]


def test_1645_concurrent_vocabulary_withdrawal_blocks_stale_result(team):  # noqa: F811
    url, auth = session(team)
    space = team[1]["space"]
    calls = []

    def delayed(text):
        calls.append(text)
        with new_client("LAB", space, 15) as peer:
            Desk(peer, url, auth).send(
                "vocabulary",
                "admin",
                {"action": "withdraw", "id": "term-1", "reason": "术语停用"},
            )

    candidate = create_app("LAB", generation=15, spaces=[space], finder_model=delayed)
    candidate.dependency_overrides.update(app.dependency_overrides)
    with TestClient(candidate) as client:
        d = Desk(client, url, auth)
        d.run("vocabulary", terms)
        d.send(
            "finder",
            "editor",
            {
                "action": "query",
                "question": "刚才那个还有吗",
                "role": "交付",
                "selected": [],
                "outcome": "全部结果",
            },
            expect=409,
        )
        assert calls == ["刚才那个还有吗"] and not d.get("finder")["state"]["terms"]


def test_1648_live_handoff_and_revocation(team):  # noqa: F811
    exercise(team, *session(team))
