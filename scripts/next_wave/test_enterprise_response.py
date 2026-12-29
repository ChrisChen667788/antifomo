"""Synthetic bid evidence and cross-account actions. Never makes a submission."""

from copy import deepcopy
from hashlib import sha256

import enterprise_response as api
import pytest

NOW = "2026-12-29T08:00:00Z"
DUE = "2027-01-08T12:00:00+08:00"


def evidence(name):
    return sha256(("synthetic-only/" + name).encode()).hexdigest()


def example(view, action, **match):
    return deepcopy(
        next(
            row["cmd"]
            for row in view["examples"]
            if row["cmd"]["action"] == action
            and all(row["cmd"].get(k) == v for k, v in match.items())
        )
    )


def integration(get, post, linked=True):
    """Exercise the HTTP-backed UI examples using caller-provided get(who), post(who,cmd)."""
    author, reviewer = ("editor", "admin") if linked else ("admin", "editor")

    def send(who, action, **extra):
        cmd = example(get(who), action)
        if "receipt" in cmd:
            cmd["receipt"] = evidence(action + who)
        return post(who, {**cmd, **extra})

    send(author, "import_pursuit" if linked else "start")
    send(reviewer, "qualify", proof=evidence("qualification"))
    send(author, "lot")
    send(author, "page")
    send(author, "requirement")
    send(author, "assign")
    send(author, "proof")
    send(author, "attach")
    send(author, "answer")
    send(author, "promise")
    send(reviewer, "verify")
    send(reviewer, "authorize")
    send(reviewer, "review", note="复核原文及服务期限")
    send(author, "quote")
    send(reviewer, "approve_price")
    send(author, "freeze")
    send(author, "release")
    send(reviewer, "release")
    export = send(reviewer, "manifest")
    assert export["result"]["handover"]["internal_only"]
    result = send(reviewer, "accept")
    assert result["state"]["accepted"]
    return result


class Lab:
    def __init__(self):
        self.now = NOW
        self.state = {}
        self.tickets = {k: evidence(k) for k in ("admin", "editor", "peer")}
        self.pursuit = {
            "id": "pursuit1",
            "title": "Cloud rollout",
            "stamp": evidence("lead"),
            "due": DUE,
            "owner": "editor",
            "expired": False,
        }
        self.history = []

    def ctx(self, who="admin"):
        return {
            "space": "tenant-A",
            "project": "o-21",
            "region": "SG",
            "actor": who,
            "admins": ["admin"],
            "editors": list(self.tickets),
            "_tickets": self.tickets,
            "now": self.now,
            "_source": {"title": "Synthetic"},
            "basis": evidence("basis"),
            "_pursuit": self.pursuit,
        }

    def get(self, who="admin"):
        ctx = self.ctx(who)
        state = api.visible(ctx, self.state)
        return {"state": state, "examples": api.examples(ctx, state), "ctx": ctx}

    def post(self, who, cmd):
        result = api.run(self.ctx(who), self.state, cmd)
        self.history.append((who, cmd["action"], deepcopy(self.state)))
        return {**self.get(who), "result": result}

    def reject(self, who, cmd):
        before = deepcopy(self.state)
        with pytest.raises(ValueError):
            self.post(who, cmd)
        assert self.state == before

    def cmd(self, who, action, **patch):
        cmd = example(self.get(who), action)
        if "receipt" in cmd:
            cmd["receipt"] = evidence(who + action)
        return {**cmd, **patch}

    def send(self, who, action, **patch):
        return self.post(who, self.cmd(who, action, **patch))

    def after(self, action):
        self.state = deepcopy(next(s for _, a, s in self.history if a == action))
        return self

    def link(self):
        return api.bridge(self.ctx(), self.state)


@pytest.fixture(scope="module")
def journey():
    lab = Lab()
    integration(lab.get, lab.post)
    return lab


@pytest.fixture
def flow(journey):
    return deepcopy(journey)


def test_725_import_withdrawal_and_standalone(flow):
    assert flow.link()["owner"] == "admin"
    flow.pursuit["stamp"] = evidence("new")
    assert flow.link() is None
    assert not flow.get()["state"]["current"]
    flow.pursuit = None
    assert flow.link() is None
    standalone = Lab()
    standalone.pursuit = None
    integration(standalone.get, standalone.post, linked=False)
    assert standalone.link()["owner"] == "editor"
    assert api.bridge(standalone.ctx() | {"region": "GB"}, standalone.state) is None


