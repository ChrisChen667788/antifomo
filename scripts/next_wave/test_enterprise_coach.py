"""Isolated project teaching with synthetic actors and server-controlled clocks."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import enterprise_coach as c
import onboard
import pytest


class Lab:
    def __init__(self):
        people = ["colleague-" + str(n) for n in range(31)]
        self.ctx = {
            "space": "space1",
            "project": "opp1",
            "region": "LAB",
            "actor": people[1],
            "editors": people,
            "admins": [people[0]],
            "_tickets": {p: "ticket" + p for p in people},
        }
        self.state = {}
        self.now = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)

    def user(self, number):
        self.ctx["actor"] = "colleague-" + str(number)

    def step(self, seconds=1):
        self.now += timedelta(seconds=seconds)
        self.ctx["now"] = self.now.isoformat()

    def view(self):
        return c.visible(self.ctx, self.state)

    def send(self, action, **args):
        self.step()
        trial = deepcopy(self.state)
        result = c.run(self.ctx, trial, {"action": action, **args})
        self.state = json.loads(json.dumps(trial))
        return result

    def deny(self, action, **args):
        with pytest.raises(ValueError):
            self.send(action, **args)

    def choose(self, role):
        self.send("choose", role=role)

    def answer(self, answers=None, assisted=False):
        q = self.view()["question"]
        if answers is None:
            answers = sorted(i + 1 for i in onboard.BANK[q["task"]][4])
        return self.send(
            "submit",
            nonce=q["nonce"],
            paper=q["paper"],
            answers=answers,
            assisted=assisted,
        )

    def practice(self, task, answers=None, assisted=False):
        self.send("start", task=task)
        self.answer(answers, assisted)
        return self.view()["last"]

    def observe(self, n, role, origin="simulated", consent=True, miss=False):
        self.user(n)
        self.choose(role)
        self.send("enroll", origin=origin, voluntary=True)
        seen = set()
        while "question" in self.view():
            data = self.view()
            assert not (
                {"last", "curves", "pilot", "demo", "requests", "feedback"} & set(data)
            )
            q = data["question"]
            assert q["task"] not in seen
            seen.add(q["task"])
            if q["arm"] == "B":
                self.send("hint", nonce=q["nonce"])
                assert self.view()["question"]["guidance"]
                self.deny("hint", nonce=q["nonce"])
            else:
                self.deny("hint", nonce=q["nonce"])
            self.step(7)
            answer = self.answer([] if miss and q["arm"] == "A" else None)
            assert set(answer) <= {"finished", "next"}
        if consent:
            self.send("consent", allow=True)
        assert len(seen) == (4 if role == "销售" else 2)

    def report(self, origin="simulated"):
        self.user(0)
        return self.send("report", authorized=True, origin=origin)


@pytest.fixture
def lab():
    return Lab()


@pytest.mark.parametrize("role", ["销售", "售前", "交付", "服务"])
def test_630_week_plan_and_scope(lab, role):
    lab.choose(role)
    v = lab.view()
    assert [d["day"] for d in v["plan"]] == [1, 2, 3, 4, 5]
    assert all(onboard.BANK[t][0] == role for t in v["tasks"])
    assert v["tasks"] == [k for k, row in onboard.BANK.items() if row[0] == role]
    lab.deny("choose", role="mentor")
    lab.deny("start", task="p1" if role == "销售" else "s1")
    lab.user(2)
    assert lab.view()["role"] is None
    lab.ctx["project"] = "opp2"
    lab.user(1)
    assert lab.view()["role"] is None


def test_631_blind_switch_and_stale_or_forged_clock(lab):
    lab.choose("售前")
    lab.send("demo", task="p1")
    example = lab.view()["demo"]
    lab.send("start", task="p1")
    v = lab.view()
    q = v["question"]
    payload = json.dumps([v, c.examples(lab.ctx, v)], ensure_ascii=False)
    for marker in [
        example["walkthrough"],
        "errors",
        "standard",
        "correct",
        "demo",
        "answers",
        "ticket",
    ]:
        assert marker not in payload
    lab.deny("demo", task="p1")
    req = {
        "nonce": q["nonce"],
        "paper": q["paper"],
        "answers": [1, 2],
        "assisted": False,
    }
    for change in [
        {"paper": "a" * 64},
        {"nonce": "bad"},
        {"assisted": 1},
        {"seconds": 4},
        {"answers": [1, 1]},
        {"answers": [True]},
    ]:
        lab.deny("submit", **{**req, **change})
    lab.send("submit", **req)
    lab.send("start", task="p1")
    lab.deny("submit", **req)
    lab.step(86401)
    assert lab.view()["expired"]
    lab.deny(
        "submit",
        **{**req, "nonce": next(iter(lab.state["people"].values()))["open"]["nonce"]},
    )
    lab.send("cancel")


def test_632_screen_lead_before_rubric_and_no_raw_choices(lab):
    lab.choose("销售")
    result = lab.practice("s1", [1, 2, 3])
    assert result["errors"] == {"missed_lead": 1, "false_positive": 2}
    assert result["standard"] and not result["passed"]
    assert "answers" not in json.dumps(lab.state)
    lab.user(0)
    assert "last" not in lab.view() and not lab.view()["requests"]


def test_633_distinguish_mandatory_and_overclaim(lab):
    lab.choose("售前")
    r = lab.practice("p1", [2, 3, 4, 5])
    assert r["errors"] == {"missing_mandatory": 1, "incorrect_commitment": 2}
    assert lab.practice("p1", [1, 2, 5])["passed"]


def test_634_meeting_clarifications_and_promises(lab):
    lab.choose("销售")
    assert lab.practice("m1", [2, 5])["errors"] == {
        "missed_clarification": 3,
        "unsupported_commitment": 1,
    }
    assert lab.practice("m2", [1, 2, 5])["passed"]


def test_635_missing_document_goes_to_source_owner(lab):
    lab.choose("交付")
    assert lab.practice("d1", [1, 2, 3])["errors"] == {
        "missing_return": 1,
        "wrong_route": 2,
    }
    assert lab.practice("d2", [1, 3])["passed"]


def test_636_shift_coverage(lab):
    lab.choose("服务")
    assert lab.practice("c1", [1, 2, 6])["errors"] == {
        "handoff_gap": 2,
        "handoff_error": 2,
    }
    assert lab.practice("c2", [1, 4, 5])["passed"]


def test_637_first_and_retests_separated(lab):
    lab.choose("销售")
    lab.practice("s1", [])
    lab.practice("s1")
    lab.practice("s2", assisted=True)
    lab.practice("m1")
    x, y, z = lab.view()["curves"]
    assert (x["skill"], x["group"], x["attempts"], x["independent"], x["assisted"]) == (
        "screen",
        "first",
        2,
        0,
        1,
    )
    assert (x["first_errors"], x["latest_errors"]) == (2, 0)
    assert (y["group"], y["independent"]) == ("repeat", 1)
    assert z["skill"] == "meeting"
    lab.choose("服务")
    assert lab.view()["curves"] == []


@pytest.mark.parametrize(
    ("answers", "expected"), [([2, 4], "repeated"), ([2, 5], "corrected")]
)
def test_638_invite_exact_error_only_and_track_new_unassisted_task(
    lab, answers, expected
):
    lab.choose("销售")
    lab.practice("s1", [1, 2, 4])
    lab.deny("ask", issue="missed_lead", reviewer="colleague-2")
    lab.deny("ask", issue="false_positive", reviewer="colleague-1")
    lab.send("ask", issue="false_positive", reviewer="colleague-2")
    ref = lab.view()["feedback"][0]["ref"]
    lab.deny("advise", ref=ref, mode="check")
    lab.user(0)
    lab.deny("advise", ref=ref, mode="check")
    lab.user(2)
    req = lab.view()["requests"][0]
    assert set(req) == {"issue", "advice", "ref"}
    lab.send("advise", ref=ref, mode="check")
    lab.deny("advise", ref=ref, mode="check")
    lab.user(1)
    lab.practice("s1")
    lab.practice("m1")
    assert lab.view()["feedback"][0]["status"] == "pending"
    lab.practice("s2", answers)
    assert lab.view()["feedback"][0]["status"] == expected
    lab.practice("s2", [])
    assert lab.view()["feedback"][0]["status"] == expected


def test_638_mentor_request_can_be_retracted_and_grant_is_pinned(lab):
    lab.choose("服务")
    lab.practice("c1", [])
    lab.send("ask", issue="handoff_gap", reviewer="colleague-2")
    ref = lab.view()["feedback"][0]["ref"]
    lab.user(2)
    lab.ctx["_tickets"]["colleague-2"] = "renewed"
    assert not lab.view()["requests"]
    lab.deny("advise", ref=ref, mode="check")
    lab.user(1)
    lab.send("retract", ref=ref)
    assert lab.view()["feedback"] == []


def test_639_consent_owner_threshold_and_regrant(lab):
    for n in range(1, 7):
        lab.observe(n, "服务", consent=n < 5)
    lab.deny("report", origin="simulated", authorized=True)
    assert not lab.report()["groups"]
    lab.deny("report", origin="simulated", authorized=False)
    lab.user(5)
    lab.send("consent", allow=True)
    report = lab.report()
    assert report["groups"][0]["participants"] == 5
    assert all(
        x not in json.dumps(report)
        for x in ["colleague", "ticket", "actor", "key", "nonce", "paper", "entries"]
    )
    lab.user(6)
    lab.deny("consent", allow=True)
    lab.user(5)
    lab.send("consent", allow=False)
    lab.deny("consent", allow=True)
    assert not lab.report()["groups"]
    lab.user(1)
    lab.ctx["_tickets"]["colleague-1"] = "new"
    assert "pilot" not in lab.view()
    lab.choose("交付")
    lab.deny("enroll", origin="simulated", voluntary=True)


def test_639_revoke_in_large_cohort_does_not_create_a_differencing_attack(lab):
    for n in range(1, 7):
        lab.observe(n, "交付")
    assert lab.report()["groups"][0]["participants"] == 6
    lab.user(2)
    lab.send("consent", allow=False)
    assert not lab.report()["groups"]


def test_639_expiry_and_prior_exposure(lab):
    lab.user(0)
    lab.send("host", enabled=True, authorized=True)
    lab.user(7)
    lab.choose("交付")
    lab.send("demo", task="d1")
    lab.deny("enroll", origin="observed_unverified", voluntary=True)
    for n in range(1, 6):
        lab.observe(n, "销售")
    assert len(lab.report()["groups"]) == 1
    lab.step(86400 * 31)
    assert not lab.report()["groups"]


def test_647_observation_requires_explicit_opt_in_and_authorized_host(lab):
    lab.choose("售前")
    lab.deny("host", enabled=True, authorized=True)
    lab.deny("enroll", origin="observed_unverified", voluntary=True)
    lab.user(0)
    lab.send("host", enabled=True, authorized=True)
    lab.user(1)
    lab.deny("enroll", origin="observed_unverified", voluntary=False)
    lab.send("enroll", origin="observed_unverified", voluntary=True)
    lab.send("cancel")
    lab.deny("consent", allow=True)
    lab.deny("enroll", origin="simulated", voluntary=True)
    assert lab.view()["pilot"]["status"] == "withdrawn"
    assert not lab.report("observed_unverified")["groups"]


def test_647_never_pool_simulated_and_self_reported(lab):
    lab.user(0)
    lab.send("host", enabled=True, authorized=True)
    for n in range(1, 9):
        lab.observe(n, "交付", origin="simulated" if n <= 4 else "observed_unverified")
    assert (
        not lab.report()["groups"] and not lab.report("observed_unverified")["groups"]
    )
    lab.observe(9, "交付", origin="observed_unverified")
    report = lab.report("observed_unverified")
    assert (
        not report["production_verified"] and report["origin"] == "observed_unverified"
    )
    assert report["groups"][0]["participants"] == 5


def test_647_synthetic_roles_coverage_and_learning_cost(lab):
    for i, role in enumerate(c.trial.ROLES):
        for n in range(1, 7):
            lab.observe(i * 6 + n, role, miss=n == 1)
    report = lab.report()
    assert len(report["groups"]) == 4 and not report["production_verified"]
    for row in report["groups"]:
        assert row["participants"] == 6
        a, b = row["arms"]["A"], row["arms"]["B"]
        assert a["independent_rate"] == 0.8333 and b["independent_rate"] == 0
        assert a["errors_per_task"] == 0.1667 and a["omissions"] > 0
        assert b["wrong"] == 0 and b["helped_tasks"] == 6 * (
            1 + (row["role"] == "销售")
        )
        assert b["after_hint_ms"] > 0 and b["median_ms"] > a["median_ms"]


@pytest.mark.parametrize("when", ["cancelled", "opened", "assisted"])
def test_638_unseen_means_first_open_after_feedback(lab, when):
    lab.choose("交付")
    lab.practice("d1", [])
    lab.send("ask", issue="missing_return", reviewer="colleague-2")
    ref = lab.view()["feedback"][0]["ref"]
    if when != "assisted":
        lab.send("start", task="d2")
        if when == "cancelled":
            lab.send("cancel")
    lab.user(2)
    lab.send("advise", ref=ref, mode="handoff")
    lab.user(1)
    if when == "opened":
        lab.answer()
    if when == "assisted":
        lab.practice("d2", assisted=True)
    lab.practice("d2")
    assert lab.view()["feedback"][0]["status"] == "pending"
    assert lab.view()["curves"][-1]["group"] == "repeat"
