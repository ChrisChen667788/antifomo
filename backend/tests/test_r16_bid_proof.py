"""2.161.2: test an expiring 01 proof, a missing 02 proof and two issued formats."""
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
import os
import subprocess
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import ZipFile

from app.services import commercial_r12_bid as book
from app.services.commercial_bid_proof import validity
from test_r5_commercial_journey import team as team
from test_commercial_r7_radar import capture, ref
from test_commercial_bid_publication import conversion, request
from r15_bid_fixture import offers, finalize


def test_unambiguous_lot_and_inclusive_beijing_date():
    end = datetime(2026,12,16,16,0,tzinfo=UTC)
    lines = ["包号：01","证书有效期至：2026年12月16日"]
    assert validity("01",lines,end-timedelta(seconds=1))["valid"]
    assert validity("01",lines,end)["reason"] == "expired"
    assert validity("02",lines,end)["reason"] == "lot_conflict"
    assert validity("01",lines+["包号：02"],end)["reason"] == "lot_conflict"
    assert validity("01",["有效至：2026-02-30"],end)["reason"] == "date_uncertain"


def test_stale_01_missing_02_and_mismatched_proof_never_sign(team,monkeypatch):
    a,b=offers(team,1,lots=("01","02"))
    req=a["req"]
    cutoff=(datetime.now(UTC)+timedelta(days=1)).astimezone(book.UTC).date()
    report=capture(req,a["kb"],"审计报告","only-01","适用标包：01\n有效至："+cutoff.isoformat()+"\n合成审计报告，已实测。")
    proof=ref(report,"已实测")
    row=a["read"]()["rows"][0]["id"]
    a["update"]("/requirements/"+row,"editor",action="submit",response="提供审计",proof_evidence=proof)
    a["update"]("/requirements/"+row,action="approve")
    a["freeze"]()
    a["send"]("assess",target=a["ids"][0],result="full",use_row_proof=True,note="已核对")
    issued=finalize(a)
    initial=a["read"]()["criteria"][0]["proof_check"]
    assert initial["explicit_lot"] and initial["valid"] and initial["expires_at"]
    doc=b["read"]()
    bad=req("editor","POST",b["url"].replace("response-book","bids")+"/requirements/"+doc["rows"][0]["id"],{
        "action":"submit","response":"错包证明","proof_evidence":proof,"expected_revision":doc["bid_revision"],"idempotency_key":str(uuid4())})
    assert bad.status_code==409
    b["send"]("assess",target=b["ids"][0],result="full",note="没有审计报告",expected=422)
    gap=b["send"]("assess",target=b["ids"][0],result="gap",note="待补报告")
    assert gap["criteria"][0]["status"]=="gap" and not gap["receipts"]
    b["send"]("sign","admin",expected_sha256=gap["sha256"],expected=409)
    class Expired(datetime):
        @classmethod
        def now(cls,tz=None):
            return datetime.fromisoformat(initial["expires_at"]).astimezone(tz)
    monkeypatch.setattr(book,"datetime",Expired)
    stale=a["read"]()
    assert stale["criteria"][0]["proof_check"]["reason"]=="expired"
    assert stale["impact"]["rows"][0]["changed"]
    assert stale["receipts"][0]["id"]==issued["id"] and not stale["receipts"][0]["valid"]
    a["send"]("sign","admin",expected_sha256=stale["sha256"],expected=409)
    assert req("admin","GET",a["url"]+"/download?receipt_id="+issued["id"]).status_code==409


def test_real_same_receipt_on_both_files(team,monkeypatch,tmp_path):
    real=os.getenv("AF_R15_REAL_PDF")=="1"
    if not real:
        from app.services import commercial_pdf_queue as queue
        monkeypatch.setattr(queue,"render_pdf",lambda word:b"%PDF-synthetic")
    a,b=offers(team,1,lots=("01","02"))
    issued=finalize(a)
    base,state=conversion(a,issued,"bid_technical")
    for ext in ("docx","pdf"):
        response=request(a,"/issued/"+ext,base)
        assert response.headers["X-Bid-Receipt"]==issued["id"]
        assert response.headers["X-Bid-Revision"]==str(issued["bid_revision"])
        if ext=="docx":
            text="".join(ElementTree.fromstring(ZipFile(BytesIO(response.content)).read("word/document.xml")).itertext())
        elif real:
            name=Path(tmp_path)/"proof.pdf"
            name.write_bytes(response.content)
            text=subprocess.check_output(["pdftotext",str(name),"-"]).decode()
        else:
            continue
        assert issued["id"] in "".join(text.split()) and "内部笔记哨兵" not in text
    request(b,"/issued/pdf",base,status=409)
    request(a,"/issued/pdf",{**base,"revision":base["revision"]+1},status=409)
