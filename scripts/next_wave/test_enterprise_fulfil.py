"""Isolated role changes against synthetic handover, receipts and controlled time."""

import json
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256

import enterprise_fulfil as f
import pytest
from enterprise_fulfil_clock import advance, checked_calendar, elapsed
from enterprise_fulfil_trial import journey
from forecast_io import instant


def proof(value):
    return sha256(f"fixture-{value}".encode()).hexdigest()


def release():
    return {
        "owner": "a",
        "id": "lot1",
        "stamp": proof(0),
        "title": "不公开的合同",
        "commitments": ["交接原文", "交付第二项"],
    }


class Lab:
    def __init__(self, response=None):
        self.s = {}
        self.ctx = {
            "actor": "a",
            "space": "org1",
            "project": "proj1",
            "region": "LOCAL",
            "admins": ["a"],
            "editors": ["a", "b", "c"],
            "_source": {"title": "独立交接"},
            "_response": response,
            "_tickets": {"a": "v1", "b": "v2", "c": "v3"},
            "now": "2030-01-07T01:00:00Z",
        }
        self.sequence = journey(response, "a", "b")

    def call(self, actor, action, **kw):
        self.ctx["actor"] = actor
        result = f.run(self.ctx, self.s, {"action": action, **kw})
        assert json.loads(json.dumps(self.s, allow_nan=False)) == self.s
        return result

    def deny(self, *args, **kw):
        old = deepcopy(self.s)
        with pytest.raises(ValueError):
            self.call(*args, **kw)
        assert self.s == old

    def view(self, actor):
        return f.visible({**self.ctx, "actor": actor}, self.s)

    def options(self, actor):
        return [
            row["cmd"]
            for row in f.examples({**self.ctx, "actor": actor}, self.view(actor))
        ]

    def through(self, action):
        for actor, c in self.sequence:
            assert c["action"] in [x["action"] for x in self.options(actor)]
            self.call(actor, **c)
            if c["action"] == action:
                return self
        raise AssertionError(action)

    @property
    def r(self):
        return self.s["cases"][-1]

    def tick(self, minutes):
        self.ctx["now"] = (
            instant(self.ctx["now"]) + timedelta(minutes=minutes)
        ).isoformat()


def test_800_authoritative_and_independent_sources():
    l = Lab(release())
    l.deny("b", "take", stamp=proof(0))
    l.deny("a", "take", stamp=proof(1))
    l.deny("b", "open", title="单独", commitments=["1"])
    l.deny("a", "open", title="重复", commitments=["1", "1"])
    l.through("take")
    assert l.s["items"]["C1"]["scope"] == "交接原文"
    l.ctx["_response"]["commitments"][0] = "修改后"
    assert l.view("b") == {"phase": "frozen", "stamp": None}
    l.deny("a", "assign", delivery="b", service="b")
    l.ctx["_response"] = None
    stamp = l.view("a")["stamp"]
    l.deny("b", "archive", stamp=stamp)
    assert l.call("a", "archive", stamp=stamp)["archived"]
    l.call("a", "open", title="新项目", commitments=["单独承诺"])
    assert l.s["origin"] == "independent"
    assert "交接原文" not in str(l.s)
    empty = Lab({**release(), "commitments": []})
    assert "notice" in empty.view("a")
    assert "take" not in [c["action"] for c in empty.options("a")]


def test_801_people_bound_to_actual_grants():
    l = Lab().through("open")
    l.deny("a", "assign", delivery="a", service="b")
    l.deny("a", "assign", delivery="b", service="outsider")
    l.call("a", "assign", delivery="b", service="c")
    assert l.s["roles"] == {"owner": "a", "delivery": "b", "service": "c"}
    assert "_pins" not in l.view("a")
    l.ctx["_tickets"]["b"] = "regranted"
    assert l.view("a")["phase"] == "frozen"


