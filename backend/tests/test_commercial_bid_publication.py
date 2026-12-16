"""Fresh synthetic lots only; optional real two-template conversion through the shared queue."""

from datetime import datetime,UTC,timedelta
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from time import monotonic,sleep
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import test_r5_commercial_journey as journey
from test_commercial_r7_radar import capture,ref
from r15_bid_fixture import offers,finalize
from app.services import commercial_r12_bid as book
from app.services import commercial_pdf_queue as queue
from app.services.commercial_pdf_preview import verify_pdf

team=journey.team


def request(w,suffix,cmd,actor="editor",status=200):
    r=w["req"](actor,"POST",w["url"]+"/formats"+suffix,cmd)
    assert r.status_code==status, (suffix,r.status_code,r.content[:180])
    return r


def conversion(w,receipt,kind):
    base={"document":kind,"revision":w["read"]()["revision"],"receipt_id":receipt["id"]}
    draft=request(w,"/inspect",base).json()
    assert draft["stage"]=="draft"
    seed={**base,"request_id":str(uuid4())}
    ticket=request(w,"/jobs",seed,status=202).json()
    status_url=w["url"]+"/formats/jobs/"+seed["request_id"]
    # Both channels share the same queue but a packet ID is not an authorization.
    other=status_url.replace("response-book","service-packs").replace("formats/jobs","pdf-jobs")
    assert w["req"]("editor","GET",other+"/file").status_code==404
    assert w["req"]("admin","GET",status_url).status_code==404
    deadline=monotonic()+80
    while ticket["status"] in ("queued","running") and monotonic()<deadline:
        sleep(0.2)
        ticket=w["req"]("editor","GET",status_url).json()
    assert ticket["status"]=="ready",ticket
    command={**seed,"action":"prepare","template_revision":draft["manifest"]["template_revision"],"idempotency_key":str(uuid4())}
    prepared=request(w,"",command).json()
    assert prepared["stage"]=="prepared" and "pdf" not in prepared
    assert request(w,"/inspect",base,"admin").json()["may_review"]
    request(w,"/issued/docx",base,status=409)
    for ext in ("docx","pdf"):
        raw=request(w,"/proof/"+ext,base,"admin").content
        assert sha256(raw).hexdigest()==prepared[ext+"_sha256"]
    approve={**base,"action":"approve","template_revision":prepared["manifest"]["template_revision"],"idempotency_key":str(uuid4()),
             **{k:prepared[k] for k in ("manifest_sha256","pdf_sha256","docx_sha256")}}
    request(w,"",approve,status=403)
    request(w,"",{**approve,"pdf_sha256":"0"*64},"admin",409)
    state=request(w,"",approve,"admin").json()
    assert state["stage"]=="issued" and state["reviewed_by"]!=state["prepared_by"]
    assert state["manifest"]["business_sha256"]==receipt["sha256"]
    assert state["manifest"]==draft["manifest"]
    return base,state


