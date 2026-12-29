"""Authenticated field release scenarios. Requires a dedicated synthetic team database."""

import os

import pytest

if os.getenv("AF_ENTERPRISE_TEST") != "1":
    pytest.skip("explicit isolated team suite", allow_module_level=True)

from enterprise_fulfil_trial import journey
from test_enterprise_pursuit import advance
from test_enterprise_response import integration
from test_enterprise_team import new_client, pack, session, team  # noqa: F401


def test_field_flow(team):  # noqa: F811
    exercise(team, *session(team))


def exercise(team, url, auth, *, preview=False):  # noqa: F811
    """Build a linked synthetic project, optionally stop before withdrawal for UI checks."""
    space = team[1]["space"]
    with new_client("LAB" if preview else "SG", space, 8) as c:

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

        for part in ("pursuit", "response", "fulfil", "library"):
            assert c.get(url + part, headers=auth["external"]).status_code in (403, 404)
        ids = {get("pursuit", who)["ctx"]["actor"]: who for who in ("admin", "editor")}
        stale = pack(get("pursuit"), "demo")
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
        hand = act("response", "admin", "manifest")["result"]["handover"]
        for actor, cmd in journey(hand, *list(ids)):
            send("fulfil", ids[actor], cmd)
        act("library", "editor", "adopt")
        published = act("library", "admin", "publish_card", note="核对验收与复验凭据")
        assert all(step["ready"] for step in published["ctx"]["journey"])
        assert len(get("library", "editor")["state"]["cards"]) == 1
        if preview:
            return
        snap = act("ops", "admin", "export")["result"]["package"]
        assert snap["schema"] == "af.partition.4"
        assert all(
            "coach" not in r["modules"] and "library" in r["modules"]
            for r in snap["projects"]
        )
        for gen, part in ((6, "pursuit"), (7, "fulfil")):
            with new_client("SG", space, gen) as old:
                assert old.get(url + part, headers=auth["admin"]).status_code == 404
                body = pack(get("ops", client=old), "export")
                assert (
                    old.post(url + "ops", headers=auth["admin"], json=body).status_code
                    == 409
                )
        act("ops", "admin", "restore", package=snap, expected=snap["digest"])
        assert all(step["ready"] for step in get("library")["ctx"]["journey"])
        act("library", "admin", "excerpt")
        act("library", "editor", "publish_card", note="独立核验")
        act("response", "admin", "withdraw", reason="撤回交付范围")
        hidden = get("library", "editor")
        assert [card["title"] for card in hidden["state"]["cards"]] == [
            "工单复验与客户确认"
        ]
        assert not any(step["ready"] for step in hidden["ctx"]["journey"][1:])


def test_authorized_two_project_extract(team):  # noqa: F811
    from enterprise_library import sample
    from test_r5_commercial_journey import sample_opportunity

    origin, auth = session(team)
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
    assert dest != origin
    with new_client("SG", ids["space"], 8) as c:

        def view(url, who="admin"):
            return c.get(url + "library", headers=auth[who]).json()

        def go(url, who, name, status=200, **kw):
            body = pack(view(url, who), name)
            body["cmd"].update(kw)
            result = c.post(url + "library", headers=auth[who], json=body)
            assert result.status_code == status, (name, who, result.text[:90])
            return result.json()

        go(
            origin,
            "admin",
            "excerpt",
            data={
                **sample(),
                "share": True,
                "source": "不得共享的背景。" + sample()["quote"],
                "start": len("不得共享的背景。"),
            },
        )
        go(dest, "editor", "connect_source", 422, project=opp["id"])
        go(dest, "admin", "connect_source", project=opp["id"])
        assert not view(dest)["state"]["cards"]
        go(origin, "editor", "publish_card", note="授权引文")
        result = view(dest, "editor")
        assert "不得共享的背景" not in str(result)
        (card,) = result["state"]["cards"]
        ref = {"key": card["key"], "stamp": card["stamp"]}
        go(dest, "editor", "use_card", instruction="联系客户核对", **ref)
        go(origin, "admin", "withdraw_card", reason="规范更改", **ref)
        lost = view(dest, "editor")["state"]
        assert not lost["cards"] and not lost["usage"][0]["current"]
        go(dest, "editor", "resolve_card", 422, **ref)
        go(dest, "admin", "disconnect_source", project=lost["sources"][0]["link"])
        assert not view(dest)["state"]["sources"]
