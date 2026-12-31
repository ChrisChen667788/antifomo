"""Exercise candidate HTTP contracts in the isolated, migrated team fixture."""

import os

import pytest

if os.getenv("AF_ENTERPRISE_TEST") != "1":
    pytest.skip("isolated team opt-in", allow_module_level=True)

from app.main import app
from enterprise_app import create_app
from fastapi.testclient import TestClient
from test_enterprise_mutual import integration as plan
from test_enterprise_pilot import integration as prove
from test_enterprise_rollout import integration as deliver
from test_enterprise_team import new_client, pack, session, team  # noqa: F401


class Desk:
    def __init__(self, client, url, auth):
        self.client, self.url, self.auth = client, url, auth

    def get(self, part, who="admin"):
        r = self.client.get(self.url + part, headers=self.auth[who])
        assert r.status_code == 200, (part, who, r.status_code)
        assert not any(k.startswith("_") for k in r.json()["ctx"])
        assert '"_grant"' not in r.text and '"_tickets"' not in r.text
        return r.json()

    def send(self, part, who, cmd, *, expect=200):
        data = self.get(part, who)
        body = {**pack(data, cmd["action"]), "cmd": cmd}
        r = self.client.post(self.url + part, headers=self.auth[who], json=body)
        assert r.status_code == expect, (part, who, cmd["action"], r.status_code)
        return r.json()

    def act(self, part, who, action, **kw):
        return self.send(part, who, pack(self.get(part, who), action, **kw)["cmd"])

    def run(self, part, exercise):
        return exercise(
            lambda who, cmd: self.send(part, who, cmd), lambda who: self.get(part, who)
        )

    def forecast(self, tier="管道", amount=15800000, probability=8300):
        pins = self.get("outlook")["state"]["pins"] if tier == "承诺" else {}
        self.act(
            "outlook",
            "editor",
            "propose",
            tier=tier,
            amount=amount,
            probability=probability,
            pins=pins,
            evidence="客户已确认试点验收，待采购签字。",
            quote="待采购签字",
            locator="合成纪要 第 3 页",
            reason="已排定采购评审",
        )
        return self.act(
            "outlook", "admin", "decide", approve=True, note="对照原件与日期"
        )


def exercise(team, url, auth, *, preview=False):  # noqa: F811
    generation = int(os.environ["AF_BROWSER_GENERATION"]) if preview else 12
    space = team[1]["space"]
    with new_client("LAB", space, generation) as c:
        desk = Desk(c, url, auth)
        for name in ("mutual", "pilot", "rollout", "outlook"):
            assert c.get(url + name, headers=auth["external"]).status_code in {403, 404}
        desk.run("mutual", plan)
        desk.run("pilot", prove)
        if generation == 11:
            return
        desk.run("rollout", deliver)
        state = desk.forecast(tier="承诺")
        assert len(state["state"]["pins"]) == 3 and state["state"]["phase"] == "已复核"
        previous = {s["module"] for s in state["ctx"]["journey"] if s["ready"]}
        stages = {"mutual", "pilot", "rollout", "outlook"}
        assert stages <= previous
        if preview:
            return
        assert (
            desk.act("outlook", "editor", "meeting")["result"]["meeting"]["open"] == 1
        )
        snap = desk.act("ops", "admin", "export")["result"]["package"]
        assert snap["schema"] == "af.partition.8"
        assert all(
            snap["projects"][0]["modules"][name]["revision"] > 0 for name in stages
        )
        assert not desk.act(
            "ops", "admin", "restore", package=snap, expected=snap["digest"]
        )["result"]["differences"]
        with new_client("LAB", space, 11) as old:
            assert old.get(url + "rollout", headers=auth["admin"]).status_code == 404
            assert len(Desk(old, url, auth).get("mutual")["ctx"]["journey"]) == 9
            Desk(old, url, auth).send("ops", "admin", {"action": "export"}, expect=409)
        desk.send("mutual", "admin", {"action": "withdraw", "reason": "客户调整目标"})
        assert desk.get("pilot")["state"]["phase"] == "stale"
        assert desk.get("rollout")["state"]["phase"] == "stale"
        fresh = desk.get("outlook")
        assert fresh["state"]["phase"] == "待重报"
        assert not stages.intersection(
            s["module"] for s in fresh["ctx"]["journey"] if s["ready"]
        )
        assert not desk.act("outlook", "editor", "meeting")["result"]["meeting"]["open"]


def test_1248_plan_to_delivery_and_revocation(team):  # noqa: F811
    exercise(team, *session(team))


def test_1245_new_task_stages_coexist_with_legacy(team):  # noqa: F811
    url, auth = session(team)
    space = team[1]["space"]
    with new_client("LAB", space, 11) as c, new_client("LAB", space, 10) as old:
        desk = Desk(c, url, auth)
        stage = next(
            x for x in desk.get("actions")["state"]["stages"] if x["module"] == "mutual"
        )
        pending = desk.act(
            "actions",
            "admin",
            "delegate",
            stage="mutual",
            stamp=stage["stamp"],
            title="复核决策日期",
        )
        assert pending["state"]["items"][0]["phase"] == "new"
        assert not Desk(old, url, auth).get("actions")["state"]["items"]
        Desk(old, url, auth).send(
            "actions",
            "editor",
            {"action": "claim", "id": pending["result"]["id"], "version": 1},
            expect=422,
        )
        assert old.get(url + "mutual", headers=auth["editor"]).status_code == 404
        desk.act("mutual", "admin", "demo")
        assert desk.get("actions")["state"]["items"][0]["phase"] == "stale"
        desk.act("actions", "admin", "rebase", title="复核新排期", reason="计划调整")
        assert desk.act("actions", "editor", "claim")["result"]["status"] == "active"


def test_1243_outlook_revoked_while_worker_runs(team):  # noqa: F811
    url, auth = session(team)
    space = team[1]["space"]
    changed = []

    def rank(p):
        if not changed:
            with new_client("LAB", space, 12) as other:
                changed.append(
                    Desk(other, url, auth).act(
                        "outlook", "editor", "withdraw", note="依据已撤销"
                    )
                )
        return {"stamp": p["stamp"], "selection": ["buyer", "pilot"]}

    candidate = create_app("LAB", generation=12, spaces=[space], local_ranker=rank)
    candidate.dependency_overrides.update(app.dependency_overrides)
    with TestClient(candidate) as client:
        desk = Desk(client, url, auth)
        row = desk.forecast()["state"]
        reply = desk.send(
            "outlook",
            "editor",
            {
                "action": "compare_signals",
                "question": "买方谁拍板",
                "keys": ["buyer", "pilot"],
                "stamp": row["signals"]["stamp"],
                "budget": 3000,
            },
            expect=409,
        )
        assert changed and reply == {"detail": {"code": "conflict"}}
        assert desk.get("outlook")["state"]["phase"] == "已撤回"
