"""Concrete, independent regressions for forecast integrity and model isolation."""

import json
from copy import deepcopy

import enterprise_outlook as api
import enterprise_signals as signals
import pytest
from enterprise_quality import Circuit
from enterprise_signal_trial import trial
from test_enterprise_ops import OWNER, WORKER, context, later


class Case:
    def __init__(self):
        self.c, self.s = context(), {}
        self.call = {
            "action": "propose",
            "amount": 150001,
            "currency": "CNY",
            "probability": 5000,
            "tier": "管道",
            "pins": {},
            "close": "2027-01-02",
            "horizon": "2027-01-31",
            "evidence": "访谈中客户口头确认一月底复盘",
            "quote": "一月底复盘",
            "locator": "访谈记录第二节",
            "expires": "2027-02-10T00:00:00Z",
            "reason": "确认排期",
        }

    def act(self, a, actor=WORKER, **kw):
        extras = (
            self.call.copy()
            if a == "propose"
            else {"stamp": self.view()["stamp"]}
            if a != "meeting"
            else {}
        )
        return api.run(dict(self.c, actor=actor), self.s, {**extras, "action": a, **kw})

    def view(self):
        return api.visible(self.c, self.s)

    def approve(self, **kw):
        self.act("propose", **kw)
        self.act("decide", OWNER, approve=True, note="已核对")
        return self

    def reject(self, *args, **kw):
        was = deepcopy(self.s)
        with pytest.raises(ValueError):
            self.act(*args, **kw)
        assert was == self.s

    def settle(self, amount=90000, on="2026-12-30"):
        self.act("record", actual=amount, won=bool(amount), on=on, receipt="回执 37")
        self.act("attest", OWNER, approve=True, note="见原件")
        return api.summary(self.c, self.s)

    def book(self, amount=100000):
        return self.act("meeting", target=amount, currency="CNY", horizon="2027-01-31")[
            "meeting"
        ]


def test_1225_period_currency_and_explicit_contract():
    t = Case()
    for kw in [
        {"close": "2026-12-29"},
        {"horizon": "2026-12-31"},
        {"currency": "any"},
        {"author": OWNER},
        {"probability": 1.0},
    ]:
        t.reject("propose", **kw)
    t.approve()
    t.reject("propose", currency="USD")
    assert t.view()["current"]["tier"] == "管道"


def test_1226_expiry_and_quotes():
    t = Case()
    for kw in [
        {"quote": "确认订单"},
        {"evidence": "\u200b"},
        {"expires": "2027-01-01T23:59:00Z"},
    ]:
        t.reject("propose", **kw)
    t.approve()
    t.c["now"] = t.call["expires"]
    assert api.bridge(t.c, t.s) is None and t.book()["pipeline"] == 0
    assert "访谈" not in str(t.view())


def test_1227_weighted_half_cent_is_never_float():
    assert api.weighted(151, 5000) == 76 and api.weighted(1, 0) == 0
    assert api.weighted(10**12, 9999) == 999900000000
    for a, p in [(0, 1), (True, 3000), (2, 10001), (2, -1), (10**12 + 1, 20)]:
        with pytest.raises(ValueError):
            api.weighted(a, p)


def test_1228_stages_and_withdrawal():
    t = Case()
    t.reject("propose", tier="争取")
    t.c["_mutual"] = {"stamp": "m"}
    t.reject("propose", tier="承诺", pins={"mutual": "m"})
    t.c["_pilot"] = {"stamp": "p"}
    t.reject("propose", tier="承诺", pins=api.pins(t.c))
    assert not t.view()["can_commit"]
    t.c["_linked_stages"] = {"pilot": True}
    assert t.view()["can_commit"]
    t.reject("propose", tier="承诺", pins={"mutual": "m", "pilot": "old"})
    t.approve(tier="承诺", pins=api.pins(t.c))
    assert t.book()["open"] == 1
    t.c["_rollout_started"] = True
    assert not api.bridge(t.c, t.s)
    t.reject("propose", tier="承诺", pins=api.pins(t.c))
    t.c["_rollout"] = {"stamp": "r"}
    t.reject("propose", tier="承诺", pins=api.pins(t.c))
    t.c["_linked_stages"]["rollout"] = True
    t.approve(tier="承诺", pins=api.pins(t.c))
    assert api.bridge(t.c, t.s)
    t.c.pop("_mutual")
    assert t.view()["phase"] == "待重报"


