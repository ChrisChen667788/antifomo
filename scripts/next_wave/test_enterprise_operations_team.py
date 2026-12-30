"""Authenticated field release scenarios. Requires a dedicated synthetic team database."""

import os

import pytest

if os.getenv("AF_ENTERPRISE_TEST") != "1":
    pytest.skip("explicit isolated team suite", allow_module_level=True)

from enterprise_fulfil_trial import journey
from test_enterprise_pursuit import advance
from test_enterprise_response import integration
from test_enterprise_team import new_client, pack, session, team  # noqa: F401


def test_1048_operations_flow(team):  # noqa: F811
    exercise(team, *session(team))


def exercise(team, url, auth, *, preview=False):  # noqa: F811
    """Build a linked synthetic project, optionally stop before withdrawal for UI checks."""
    space = team[1]["space"]
    with new_client("LAB" if preview else "SG", space, 10) as c:

        def get(part, who="admin", client=c):
            r = client.get(url + part, headers=auth[who])
            assert r.status_code == 200, (part, who, r.text[:100])
            assert not any(k.startswith("_") for k in r.json()["ctx"])
            return r.json()

        def send(part, who, cmd):
            data = get(part, who)
            body = {**pack(data, cmd["action"]), "cmd": cmd}
            r = c.post(url + part, headers=auth[who], json=body)
            assert r.status_code == 200, (part, who, cmd["action"], r.text[:100])
            return r.json()

        def act(part, who, action, **kw):
            return send(part, who, pack(get(part, who), action, **kw)["cmd"])

        for part in ("sourcing", "strategy", "success", "actions", "library"):
            assert c.get(url + part, headers=auth["external"]).status_code in (403, 404)
        ids = {get("pursuit", who)["ctx"]["actor"]: who for who in ("admin", "editor")}
        stale = pack(get("pursuit"), "demo")
        from test_enterprise_sourcing import approve
        from test_enterprise_strategy import integration as strategize
        from test_enterprise_success import integration as review

        lead = approve(
            lambda who, cmd: send("sourcing", who, cmd),
            lambda who: get("sourcing", who),
        )
        act("pursuit", "admin", "accept_source", stamp=lead["stamp"])
        advance(
            lambda who, cmd: send("pursuit", who, cmd), lambda who: get("pursuit", who)
        )
        assert (
            c.post(url + "pursuit", json=stale, headers=auth["admin"]).status_code
            == 409
        )
        integration(
            lambda who: get("response", who),
            lambda who, cmd: send("response", who, cmd),
        )
        strategize(
            lambda who: get("strategy", who),
            lambda who, cmd: send("strategy", who, cmd),
            linked=True,
            with_response=True,
        )
        hand = act("response", "admin", "manifest")["result"]["handover"]
        for actor, cmd in journey(hand, *list(ids)):
            send("fulfil", ids[actor], cmd)
        review(
            lambda who: get("success", who), lambda who, cmd: send("success", who, cmd)
        )
        act("library", "editor", "adopt")
        published = act("library", "admin", "publish_card", note="核对验收与复验凭据")
        assert all(step["ready"] for step in published["ctx"]["journey"])
        assert len(get("library", "editor")["state"]["cards"]) == 1
        init = get("actions")
        assert len(init["state"]["stages"]) == 7
        task = act(
            "actions",
            "admin",
            "delegate",
            owner=get("actions", "editor")["ctx"]["actor"],
            title="核对下次续约窗口与关键联系人",
        )
        assert task["result"]["status"] == "new"
        if preview:
            second_project(team, url, auth)
            return
        act("actions", "editor", "claim")
        act(
            "actions",
            "editor",
            "submit_work",
            result="确认最新客户回顾记录",
            proof="a" * 64,
        )
        done = act(
            "actions",
            "admin",
            "inspect",
            approve=True,
            note="核对复验记录完整",
            proof="b" * 64,
        )
        assert not done["state"]["queue"]
        snap = act("ops", "admin", "export")["result"]["package"]
        assert snap["schema"] == "af.partition.6"
        assert all(
            "coach" not in r["modules"] and "library" in r["modules"]
            for r in snap["projects"]
        )
        for gen, part in ((8, "strategy"), (9, "actions")):
            with new_client("SG", space, gen) as old:
                assert old.get(url + part, headers=auth["admin"]).status_code == 404
                body = pack(get("ops", client=old), "export")
                assert (
                    old.post(url + "ops", headers=auth["admin"], json=body).status_code
                    == 409
                )
        act("ops", "admin", "restore", package=snap, expected=snap["digest"])
        assert all(step["ready"] for step in get("library")["ctx"]["journey"])
        act("response", "admin", "withdraw", reason="撤回交接")
        remaining = {
            x["module"] for x in get("actions")["ctx"]["journey"] if x["ready"]
        }
        assert not remaining.intersection(
            {"success", "strategy", "fulfil", "library", "response"}
        )


