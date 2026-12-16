"""Two unrelated lots with controlled row/proof dependencies in a disposable team."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from test_commercial_r7_radar import capture, ok, project, ref, source


def offers(team, count=3, second=1, *, before_project=None, lots=("A", "B")):
    req, ids = team
    src = source(team, "procurement")
    kb = source(team, "policy")
    header = "采购人：示例单位\n统一社会信用代码：91310000000000020X\n项目编号：2026-MATRIX\n包号："
    end = (datetime.now(UTC) + timedelta(days=10)).strftime("%Y年%m月%d日")
    quotes = [f"技术要求：必须提供第{i}项授权审计报告。" for i in range(1, max(count,second)+1)]
    notices = {key: capture(req, src, "采购招标公告", "notice-"+key,
                           header+key+"\n"+"\n".join(quotes[:n])+f"\n投标截止时间：{end}10:00（北京时间）")
               for key,n in ((lots[0],count),(lots[1],second))}
    if before_project is not None:
        before_project(notices)
    deal = project(team, notices[lots[0]])
    oid = deal["id"]
    endpoint = "/api/commercial/opportunities/" + oid
    proofs = {kind: capture(req, kb, "独立测评报告"+kind, "report-"+kind,
                            "独立测评：已实测审计和回放。材料编号"+kind+"。")
              for kind in ("共同", "独立", "乙项", "更换")}

    def make(key, size):
        package = ok(req("admin","POST",endpoint+"/bids",{
            "package_key":key, "title":"审计服务"+key, "idempotency_key":"packet-"+key}))
        bid = endpoint+"/bids/"+package["id"]
        url = endpoint+"/response-book/"+package["id"]

        def update(path, actor="admin", **values):
            nonlocal package
            package = ok(req(actor,"POST",bid+path,dict(
                **values, expected_revision=package["revision"],idempotency_key=str(uuid4()))))
            return package

        def proof(i, kind):
            target = "/requirements/"+package["data"]["rows"][i]["id"]
            update(target, "editor", action="submit",response="提供已核对的报告",proof_evidence=ref(proofs[kind],"已实测"))
            return update(target,action="approve")

        def freeze():
            update("/decision",decision="freeze",purpose="bid_response",reason="独立核对")

        def read():
            return ok(req("admin","GET",url))

        def send(action, actor="editor",expected=200, **values):
            doc = read()
            body = dict(action=action,bid_revision=doc["bid_revision"],expected_revision=doc["revision"],
                        idempotency_key=str(uuid4()))
            body.update(values)
            res = req(actor,"POST",url,body)
            assert res.status_code==expected, res.text[:250]
            return res.json()

        for i, quote in enumerate(quotes[:size]):
            update("/requirements", label=f"{key} 核验 {i+1}",category="hard_gate",
                   quote=quote,evidence=ref(notices[key],quote),owner_id=ids["editor"],reviewer_id=ids["admin"])
            proof(i,"乙项" if key==lots[1] else "共同" if i<2 else "独立")
        freeze()
        ids_for_review=[]
        for i, row in enumerate(read()["rows"]):
            out=send("split",row_id=row["id"],source_key=row["source_keys"][0],quote=quotes[i],
                     obligation="required",check=f"核实第{i+1}项审计")
            cid=out["criteria"][-1]["id"]
            ids_for_review.append(cid)
            send("assess",target=cid,result="full",note="内部笔记哨兵",use_row_proof=True)
        return dict(ids=ids_for_review,send=send,read=read,proof=proof,freeze=freeze,update=update,url=url,
                    req=req,src=src,header=header+key+"\n",kb=kb,notice=notices[key],deal=deal)
    return make(lots[0],count),make(lots[1],second)


def finalize(w, long=False):
    send=w["send"]
    send("review_many","admin",targets=w["ids"],decision="accept",reason="逐项核验材料")
    for i,cid in enumerate(w["ids"]):
        wording=f"第{i+1}项提供审计报告。"
        if long and i==1:
            wording+="在指定的授权环境内复现审计流程，书面核对输入、观察窗口及结果。"*25
        doc=send("paragraph",heading=f"技术条款第{i+1}项",criteria=[cid],wording=wording)
    assert not doc["blockers"], doc["blockers"]
    return send("sign","admin",expected_sha256=doc["sha256"])["receipts"][-1]