def test_726_no_self_qualification_or_partial_pass(flow):
    flow.after("import_pursuit")
    cmd = flow.cmd("admin", "qualify", proof=evidence("q"))
    flow.reject("editor", cmd)
    flow.post("admin", cmd | {"fit": False})
    assert not flow.get()["state"]["admitted"]
    assert "lot" not in {x["cmd"]["action"] for x in flow.get("editor")["examples"]}


def test_727_separate_lots_and_submission_deadline(flow):
    flow.after("lot")
    cmd = flow.cmd("editor", "lot", currency="SGD", limit=100)
    flow.reject("editor", cmd | {"due": "2027-01-09T00:00:00Z"})
    flow.reject("editor", cmd | {"lot": "L1"})
    flow.post("editor", cmd)
    assert flow.state["lots"]["L2"]["currency"] == "SGD"
    flow.pursuit.update(stamp=evidence("correction"), due="2027-01-01T00:00:00Z")
    reset = flow.send("editor", "renew")["state"]
    assert all(lot["due"] == flow.pursuit["due"] for lot in reset["lots"].values())
    assert not reset["admitted"]


def test_728_immutable_source_page_and_digest(flow):
    flow.after("page")
    page = flow.state["lots"]["L1"]["pages"]["RFP/1"]
    assert page["hash"] == sha256(page["text"].encode()).hexdigest()
    flow.reject("editor", flow.cmd("editor", "page", number=1, text="changed"))
    flow.reject("admin", flow.cmd("editor", "page"))


def test_729_exact_page_range_no_ambiguous_quotation(flow):
    flow.after("page")
    flow.send("editor", "page", text="🧭 服务 缺口 服务 模型")
    cmd = flow.cmd("editor", "requirement", number=2, excerpt="服务")
    flow.reject("editor", cmd)
    flow.reject("editor", cmd | {"excerpt": "含糊"})
    flow.post("editor", cmd | {"excerpt": "缺口 服务"})
    cite = flow.state["lots"]["L1"]["items"]["R1"]["citation"]
    assert (cite["start"], cite["end"]) == (5, 10)


def test_730_matrix_required_coverage_and_price_independent(flow):
    flow.after("requirement")
    before = flow.send("admin", "matrix")["result"]
    assert before["mandatory_open"] == 1 and not before["coverage_bp"]
    flow.after("review")
    after = flow.send("admin", "matrix")["result"]
    assert after["coverage_bp"] == 10000 and after["gates"] == ["L1/price"]
    assert flow.send("editor", "lot")["result"]["selection"] == {"lot": "L2"}
    show = flow.get()["state"]["assessment"]["by_lot"]
    assert show["L1"]["coverage_bp"] == 10000 and show["L2"]["coverage_bp"] == 0


def test_731_author_grant_reissued_requires_reassignment(flow):
    flow.after("approve_price")
    flow.tickets["admin"] = evidence("new-grant")
    assert not flow.get()["state"]["assessment"]["ready"]
    assert not flow.get()["state"]["admitted"]
    flow.send("admin", "qualify", proof=evidence("confirm"))
    flow.reject("editor", flow.cmd("editor", "assign", reviewer="editor"))
    flow.send("editor", "assign")
    assert not flow.get()["state"]["lots"]["L1"]["items"]["R1"]["current"]


def test_732_proof_temporal_validity_and_uniqueness(flow):
    flow.after("proof")
    cmd = flow.cmd("editor", "proof")
    flow.reject("editor", cmd | {"receipt": "x"})
    flow.reject("editor", cmd | {"proof": "P1"})
    flow.reject("editor", cmd | {"expires": "2025-01-01T00:00:00Z"})


def test_733_no_expired_or_cross_lot_proofs(flow):
    flow.after("proof")
    flow.send("editor", "lot")
    flow.send("editor", "proof", lots=["L2"])
    flow.send("editor", "proof", expires="2026-12-30T14:00:00Z")
    flow.send("editor", "proof", valid_from="2027-01-01T00:00:00Z")
    for ident in ("P2", "P3", "P4"):
        flow.reject("editor", flow.cmd("editor", "attach", proof=ident))
    flow.send("editor", "attach")
    assert flow.state["lots"]["L1"]["items"]["R1"]["proof"] == "P1"


