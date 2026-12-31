"""Regression cases for current authority, handoffs and advisory-only ranking."""

from copy import deepcopy

import enterprise_actions as actions
import enterprise_library as library
import enterprise_order as order
import pytest
from enterprise_quality import Circuit
from test_enterprise_actions import Case, evidence
from test_enterprise_fulfil import Lab as Service
from test_enterprise_fulfil import proof
from test_enterprise_library import live
from test_enterprise_ops import OTHER, OWNER, WORKER, later
from test_enterprise_success import Lab as Success


def test_reviewer_role_changed_without_rotating_the_editor_grant():
    lab = Case(active=True)
    lab.c["admins"] = [OTHER]
    assert lab.show()["phase"] == "stale"
    lab.reject("submit_work", proof="a" * 64, result="需重派")
    lab.reject("history", OWNER)
    lab.act(
        "rebase",
        OTHER,
        stamp=actions.version(lab.c, "success"),
        owner=WORKER,
        reason="复核人调整",
        due=later(lab.c, 2000)["now"],
        title="复核资料",
    )
    assert lab.show()["phase"] == "new"
    assert len(lab.act("history", OTHER)["history"]) == 1


def test_escalating_submitted_work_keeps_proof_and_result_together_for_participants():
    lab = Case(active=True)
    lab.act("submit_work", proof="c" * 64, result="已回签")
    lab.c = later(lab.c, 1000)
    lab.act("escalate", OWNER, reason="复核超期")
    row = lab.show()
    assert row["message"] == "复核超期"
    assert row["result"] == "已回签" and row["receipt"] == "c" * 64
    view = actions.visible(dict(lab.c, actor=OTHER), lab.s)
    assert "已回签" not in str(view) and "复核超期" not in str(view)
    lab.act("inspect", OWNER, approve=False, note="复核退回", proof="d" * 64)
    assert not lab.show().get("result")
    lab.act("submit_work", proof="e" * 64, result="重新回签")
    assert lab.show()["result"] == "重新回签"


def test_expired_delay_can_only_be_declined_and_does_not_reset_deadline():
    lab = Case(active=True)
    old = lab.show()["due"]
    lab.act("delay", due=later(lab.c, 1100)["now"], reason="等确认")
    lab.c = later(lab.c, 1100)
    commands = actions.examples(lab.c, actions.visible(lab.c, lab.s))
    assert [
        x["cmd"]["approve"] for x in commands if x["cmd"]["action"] == "settle"
    ] == [False]
    lab.act("settle", OWNER, approve=False, note="需重新申请")
    assert lab.show()["due"] == old and lab.show()["priority"] == "已逾期"


@pytest.mark.parametrize("change", ["reissued", "removed"])
def test_pending_handoff_loses_its_grant_without_stalling_original_handler(change):
    lab = Service().through("respond")
    lab.call(
        "b",
        "offer",
        case="S1",
        to="c",
        promise="仅交班双方查看",
        update="2030-01-07T02:00:00Z",
    )
    assert lab.view("c")["cases"][0]["offer"]["promise"] == "仅交班双方查看"
    assert "仅交班双方查看" not in str(lab.view("a"))
    if change == "removed":
        del lab.ctx["_tickets"]["c"]
    else:
        lab.ctx["_tickets"]["c"] = "rev2"
        assert "仅交班双方查看" not in str(lab.view("c"))
    original = deepcopy(lab.s)
    view = lab.view("b")["cases"][0]
    assert "offer" not in view and view["shifts"][-1]["outcome"] == "revoked"
    assert lab.s == original
    lab.call("b", "repair", case="S1", proof=proof(501))
    assert lab.r["status"] == "retesting" and lab.r["owner"] == "b"
    assert lab.r["shifts"][-1]["outcome"] == "revoked"


def test_archive_preserves_used_receipts_without_old_business_content():
    lab = Service().through("respond")
    old = lab.r["response"]["proof"]
    lab.ctx["_tickets"]["b"] = "renewed"
    lab.call("a", "archive", stamp=lab.view("a")["stamp"])
    lab.call("a", "open", title="新履约", commitments=["新范围"])
    assert old in lab.s["_proofs"] and old not in str(lab.view("a"))
    lab.call("a", "assign", delivery="b", service="b")
    lab.deny("a", "send", lines=[{"item": "C1", "due": "2030-01-20", "proof": old}])


def test_overdue_intervention_status_is_not_a_second_intervention_type():
    lab = Success().until("assign")
    lab.go("issue", owner="support", remedy="现场辅导")
    lab.shift(8)
    for risk in ("干预已逾期", "干预尚未复验"):
        lab.deny(
            "issue", risk=risk, owner="support", remedy="重复干预", due="2029-04-03"
        )


def test_customer_expansion_must_fit_a_renewable_contract():
    lab = Success().until("quality")
    lab.deny("expand", demand=1000000, price=1, proof="b" * 64)
    lab.go("expand", demand=999908, price=1)
    assert lab.data["proposal"]["total"] == 1000000


def test_knowledge_requires_current_authority_even_for_read_only_views():
    c, state, _ = live()
    for who in ("not-on-project", OTHER):
        c["_tickets"][OTHER] = ""
        with pytest.raises(ValueError):
            library.visible(dict(c, actor=who), state)


@pytest.mark.parametrize("shared", [False, True])
def test_new_grant_cannot_run_previous_advisory_selection(shared):
    c, state, ref = live(share=shared)
    calls = []
    c.update(_generation=10, actor=OTHER, _ranker=calls.append)
    c["_tickets"][OTHER] = "old-grant"
    source = c
    if shared:
        c = deepcopy(source)
        c.update(project=OTHER, _peers={source["project"]: (source, state)})
        state = {}
        c["admins"].append(OTHER)
        library.run(
            c, state, {"action": "connect_source", "project": source["project"]}
        )
    query = {
        "query": "关单",
        "role": "服务",
        "sector": "",
        "limit": 5,
        "budget": 4096,
        "reserve": 512,
    }
    pack = library.run(c, state, dict(action="pack_cards", **query))
    source["_tickets"][OTHER] = "renewed"
    with pytest.raises(ValueError):
        library.run(
            c,
            state,
            dict(
                action="order_selected", keys=[ref["key"]], stamp=pack["stamp"], **query
            ),
        )
    assert not calls


def test_incomplete_ordering_falls_back_without_dropping_citations():
    pack = order.selected(evidence(), "问题", ["b", "a"], 4096, 512)
    gate = Circuit()
    response = order.order(
        pack, lambda x: {"stamp": x["stamp"], "selection": ["b"]}, circuit=gate
    )
    assert response == {
        "reason": "invalid",
        "route": "rules",
        "items": pack["citations"],
        "approved": False,
    }
    assert order.order(pack, lambda _: None, circuit=gate)["reason"] == "cooldown"
