from test_r5_commercial_journey import team
from test_commercial_r7_radar import capture, source, project, ref, ok, restrict


def test_first_visit_atomic_assignment_retry_conflict_and_revocation(team):
    req, ids = team
    src = source(team, "procurement")
    notice = capture(req, src, "平台采购公告", "main", "包号：02\n资格要求：须提交厂商授权书")
    opp = project(team, notice)
    base = "/api/commercial/opportunities/" + opp["id"]
    package = ok(req("admin", "POST", base+"/bids", {
        "package_key":"02", "title":"系统集成标包", "idempotency_key":"pkg"}))
    rows = base+"/bids/"+package["id"]+"/requirements"
    row_cmd = {"label":"授权材料", "category":"hard_gate", "quote":"厂商授权书",
               "evidence":ref(notice,"资格要求"), "owner_id":ids["editor"],
               "reviewer_id":ids["admin"], "expected_revision":1, "idempotency_key":"row"}
    matrix = ok(req("admin","POST",rows,row_cmd))
    row = matrix["data"]["rows"][0]["id"]
    url = base+"/coaching/first-visits"
    query = "?role=sa&bid_id="+package["id"]+"&row_id="+row
    sheet = ok(req("editor","GET",url+query))
    assert sheet["items"] == [] and "签发主体" in sheet["questions"][0]
    cmd = {"bid_id":package["id"],"row_id":row,"bid_revision":sheet["revision"],
           "role":"sa","working_note":"内部工作摘记","question":"授权书覆盖哪种型号？",
           "next_action":"联系厂商核验范围","due_at":"2028-09-01T02:00:00Z",
           "owner_id":ids["editor"],"idempotency_key":"register-first-visit"}
    assert req("editor","POST",url,{**cmd,"role":"sales"}).status_code == 403
    saved = ok(req("editor","POST",url,cmd))
    ok(req("admin","POST",rows,{**row_cmd,"label":"另项","expected_revision":2,"idempotency_key":"more"}))
    assert ok(req("editor","POST",url,cmd)) == saved
    assert req("editor","POST",url,{**cmd,"question":"另一条问题"}).status_code == 409
    assert req("editor","POST",url,{**cmd,"idempotency_key":"different"}).status_code == 409
    fresh = ok(req("editor","GET",url+query))
    assert fresh["revision"] == 3 and fresh["items"][0]["data"]["bid_context_ref"]["revision"] == 2
    assert not ok(req("editor","GET",base+"/coaching/sessions"))["items"]
    tasks = [r for r in ok(req("editor","GET",base+"/assignments"))["items"] if r["origin_key"].startswith("first-visit:")]
    assert len(tasks) == 1 and tasks[0]["id"] == saved["data"]["assignment_id"]
    assert tasks[0]["owner_id"] == ids["editor"]
    restrict(req,src)
    for method,path,payload in (("GET",url+query,None),("POST",url,cmd),("GET",base+"/assignments",None)):
        result=req("editor",method,path,payload)
        assert result.status_code in (200,403,404)
        assert "内部工作摘记" not in result.text and "联系厂商核验范围" not in result.text


def test_public_change_projection_uses_only_explicit_same_field_and_lot(team):
    req, ids = team
    src = source(team, "procurement")
    body = "\n".join(("包号：02","第02包投标截止时间、开标时间由2028年9月10日14时00分更正为2028年9月11日09时00分（北京时间）。",
        "第02包纸质保函送达由2028年8月25日09时00分更正为2028年9月11日09时00分。",
        "第02包技术要求：提供利旧设备联调计划。",
        "第01包投标截止2028年8月25日09时00分，第02包更正为2028年9月11日09时00分。"))
    notice = capture(req,src,"系统集成更正公告","change",body)
    path = "/api/commercial/spaces/"+ids["space"]+"/radar-operations"
    event = next(e for g in ok(req("editor","GET",path))["groups"] for e in g["events"] if e["revision_id"]==notice["revision_id"])
    rows = event["obligations"]
    bond=next(r for r in rows if r["kind"]=="bond")
    assert "8月25日" in bond["old"] and "9月11日" in bond["new"] and bond["package"]=="02"
    assert bond["span_id"] in {s["id"] for s in notice["spans"]}
    assert "9月10日" in next(r["old"] for r in rows if r["kind"]=="opening")
    technical=next(r for r in rows if r["kind"]=="technical")
    assert technical["old"] is None and technical["new"] is None
    ambiguous=next(r for r in rows if "第01包" in r["excerpt"])
    assert ambiguous["old"] is None and ambiguous["new"] is None and ambiguous["package"] is None
    restrict(req,src)
    assert notice["revision_id"] not in req("editor","GET",path).text


def test_date_pair_requires_confirmed_scope_and_one_explicit_obligation():
    from app.services.commercial_notice_obligations import obligations

    pair = "投标截止时间由2028年9月10日14时00分调整为2028年9月11日09时00分。"
    def read(text, lot=None):
        return obligations({"kind":"procurement","notice_kind":"correction","project":{"package_number":lot},
                            "spans":[{"id":"one","text":text}]})[0]
    assert read(pair)["old"] is None
    assert read("第01包"+pair,"02")["old"] is None
    assert read("例如"+pair,"02")["old"] is None
    all_lots = read("适用于本项目全部标包，"+pair)
    assert all_lots["scope"] == "全项目所有标包" and "9月11日" in all_lots["new"]
