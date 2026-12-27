"""Development set only. No production accounts or network calls."""
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from app.services import commercial_skill_search as search
from test_commercial_memory_role_workflows import review_procedure
from test_commercial_r7_radar import capture, ok, project, source
from test_r5_commercial_journey import team  # noqa: F401

DATA = Path(__file__).resolve().parents[2]/"docs/r14/questions.json"


def setup(team):
    req, ids = team
    notice = capture(req, source(team,"procurement"), "训练公告","train","合成公告：按标包核验授权、承诺与交接。")
    scope = "?project_id="+project(team,notice)["id"]
    base = "/api/commercial/spaces/"+ids["space"]+"/memories"
    ref = dict(resource_type="evidence",resource_id=notice["revision_id"],
               revision=notice["version"],content_digest=notice["content_sha256"])
    def add(key,role,title,steps,stop,handoff):
        text=f"适用岗位：{role}\n适用情形：{title}\n停止或转人工的条件：{stop}\n办理步骤：{steps}\n交给下一岗的产物：{handoff}"
        item=ok(req("admin","POST",base+"/candidates"+scope,dict(idempotency_key=key,content=text,
            audience="project",kind="procedure",source_refs=[ref])))
        review_procedure(req,"admin","editor",base+"/"+item["id"],item,scope)
        return item["id"]
    def lookup(q,**kw):
        return ok(req("editor","POST",base+"/recall"+scope,dict(query=q,limit=3,**kw)))
    return add,lookup,notice,base,scope


def test_replay_known_queries_with_real_originals(team,monkeypatch):
    req,_ = team
    add,lookup,notice,_,_ = setup(team)
    bank=json.loads(DATA.read_bytes())
    labels={add(*card):card[0] for card in bank["cards"]}
    rows=[]
    def blocked(*a):
        raise AssertionError("no supplement for a concrete value")
    monkeypatch.setattr(search,"supplement",blocked)
    for role,questions in bank["questions"].items():
        for category,expected,q in questions:
            answer=lookup(q)
            first=answer["items"][0] if answer["items"] else None
            if first:
                assert answer["card_revision"]==1
                assert answer["source_ref"]["resource_id"]==notice["revision_id"]
                raw=ok(req("editor","GET","/api/intelligence/evidence/"+notice["revision_id"]+"?memory_id="+first["id"]))
                assert raw["content_digest"]==notice["content_sha256"]
            rows.append(dict(role=role,category=category,query=q,expected=expected,
                             top=labels[first["id"]] if first else "-", route=answer["route"],reason=answer["reason"]))
    assert all(r["top"]==r["expected"] for r in rows if r["category"] in ("原词","跨岗"))
    assert sum(r["top"]!="-" for r in rows if r["category"]=="无对应")<=1
    for _ in range(5):
        a=lookup("能把上家客户的 SLA 直接拿来算这张单吗？",supplement_local=True,use_providers=True)
        assert a["route"]=="contract" and not a["items"]
    for q in ("本包实际预算多少","首响是多少分钟","合同号是哪个","这次续签报价多少钱",
              "这个合同税率是多少","最终查明的责任人","本单签约承诺是什么","投标截止时间是几点"):
        a=lookup(q,supplement_local=True,use_providers=True)
        assert a["choice"]=="source_required" and not a["items"]
    q="能不能交？"
    assert lookup(q)["clarify_key"]=="object"
    for target in ["submission","acceptance"]:
        assert lookup(q,clarify_answer=target)["route"]==target
    assert lookup("电子版能不能交")["route"]=="submission"
    if out:=os.getenv("R15_SEARCH_OUTPUT"):
        Path(out).write_text(json.dumps({"bank_sha256":sha256(DATA.read_bytes()).hexdigest(),"rows":rows},
                                      indent=2,ensure_ascii=False)+"\n")


def test_optional_search_rechecks_source_and_never_retries(team,monkeypatch):
    req,_ = team
    add,lookup,_,base,scope=setup(team)
    uid=add("a","售前","投标说明","核对签章","无权限","清单")
    calls=[]
    def revoked(s,q,rows):
        calls.append(1)
        ok(req("admin","POST",base+"/"+uid+"/revoke"+scope,dict(reason="撤权")))
        return rows[0].id,"matched","index"
    monkeypatch.setattr(search,"supplement",revoked)
    assert not lookup("演练稀疏词")["items"] and not calls
    assert lookup("投标说明",supplement_local=True)["items"] and not calls
    denied=lookup("演练稀疏词",supplement_local=True)
    assert not denied["items"] and denied["semantic_status"]=="source_changed" and calls==[1]


def test_stop_conflict_and_index_timeout(monkeypatch):
    import subprocess
    scope=SimpleNamespace(space_id=uuid4(),project_id=uuid4())
    card=SimpleNamespace(kind="procedure",audience="project",id=uuid4(),revision=1,content_digest="x",
        content="适用岗位：交付\n适用情形：验收\n停止或转人工的条件：版本不符\n办理步骤：按样本验证\n交给下一岗的产物：记录")
    assert search.blocked("版本不符能验收吗",card)
    monkeypatch.setenv("COMMERCIAL_LOCAL_BGE_DIR","test-only")
    monkeypatch.setattr(search.subprocess,"run",lambda *a,**kw: (_ for _ in ()).throw(subprocess.TimeoutExpired("test",1)))
    assert search.supplement(scope,"难题",[card])==(None,"timeout",None)
    monkeypatch.setattr(search.subprocess,"run",lambda *a,**kw:SimpleNamespace(stdout=b'{"watermark":"stale"}'))
    assert search.supplement(scope,"难题",[card])==(None,"stale_index",None)

def test_consequential_decisions_never_start_a_provider(team, monkeypatch):
    _,lookup,*_=setup(team)
    def forbidden(*args):
        raise AssertionError("no provider or index lookup")
    monkeypatch.setattr(search,"supplement",forbidden)
    for q in ("可以先开工等项目签字吗","能否先对外报价？","没有授权，是否可以先拿工单做培训？",
              "请查发票号码","帮忙查本月的工资单","帮我下载安装包"):
        answer=lookup(q,supplement_local=True,use_providers=True)
        assert not answer["items"] and answer["choice"] in ("clarify","source_required","no_match")
    assert not search.distinguish("如何验证承诺是否有依据？")