def test_734_clarification_must_close_and_reopen_review(flow):
    flow.after("approve_price")
    flow.send("editor", "ask", question="期限按哪一地计算？")
    cmd = flow.cmd("admin", "clarify", reply="按采购地当地时间。")
    flow.reject("editor", cmd)
    assert "clarification" in flow.get()["state"]["assessment"]["lines"][0]["blockers"]
    flow.reject("peer", cmd)
    flow.post("admin", cmd)
    assert flow.get()["state"]["assessment"]["lines"][0]["blockers"] == ["review"]
    flow.send("editor", "ask", responder="peer", question="复核送达地址")
    del flow.tickets["peer"]
    flow.send("admin", "clarify", reply="已复核")


def test_735_amendment_only_invalidates_target(flow):
    flow.after("approve_price")
    flow.send("editor", "requirement", kind="info")
    items = flow.state["lots"]["L1"]["items"]
    other = deepcopy(items["R2"])
    flow.send("editor", "page", text="补遗 · 增补授权委托书")
    result = flow.send("editor", "amend")["result"]
    assert result["impact"] == [["L1", "R1"]]
    assert flow.state["lots"]["L1"]["items"]["R2"] == other
    assert "answer" in flow.get()["state"]["assessment"]["lines"][0]["blockers"]


def test_736_concurrent_answer_and_version_preservation(flow):
    flow.after("answer")
    cmd = flow.cmd("editor", "answer", text="修订条款")
    flow.post("editor", cmd)
    flow.reject("editor", cmd)
    rows = flow.state["lots"]["L1"]["items"]["R1"]["responses"]
    assert [r["version"] for r in rows] == [1, 2] and rows[1]["text"] == "修订条款"


def test_737_old_proof_or_answer_reference_refused(flow):
    flow.after("answer")
    cmd = flow.cmd("admin", "verify")
    flow.reject("editor", cmd)
    flow.send("editor", "answer", text="新答复")
    flow.reject("admin", cmd)
    flow.send("admin", "verify")


def test_738_returned_answer_cannot_be_reapproved_without_revision(flow):
    flow.after("authorize")
    approve = flow.cmd("admin", "review", note="符合")
    flow.post("admin", approve | {"decision": "return", "note": "请补服务窗口"})
    flow.reject("admin", approve)
    flow.reject("editor", flow.cmd("editor", "answer"))
    flow.send("editor", "answer", text="仅工作日", commitment=False)
    flow.send("admin", "verify")
    flow.send("admin", "review", note="已补充")
    assert [
        m["decision"] for m in flow.state["lots"]["L1"]["items"]["R1"]["comments"]
    ] == ["return", "pass"]


def test_739_exception_cannot_override_mandatory_clause(flow):
    flow.after("attach")
    flow.reject("editor", flow.cmd("editor", "answer", alternative="仅工作日"))
    flow.after("page")
    flow.send("editor", "requirement", kind="score", evidence_required=False)
    flow.send("editor", "assign")
    flow.send("editor", "answer", commitment=False, alternative="仅工作日")
    flow.send("admin", "verify")
    decision = flow.cmd("admin", "review", note="已核")
    flow.reject("admin", decision)
    flow.send("admin", "exception")
    flow.post("admin", decision)


def test_740_commitment_bound_to_person_and_service_deadline(flow):
    flow.after("answer")
    promise = flow.cmd("editor", "promise")
    flow.reject("editor", promise | {"owner": "inactive"})
    flow.reject("editor", promise | {"service_due": DUE})
    flow.post("editor", promise)
    assert flow.state["lots"]["L1"]["items"]["R1"]["promise"]["owner"]["by"] == "admin"


def test_741_change_revokes_promise_authorization(flow):
    flow.after("authorize")
    previous = flow.cmd("admin", "authorize")
    flow.send("editor", "promise", text="调整交付范围")
    flow.reject("admin", previous)
    assert "promise" in flow.get()["state"]["assessment"]["lines"][0]["blockers"]


