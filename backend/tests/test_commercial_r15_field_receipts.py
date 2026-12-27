"""Four isolated migrated projects, four independently persisted business fields each."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import pytest
import test_commercial_service_cases as cases
from sqlalchemy import create_engine
from test_commercial_r12_bid import workflow  # noqa: F401
from test_commercial_r7_radar import ok
from test_r5_commercial_journey import team  # noqa: F401


def approve(w):
    req, signal = w["req"], w["notice"]
    base = "/api/commercial/spaces/" + w["people"]["space"] + "/memories"
    suffix = "?project_id=" + w["op"]["id"]
    source = dict(resource_type="evidence", resource_id=signal["revision_id"],
                  revision=signal["version"], content_digest=signal["content_sha256"])
    body = dict(kind="procedure", audience="project", idempotency_key=str(uuid4()), source_refs=[source],
                content="适用岗位：联访\n适用情形：对齐范围\n停止或转人工的条件：无证据\n办理步骤：先核实输入\n交给下一岗的产物：已确认清单")
    card = ok(req("admin", "POST", base+"/candidates"+suffix, body))
    root = base + "/" + card["id"]
    review = ok(req("admin", "POST", root+"/review"+suffix))
    ok(req("editor", "POST", "/api/reviews/"+review["id"]+"/decision",
           dict(expected_revision=review["draft_revision"], expected_digest=review["content_digest"],
                decision="approved", reason="按原件复核")))
    result = ok(req("admin", "POST", root+"/approve"+suffix, dict(
        expected_digest=card["content_digest"], expected_revision=1, review_id=review["id"])))
    return (dict(memory_id=card["id"], content_digest=result["content_digest"], card_revision=result["revision"]),
            lambda action: root + "/" + action + suffix)


def visit(w, pin, cause):
    people = w["people"]
    return dict(role="sales", customer_facts="排查慢", next_contact="负责人", unconfirmed="是否在排队",
                next_action="先核实输入并安排下次会谈", owner_id=people["admin"], skill_ref=pin,
                due_at="2027-01-08T10:00:00+08:00", idempotency_key="visit",
                brief=dict(decision="预算摸底" if cause == "input" else "正式选型", unknown="谁接收",
                           verifier_id=people["editor"], bottleneck=cause, rejected="直接迁移",
                           partner_id=people["editor"], partner_action="复现一笔办理并核实交接范围"))


def cast(req, path, body):
    return req("admin", "POST", path, body)


@pytest.mark.parametrize(("cause", "hint"), [
    ("input", "样本"), ("approval", "审批"), ("local_only", "现场"), ("capacity", "高峰"),
])
def test_four_fields(workflow, cause, hint, tmp_path, monkeypatch):
    w = workflow
    req, send, oid = w["req"], w["send"], w["op"]["id"]
    pin, endpoint = approve(w)
    root = "/api/commercial/opportunities/" + oid
    audit = root + "/skill-uses"
    meetings = root + "/meetings"
    payload = visit(w, pin, cause)
    assert req("external", "GET", audit).status_code == 403
    assert cast(req, meetings, dict(payload, skill_ref=dict(pin, card_revision=42))).status_code == 409
    assert not ok(req("admin", "GET", meetings))["items"]
    assert not ok(req("admin", "GET", audit))["history"]
    meeting = ok(cast(req, meetings, payload))
    assert meeting == ok(cast(req, meetings, payload))
    assert hint in meeting["data"]["verify_next"]
    assert meeting["data"]["assignment_id"] != meeting["data"]["partner_assignment_id"]
    cid = send("split", **w["clause"])["criteria"][0]["id"]
    send("assess", target=cid, result="full", note="核实输入后查看报告", use_row_proof=True, skill_ref=pin)
    send("review", actor="admin", target=cid, decision="accept", reason="复核材料一致")
    book = send("paragraph", criteria=[cid], heading="技术响应", wording="提交可核验的审计报告。")
    signed = send("sign", actor="admin", expected_sha256=book["sha256"])["receipts"][-1]
    download = w["url"] + "/download?receipt_id=" + signed["id"]
    pdf = req("admin", "GET", download)
    assert pdf.status_code == 200 and sha256(pdf.content).hexdigest() == signed["sha256"]

    # Reuse the exact same project through won, delivery, handoff and first response.
    def with_pin(actor, method, path, data=None):
        if "/handoffs/" in path and path.endswith("/review"):
            data = dict(data, skill_ref=pin)
        return req(actor, method, path, data)
    monkeypatch.setattr(cases, "sample_opportunity", lambda team: (w["notice"], w["op"]))
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        call, _, url, data, _ = cases.seed_service_basis((with_pin, w["people"]), engine)
    finally:
        engine.dispose()
    issue = call("editor", "POST", url, data)
    url += "/" + issue["id"] + "/events"
    event = dict(expected_revision=1, action="respond", note="已接收，先检查输入", skill_ref=pin, idempotency_key="svc")
    call("editor", "POST", url, event)
    call("editor", "POST", url, dict(event, expected_revision=2, idempotency_key="again"), 422)

    def get():
        return ok(req("admin", "GET", audit))

    results = get()
    refs = results["references"]
    assert len(results["history"]) == len(refs) == 4
    assert {r["target_kind"] for r in refs} == {"meeting", "r12_bid_book", "delivery_project", "service_case"}
    assert all(r["edited"] and not r["needs_review"] and r["card_revision"] == 1 for r in refs)
    assert "先核实输入" not in str(results)
    assert results["counts"]["adopted_tasks"] == 4
    mid = next(r for r in refs if r["target_kind"] == "meeting")
    assert mid["task_ref"] == meeting["data"]["assignment_id"]
    feedback = endpoint("feedback")
    votes = []
    for ref in refs:
        vote = dict(event_id=str(uuid4()), task_ref=ref["task_ref"], outcome="useful", reason="verified",
                    card_revision=pin["card_revision"], content_digest=pin["content_digest"])
        if ref["actor_id"] == w["people"]["admin"]:
            vote["reference_id"] = ref["event_id"]
        with ThreadPoolExecutor(5) as pool:
            rows = list(pool.map(lambda _: ok(cast(req, feedback, vote)), range(5)))
        assert len({row["event_id"] for row in rows}) == 1
        votes.append(vote)
    assert get()["counts"]["votes"] == 4
    vote = votes[0]
    assert cast(req, feedback, dict(vote, outcome="irrelevant")).status_code == 409
    other = dict(vote, event_id=str(uuid4()), reference_id=None, reason="handover", handover_to="sa", stop_reason="permission", outcome="irrelevant")
    ok(req("editor", "POST", feedback, other))
    assert get()["counts"] == dict(adopted_tasks=4, votes=5, pending=0, handover=1)
    def revise(_):
        return cast(req, feedback, dict(vote, event_id=str(uuid4()), prev_event_id=vote["event_id"],
                                        reason="corrected", outcome="outdated")).status_code
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(revise, range(2))) == [201, 409]
    assert get()["counts"]["votes"] == 5
    # A supervisor can initiate and release a review, without editing any original field.
    cmd = dict(action="review", event_id=str(uuid4()), prev_event_id=mid["event_id"],
               expected_revision=mid["current_revision"])
    ticket = ok(cast(req, audit, cmd))
    assert ok(cast(req, audit, cmd)) == ticket and get()["counts"]["pending"] == 1
    ok(cast(req, audit, dict(cmd, action="verify", event_id=str(uuid4()), prev_event_id=ticket["event_id"])))
    assert get()["counts"]["pending"] == 0
    start = perf_counter()
    for _ in range(2):
        ok(cast(req, endpoint("revoke"), {"reason":"已撤回"}))
    after = get()
    elapsed_ms = round((perf_counter()-start)*1000, 2)
    assert after["counts"]["pending"] == 4
    assert cast(req, meetings, dict(payload, idempotency_key="stale")).status_code == 409
    assert cast(req, feedback, dict(vote, event_id=str(uuid4()))).status_code == 409
    # Winning and changing the delivery baseline can require fresh authorization.
    check = ok(req("admin", "GET", w["url"] + "/verify/" + signed["id"]))
    assert check["sha256"] == sha256(pdf.content).hexdigest()
    old = req("admin", "GET", download)
    assert old.content == pdf.content if check["valid"] else old.status_code == 409
    if path := os.getenv("R15_FIELD_OUTPUT"):
        Path(path, cause + ".json").write_text(json.dumps(dict(
            project=oid, fields=refs, votes_before_correction=4, replays_per_vote=5,
            after=after["counts"], revoked_to_list_ms=elapsed_ms, signed_sha256=signed["sha256"],
        ), ensure_ascii=False, indent=2)+"\n")


def test_withdrawn_before_signature_no_notification(workflow):
    w = workflow
    req, send = w["req"], w["send"]
    pin, endpoint = approve(w)
    root = "/api/commercial/opportunities/" + w["op"]["id"]
    ok(cast(req, root+"/meetings", visit(w, pin, "approval")))
    cid = send("split", **w["clause"])["criteria"][0]["id"]
    send("assess", target=cid, result="full", note="先核实输入", use_row_proof=True, skill_ref=pin)
    send("review", actor="admin", target=cid, decision="accept", reason="复核材料一致")
    book = send("paragraph", criteria=[cid], heading="技术响应", wording="提交可核验的审计报告。")
    assert not book["blockers"]
    for _ in range(2):
        ok(cast(req, endpoint("revoke"), {"reason": "撤回先于签发"}))
    rejected = send("sign", actor="admin", expected_sha256=book["sha256"], expected=409)
    assert "经验" in rejected["detail"]
    assert not w["read"]()["receipts"]
    result = ok(req("admin","GET",root+"/skill-uses"))
    assert result["counts"]["pending"] == 2
    assert len(result["history"]) == 2
    assert all(not e["edited"] for e in result["references"] if e["target_kind"] == "r12_bid_book")


def test_existing_feedback_migration_and_traced_lookup(workflow, tmp_path):
    import subprocess
    import sys
    from sqlalchemy import text
    w = workflow
    pin, endpoint = approve(w)
    req = w["req"]
    root = "/api/commercial/opportunities/"+w["op"]["id"]
    base = "/api/commercial/spaces/"+w["people"]["space"]+"/memories"
    scope = "?project_id="+w["op"]["id"]
    url = f"sqlite:///{tmp_path / 'r5.sqlite'}"
    engine = create_engine(url)
    def migrate(command, revision):
        subprocess.run([sys.executable, "-m", "alembic",command,revision],check=True,
                       env=dict(os.environ,DATABASE_URL=url),capture_output=True)
    def legacy_digest():
        with engine.connect() as db:
            rows = db.execute(text("SELECT * FROM commercial_memory_feedback ORDER BY id")).all()
            assert len(rows)==1
            return sha256(repr(rows).encode()).hexdigest()
    try:
        migrate("downgrade", "20261201_0049")
        ok(cast(req, endpoint("feedback"), dict(task_ref="legacy", outcome="useful")))
        before = legacy_digest()
        migrate("upgrade","head")
        assert before == legacy_digest()
        body = ok(req("admin","GET",root+"/skill-uses"))
        assert body["legacy"][0]["card_revision"] is None and not body["votes"]
        assert body["funnel"]["adoption_rate"] is None
        query = dict(task_ref="review-task", query="对齐范围 核实输入",limit=8)
        trace = ok(cast(req,base+"/recall"+scope,query))
        assert trace["items"][0]["id"]==pin["memory_id"]
        evidence = ("/api/intelligence/evidence/"+w["notice"]["revision_id"]+
                    "?memory_id="+pin["memory_id"]+"&lookup_id="+trace["lookup_id"])
        for _ in range(2):
            ok(req("admin","GET",evidence))
        assert req("editor","GET",evidence).status_code==404
        result=ok(req("admin","GET",root+"/skill-uses"))["funnel"]
        assert result["queries"]==result["candidates"]==result["opened"]==1
        assert result["adoption_rate"]==0 and result["adopted"]==0
    finally:
        engine.dispose()