def test_802_packet_reject_duplicates_and_stale_receipts():
    l = Lab().through("assign")
    rows = l.sequence[2][1]["lines"]
    l.deny("a", "send", lines=rows[:1])
    l.deny("a", "send", lines=[rows[0], rows[0]])
    l.deny("a", "send", lines=[rows[0], {**rows[1], "proof": rows[0]["proof"]}])
    l.deny("a", "send", lines=[rows[0], {**rows[1], "due": "2020-10-11"}])
    l.call("a", "send", lines=rows)
    assert list(l.s["packets"][0]["lines"]) == ["C1", "C2"]


def returned():
    l = Lab().through("assign")
    rows = deepcopy(l.sequence[2][1]["lines"])
    rows[1]["proof"] = ""
    l.call("a", "send", lines=rows)
    return l


def test_803_return_must_cover_all_missing_and_name_sponsor():
    l = returned()
    l.deny("b", "accept")
    l.deny("b", "return", issues=[{"item": "C1", "reason": "不齐"}])
    l.deny("c", "return", issues=[{"item": "C2", "reason": "缺件"}])
    l.call("b", **l.options("b")[0])
    p = l.s["packets"][-1]
    assert p["responsible"] == "a" and set(p["issues"]) == {"C2"}


def test_804_resend_immutable_and_local_to_returned_rows():
    l = returned()
    l.call("b", **l.options("b")[0])
    rows = l.sequence[2][1]["lines"]
    l.deny("a", "resend", lines=rows)
    l.deny("b", "resend", lines=rows[1:])
    l.call("a", "resend", lines=rows[1:])
    prev, current = l.s["packets"]
    assert prev["lines"]["C1"] == current["lines"]["C1"]
    assert not prev["lines"]["C2"]["proof"] and current["lines"]["C2"]["proof"]


def test_805_lock_requires_live_packet_and_independent_acceptor():
    l = Lab().through("send")
    l.deny("a", "accept")
    old = deepcopy(l)
    old.ctx["now"] = "2100-01-01T00:00:00Z"
    old.deny("b", "accept")
    l.call("b", "accept")
    assert len(l.s["baseline"]) == 64
    l.deny("b", "return", issues=[{"item": "C1", "reason": "过期"}])


def test_806_each_evidence_binds_line_and_baseline():
    l = Lab().through("accept")
    l.deny("a", "evidence", item="C1", proof=proof(1))
    l.deny("b", "evidence", item="C9", proof=proof(1))
    l.call("b", "evidence", item="C1", proof=proof(1))
    l.deny("b", "evidence", item="C2", proof=proof(1))
    assert l.s["items"]["C1"]["checks"][-1]["basis"] == l.s["baseline"]
    assert l.s["items"]["C2"]["status"] == "pending"


def test_807_own_evidence_cannot_pass_rework_retains_record():
    l = Lab().through("evidence")
    l.deny("b", "inspect", item="C1", decision="accept", proof=proof(1))
    l.call("a", "inspect", item="C1", decision="repair", proof=proof(2))
    l.deny("a", "inspect", item="C1", decision="accept", proof=proof(3))
    l.call("b", "evidence", item="C1", proof=proof(4))
    l.call("a", "inspect", item="C1", decision="accept", proof=proof(5))
    assert [r["decision"] for r in l.s["items"]["C1"]["checks"]] == ["repair", "accept"]


def proposal():
    l = Lab().through("inspect")
    l.call("b", "evidence", item="C2", proof=proof(12))
    l.call("a", "inspect", item="C2", decision="accept", proof=proof(13))
    l.call("a", "change", item="C1", scope="修订范围", due="2030-02-01", delta_fen=-999)
    return l, l.s["changes"][-1]["stamp"]


def test_808_delta_and_veto_keep_original_deliverables():
    l, stamp = proposal()
    before = deepcopy(l.s["items"])
    l.deny("a", "verify", proof=proof(2))
    l.deny("c", "vote", stamp=stamp, approve=True, proof=proof(3))
    l.call("b", "vote", stamp=stamp, approve=False, proof=proof(3))
    change = l.s["changes"][-1]
    assert change["status"] == "declined" and change["delta_fen"] == -999
    assert change["before"]["scope"] == before["C1"]["scope"]
    assert l.s["items"] == before