def test_742_integer_amount_currency_and_ceiling(flow):
    flow.after("review")
    cmd = flow.cmd("editor", "quote")
    flow.reject("editor", cmd | {"currency": "USD"})
    for price in (False, 0, 1.2, 5000001):
        flow.reject(
            "editor", cmd | {"lines": [{"sku": "A", "unit": price, "quantity": 1}]}
        )
    row = cmd["lines"][0]
    flow.reject("editor", cmd | {"lines": [row, row]})
    flow.post("editor", cmd)
    assert flow.state["lots"]["L1"]["price"]["amount"] == row["unit"]


def test_743_repricing_invalidates_verification(flow):
    flow.after("quote")
    approval = flow.cmd("admin", "approve_price")
    flow.reject("editor", approval)
    flow.post("admin", approval)
    flow.send("editor", "quote", lines=[{"sku": "X", "unit": 50, "quantity": 8}])
    flow.reject("admin", approval)
    assert not flow.get()["state"]["assessment"]["ready"]


def test_744_deadline_in_absolute_time(flow):
    flow.after("approve_price")
    freeze = flow.cmd("editor", "freeze")
    flow.now = "2027-01-08T03:15:00Z"
    assert flow.send("admin", "calendar")["result"]["deadlines"] == [
        {"due": DUE, "lot": "L1", "remaining_minutes": 45, "status": "urgent"}
    ]
    flow.now = "2027-01-08T04:00:00Z"
    flow.reject("editor", freeze)


def test_745_immutable_frozen_packet(flow):
    flow.after("approve_price")
    previous = flow.cmd("editor", "quote")
    flow.send("editor", "freeze")
    flow.reject("editor", previous)
    cmd = flow.cmd("editor", "release")
    flow.state["lots"]["L1"]["title"] = "tampered"
    flow.reject("editor", cmd)
    assert not flow.get()["state"]["intact"]


def test_746_distinct_signers_and_independent_proof(flow):
    flow.after("freeze")
    cmd = flow.cmd("editor", "release")
    flow.reject("admin", cmd)
    flow.post("editor", cmd)
    flow.reject("editor", cmd)
    flow.reject("admin", cmd)
    flow.send("admin", "release")
    assert flow.get()["state"]["released"]
    assert flow.link() is None


def test_747_export_only_current_internal_packet(flow):
    flow.after("release")
    flow.send("admin", "release")
    view = flow.send("admin", "manifest")
    doc = view["result"]["handover"]
    assert (
        doc["submitted"] is False
        and doc["packages"][0]["items"][0]["source"]["page"] == "RFP/1"
    )
    assert "_grant" not in str(view["state"]) and "_grant" not in str(doc)
    assert "receipt" in doc["reviews"][0]


def test_748_acceptance_persists_past_tender_deadline_not_grant_changes(flow):
    flow.after("release")
    flow.send("admin", "release")
    cmd = flow.cmd("admin", "accept")
    flow.reject("editor", cmd)
    flow.post("admin", cmd)
    handover = flow.link()
    assert handover["commitments"] and handover["owner"] == "admin"
    flow.now = "2027-01-10T09:00:00Z"
    flow.pursuit["expired"] = True
    assert flow.link() == handover
    flow.tickets["admin"] = evidence("changed")
    assert not flow.link()


def test_749_immediate_withdrawal_even_if_upstream_lost(flow):
    cmd = flow.cmd("editor", "withdraw", reason="收到采购更正")
    flow.pursuit = None
    flow.reject("peer", cmd)
    flow.post("admin", cmd)
    assert flow.link() is None
    assert flow.state["withdrawals"][0]["stamp"] == cmd["stamp"]
    flow.reject("editor", cmd)