def test_independent_formats_and_expiry(team,monkeypatch,tmp_path):
    real=os.environ.get("AF_R15_REAL_PDF")=="1"
    if not real:
        monkeypatch.setattr(queue,"render_pdf",lambda word:b"%PDF-synthetic"+sha256(word).digest())
    a,b=offers(team,6 if real else 2)
    issued=finalize(a,long=True)
    other=finalize(b)
    evidence={}
    for template in ("bid_summary","bid_technical"):
        cmd,state=conversion(a,issued,template)
        docx=request(a,"/issued/docx",cmd).content
        word="".join(ET.fromstring(ZipFile(BytesIO(docx)).read("word/document.xml")).itertext())
        pdf=request(a,"/issued/pdf",cmd).content
        assert sha256(docx).hexdigest()==state["docx_sha256"]
        assert sha256(pdf).hexdigest()==state["pdf_sha256"]
        assert "内部笔记哨兵" not in word and "独立测评" not in word
        assert all(row["pin"]["quote"] in word for row in state["manifest"]["rows"])
        if real:
            path=tmp_path/(template+".pdf")
            path.write_bytes(pdf)
            text="".join(subprocess.check_output(["pdftotext",str(path),"-"]).decode().split())
            assert "内部笔记哨兵" not in text and "独立测评" not in text
            assert state["manifest"]["business_sha256"] in text
            for row in state["manifest"]["rows"]:
                assert row["pin"]["quote"] in text
                assert "".join(row["wording"].split()) in text
            state["visual_checks"]=verify_pdf(path,tmp_path)
            if destination:=os.environ.get("AF_PUBLICATION_RECEIPT"):
                target=Path(destination)
                target.mkdir(parents=True,exist_ok=True)
                (target/(template+".pdf")).write_bytes(pdf)
                (target/(template+".docx")).write_bytes(docx)
            evidence[template]=state
    cb,_=conversion(b,other,"bid_summary")
    old=request(a,"/issued/pdf",cmd).content
    correction=capture(b["req"],b["src"],"采购更正公告","correction-b",b["header"]+"更正为必须提供第三方签章。")
    b["update"]("/corrections",kind="requirements",raw_text="必须提供第三方签章",evidence=ref(correction,"必须提供第三方签章"),
                affected_row_ids=[b["read"]()["rows"][0]["id"]])
    request(b,"/issued/pdf",cb,status=409)
    assert request(a,"/issued/pdf",cmd).content==old
    deadline=datetime.fromisoformat(a["read"]()["clock"])
    class Cutoff(datetime):
        @classmethod
        def now(cls,tz=None):
            return deadline.astimezone(tz)
    monkeypatch.setattr(book,"datetime",Cutoff)
    request(a,"/issued/pdf",cmd,status=409)
    if real and evidence and os.environ.get("AF_PUBLICATION_RECEIPT"):
        (target/"receipt.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+"\n")


def test_signed_attachment_replacement_and_access_loss(team,monkeypatch):
    from base64 import b64encode
    from test_commercial_r7_radar import ok
    monkeypatch.setattr(queue,"render_pdf",lambda word:b"%PDF-synthetic"+sha256(word).digest())
    a,b=offers(team,1)
    src=b["src"]
    req=b["req"]
    url="/api/intelligence/sources/"+src["id"]
    cfg=ok(req("admin","PATCH",url,{**src["config"],"readable_scope":"body_and_attachments","expected_revision":src["revision"]}))
    def attach(w,old):
        value="需提供验收表。"
        path="/api/intelligence/signals/"+w["notice"]["id"]+"/attachments"
        file=ok(req("admin","POST",path,dict(revision_id=w["notice"]["revision_id"],url=src["config"]["entry_url"]+w["notice"]["id"]+"/附件.txt",
            filename="附件.txt",expected_version=old,page_no=2,content_base64=b64encode(("首页\f"+value+"样例"+str(old)).encode()).decode())))
        if old:return
        w["update"]("/requirements",label="交付明细",category="document",quote=value,attachment_id=file["id"],
                    page_no=2,owner_id=team[1]["editor"],reviewer_id=team[1]["admin"])
        w["proof"](1,"乙项")
        w["freeze"]()
        row=w["read"]()["rows"][-1]
        split=w["send"]("split",row_id=row["id"],source_key=row["source_keys"][0],quote=value,check="验收表",obligation="required")
        cid=split["criteria"][-1]["id"]
        w["send"]("assess",target=cid,result="full",note="内部意见",use_row_proof=True)
        w["ids"].append(cid)
    attach(a,0);attach(b,0)
    ca,sa=conversion(a,finalize(a),"bid_technical")
    cb,sb=conversion(b,finalize(b),"bid_technical")
    for state in (sa,sb):
        last=state["manifest"]["rows"][-1]
        assert last["page"]==2 and last["attachment_revision"]==1
    old=request(a,"/issued/docx",ca).content
    attach(b,1)
    request(b,"/issued/docx",cb,status=409)
    assert request(a,"/issued/docx",ca).content==old
    ok(req("admin","PATCH",url,{**cfg["config"],"readable_scope":"body_only","expected_revision":cfg["revision"]}))
    request(a,"/issued/docx",ca,status=403)
