"""Run the actual authenticated team router on a private temporary PostgreSQL cluster."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from io import BytesIO
from zipfile import ZipFile
import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from time import monotonic
from uuid import UUID,uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine,event,inspect,select,text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
os.environ.update(COMMERCIAL_TEAM_MODE="true",DATABASE_URL="sqlite://",WECHAT_AGENT_AUTO_START="false",
                  RESEARCH_JOB_WORKER_ENABLED="false",PENDING_ITEM_RECOVERY_ENABLED="false")
from app.db.session import get_db
from app.models.commercial_work_record import WorkRecord,WorkRecordRevision
from app.models.commercial_signal_evidence import SignalAttachmentRevision,SignalDuplicateDecision
from app.models.research_entities import ResearchReportVersion
from app.services.commercial_identity import bootstrap_identity
from r5_migration_rehearsal import pg_rehearsal,seed,upgrade


def team(url,restore):
    from app.main import app
    upgrade(url,"20261030_0045")
    _,_,_,legacy=seed(url)
    upgrade(url,"20261118_0048")
    engine=create_engine(url,pool_pre_ping=True)
    factory=sessionmaker(engine)
    inspector=inspect(engine)
    expected={"commercial_work_records","commercial_work_record_revisions","commercial_playbook_revisions","commercial_migration_items",
              "commercial_action_assignments",SignalAttachmentRevision.__tablename__,SignalDuplicateDecision.__tablename__}
    assert expected <= set(inspector.get_table_names())
    for table in expected:
        assert inspector.get_foreign_keys(table) and inspector.get_unique_constraints(table),table
    ids={}
    pwd=secrets.token_urlsafe(24)
    with factory() as db:
        owner,space=bootstrap_identity(db,username="pg-sales",password=pwd,name="PG演练销售",persona="sales",space_name="隔离商业流程")
        reviewer,_=bootstrap_identity(db,username="pg-sa",password=pwd,name="PG演练售前",persona="sa",space_id=space.id,role="editor")
        ids={"sales":str(owner.id),"sa":str(reviewer.id)}
        space_id=str(space.id)
        assert db.get(ResearchReportVersion,legacy[0]["source_id"]).report_payload["keyword"]
    def session():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db]=session
    client=TestClient(app)
    tokens={}
    def call(role,method,path,body=None,expect=(200,201)):
        response=client.request(method,path,json=body,headers={"Authorization":"Bearer "+tokens[role]})
        if response.status_code not in expect:
            raise ValueError(f"{method} {path}: HTTP {response.status_code} {response.text[:200]}")
        return response.json()
    for role in ids:
        r=client.post("/api/commercial/auth/login",json={"username":"pg-"+role,"password":pwd})
        r.raise_for_status()
        tokens[role]=r.json()["access_token"]
    source=call("sales","POST","/api/intelligence/sources",{"name":"PG 数据库回放","space_id":space_id,"kind":"procurement",
                "entry_url":"https://fixture.example/pg","approved_domains":["fixture.example"],"authorization_ref":"local only",
                "status":"active","collection_method":"authorized_import","idempotency_key":"source"})
    sig=call("sales","POST",f"/api/intelligence/sources/{source['id']}/imports",{"url":"https://fixture.example/pg","title":"PG 设备巡检演练",
             "body":"采购人：合成设备中心\n项目编号：PG-0048\n资料用途：本机 PostgreSQL 演练","authorization_ref":"local only","idempotency_key":"srcver"})["signals"][0]
    acct=call("sales","POST","/api/commercial/accounts",{"space_id":space_id,"name":"合成设备中心","signal_ids":[sig["id"]],"idempotency_key":"account"})
    opp=call("sales","POST","/api/commercial/opportunities",{"space_id":space_id,"signal_id":sig["id"],"account_id":acct["id"],
             "title":"PG 演练","owner_id":ids["sales"],"next_action":"拜访接口人","reason":"核对需求","idempotency_key":"opp"})
    path=f"/api/commercial/opportunities/{opp['id']}"
    visit={"role":"sales","customer_facts":"演练：样本脱敏后可以讨论","unconfirmed":"接口负责人尚未确认","next_contact":"待核",
           "next_action":"核对设备编码","owner_id":ids["sa"],"idempotency_key":"meeting"}
    meeting=call("sales","POST",path+"/meetings",visit)
    assert call("sales","POST",path+"/meetings",visit)["id"]==meeting["id"]
    call("sales","POST",path+"/meetings",{**visit,"customer_facts":"修改同键内容"},expect=(409,))
    # Both browser retries have read revision one before either attempts to commit its comment.
    writers = Barrier(2, timeout=15)
    def synchronize_writes(connection, cursor, statement, params, context, many):
        if context.isupdate and context.compiled.statement.table.name == WorkRecord.__tablename__:
            writers.wait()
    comment_path = f"{path}/meetings/{meeting['id']}/comments"
    comment = {"expected_revision": 1, "field": "next_action", "comment": "先核对负责同事",
               "idempotency_key": "same-comment-after-network-retry"}
    event.listen(engine, "before_cursor_execute", synchronize_writes)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            requests = [pool.submit(call, "sa", "POST", comment_path, comment) for _ in range(2)]
            meeting, duplicate = (request.result() for request in requests)
    finally:
        event.remove(engine, "before_cursor_execute", synchronize_writes)
    assert meeting == duplicate and meeting["revision"] == 2 and len(meeting["data"]["comments"]) == 1
    call("sa", "POST", comment_path, {**comment, "comment": "另一条意见"}, expect=(409,))
    assignment=meeting["data"]["assignment_id"]
    p={"title":"PG 对照试验","sample":"同一脱敏设备清单","environment":"本地测试机","data_scale":"待客户确认","interfaces":"静态样本",
       "compute":"单进程","network":"无外网","acceptance":"复核编码完整性","rollback":"恢复人工核对","owner_id":ids["sa"],
       "scope":"internal","idempotency_key":"poc","routes":[{"route":t,"decision":"selected" if t=="data" else "deferred",
              "reason":"先对齐设备编码，再复核投入"} for t in ("process","data","ai")],
       "measurements":[{"metric":"漏项","threshold":0,"unit":"项"}]}
    poc=call("sales","POST",path+"/pocs",p)
    approved=call("sa","POST",f"{path}/pocs/{poc['id']}/review",{"idempotency_key":"review","expected_revision":1,"reason":"范围核对通过"})
    quality = f"/api/commercial/spaces/{space_id}/quality"
    call("sales", "POST", quality + "/policy", {
        "idempotency_key": "r5-quality", "expected_revision": 0, "release": "2.21-pg",
        "max_p95_seconds": 10, "min_citation_fraction": 0.95, "max_cost_minor": 0,
        "reason": "冻结本机数据库演练指标",
    })
    sample = call("sa", "POST", quality + "/samples", {
        "opportunity_id": opp["id"], "role": "presales", "question": "采购人是谁",
        "evidence_quote": "合成设备中心", "answerable": True, "difficulty": "routine",
        "baseline_tool": "阅读原文", "authorization_ref": "本次隔离演练", "idempotency_key": "r5-sample",
    })
    def snapshot():
        tasks=call("sa","GET",path+"/assignments")["items"]
        assert len(tasks)==1 and tasks[0]["id"]==assignment and tasks[0]["owner_id"]==ids["sa"]
        m=call("sa","GET",path+"/meetings")["items"]
        actual=call("sales","GET",path+"/pocs")["items"]
        assert m[0]["data"]==meeting["data"] and actual[0]["data"]==approved["data"] and actual[0]["revision"]==2
        assert call("sales","GET","/api/intelligence/signals/"+sig["id"])["facts"]["project_number"]["value"]=="PG-0048"
        board = call("sales", "GET", quality)
        assert any(item["id"] == sample["id"] for item in board["samples"])
        archive_response = client.get(f"/api/commercial/spaces/{space_id}/pilot/archive",
                                      headers={"Authorization": "Bearer " + tokens["sales"]})
        archive_response.raise_for_status()
        from r5_workspace_archive import verify
        with ZipFile(BytesIO(archive_response.content)) as archive:
            manifest = verify(archive)
        assert any(sample["id"] == item["id"] for item in manifest["objects"])
        assert call("sa", "GET", f"/api/commercial/spaces/{space_id}/service-cases")["items"] == []
        return {"sample_id": sample["id"], "portable_archive_counts": manifest["counts"], "meeting_id":m[0]["id"],"poc_id":actual[0]["id"],"assignment":tasks[0]["id"],"poc_revision":actual[0]["revision"]}
    before=snapshot()
    rejection={}
    with factory() as db:
        fields={"space_id":UUID(space_id),"opportunity_id":UUID(opp["id"]),"kind":"pg_constraint","object_key":"one","revision":1}
        db.add(WorkRecord(id=uuid4(),**fields))
        db.commit()
        for check,values in [("duplicate",fields),("foreign_key",{**fields,"object_key":"outside","opportunity_id":uuid4()})]:
            db.add(WorkRecord(id=uuid4(),**values))
            try:
                db.commit()
                raise AssertionError(check+" constraint was not enforced")
            except DBAPIError as exc:
                code=exc.orig.args[0].get("C")
                expected_code={"duplicate":"23505","foreign_key":"23503"}[check]
                assert code==expected_code,code
                rejection[check]=code
                db.rollback()
        assert db.scalar(select(WorkRecordRevision).where(WorkRecordRevision.record_id==UUID(poc["id"]),
                                                          WorkRecordRevision.revision==2)).data==approved["data"]
    engine.dispose()
    started=monotonic()
    restore()
    assert snapshot()==before
    with factory() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version"))=="20261118_0048"
        assert db.get(ResearchReportVersion,legacy[0]["source_id"]).report_payload["keyword"]
    client.close()
    engine.dispose()
    return {"baseline":"20261030_0045","upgraded_to":"20261118_0048","table_fk_unique_checks":sorted(expected),
            "database_enforced_sqlstate":rejection,"legacy_report_after_restore":True,
            "team_http_journey":["authenticated source import","opportunity","meeting","assigned action read by second identity",
                 "POC saved and independently approved","repeat key returned same meeting","changed payload rejected 409"],
            "parallel_same_comment_one_revision":True,"json_revision_sql_matches_http":True,
            "quality_sample_restored":True,"member_archive_verified_before_and_after_restore":True,"cold_cluster_restore_same_ids_and_json":True,
            "restore_and_readback_seconds":round(monotonic()-started,3),"result":"passed"}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pg-bin",required=True,type=Path)
    p.add_argument("--receipt",type=Path)
    args=p.parse_args()
    with tempfile.TemporaryDirectory(prefix="afpg-team-") as folder:
        receipt=pg_rehearsal(Path(folder),args.pg_bin.resolve(),team)
    result=json.dumps(receipt,ensure_ascii=False,indent=2)+"\n"
    print(result,end="")
    if args.receipt:
        args.receipt.write_text(result)