def test_deadline_correction_after_upstream_extension(flow):
    flow.after("approve_price")
    flow.now = "2027-01-09T04:00:00Z"
    flow.pursuit.update(stamp=evidence("new-notice"), due="2027-01-20T04:00:00Z")
    flow.send("editor", "renew")
    assert flow.state["lots"]["L1"]["due"] == DUE
    command = flow.cmd("editor", "adjust_lot", reason="更正公告延长截标")
    flow.reject("admin", command)
    flow.reject("editor", command | {"due": "2027-01-21T04:00:00Z"})
    flow.reject("editor", command | {"receipt": ""})
    flow.reject("editor", command | {"reason": "  "})
    flow.reject(
        "editor",
        {
            "action": "adjust_deadline",
            "stamp": api.date_stamp(flow.state),
            "due": "2027-03-01T00:00:00Z",
            "reason": "自行延长",
            "receipt": evidence("x"),
        },
    )
    view = flow.post("editor", command)
    assert view["result"]["affected"] == ["L1"]
    flow.reject("editor", command)
    flow.send("admin", "qualify", proof=evidence("recheck"))
    assert not flow.get()["state"]["assessment"]["ready"]
    lot = flow.state["lots"]["L1"]
    assert len(lot["prices"]) == 1 and "price" not in lot
    assert len(lot["items"]["R1"]["responses"]) == 1
    assert "proof" in flow.get()["state"]["assessment"]["lines"][0]["blockers"]
    flow.send("editor", "assign")
    flow.send("editor", "proof", receipt=evidence("new-cert"))
    flow.send("editor", "attach")
    flow.send("editor", "answer", commitment=False, text="资质按新截止核对")
    flow.send("admin", "verify")
    flow.send("admin", "review", note="已对照新截止")
    flow.send("editor", "quote")
    flow.send("admin", "approve_price")
    flow.send("editor", "freeze")
    assert flow.get()["state"]["intact"]


def test_retire_expired_lot_preserves_only_remaining_obligations(flow):
    flow.after("approve_price")
    kept = deepcopy(flow.state["lots"]["L1"])
    due = "2026-12-31T03:00:00Z"
    flow.send("editor", "lot", due=due)
    flow.post("editor", example(flow.get("editor"), "page", lot="L2"))
    flow.now = due
    cmd = example(flow.get("editor"), "retire_lot", lot="L2") | {
        "reason": "包二资格不符",
        "receipt": evidence("no-bid"),
    }
    flow.reject("admin", cmd)
    flow.reject("editor", cmd | {"lot": "L1"})
    view = flow.post("editor", cmd)["state"]
    assert not view["admitted"] and view["on_time"]
    assert flow.state["lots"] == {"L1": kept} and flow.state["retired"]["L2"]["pages"]
    assert view["corrections"][-1]["reason"] == "包二资格不符" and "_grant" not in str(
        view
    )
    flow.send("admin", "qualify", proof=evidence("remaining"))
    flow.reject("editor", flow.cmd("editor", "lot", lot="L2"))
    assert flow.cmd("editor", "lot")["lot"] == "L3"
    adjust = flow.cmd("editor", "adjust_lot", due="2027-01-05T00:00:00Z", reason="提前")
    flow.send("editor", "freeze")
    flow.reject("editor", adjust)
    flow.send("editor", "release")
    flow.send("admin", "release")
    doc = flow.send("admin", "manifest")["result"]["handover"]
    assert [row["lot"] for row in doc["packages"]] == ["L1"]
    assert "retired" not in str(doc)
    flow.send("admin", "accept")
    assert flow.link()["commitments"] == doc["commitments"]


def test_independent_project_deadline_reopened_then_tightened():
    flow = Lab()
    integration(flow.get, flow.post, linked=False)
    flow.after("approve_price")
    previous = flow.state["source"]["due"]
    flow.now = previous
    regranted = deepcopy(flow)
    regranted.tickets["admin"] = evidence("new-local-authorization")
    assert not regranted.get()["state"]["current"]
    resumed = regranted.send("admin", "renew")["state"]
    assert resumed["current"] and not resumed["on_time"]
    assert regranted.cmd("admin", "adjust_deadline")["due"] == previous
    new = "2027-01-25T08:00:00Z"
    flow.send("admin", "adjust_deadline", due=new, reason="独立项目公告延期")
    assert flow.state["lots"]["L1"]["due"] == previous
    view = flow.send("admin", "adjust_lot", reason="包一同步公告")["state"]
    assert view["lots"]["L1"]["due"] == new
    assert view["corrections"][-1]["changes"][0]["payment"]["receipt"]
    flow.send("admin", "adjust_deadline", due="2027-01-20T08:00:00Z", reason="采购更正")
    assert flow.state["lots"]["L1"]["due"] == "2027-01-20T08:00:00Z"
    flow.send("admin", "retire_lot", reason="放弃响应")
    flow.send("editor", "qualify", proof=evidence("q"))
    assert not flow.get()["state"]["assessment"]["ready"]
    flow.reject("admin", {"action": "freeze", "recipient": "editor"})
