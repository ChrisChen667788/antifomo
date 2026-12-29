"""Run with AF_ENTERPRISE_TEST=1, PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave."""

import os
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from uuid import uuid4

import pytest

if os.getenv("AF_ENTERPRISE_TEST") != "1":
    pytest.skip("explicit isolated team suite", allow_module_level=True)

from app.main import app
from enterprise_app import create_app
from fastapi.testclient import TestClient
from test_r5_commercial_journey import sample_opportunity, team  # noqa: F401


def new_client(region, space, generation=6):
    candidate = create_app(region, spaces=[space], generation=generation)
    candidate.dependency_overrides.update(app.dependency_overrides)
    return TestClient(candidate)


def session(fixture):
    ask, _ids = fixture
    _, opp = sample_opportunity(fixture)
    url = f"/api/commercial/opportunities/{opp['id']}/enterprise/"
    return url, {
        who: {
            "authorization": ask(who, "GET", "/api/commercial/spaces").request.headers[
                "authorization"
            ]
        }
        for who in ("admin", "editor", "external")
    }


def pack(data, action, **kw):
    cmd = next(
        (ex["cmd"] for ex in data["examples"] if ex["cmd"]["action"] == action),
        {"action": action},
    )
    return {
        "revision": data["ctx"]["rev"],
        "basis": data["ctx"]["basis"],
        "idempotency_key": uuid4().hex,
        "cmd": {**cmd, **kw},
    }


