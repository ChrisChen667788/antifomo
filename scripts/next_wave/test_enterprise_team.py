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

        for module in ["ops", "tools", "capacity", "commerce", "crm"]:
            assert c.get(url + module, headers=auth["external"]).status_code in (
                403,
                404,
            )
            assert c.get(url + module).status_code == 401
        with new_client("SG", str(uuid4())) as foreign:
            assert foreign.get(url + "ops", headers=auth["admin"]).status_code == 403
        with new_client("SG", space, 5) as v5:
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
        first = send("ops", "document")
        assert first["result"]["stored"]
        assert "documents" not in get("ops", client=b)["state"]
        snapshot = send("ops", "export")["result"]["package"]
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
