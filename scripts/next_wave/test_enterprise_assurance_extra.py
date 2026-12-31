"""Cross-generation procurement and role-scoped sales meetings on migrated test data."""

import os
from datetime import date, timedelta

import pytest

if os.getenv("AF_ENTERPRISE_TEST") != "1":
    pytest.skip("isolated team opt-in", allow_module_level=True)

from test_enterprise_assurance_team import Desk
from test_enterprise_mutual import integration as plan
from test_enterprise_pursuit import advance
from test_enterprise_team import new_client, session, team  # noqa: F401
from test_r5_commercial_journey import sample_opportunity
from test_r20_pursuit_duty import group  # noqa: F401


def test_procurement_handoff_and_source_withdrawal(team):  # noqa: F811
    url, auth = session(team)
    space = team[1]["space"]
    with new_client("LAB", space, 7) as old, new_client("LAB", space, 11) as new:
        source, desk = Desk(old, url, auth), Desk(new, url, auth)
        lead = source.run("pursuit", advance)
        assert old.get(url + "mutual", headers=auth["editor"]).status_code == 404
        desk.send(
            "mutual",
            "admin",
            {"action": "import_pursuit", "stamp": lead["stamp"]},
            expect=422,
        )
        approved = desk.run("mutual", lambda send, get: plan(send, get, linked=True))
        state = approved["state"]
        assert state["linked"] and state["phase"] == "approved"
        handoff = state["handoff"]
        for key in ("owner", "title", "due"):
            assert handoff[key] == lead[key]
        assert desk.act("mutual", "editor", "handoff")["result"]["handoff"] == handoff
        assert {"mutual", "pursuit"} <= {
            row["module"] for row in approved["ctx"]["journey"] if row["ready"]
        }

        source.act(
            "pursuit", "admin", "withdraw", reason="采购方撤回公告", reference="7" * 64
        )
        after = desk.get("mutual", "editor")
        assert after["state"]["phase"] == "stale" and not after["state"].get("handoff")
        assert not {"mutual", "pursuit"}.intersection(
            row["module"] for row in after["ctx"]["journey"] if row["ready"]
        )
        desk.send(
            "mutual",
            "editor",
            {"action": "handoff", "stamp": handoff["stamp"]},
            expect=422,
        )


def _project(request, ids, signal, name):
    account = request(
        "editor",
        "POST",
        "/api/commercial/accounts",
        {
            "space_id": ids["space"],
            "name": f"合成工厂{name}",
            "signal_ids": [signal["id"]],
            "idempotency_key": f"buyer-{name}",
        },
    )
    assert account.is_success
    project = request(
        "editor",
        "POST",
        "/api/commercial/opportunities",
        {
            "space_id": ids["space"],
            "account_id": account.json()["id"],
            "signal_id": signal["id"],
            "title": f"合成项目{name}",
            "owner_id": ids["editor"],
            "next_action": "核对预测依据",
            "reason": "跨项目例会",
            "idempotency_key": f"opportunity-{name}",
        },
    )
    assert project.is_success
    return f"/api/commercial/opportunities/{project.json()['id']}/enterprise/"


def _approve(desk, horizon, amount, probability, currency="CNY", author="editor"):
    desk.act(
        "outlook",
        author,
        "propose",
        currency=currency,
        horizon=horizon,
        amount=amount,
        probability=probability,
        evidence="合成客户已排定现场评审",
        quote="现场评审",
        locator="会议纪要 第 1 页",
        reason="复核签约日期",
    )
    result = desk.act("outlook", "admin", "decide", approve=True, note="核对原文与日期")
    assert result["state"]["phase"] == "已复核"


def test_meeting_respects_project_roles_currency_and_period(team, group):  # noqa: F811
    url, auth = session(team)
    request, ids = team
    auth["engineer"] = {
        "authorization": group["req"](
            "engineer", "GET", "/api/commercial/spaces"
        ).request.headers["authorization"]
    }
    signal, _ = sample_opportunity(team)
    with new_client("LAB", ids["space"], 12) as client:
        base = Desk(client, url, auth)
        horizon = base.forecast(amount=10000, probability=6000)["state"]["current"][
            "horizon"
        ]
        later = (date.fromisoformat(horizon) + timedelta(days=10)).isoformat()
        peer, foreign, deferred, private = (
            Desk(client, _project(request, ids, signal, name), auth)
            for name in ("peer", "foreign", "deferred", "private")
        )
        _approve(peer, horizon, 20000, 5000)
        _approve(foreign, horizon, 40000, 5000, "USD")
        _approve(deferred, later, 80000, 5000)

        # Restrict this single opportunity before a different editor files a valid forecast.
        staff = private.url.removesuffix("/enterprise/") + "/staffing"
        revision = request("admin", "GET", staff).json()["revision"]
        change = request(
            "admin",
            "POST",
            staff,
            {
                "expected_revision": revision,
                "action": "scope",
                "role": "sa",
                "members_only": True,
                "idempotency_key": "private-project-scope",
            },
        )
        assert change.is_success
        _approve(private, horizon, 160000, 5000, author="engineer")
        for who in ("editor", "external"):
            assert client.get(
                private.url + "outlook", headers=auth[who]
            ).status_code in {403, 404}

        def meeting(desk, who="editor", currency="CNY", cutoff=horizon):
            return desk.act(
                "outlook",
                who,
                "meeting",
                currency=currency,
                horizon=cutoff,
                target=30000,
            )["result"]["meeting"]

        report = meeting(base)
        assert report == meeting(peer)
        assert report["open"] == 2 and report["closed"] == 0 and not report["limited"]
        assert report["tier_counts"] == {"管道": 2} and report["gross"] == 30000
        assert report["pipeline"] == report["projected"] == 16000
        assert report["shortfall"] == 14000 and report["stress_gap"] == 24000
        assert report["excluded"] == {"异期间": 1, "异币种": 1}
        elevated = meeting(base, "admin")
        assert elevated["open"] == 3 and elevated["gross"] == 190000
        assert (
            elevated["projected"] == 96000
            and elevated["excluded"] == report["excluded"]
        )
        assert meeting(base, currency="USD")["projected"] == 20000
        assert meeting(base, cutoff=later)["projected"] == 40000
        with new_client("SG", ids["space"], 12) as regional:
            other = Desk(regional, url, auth)
            _approve(other, horizon, 320000, 5000)
            assert meeting(other)["open"] == 1 and meeting(other)["gross"] == 320000
            assert report == meeting(base)