def test_809_dual_approval_invalidates_only_touched_item():
    l, stamp = proposal()
    first = l.s["baseline"]
    other = deepcopy(l.s["items"]["C2"])
    l.deny("a", "vote", stamp=proof(1), approve=True, proof=proof(10))
    l.call("a", "vote", stamp=stamp, approve=True, proof=proof(10))
    l.deny("a", "vote", stamp=stamp, approve=True, proof=proof(14))
    assert first == l.s["baseline"]
    l.call("b", "vote", stamp=stamp, approve=True, proof=proof(14))
    assert first != l.s["baseline"] and other == l.s["items"]["C2"]
    assert l.s["items"]["C1"]["status"] == "pending"
    assert l.s["items"]["C1"]["checks"][0]["basis"] == first
    l.deny("a", "verify", proof=proof(4))


def test_810_acceptance_requires_complete_customer_evidence():
    l = Lab().through("inspect")
    l.deny("a", "verify", proof=proof(1))
    l.call("b", "evidence", item="C2", proof=proof(2))
    l.call("a", "inspect", item="C2", decision="accept", proof=proof(3))
    l.deny("b", "verify", proof=proof(4))
    l.deny("a", "verify", proof="只有口头同意")
    l.call("a", "verify", proof=proof(4))
    assert l.s["phase"] == "service" and l.s["acceptance"]["basis"] == l.s["baseline"]
    l.deny("a", "change", item="C1", scope="事后修改", due="2030-02-01", delta_fen=1)


def test_811_calendar_holiday_dst_and_bad_boundary():
    l = Lab().through("calendar")
    cal = {**l.s["calendar"], "holidays": ["2030-01-14"]}
    start = instant("2030-01-11T09:00:00Z")
    assert advance(start, timedelta(hours=2), cal) == instant("2030-01-15T02:00:00Z")
    sunday = checked_calendar(
        {
            "zone": "America/New_York",
            "weekdays": [7],
            "start_hour": 0,
            "end_hour": 5,
            "holidays": [],
        }
    )
    start = instant("2026-03-08T05:00:00Z")
    end = advance(start, timedelta(hours=4), sunday)
    assert end == instant("2026-03-08T09:00:00Z") and elapsed(
        start, end, sunday
    ) == timedelta(hours=4)
    with pytest.raises(ValueError):
        advance(start, timedelta(hours=1), {**sunday, "start_hour": 2})
    l.deny("a", "calendar", **{**cal, "weekdays": [True]})
    l.deny("a", "calendar", **{**cal, "zone": "Unknown/Region"})


def test_812_service_scope_severity_and_date_snapshot():
    l = Lab().through("calendar")
    l.deny("a", "case", item="C1", priority="P1", impact="停服")
    l.deny("b", "case", item="C3", priority="P1", impact="停服")
    l.call("b", "case", item="C1", priority="P1", impact="停服")
    assert instant(l.r["first_due"]) == instant(l.ctx["now"]) + timedelta(minutes=30)
    assert instant(l.r["restore_due"]) == instant(l.ctx["now"]) + timedelta(hours=4)
    l.call("a", "calendar", **{**l.s["calendar"], "end_hour": 17})
    assert l.r["calendar"]["end_hour"] == 18


def test_813_response_once_exact_deadline_and_a_second_after():
    l = Lab().through("case")
    l.tick(120)
    late = deepcopy(l)
    l.deny("a", "respond", case="S1", proof=proof(1))
    l.call("b", "respond", case="S1", proof=proof(1))
    l.deny("b", "respond", case="S1", proof=proof(2))
    late.tick(1 / 60)
    late.call("b", "respond", case="S1", proof=proof(2))
    assert not l.r["first_late"] and late.r["first_late"]