def test_1229_review_preconditions():
    t = Case()
    t.act("propose")
    t.reject("decide", approve=True, note="自批")
    t.reject("decide", OWNER, stamp="old", approve=True, note="旧版")
    t.reject("decide", OWNER, approve=1, note="无效布尔")
    assert t.book()["open"] == 0
    t.act("decide", OWNER, approve=True, note="已核对")
    assert t.book()["pipeline"] == 75001
    t.reject("decide", OWNER, approve=True, note="重复")


def test_1230_rework_retains_history():
    t = Case()
    t.act("propose")
    t.act("decide", OWNER, approve=False, note="请确认价格")
    assert t.view()["current"]["review"]["note"] == "请确认价格"
    before = deepcopy(t.s)
    t.approve(amount=200)
    assert before["rounds"][0] == t.s["rounds"][0]
    assert t.view()["trend"]["bridge"] is None and t.book()["pipeline"] == 100


def test_1231_regrant_does_not_revive_old_call():
    t = Case().approve()
    t.c["_tickets"][WORKER] = "reissued"
    assert not api.bridge(t.c, t.s) and t.book()["excluded"]["待重报"] == 1
    t.reject("propose")
    t.act("propose", OWNER)
    t.act("decide", WORKER, approve=True, note="新授权下重审")
    assert api.bridge(t.c, t.s)
    t.c["basis"] = "different"
    assert not api.bridge(t.c, t.s)


def test_1232_changes_reconcile_to_prior_window():
    t = (
        Case()
        .approve()
        .approve(
            amount=200000, probability=7500, close="2027-02-01", horizon="2027-02-28"
        )
    )
    b = t.view()["trend"]["bridge"]
    assert b["amount"] == 24999 and b["probability"] == 50000 and b["timing"] == -150000
    assert (
        sum(b[k] for k in ("prior", "amount", "probability", "timing"))
        == b["closing"]
        == 0
    )


def test_1233_slips_not_counting_held_dates():
    t = Case().approve().approve(close="2027-01-04").approve(close="2027-01-09")
    assert t.view()["trend"]["slips"] == 2 and t.view()["trend"]["days"] == 7
    t.approve(close="2027-01-09")
    assert t.view()["trend"]["slips"] == 0


def test_1234_result_requires_author_plus_peer_and_realistic_day():
    t = Case().approve()
    args = {"won": False, "on": "2026-12-30", "receipt": "结果单", "actual": 0}
    t.reject("record", OWNER, **args)
    for patch in [
        {"on": "2026-12-31"},
        {"on": "2025-12-30"},
        {"actual": 1},
        {"won": True},
    ]:
        t.reject("record", **(args | patch))
    t.act("record", **args)
    t.reject("attest", approve=True, note="自批")
    t.act("attest", OWNER, approve=False, note="附件不对")
    assert t.view()["phase"] == "已复核" and t.view()["current"]["returns"]
    t.settle()
    t.reject("propose")


def test_1235_late_win_is_zero_at_cutoff():
    t = Case().approve()
    t.c = later(t.c, 35 * 86400)
    score = t.settle(on="2027-02-01")["score"]
    assert score == {
        "actual": 0,
        "late_win": True,
        "hit": False,
        "variance": -75001,
        "squared": 25000000,
    }
    assert t.book()["late"] == 1


def test_1236_peer_filter_and_partial_scope():
    t = Case().approve()
    row = api.summary(t.c, t.s)
    t.c["_forecasts"] = {
        "rows": [
            row | {"currency": "GBP"},
            row | {"horizon": "2027-02-28"},
            {"status": "待复核"},
        ],
        "limited": True,
    }
    report = t.book()
    assert (
        report["excluded"] == {"异期间": 1, "异币种": 1, "待复核": 1}
        and report["limited"]
        and report["open"] == 1
    )


