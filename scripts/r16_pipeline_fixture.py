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
        if "--joint-discovery" in sys.argv:
            from r19_sales_fixture import scenario as sales_scenario
            world = sales_scenario(team)
            if "--workbench-review" in sys.argv:
                from r20_queue_fixture import seed
                seed(team)
            world["facts"]()
            world["links"]()
            world["send"]("route", option="incumbent", topic="pain", hypothesis="继续沿用人工流程会拖慢响应",
                          counterexample="旧流程通过排班调整就能达标")
            world["send"]("request", **world["slot"])
            write_private_json(directory / "pipeline.json", {"project": world["deal"]["id"]})
            return
        if "--bid-strategy" in sys.argv:
            from r18_proposal_fixture import scenario, claim
            offer = scenario(team)
            claim(offer)
            claim(offer, "受限环境补充说明", "不支持离线检索。")
            write_private_json(directory / "pipeline.json", {
                "project": offer["deal"]["id"], "bid": offer["url"].split("/")[-1],
                "target": offer["targets"][1],
            })
            return
        with SessionLocal() as db:
            call, _, path, body, _ = seed_service_basis(team,db.get_bind())
            case = call("editor","POST",path,body)
        if "--outcomes" in sys.argv:
            from r19_impact_fixture import seed as seed_impact
            seed_impact(call, path, case, client, accounts, headers)
        if "--service-review" in sys.argv:
            root = path.replace("/service-cases", "/delivery-projects")
            project = call("editor", "GET", root)["items"][0]
            url = root + "/" + body["delivery_id"]

            def write(actor, suffix, key, **change):
                return call(actor, "POST", url + suffix, {
                    "expected_revision": project["revision"], "idempotency_key": key, **change,
                })

            project = write("editor", "/handoffs", "second", title="复测",
                            source=project["data"]["items"][0]["source"],
                            deliverable="复测记录", acceptance_criteria="回执抽验", owner_id=ids["admin"])
            second = project["data"]["items"][-1]["id"]
            project = write("admin", "/handoffs/" + second + "/review", "accept2",
                            decision="accept", reason="确认复测")
            for i, item in enumerate(project["data"]["items"]):
                project = write("editor", "/changes", "extra-" + str(i), item_id=item["id"],
                                field="deliverable", new_value=["补充模拟环境", "增加抽验轮次"][i],
                                impact="增加复测", dependencies=["测试账号", "模拟环境"][i],
                                effort_days=i+1, delay_days=i+2, additional_cost=2500*(i+1),
                                acceptance_impact="保留双轮回执")
            write_private_json(directory / "pipeline.json",
                               {"project":case["opportunity_id"], "case":case["id"], "revision": project["revision"]})
            return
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