def test_814_wait_only_after_reply_and_with_cumulative_cap():
    l = Lab().through("case")
    l.deny("b", "pause", case="S1", proof=proof(1), minutes=1)
    l.call("b", "respond", case="S1", proof=proof(2))
    l.deny("b", "pause", case="S1", proof=proof(1), minutes=241)
    l.call("b", "pause", case="S1", proof=proof(1), minutes=120)
    l.tick(30)
    l.deny("b", "repair", case="S1", proof=proof(3))
    l.call("b", "resume", case="S1", proof=proof(3))
    l.deny("b", "pause", case="S1", proof=proof(4), minutes=121)
    assert l.r["excluded_seconds"] == 1800
    assert instant(l.r["restore_due"]) == instant(l.r["restore_base"]) + timedelta(
        minutes=30
    )


def test_815_auto_resume_counts_only_work_and_read_is_pure():
    l = Lab().through("calendar")
    l.ctx["now"] = "2030-01-11T09:00:00Z"
    l.call("b", "case", item="C1", priority="P2", impact="停服")
    l.call("b", "respond", case="S1", proof=proof(1))
    l.call("b", "pause", case="S1", proof=proof(2), minutes=120)
    l.tick(150)
    v = l.view("b")["cases"][0]
    assert l.r["status"] == "waiting" and v["status"] == "active"
    assert v["excluded_seconds"] == 3600
    assert instant(v["restore_due"]) == instant("2030-01-14T09:00:00Z")
    l.call("b", "repair", case="S1", proof=proof(3))
    assert l.r["waits"][0]["reply"] is None and l.r["excluded_seconds"] == 3600


def test_816_overdue_routes_once_per_reason_and_preserves_breaches():
    l = Lab().through("case")
    l.deny("b", "escalate", case="S1", reason="first_late")
    l.tick(121)
    l.call("b", "escalate", case="S1", reason="first_late")
    l.deny("b", "escalate", case="S1", reason="first_late")
    l.call("b", "respond", case="S1", proof=proof(1))
    l.tick(370)
    l.deny("b", "pause", case="S1", minutes=10, proof=proof(2))
    l.call("b", "escalate", case="S1", reason="restore_late")
    assert [x["level"] for x in l.r["escalations"].values()] == [1, 2]
    assert l.r["escalations"]["restore_late"]["to"] == "a" and not l.r["needs"]


def test_817_receiver_must_restate_all_three_fields_and_have_original_grant():
    l = Lab().through("respond")
    info = {"promise": "恢复后按批复验", "update": "2030-01-07T02:00:00Z"}
    l.call("b", "offer", case="S1", to="c", **info)
    assert l.r["owner"] == "b" and "pin" not in l.view("c")["cases"][0]["offer"]
    l.deny("c", "receive", case="S1", impact="错", **info)
    expired = deepcopy(l)
    expired.tick(60)
    expired.deny("c", "receive", case="S1", impact=l.r["impact"], **info)
    assert expired.view("b")["cases"][0]["shifts"][0]["outcome"] == "expired"
    stale = deepcopy(l)
    stale.ctx["_tickets"]["c"] = "new-grant"
    stale.deny("c", "receive", case="S1", impact=l.r["impact"], **info)
    l.call("c", "receive", case="S1", impact=l.r["impact"], **info)
    assert l.r["owner"] == "c"
    l.deny("b", "repair", case="S1", proof=proof(1))
    l.call("c", "repair", case="S1", proof=proof(1))


def test_818_failed_retest_rolls_back_and_independent_verifier_stops_clock():
    l = Lab().through("repair")
    l.deny("b", "retest", case="S1", passed=True, proof=proof(1))
    l.call("a", "retest", case="S1", passed=False, proof=proof(1))
    assert l.r["status"] == "active"
    l.call("b", "repair", case="S1", proof=proof(2))
    l.tick(481)
    l.call("a", "retest", case="S1", passed=True, proof=proof(3))
    assert [x["passed"] for x in l.r["repairs"]] == [False, True]
    assert l.r["status"] == "verified" and l.r["restore_late"]


