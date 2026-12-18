"""Fresh isolated team for browser checks. No external HTTP and no durable login artifacts."""
import json
from pathlib import Path
import sys

from r5_provision_team_browser import BACKEND, provision, write_private_json


def main(directory, presales=False):
    provision(directory)
    sys.path.insert(0, str(BACKEND / "tests"))
    from fastapi.testclient import TestClient
    from pytest import MonkeyPatch
    from app.db.session import get_db, SessionLocal
    from app.main import app
    from test_commercial_r15_read_budget import seed_plans
    from test_r15_manifest import fixture, run
    from test_commercial_service_cases import seed_service_basis
    from test_commercial_r7_radar import ok
    from r15_bid_fixture import offers, finalize

    def session():
        with SessionLocal() as db:
            yield db

    auth = json.loads((directory / "synthetic-access.json").read_text())
    accounts = auth["accounts"]
    ids = {"space": auth["space_id"], "admin": accounts["owner"]["user_id"], "editor":accounts["sa"]["user_id"]}
    with MonkeyPatch.context() as patch, TestClient(app) as client:
        patch.setitem(app.dependency_overrides, get_db, session)
        headers = {}
        for key, role in [("admin","owner"),("editor","sa")]:
            record = accounts[role]
            response = client.post("/api/commercial/auth/login",json={k:record[k] for k in ("username","password")})
            assert response.is_success
            headers[key] = {"Authorization":"Bearer "+response.json()["access_token"]}

        def req(actor, method, path, body=None):
            return client.request(method, path, headers=headers[actor], json=body)

        team = req, ids
        with SessionLocal() as db:
            call, _, path, body, _ = seed_service_basis(team,db.get_bind())
            case = call("editor","POST",path,body)
        a,b = offers(team,2,lots=("01","02"))
        finalize(a, long=presales and "--meeting" not in sys.argv)
        exercise = {}
        if presales:
            a["send"]("recall", "admin", reason="合成演练，核对并重新签发")
            row = b["read"]()["rows"][0]
            view = b["send"]("split", row_id=row["id"], source_key=row["source_keys"][0],
                             quote="必须提供第1项授权审计报告。", obligation="required",
                             check="报告的供应商授权页")
            exercise = dict(second=b["url"].split("/")[-1], criterion=view["criteria"][-1]["id"],
                            revision=view["revision"])
        seed_plans(a["deal"]["id"],ids)
        _, path, tid, _, _, cmd = fixture(team,patch)
        ok(req("admin","POST",path,cmd))
        run(team,tid,"seeded")
        write_private_json(directory/"pipeline.json", {
            "service":case["opportunity_id"], "case":case["id"],
            **exercise, "project":a["deal"]["id"], "bid": a["url"].split("/")[-1], "track":tid,
        })


if __name__=="__main__":
    main(Path(sys.argv[1]), "--presales" in sys.argv)
