"""2.161.1 double-lot handoff without oral context."""
from test_r5_commercial_journey import team as team
from test_r15_claim_match import account, identifier, setup, match, evidence
from test_r15_claim_pair import issue
from test_commercial_r7_radar import capture, ok
from test_commercial_r15_read_budget import seed_plans


def test_agenda_two_lots_and_namesake_owner_return(team):
    req, ids, src, path, _, customer = setup(team)
    notice = capture(req, src, "同名客户采购公告", "second", evidence(customer["name"], identifier(2)))
    other = account(team, notice, customer["name"], "other", identifier(2))
    for index, lot in enumerate(("A", "B")):
        ok(match(req, path, customer, lot=lot, key="choose-" + lot))
        pair = ok(req("admin", "POST", path + "/assignments", issue(ids, lot, index)))["data"]
    oid = pair["opportunity_id"]
    meetings = "/api/commercial/opportunities/" + oid + "/meetings"
    def choices():
        return ok(req("admin", "GET", meetings+"?agenda=true"))
    missing = choices()
    assert not missing["cards"] and missing["lots"] == ["A", "B"]
    assert missing["account_id"] == customer["id"] != other["id"]
    seed_plans(oid, ids)
    view = choices()
    assert len(view["cards"]) == 6 and len(view["questions"]["sales"]) == len(view["questions"]["sa"]) == 3
    agenda = {"basis": view["basis"], "cards":[view["cards"][0]["action_type"]], "lot_id":"A"}
    body = {
        "role":"sales", "customer_facts":"客户原话仅确认可讨论样本", "unconfirmed":"初判需离线验证",
        "next_action":"约预算审批人", "owner_id":ids["admin"], "due_at":issue(ids)["due_at"],
        "brief":{"decision":"确认选型", "unknown":"验收人待核", "verifier_id":ids["editor"],
                 "partner_id":ids["editor"],"partner_action":"确认样本授权","agenda":agenda},
        "idempotency_key":"sheet",
    }
    for change in ({"cards":["wrong"]},{"lot_id":"C"},{"basis":missing["basis"]}):
        invalid = {**body, "brief":{**body["brief"],"agenda":{**agenda,**change}}}
        assert req("admin","POST",meetings,invalid).status_code == 409
    for lot in ("A","B"):
        agenda["lot_id"] = lot
        body["idempotency_key"] = "sheet-" + lot
        event = ok(req("admin","POST",meetings,body))
        assert ok(req("admin","POST",meetings,body))["id"] == event["id"]
    read = ok(req("editor","GET",meetings))
    sheets = [entry["data"] for entry in read["items"] if "visit_sheet" in entry["data"]]
    assert len(sheets)==2 and {m["visit_sheet"]["lot_id"] for m in sheets}=={"A","B"}
    for m in sheets:
        assert m["brief"]["unknown"]=="验收人待核" and m["visit_sheet"]["requires_sample"]
        assert m["owner_id"]==ids["admin"] and m["brief"]["partner_id"]==ids["editor"] and m["due_at"]
    action="/api/commercial/assignments/"+sheets[0]["partner_assignment_id"]
    returned=ok(req("editor","PATCH",action,{"action":"return","expected_revision":1,"reason":"缺样本","idempotency_key":"return"}))
    assert returned["owner_id"]==ids["admin"] and returned["status"]=="returned"