def test_1237_calibration_zero_truth_and_weighting():
    t = Case().approve()
    assert t.book()["brier"] is None
    t.settle(0)
    assert t.book()["wape_bps"] is None
    t.c["_forecasts"] = {
        "rows": [Case().approve(amount=50000, probability=10000).settle(100000)],
        "limited": False,
    }
    assert t.book()["brier"] == 0.125 and t.book()["wape_bps"] == 12500


def test_1238_pressure_only_removes_largest_open_deal():
    t = Case().approve()
    peer = Case().approve(amount=90000, probability=10000)
    t.c["_forecasts"] = {
        "rows": [api.summary(peer.c, peer.s), Case().approve().settle(110000)],
        "limited": False,
    }
    report = t.book(260000)
    assert (
        report["projected"] == 275001
        and report["shortfall"] == 0
        and report["stress_gap"] == 74999
    )


def test_1239_report_contains_no_raw_notes_or_identity():
    t = Case().approve()
    before = deepcopy(t.s)
    result = json.dumps(t.book(), ensure_ascii=False)
    assert not any(
        x in result
        for x in ("访谈", OWNER, WORKER, t.c["basis"], "一月底复盘", t.c["space"])
    )
    assert t.s == before


def risk():
    t = Case().approve(probability=8000)
    view = t.view()["signals"]
    return view, {
        "stamp": view["stamp"],
        "action": "compare_signals",
        "question": "谁来拍板",
        "keys": ["pilot", "buyer"],
        "budget": 3000,
    }


def test_1240_intent_and_abstention():
    cards, cmd = risk()

    def find(q):
        return signals.query(cards, cmd | {"action": "question", "question": q})[
            "items"
        ]

    for q in ["买方谁负责", "which buyer?", "WHO makes the decision?"]:
        assert [x["key"] for x in find(q)] == ["buyer"]
    assert not find("谁验收付款") and not find("已经滑期了没")
    assert not find("commercial pilotschool")
    assert len(find("有什么风险")) == 3


def test_1241_controlled_prompts_and_budget():
    cards, cmd = risk()
    for patch in [
        {"stamp": "old"},
        {"keys": ["buyer"]},
        {"keys": ["buyer", "buyer"]},
        {"budget": 512},
        {"keys": ["buyer", "timing"]},
    ]:
        with pytest.raises(ValueError):
            signals.query(cards, cmd | patch)
    sent = []

    def rank(p):
        sent.append(p)
        return {"stamp": p["stamp"], "selection": ["buyer", "pilot"]}

    result = signals.query(cards, cmd | {"question": "客户秘密代号 Z19 谁拍板"}, rank)
    assert len(sent) == 2 and result["max_bytes"] <= 2872
    assert not any(
        x in json.dumps(sent, ensure_ascii=False)
        for x in ("Z19", WORKER, "一月底复盘", "confidence", cards["stamp"])
    )


def test_1242_reverse_order_stability_and_no_cooldown_on_disagreement():
    cards, cmd = risk()
    circuit = Circuit()

    def bias(p):
        return {"stamp": p["stamp"], "selection": [r["key"] for r in p["citations"]]}

    def stable(p):
        return {"stamp": p["stamp"], "selection": ["buyer", "pilot"]}

    result = signals.query(cards, cmd, bias, circuit=circuit)
    assert result["reason"] == "position_sensitive" and result["route"] == "rules"
    assert signals.query(cards, cmd, stable, circuit=circuit)["route"] == "review"
    wrong = lambda p: {"stamp": p["stamp"], "selection": ["pilot", "buyer"]}
    assert signals.query(cards, cmd, wrong, circuit=circuit)["reason"] == "irrelevant"
    result = signals.query(
        cards,
        cmd,
        lambda p: {"stamp": p["stamp"], "selection": ["buyer"]},
        circuit=circuit,
    )
    assert result["reason"] == "invalid" and not result["approved"]


