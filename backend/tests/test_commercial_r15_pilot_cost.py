import pytest
from fastapi import HTTPException

from app.services.commercial_pilot_cost import report
from app.services.commercial_runtime import digest
from test_commercial_pilot import checked, pilot_payload, prepare, trial  # noqa: F401


def row(key, start=0, end=10, **extra):
    return dict(dict(id=key,opportunity_id="1",actor_id="sales",role="sales",proficiency="new",
        difficulty="routine",phase="work",pair_id="a",arm="local",task_ref="a",hourly_fen=24000,
        start=start,end=end,outcome="qualified"), **extra)


def test_cost_union_separate_review_wait_and_conflicting_phases():
    rows = [row(1), row(2,5,15), row(3,2,7,phase="review",actor_id="sa",role="sa"),
            row(4,15,35,phase="wait",hourly_fen=None)]
    stats = report(rows)["arms"]["local"]
    assert (stats["minutes"],stats["waiting"],stats["unit_fen"]) == (20,20,8000)
    rows.append(row(5,7,10,phase="help"))
    stats = report(rows)["arms"]["local"]
    assert stats["overlap"]==3 and stats["unit_fen"] is None and stats["minutes"]==20


def test_cost_includes_failures_and_rounds_shares_only_once():
    bill = dict(expense_id="E1", category="storage", fen=1000, share_bp=10000)
    rows = [row(1,end=15,expense=bill),row(2,end=15,expense=bill),
            row(3,start=15,end=20,task_ref="b",pair_id="b",outcome="failed")]
    assert report(rows)["arms"]["local"]["unit_fen"]==9000
    rows[2]["expense"]=bill
    with pytest.raises(HTTPException):
        report(rows)
    for r in rows:
        r["expense"]=dict(bill,share_bp=5000,fen=1)
    assert report(rows)["arms"]["local"]["unit_fen"]==8001


def test_all_abandoned_partial_correction_and_negative_time():
    rows = [row("old",hourly_fen=None,outcome="abandoned")]
    first = report(rows)["arms"]["local"]
    assert first["unit_fen"] is None and first["unpriced"]==10
    rows.append(row("new",replaces="old",outcome="abandoned"))
    improved = report(rows)["arms"]["local"]
    assert improved["unit_fen"] is None and improved["unpriced"]==0 and improved["minutes"]==10
    comparison = report([row(1,arm="baseline"),row(2,end=12)])["pairs"]
    assert comparison[0]["released_minutes"]==-2 and comparison[0]["extra_expense_fen"]==0
    assert comparison[1]["missing"]=="enhanced"


def test_pilot_scope_identity_revisions_and_export(trial):
    req,ids,sid,_,_ = trial
    _,oids=prepare(trial)
    root=f"/api/commercial/spaces/{sid}/pilot"
    trial_id = checked(req("sales","POST",root,pilot_payload(ids,oids,"rehearsal")))["id"]
    url=root+"/"+trial_id
    body=dict(expected_revision=1,idempotency_key="confirm",attestation="rehearsal",note="隔离计时")
    checked(req("sales","POST",url+"/confirm",body))
    cmd=dict(opportunity_id=oids[0],task_ref="T1",pair_id="P1",arm="local",phase="prepare",proficiency="new",
             start=0,end=10,outcome="qualified",expected_revision=2,idempotency_key="record")
    post=url+"/worklogs"
    assert req("sa","POST",post,cmd).status_code==409
    assert req("sales","POST",post,dict(cmd,actor_id=ids["sa"])).status_code==422
    assert checked(req("sales","POST",post,cmd))["revision"]==3
    assert checked(req("sales","POST",post,cmd))["revision"]==3
    export=url+"/costs?revision="
    result=checked(req("sales","GET",export+"3"))
    assert result["arms"]["local"]["unit_fen"] is None
    assert result["provenance"]=="rehearsal" and result["rows"][0]["actor_id"]=="sales"
    patch=dict(cmd,expected_revision=3,idempotency_key="price",hourly_fen=12000,replaces=result["rows"][0]["id"])
    checked(req("sales","POST",post,patch))
    assert checked(req("sales","GET",export+"3"))==result
    updated=checked(req("sales","GET",export+"4"))
    assert updated["arms"]["local"]["unit_fen"]==2000
    assert updated.pop("digest")==digest(updated)
    assert "worklogs" not in checked(req("sales","GET",root))["items"][0]["data"]
    assert req("another","GET",export+"4").status_code==403

def test_cross_case_time_cannot_inflate_savings():
    events=[row(1,0,10),row(2,5,15,task_ref="b",pair_id="b"),row(3,0,9,actor_id="sa",role="sa"),
            row(4,16,35,arm="baseline")]
    result=report(events)
    local=result["arms"]["local"]
    assert (local["minutes"],local["conflicting"],local["unit_fen"])==(24,5,None)
    assert all(c["released_minutes"] is None for c in result["pairs"])
    events[1].update(start=10,end=15)
    fixed=report(events)["arms"]["local"]
    assert fixed["minutes"]==24 and fixed["unit_fen"]==4800