def test_819_customer_confirmation_separate_from_technical_proof():
    l = Lab().through("retest")
    l.deny("b", "close", case="S1", proof=proof(1))
    l.deny("a", "close", case="S1", proof=l.r["repairs"][-1]["receipt"])
    out = l.call("a", "close", case="S1", proof=proof(1))
    assert l.r["status"] == "closed" and not out["sent"]
    assert l.r["confirmation"] == proof(1)


def test_820_reopen_links_new_timer_and_preserves_original():
    l = Lab().through("close")
    old = deepcopy(l.r)
    l.tick(1440)
    l.call("b", "reopen", case="S1", impact="同案复发", proof=proof(1))
    assert l.r["parent"] == "S1" and l.r["status"] == "open"
    assert instant(l.r["first_due"]) > instant(old["first_due"])
    assert l.s["cases"][0]["confirmation"] == old["confirmation"]
    l.deny("b", "reopen", case="S1", impact="重复复发", proof=proof(2))


def test_821_summary_reconciles_wait_rework_and_late_without_mutating_case():
    l = Lab().through("case")
    l.deny("a", "retrospect")
    l.tick(125)
    l.call("b", "escalate", case="S1", reason="first_late")
    l.call("b", "respond", case="S1", proof=proof(1))
    l.call("b", "pause", case="S1", proof=proof(2), minutes=15)
    l.tick(20)
    for idx in (3, 5):
        l.call("b", "repair", case="S1", proof=proof(idx))
        l.call("a", "retest", case="S1", proof=proof(idx + 1), passed=idx == 5)
    l.call("a", "close", case="S1", proof=proof(7))
    before = deepcopy(l.r)
    l.call("b", "retrospect")
    m = l.s["summary"]["metrics"]
    assert m["first_late"] == m["escalations"] == m["rework"] == m["waiting"] == 1
    assert m["paused_seconds"] == 900 and before == l.r
    assert set(l.s["summary"]["patterns"]) == {"verify", "rework", "pause", "breach"}


def test_822_draft_only_for_real_role_and_observed_event():
    l = Lab().through("retrospect")
    l.deny("b", "draft", role="owner", pattern="verify")
    l.deny("b", "draft", role="service", pattern="reopen")
    l.deny("b", "draft", role="service", pattern="verify", lesson="泄露原文")
    l.call("b", "draft", role="service", pattern="verify")
    assert l.s["lesson"]["status"] == "proposed" and f.bridge(l.ctx, l.s) is None


def test_823_two_people_review_outputs_minimum_trusted_derivative():
    l = Lab(release()).through("draft")
    l.deny("b", "review", days=10, proof=proof(1))
    l.deny("a", "review", days=181, proof=proof(1))
    l.call("a", "review", days=10, proof=proof(1))
    b = f.bridge(l.ctx, l.s)
    assert set(b) == {"id", "title", "owner", "lesson", "stamp"} and b["owner"] == "b"
    assert all(
        v not in str(b)
        for v in ("合同", "交接原文", l.r["impact"], proof(1), l.ctx["project"] + "-")
    )
    l.s["items"]["C1"]["scope"] = "篡改"
    assert f.bridge(l.ctx, l.s) is None


def test_824_recheck_source_grants_region_expiry_recurrence_and_withdrawal():
    l = Lab(release()).through("review")
    assert f.bridge(l.ctx, l.s)
    for opts in (
        {"region": "other"},
        {"_response": None},
        {"_tickets": {"a": "v1", "b": "regrant"}},
    ):
        assert f.bridge({**l.ctx, **opts}, l.s) is None
    expired = deepcopy(l)
    expired.tick(30 * 1440)
    assert not expired.view("b")["lesson"]["reusable"]
    reopened = deepcopy(l)
    reopened.call("b", "reopen", case="S1", impact="复发", proof=proof(10))
    assert "summary" not in reopened.s and f.bridge(reopened.ctx, reopened.s) is None
    l.deny("c", "withdraw")
    l.call("b", "withdraw")
    assert l.s["withdrawals"][0]["reason"] == "manual"
    assert f.bridge(l.ctx, l.s) is None
