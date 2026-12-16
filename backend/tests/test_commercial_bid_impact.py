import json
import os
from pathlib import Path

from test_commercial_r7_radar import capture, ref
from app.services import commercial_r12_bid as book
from hashlib import sha256

import test_r5_commercial_journey as journey
from r15_bid_fixture import offers, finalize

team = journey.team


def test_shared_proof_revision_and_batch_atomicity(team):
    a,b=offers(team)
    send=a["send"]
    ids=a["ids"]
    baseline=a["read"]()["revision"]
    for targets,actor in ((ids,"editor"),(ids+[b["ids"][0]],"admin"),(ids+[ids[0]],"admin")):
        send("review_many",actor,targets=targets,decision="accept",reason="不允许",expected=409)
        assert a["read"]()["revision"]==baseline
    receipt=finalize(a)
    other=finalize(b)
    def download(w,r):
        return w["req"]("editor","GET",w["url"]+"/download?receipt_id="+r["id"])
    old=download(a,receipt).content
    assert sha256(old).hexdigest()==receipt["sha256"]
    state=a["read"]()
    assert state["impact"]["rows"][0]["dependent_ids"]==ids[:2]
    assert all(row["reviewed_at"] for row in state["impact"]["rows"])
    sections=[s["id"] for s in state["sections"]]
    reordered=send("order",sections=sections[::-1])
    assert all(not row["changed"] for row in reordered["impact"]["rows"])
    for i in range(2):
        a["proof"](i,"更换")
    a["freeze"]()
    affected=a["read"]()
    assert [r["criterion_id"] for r in affected["impact"]["rows"] if r["changed"]]==ids[:2]
    assert affected["criteria"][-1]["ready"]
    assert download(a,receipt).status_code==409
    assert download(b,other).status_code==200
    assert all(not r["changed"] for r in b["read"]()["impact"]["rows"])
    for cid in ids[:2]:
        send("assess",target=cid,result="full",use_row_proof=True,note="核对新版")
    stale=send("review_many","admin",expected=409,targets=ids[:2],expected_revision=baseline,reason="旧意见",decision="accept")
    assert stale["detail"]["current_revision"]==a["read"]()["revision"]
    fresh=send("review_many","admin",targets=ids[:2],decision="accept",reason="核对证明")
    for section in fresh["sections"]:
        if section["criteria"][0] in ids[:2]:
            curr=send("paragraph",target=section["id"],criteria=section["criteria"],heading=section["heading"],wording=section["wording"])
    latest=send("sign","admin",expected_sha256=curr["sha256"])
    assert [r["valid"] for r in latest["receipts"]]==[False,True]
    assert latest["receipts"][0]["sha256"]==sha256(old).hexdigest()

    if destination:=os.getenv("AF_MATRIX_RECEIPT"):
        Path(destination).write_text(json.dumps({
            "format":"synthetic", "original": state["impact"], "pending":affected["impact"], "corrected": latest["impact"],
            "lot_b":b["read"]()["impact"],"old_file":sha256(old).hexdigest(),"new_file":latest["receipts"][-1]["sha256"],
            "stale_revision":stale["detail"]["current_revision"],"new_valid_receipts":1,
        },ensure_ascii=False,indent=2)+"\n")


def test_missing_mapping_stops_local_review_and_termination_stops_other_lot(team,monkeypatch):
    a,b=offers(team,2)
    finalize(a)
    receipt=finalize(b)
    original=book.load_sources
    def empty(*args,**kwargs):
        ctx=original(*args,**kwargs)
        if ctx.bid["package_key"]=="A":
            for key in ctx.by_row:
                ctx.by_row[key]["keys"]=[]
        return ctx
    monkeypatch.setattr(book,"load_sources",empty)
    view=a["read"]()
    assert view["impact"]["manual"] and all(row["reason"]=="ambiguous" for row in view["impact"]["rows"])
    assert not any(c["ready"] for c in view["criteria"])
    a["send"]("sign","admin",expected=409,expected_sha256=view["sha256"])
    assert b["read"]()["receipts"][0]["valid"]
    notice=capture(b["req"],b["src"],"采购终止公告","termination-b",b["header"]+"本标包终止采购。")
    b["update"]("/corrections",kind="termination",raw_text="本标包终止采购",evidence=ref(notice,"本标包终止采购"))
    inactive=b["read"]()
    assert inactive["impact"]["terminated"] and not inactive["receipts"][0]["valid"]
    b["send"]("sign","admin",expected=409,expected_sha256=receipt["sha256"])
    assert b["req"]("editor","GET",b["url"]+"/download?receipt_id="+receipt["id"]).status_code==409