def test_1025_authorized_queue(team):  # noqa: F811
    origin, auth = session(team)
    peer = second_project(team, origin, auth)
    assert not peer["items"]


def second_project(team, origin, auth):  # noqa: F811
    from test_r5_commercial_journey import sample_opportunity

    signal, opp = sample_opportunity(team)
    ask, ids = team
    other = ask(
        "editor",
        "POST",
        "/api/commercial/accounts",
        {
            "space_id": ids["space"],
            "name": "第二合成工厂",
            "signal_ids": [signal["id"]],
            "idempotency_key": "buyer-two",
        },
    )
    assert other.is_success
    made = ask(
        "editor",
        "POST",
        "/api/commercial/opportunities",
        {
            "space_id": ids["space"],
            "account_id": other.json()["id"],
            "signal_id": signal["id"],
            "title": "第二个服务项目",
            "owner_id": ids["editor"],
            "next_action": "核对其他项目经验",
            "reason": "跨项目演练",
            "idempotency_key": "deal-two",
        },
    )
    assert made.is_success, (made.status_code, list(opp))
    dest = origin.replace(opp["id"], made.json()["id"])
    with new_client("LAB", ids["space"], 10) as client:

        def read(url, who):
            res = client.get(url + "actions", headers=auth[who])
            assert res.status_code == 200
            return res.json()

        data = read(dest, "admin")
        cmd = pack(data, "delegate", owner=ids["editor"], title="安排验收")
        res = client.post(dest + "actions", headers=auth["admin"], json=cmd)
        assert res.status_code == 200, res.text[:100]
        peer = read(origin, "editor")["state"]
        assert peer["projects"] == 2 and peer["queue"][0]["mine"]
        assert "proof" not in peer["queue"][0]
        with new_client("SG", ids["space"], 10) as foreign:
            assert (
                foreign.get(origin + "actions", headers=auth["editor"]).json()["state"][
                    "queue"
                ]
                == []
            )
        return peer


def test_1040_http_selection_uses_current_pack(team):  # noqa: F811
    url, auth = session(team)
    with new_client("LAB", team[1]["space"], 10) as client:

        def do(who, action, **kw):
            path = url + "library"
            page = client.get(path, headers=auth[who]).json()
            return client.post(path, json=pack(page, action, **kw), headers=auth[who])

        assert do("admin", "excerpt").status_code == 200
        assert do("editor", "publish_card", note="复核同意").status_code == 200
        params = {
            "role": "服务",
            "sector": "",
            "query": "关单",
            "limit": 6,
            "budget": 8192,
            "reserve": 2048,
        }
        data = do("admin", "pack_cards", **params).json()["result"]
        params.update(stamp=data["stamp"], keys=[data["citations"][0]["key"]])
        result = do("admin", "order_selected", **params)
        assert result.status_code == 200, result.text[:120]
        assert result.json()["result"]["reason"] == "not_configured"
        params.update(query="另一个关单问题")
        assert do("admin", "order_selected", **params).status_code == 422