def test_team_durable_cross_account_and_restore(team):  # noqa: F811
    url, auth = session(team)
    space = team[1]["space"]
    with new_client("SG", space) as c, new_client("GB", space) as b:

        def get(part, who="admin", client=c):
            response = client.get(url + part, headers=auth[who])
            assert response.status_code == 200, response.text[:100]
            assert "no-store" in response.headers["cache-control"]
            data = response.json()
            assert "_tickets" not in data["ctx"] and len(data["ctx"]["editors"]) == 2
            return data

        def post(part, body, who="admin", status=200):
            response = c.post(url + part, headers=auth[who], json=body)
            assert response.status_code == status, (
                part,
                body["cmd"]["action"],
                response.text[:120],
            )
            return response.json()

        def send(part, action, who="admin", **kw):
            return post(part, pack(get(part, who), action, **kw), who)

        for module in [
            "ops",
            "tools",
            "capacity",
            "commerce",
            "crm",
            "coach",
            "region",
            "desk",
        ]:
            assert c.get(url + module, headers=auth["external"]).status_code in (
                403,
                404,
            )
            assert c.get(url + module).status_code == 401
        with new_client("SG", str(uuid4())) as foreign:
            assert foreign.get(url + "ops", headers=auth["admin"]).status_code == 403
        with new_client("SG", space, 5) as v5:
            assert v5.get(url + "region", headers=auth["admin"]).status_code == 404
            blank = v5.post(
                url + "ops",
                headers=auth["admin"],
                json=pack(get("ops", client=v5), "export"),
            ).json()
            assert blank["result"]["package"]["schema"] == "af.partition.1"
            info = get("tools", client=v5)
            assert [x["cmd"]["action"] for x in info["examples"]] == ["inventory"]
            assert (
                v5.post(
                    url + "tools", headers=auth["admin"], json=pack(info, "install")
                ).status_code
                == 403
            )
            assert (
                v5.post(
                    url + "tools", headers=auth["admin"], json=pack(info, "inventory")
                ).json()["result"]["blocked"]
                == 1
            )
        assert c.get("/assets/x.py").status_code == 404
        bad = post(
            "crm", pack(get("crm"), "unknown", secret_sample="DO-NOT-LOG"), status=422
        )
        assert "DO-NOT-LOG" not in str(bad)
        proposal = pack(get("capacity"), "demo")
        board = post("capacity", proposal, "editor")
        assert board["ctx"]["rev"] == 1
        assert post("capacity", proposal, "editor")["result"] == {"replayed": True}
        stale = deepcopy(proposal)
        stale["idempotency_key"] = uuid4().hex
        post("capacity", stale, status=409)
        assert get("capacity", client=b)["ctx"]["rev"] == 0
        assert send("capacity", "sensitivity")["result"]["including_missing"]
        assert (
            send("capacity", "compare_period", "editor")["result"]["organizational_roi"]
            is None
        )
        assert (
            send("capacity", "attest_period", receipt="1" * 64)["result"][
                "organizational_roi"
            ]
            is None
        )
        # New observation only, before the project has any tools/region/desk data.
        with new_client("SG", space, 5) as legacy:
            projected = get("capacity", client=legacy)
            assert "value_observation" not in projected["state"]
            for action in ("compare_period", "attest_period", "replay_radar"):
                assert all(x["cmd"]["action"] != action for x in projected["examples"])
                assert (
                    legacy.post(
                        url + "capacity",
                        headers=auth["admin"],
                        json=pack(projected, action),
                    ).status_code
                    == 403
                )
            assert (
                legacy.post(
                    url + "ops",
                    headers=auth["admin"],
                    json=pack(get("ops", client=legacy), "export"),
                ).status_code
                == 409
            )
            assert "value_observation" in get("capacity")["state"]
        for action in ("inspect", "map", "pull", "balance"):
            send("crm", action)
        assert send("commerce", "simulate")["result"]["kind"] == "simulation"
        entry = send("commerce", "cash", "editor")
        assert entry["ctx"]["rev"] == 1
        assert send("commerce", "review_cash", evidence="b" * 64)["ctx"]["rev"] == 2
        assert send("commerce", "close_check")["result"]["kind"] == "close_check"
        assert send("tools", "inventory")["result"]["blocked"] == 1
        tool = send("tools", "install")
        assert tool["state"]["active"]["manifest"]["protocol"] == "af.tool.2"
        assert send("tools", "draft", "editor")["result"]["status"] == "paused"
        assert send("tools", "resume", "editor")["result"]["status"] == "draft_only"
        assert send("tools", "trace")["result"]["steps"][0]["text"]
        assert (
            send("tools", "correct", note="核对主办方原文")["result"]["next"]
            == "reselect_source"
        )
        assert send("tools", "rollback")["result"]["legacy_callable"] is False
        assert send("tools", "history")["result"]["retired"]
        native = send("tools", "draft", "editor")
        assert native["result"]["status"] == "native_fallback"
        assert "ticket" not in native["state"]["native"][0]
        assert (
            send("tools", "complete_native", "editor", receipt="3" * 64)["result"][
                "status"
            ]
            == "recorded"
        )
        assert get("desk")["state"]["accounts"]
        assert (
            send("capacity", "replay_radar")["result"]["all"]["first"]["total"] == 351
        )
        send("region", "prepare", "editor")
        send("region", "confirm_date", "editor", region="SG")
        send("region", "publish")
        send("region", "grant", evidence="2" * 64)
        proof = send("region", "handover", "editor")["result"]
        assert not proof["sent"] and proof["docx"].startswith("UEs")
        send("region", "revoke")
        assert all(
            e["cmd"]["action"] != "handover"
            for e in get("region", "editor")["examples"]
        )
        send("coach", "choose", "editor", role="售前")
        attempt = send("coach", "start", "editor", task="p1")
        assert not get("coach")["state"].get("question")
        assert not get("coach", "editor", client=b)["state"].get("question")
        question = attempt["state"]["question"]
        send(
            "coach",
            "submit",
            "editor",
            nonce=question["nonce"],
            paper=question["paper"],
            answers=[1, 2],
            assisted=False,
        )
        assert get("coach", "editor")["state"]["last"]["passed"]
        assert not get("coach", "admin")["state"].get("last")
        with new_client("SG", space, 5) as legacy:
            blocked = legacy.post(
                url + "ops",
                headers=auth["admin"],
                json=pack(get("ops", client=legacy), "export"),
            )
            assert blocked.status_code == 409
        first = send("ops", "document")
        assert first["result"]["stored"]
        assert "documents" not in get("ops", client=b)["state"]
        snapshot = send("ops", "export")["result"]["package"]
        assert snapshot["schema"] == "af.partition.2"
        assert all(
            "coach" not in r["modules"]
            and "desk" in r["modules"]
            and "region" in r["modules"]
            for r in snapshot["projects"]
        )
        send("ops", "enqueue", "editor")
        send("ops", "lease")
        send("ops", "finish")
        restored = send(
            "ops", "restore", package=snapshot, expected=snapshot["digest"]
        )["result"]
        assert len(restored["differences"]) == 1 and restored["attachments"] == 1
        assert send("ops", "drill")["result"]["differences"] == []
        frozen = send("ops", "maintenance")
        assert frozen["ctx"]["readonly"]
        assert get("commerce", "editor")["ctx"]["readonly"]
        for mod in ("commerce", "capacity", "ops", "tools", "crm"):
            post(mod, pack(get(mod), "write_attempt"), status=423)
        assert send("ops", "maintenance")["ctx"]["readonly"] is False
        send("ops", "enqueue")
        claim = pack(get("ops"), "lease")
        gate = Barrier(2)

        def take(who):
            gate.wait(timeout=15)
            return c.post(
                url + "ops",
                headers=auth[who],
                json={**claim, "idempotency_key": uuid4().hex},
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(take, ["editor", "admin"])) == [200, 409]