def test_1244_frozen_queries_and_position_bias_accounting():
    def bias(pack):
        return {
            "stamp": pack["stamp"],
            "selection": [r["key"] for r in pack["citations"]],
        }

    report = trial(bias)
    assert (
        report["eligible"]
        == report["rule_hits"]
        == report["valid_pairs"]
        == report["inconsistent"]
        == 12
    )
    assert (
        report["abstained"] == 2
        and report["matched"] == 0
        and not report["auto_enabled"]
    )


def test_closed_record_keeps_historical_score_after_expiry():
    t = Case().approve()
    t.settle(90000)
    t.c["now"] = t.call["expires"]
    assert not api.bridge(t.c, t.s)
    assert t.view()["phase"] == "已结案 · 历史" and t.view()["score"]["actual"] == 90000
    assert not t.view()["can_propose"] and t.book()["actual"] == 0


def test_past_horizon_and_held_proposal():
    t = Case()
    t.act("propose")
    t.c = later(t.c, 5 * 86400)
    assert t.view()["can_propose"]
    t.approve(close="2027-01-12")
    t.c = later(t.c, 30 * 86400)
    assert t.book()["pipeline"] == 0 and t.book()["excluded"] == {"跨期待核": 1}
    t.settle(on="2027-02-01")
    assert t.book()["late"] == 1


def test_old_receipt_not_accepted_on_resubmission():
    t = Case().approve()
    cmd = {"actual": 450, "won": True, "receipt": "签字单", "on": "2026-12-30"}
    t.act("record", **cmd)
    t.act("attest", OWNER, approve=False, note="原件有误")
    t.reject("record", **cmd)
    t.act("record", **(cmd | {"receipt": "补正页 11"}))


def test_retracted_forecast_and_reversed_clock():
    t = Case().approve()
    t.act("withdraw", note="前提失效")
    t.act("propose", close="2027-01-06")
    t.c = later(t.c, 86400)
    t.act("decide", OWNER, approve=True, note="另行复核")
    assert not t.view()["trend"]["slips"]
    t.c = later(t.c, -86400)
    assert not api.bridge(t.c, t.s)


def test_author_departure_requires_administrator_takeover():
    t = Case().approve()
    with pytest.raises(ValueError):
        api.visible(dict(t.c, actor="external"), t.s)
    t.c["_tickets"][WORKER] = "new"
    t.c["_tickets"]["third"] = "alternate"
    t.c["editors"].append("third")
    t.reject("propose", "third")
    assert not api.visible(dict(t.c, actor="third"), t.s)["can_propose"]
    t.act("propose", OWNER)
    assert t.view()["phase"] == "待复核"


def test_out_of_scope_queries_do_not_surface_pilot():
    for q in ("What did the pilot cost?", "购置服务器的技术参数"):
        assert signals.topics(q) == ([], False)


def test_across_period_requires_settlement_before_reuse():
    t = Case().approve()
    stamp = t.view()["signals"]["stamp"]
    t.c["now"] = "2027-02-01T01:00:00Z"
    assert t.view()["period_pending"] and not api.bridge(t.c, t.s)
    assert not api.same_signals(t.c, t.s, stamp)
    t.act("record", actual=7000, won=True, on="2027-01-31", receipt="期后补录")
    assert not api.bridge(t.c, t.s) and not t.book()["projected"]
    t.act("attest", OWNER, approve=True, note="期内成交，期后核实")
    assert api.bridge(t.c, t.s) and t.book()["actual"] == 7000


def test_shorter_approval_is_the_renewal_deadline_and_warns_without_altering_quote():
    t = Case()
    expiry = "2027-01-03T12:00:00Z"
    t.c["_mutual"] = {"stamp": "plan", "due": "2027-01-26T00:00:00Z", "expires": expiry}
    t.approve(tier="争取", pins=api.pins(t.c))
    v = t.view()
    assert (
        v["effective_until"] == expiry and v["current"]["expires"] == t.call["expires"]
    )
    assert "proof" in {r["key"] for r in v["signals"]["items"]}
