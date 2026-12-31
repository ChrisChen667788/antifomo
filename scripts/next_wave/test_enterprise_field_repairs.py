"""Regression coverage for historical sign-offs versus active sales work, offline only."""

from copy import deepcopy
from datetime import timedelta

import enterprise_chain
import pytest
from forecast_io import instant
from test_enterprise_intake import launch
from test_enterprise_pursuit import Lab as Sales
from test_enterprise_pursuit import advance
from test_enterprise_response import Lab as Bid
from test_enterprise_response import integration
from test_enterprise_sourcing import Lab as Intake
from test_enterprise_strategy import Lab as Strategy
from test_enterprise_strategy import result


@pytest.mark.parametrize("linked", [False, True])
def test_reconfirm_original_publication_after_host_regrant(linked):
    sales = launch(Intake()) if linked else Sales()
    old = advance(sales.send, sales.get)
    original = deepcopy(sales.active["revisions"][0])
    host = original["host"]
    sales.do("source", host=host, enabled=False, evidence="c" * 64)
    assert not sales.hand()
    sales.do("source", host=host, enabled=True, evidence="e" * 64)
    assert not sales.hand()
    if linked:
        command = sales.cmd("accept_source")
    else:
        command = sales.cmd("amend", reason="重核原公告")
        assert command["notice"] == original["data"]
        bad = deepcopy(command)
        bad["notice"]["title"] = "不允许改写同一时间的原文"
        with pytest.raises(ValueError):
            sales.send("admin", bad)
    assert (
        sales.send("admin", command)["result"]["version" if linked else "revision"] == 2
    )
    with pytest.raises(ValueError):
        sales.send("admin", command)
    assert not sales.hand() and not sales.active["work"]
    assert sales.active["history"][0]["work"]["release"]["stamp"] == old["stamp"]
    fresh = sales.active["revisions"][-1]
    assert fresh["stamp"] != original["stamp"] and fresh["data"] == original["data"]
    assert sales.get()["state"]["rows"][0]["trusted"]


@pytest.fixture
def signed_bid():
    bid = Bid()
    integration(bid.get, bid.post)
    return bid


def test_proof_expires_today_without_revoking_past_handover(signed_bid):
    bid = signed_bid
    handoff = bid.link()
    bid.now = bid.state["proofs"]["P1"]["expires"]
    assert bid.get()["state"]["proofs"]["P1"]["active"]
    bid.now = (instant(bid.now) + timedelta(microseconds=1)).isoformat()
    shown = bid.get()["state"]
    assert not shown["proofs"]["P1"]["active"]
    assert shown["lots"]["L1"]["items"]["R1"]["proof_ok"]
    assert bid.link() == handoff


def test_signoff_receipts_cannot_double_as_acceptance(signed_bid):
    bid = signed_bid.after("release")
    bid.send("admin", "release")
    for sign in bid.state["frozen"]["signs"]:
        bid.reject("admin", bid.cmd("admin", "accept", receipt=sign["receipt"]))
    assert not bid.link()
    bid.send("admin", "accept")
    assert bid.link()


def test_expired_unbound_strategy_not_a_live_milestone_but_retains_history():
    lab = Strategy()
    lab.act("demo")
    stamp = lab.approve()
    lab.now = lab.s["due"]
    rows = {name: (0, {}) for name in enterprise_chain.FIELD_LEVEL}
    rows["strategy"] = (1, lab.s)
    live = enterprise_chain.linked(lab.ctx(), rows)
    assert not live["_milestones"]["strategy"]["ready"]
    assert lab.get()["state"]["expired"]
    brief = lab.act("brief")["result"]["brief"]["strategy"]
    assert brief["stamp"] == stamp and brief["expired"]
    lab.act("result", **result())
    assert lab.get()["state"]["phase"] == "outcome"


def test_strategy_with_current_accepted_handover_preserves_after_due():
    lab = Strategy()
    lab.act("demo")
    lab.bid_origin = lab.ctx()["basis"]
    lab.act("bind_bid", stamp=lab.bid["stamp"])
    lab.approve()
    lab.now = lab.s["due"]
    assert lab.link() and not lab.link().get("expired")
    lab.bid = None
    assert not lab.link()


def test_same_instant_conflict_preserves_both_proofs_and_stops_handover():
    from test_enterprise_sourcing import approve, base, event, first, page, submit

    source = base()
    handoff = approve(source.send, source.get)
    original = first(source)
    conflict = event(1, title="同一时刻但公告内容不一致")
    alternate = page(conflict)
    assert submit(source, alternate)["ambiguous"] == 1
    disputed = first(source)
    assert not source.get()["state"]["handoff"]
    assert not disputed["valid"] and not disputed["stamp"]
    assert disputed["conflicts"][0]["evidence"] == alternate["evidence"]
    assert disputed["suspended_stamp"] == handoff["stamp"]
    assert disputed["evidence"] == original["evidence"]
    assert submit(source, page(conflict, event(1)))["duplicate"] == 2
    assert len(first(source)["conflicts"]) == 1
    submit(source, page(event(2, title="正式更正")))
    replacement = first(source)
    assert not replacement["valid"] and not replacement["conflicts"]
    prior = replacement["history"][-1]
    assert prior["conflicts"] == disputed["conflicts"]
    assert prior["prior_stamp"] == handoff["stamp"] and prior["prior_release"]
    assert "private-grant" not in str(replacement)


def test_expired_renew_not_offered_when_upstream_is_already_closed(signed_bid):
    bid = signed_bid.after("approve_price")
    bid.now = bid.state["source"]["due"]
    bid.pursuit.update(expired=True, stamp="new-version")
    assert not any(
        item["cmd"]["action"] == "renew" for item in bid.get("editor")["examples"]
    )
    bid.reject("editor", {"action": "renew", "stamp": "new-version"})
