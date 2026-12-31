"""Synthetic, isolated checks of reviewed local routing corrections."""

from copy import deepcopy

import enterprise_calibration as cal
import pytest

TERM = "白鹭折返"
POSITIVE = "白鹭折返补测"
NEGATIVE = "白鹭折返演练"
ROLE = "交付"
NOW = "2032-01-05T08:00:00Z"
END = "2032-02-01T08:00:00Z"
EMPTY = {"add": [], "remove": []}
DELTA = {"add": ["rework"], "remove": []}


def integration(send, get):
    """Exercise the same commands and version stamps issued to two real sessions."""

    def act(who, action, **fields):
        command = next(
            x["cmd"] for x in get(who)["examples"] if x["cmd"]["action"] == action
        )
        return send(who, {**command, **fields})

    result = act(
        "editor",
        "feedback",
        phrase=TERM,
        sanitized=True,
        role=ROLE,
        reviewer=get("admin")["ctx"]["actor"],
    )
    assert result["result"]["id"] == "fix-1"
    for phrase, positive in [(POSITIVE, True), (NEGATIVE, False)]:
        act("editor", "sample", phrase=phrase, positive=positive, sanitized=True)
    checked = act("editor", "check")
    assert not checked["result"]["evaluation"]["errors"]
    act("editor", "submit")
    trial = act("admin", "decide")
    assert trial["state"]["trial"] == 1 and trial["state"]["enabled"] == 0
    for who in ["admin", "editor"]:
        assert act(who, "inspect", text=TERM)["result"]["add"] == ["rework"]
        act(who, "report")
    result = act("admin", "promote")
    assert result["state"]["enabled"] == 1
    return result


class Lab:
    def __init__(self):
        self.s = {}
        self.now = NOW
        self.basis = "v1"
        self.grants = {who: "ticket-" + who for who in ("admin", "editor", "other")}
        self.admins = ["admin"]
        self.readonly = False

    def ctx(self, who="editor"):
        return {
            "space": "lab",
            "project": "egret",
            "region": "north",
            "basis": self.basis,
            "now": self.now,
            "actor": who,
            "_tickets": self.grants,
            "editors": list(self.grants),
            "admins": self.admins,
            "readonly": self.readonly,
        }

    def get(self, who="editor"):
        c = self.ctx(who)
        state = cal.visible(c, self.s)
        return {"ctx": c, "state": state, "examples": cal.examples(c, state)}

    def send(self, who, command):
        result = cal.run(self.ctx(who), self.s, command)
        return {**self.get(who), "result": result}

    def command(self, op, who="editor", key=None, **kw):
        cmd = next(
            x["cmd"]
            for x in self.get(who)["examples"]
            if x["cmd"]["action"] == op and (not key or x["cmd"].get("id") == key)
        )
        return {**cmd, **kw}

    def act(self, op, who="editor", key=None, **kw):
        return self.send(who, self.command(op, who, key, **kw))

    def reject(self, cmd, who="editor"):
        before = deepcopy(self.s)
        with pytest.raises(ValueError, match="invalid_calibration_operation"):
            self.send(who, cmd)
        assert before == self.s

    def row(self, who="editor", i=0):
        return self.get(who)["state"]["rows"][i]

    def propose(self, phrase=TERM, who="editor", **fields):
        return self.act("feedback", who, phrase=phrase, sanitized=True, **fields)[
            "result"
        ]["id"]

    def samples(self, key="fix-1", positive=POSITIVE, negative=NEGATIVE, who="editor"):
        for phrase, value in ((positive, True), (negative, False)):
            self.act("sample", who, key, phrase=phrase, positive=value, sanitized=True)

    def submit(self, key="fix-1", phrase=TERM, who="editor", **fields):
        self.propose(phrase, who, **fields)
        self.samples(key, phrase + "补测", phrase + "演练", who)
        self.act("check", who, key)
        self.act("submit", who, key)

    def trial(self, **fields):
        self.submit(**fields)
        self.act("decide", "admin")

    def ready(self):
        return integration(self.send, self.get)

    def bridge(self, who="editor"):
        return cal.bridge(self.ctx(who), self.s)

    def predict(self, text=TERM, role=ROLE, who="editor"):
        return cal.apply((self.bridge(who) or {}).get("entries", []), text, role)


def test_1800_feedback_is_project_scoped_and_never_auto_published():
    lab = Lab()
    key = lab.propose()
    assert key == "fix-1" and lab.row()["phase"] == "draft"
    assert not lab.bridge() and not lab.get("other")["state"]["rows"]
    assert lab.row()["expected"] == "rework" and not lab.row()["observed"]


def test_1801_rewrite_and_minimize_input():
    lab = Lab()
    correct = lab.command("feedback", phrase=TERM, sanitized=True)
    for field, value in (
        ("sanitized", False),
        ("sanitized", 1),
        ("question", "原始问句"),
        ("actor", "admin"),
        ("phrase", "查吗"),
        ("phrase", "请问有哪些案例"),
        ("phrase", "电话１３８１２３４５６７８"),
        ("phrase", "银杏客户有限公司"),
        ("phrase", "api key xyz"),
        ("phrase", "x@example.cn"),
        ("phrase", "x\u200bw"),
        ("phrase", "a" * 13),
        ("phrase", "白鹭折返？"),
        ("phrase", "不查白鹭折返"),
    ):
        lab.reject({**correct, field: value})
    lab.send("editor", correct)
    lab.reject(lab.command("sample", phrase=POSITIVE))
    lab.reject(lab.command("sample", phrase=POSITIVE, positive=1, sanitized=True))
    lab.reject(lab.command("sample", phrase=POSITIVE, text="备忘", sanitized=True))


def test_1802_correction_can_add_replace_or_remove():
    lab = Lab()
    for observed, expected in (
        ("", ""),
        ("scope", "scope"),
        ("other", ""),
        ("", "bad"),
    ):
        lab.reject(
            lab.command(
                "feedback",
                observed=observed,
                expected=expected,
                phrase=TERM,
                sanitized=True,
            )
        )
    for observed, expected in (("", "rework"), ("scope", "rework"), ("reuse", "")):
        lab = Lab()
        lab.trial(observed=observed, expected=expected)
        assert lab.predict() == {
            "add": [expected] if expected else [],
            "remove": [observed] if observed else [],
        }


def test_1803_partition_and_role_bounds():
    lab = Lab()
    lab.reject(lab.command("feedback", role="项目管理员", phrase=TERM, sanitized=True))
    lab.ready()
    for field in ("project", "region", "space"):
        c = {**lab.ctx(), field: "foreign"}
        assert not cal.bridge(c, lab.s)
        with pytest.raises(ValueError):
            cal.visible(c, lab.s)
        with pytest.raises(ValueError):
            cal.run(c, lab.s, lab.command("withdraw"))
    for role in ("销售", "售前", "服务", ""):
        assert lab.predict(role=role) == EMPTY
    assert lab.predict() == DELTA


def test_1804_normalized_duplicate_in_same_role():
    lab = Lab()
    lab.propose("ＡＸ  Echo")
    assert lab.row()["phrase"] == "ax echo"
    lab.reject(lab.command("feedback", phrase="ax echo", sanitized=True))
    lab.propose("ax echo", role="销售", expected="scope")
    lab.act("sample", key="fix-1", phrase="ax echo win", sanitized=True)
    lab.reject(
        lab.command(
            "sample",
            key="fix-1",
            phrase="ＡＸ echo WIN",
            sanitized=True,
            positive=False,
        )
    )


def test_1805_positive_and_negative_evidence_required():
    lab = Lab()
    lab.propose()
    for i in range(cal.MAX_CASES):
        row = lab.row()
        lab.reject({"action": "check", "id": row["id"], "stamp": row["stamp"]})
        cmd = lab.command("sample", phrase=TERM + chr(ord("a") + i), sanitized=True)
        lab.send("editor", cmd)
    lab.reject(
        {**cmd, "stamp": lab.row()["stamp"], "phrase": NEGATIVE, "positive": False}
    )
    lab.act("discard")
    lab.act("sample", phrase=NEGATIVE, positive=False, sanitized=True)
    assert lab.act("check")["result"]["evaluation"]["total"] == cal.MAX_CASES + 2


def test_1806_counterexamples_constrain_inference():
    lab = Lab()
    lab.ready()
    assert lab.predict(POSITIVE) == DELTA
    assert lab.predict("专看" + NEGATIVE + "记录") == EMPTY
    assert lab.predict(NEGATIVE + "，改查" + POSITIVE) == DELTA
    for question in ("别看" + TERM, "并非" + TERM, "与" + TERM + "无关"):
        assert lab.predict(question) == EMPTY
    assert lab.predict("不查别的，只看" + TERM) == DELTA


def test_1807_counterexample_collision_blocks_review():
    lab = Lab()
    lab.propose()
    lab.samples(positive=NEGATIVE + "现场")
    report = lab.act("check")["result"]["evaluation"]
    assert report == {"total": 4, "passed": 3, "errors": ["case-1"]}
    lab.reject({"action": "submit", "id": "fix-1", "stamp": lab.row()["stamp"]})
    lab.act("discard")
    lab.act("sample", phrase=POSITIVE, sanitized=True)
    assert lab.act("check")["state"]["rows"][0]["fresh"]


def test_1808_replay_without_showing_others_examples():
    lab = Lab()
    lab.ready()
    key = lab.propose("折返补测", who="other", expected="dependency")
    lab.samples(key, "折返补测现场", "折返补测草案", "other")
    report = lab.act("check", "other", key)["result"]["evaluation"]
    assert report["total"] == 8 and "关联规则" in report["errors"]
    assert POSITIVE not in str(report) and NEGATIVE not in str(report)


def test_1809_sample_edits_invalidate_checks_and_old_commands():
    lab = Lab()
    lab.propose()
    lab.samples()
    lab.act("check")
    old = lab.command("submit")
    lab.act("discard")
    assert "check" not in lab.row()
    lab.reject(old)
    lab.act("sample", phrase=POSITIVE, sanitized=True)
    lab.reject({**old, "stamp": lab.row()["stamp"]})
    lab.act("check")
    lab.reject(old)


def test_1810_freeze_cancel_and_resubmit():
    lab = Lab()
    lab.submit()
    row = lab.row()
    lab.reject(
        {
            "action": "discard",
            "id": row["id"],
            "sample": "case-1",
            "stamp": row["stamp"],
        }
    )
    old = lab.command("decide", "admin")
    lab.act("cancel")
    assert "check" not in lab.row() and lab.row()["phase"] == "draft"
    lab.act("check")
    lab.act("submit")
    lab.reject(old, "admin")


def test_1811_independent_granted_pair_only():
    lab = Lab()
    for reviewer in ("editor", "unknown", "other", None):
        lab.reject(
            lab.command("feedback", phrase=TERM, sanitized=True, reviewer=reviewer)
        )
    lab.submit()
    cmd = lab.command("decide", "admin")
    for who in ("editor", "other"):
        lab.reject(cmd, who)
    lab.reject({**cmd, "stamp": lab.row()["stamp"]})
    lab.reject({**cmd, "approve": 1}, "admin")
    lab.reject({**cmd, "reason": "未经核对"}, "admin")
    lab.send("admin", cmd)
    assert lab.bridge()


def test_1812_reject_and_revise():
    lab = Lab()
    lab.submit()
    old = lab.command("decide", "admin")
    lab.act("decide", "admin", approve=False, reason=cal.REASONS[1])
    assert lab.row()["history"][-1]["reason"] == cal.REASONS[1]
    lab.act("revise", expected="estimate", sanitized=True)
    assert (
        lab.row()["phase"] == "draft" and "check" not in lab.row() and not lab.bridge()
    )
    lab.act("check")
    lab.act("submit")
    lab.reject(old, "admin")


def test_1813_review_depends_on_current_rule_set():
    lab = Lab()
    lab.submit()
    lab.submit("fix-2", "清风拐弯")
    pending = lab.command("decide", "admin", "fix-1")
    lab.act("decide", "admin", "fix-2")
    assert not lab.row()["fresh"]
    lab.reject(pending, "admin")
    lab.act("cancel")
    lab.act("check")
    assert lab.row()["fresh"]


def test_1814_trial_is_visible_only_to_the_pair():
    lab = Lab()
    lab.trial()
    assert lab.predict(who="editor") == lab.predict(who="admin") == DELTA
    assert lab.predict(who="other") == EMPTY
    assert lab.get()["state"]["enabled"] == 0 and not lab.get("other")["state"]["rows"]
    lab.reject(lab.command("report"), "other")
    assert lab.send("other", {"action": "replay"})["result"]["evaluation"]["total"] == 0


def test_1815_two_confirmations_and_reviewer_release():
    lab = Lab()
    lab.trial()
    lab.act("report", "admin")
    lab.reject(lab.command("report", "admin", verdict=cal.VERDICTS[0]), "admin")
    lab.reject(
        {"action": "promote", "id": "fix-1", "stamp": lab.row("admin")["stamp"]},
        "admin",
    )
    lab.act("report")
    assert lab.row()["ready"] and lab.row()["confirmed"] == 2
    lab.reject({**lab.command("promote", "admin"), "stamp": lab.row()["stamp"]})
    trial = lab.bridge()["stamp"]
    lab.act("promote", "admin")
    assert lab.bridge()["stamp"] != trial and lab.predict(who="other") == DELTA


def test_1816_minimal_projection_and_traceable_receipts():
    lab = Lab()
    lab.ready()
    public = lab.row("other")
    assert not {"author", "assigned", "samples", "history", "check"} & set(public)
    assert POSITIVE not in str(public) and NEGATIVE not in str(public)
    assert set(lab.bridge()) == {"entries", "stamp"}
    assert "ticket-" not in str(lab.bridge()) + str(lab.get()["state"])
    assert [e["action"] for e in lab.row()["history"]] == [
        "feedback",
        "sample",
        "sample",
        "check",
        "submit",
        "decide",
        "report",
        "report",
        "promote",
    ]
    assert all(len(e["reference"]) == 64 for e in lab.row()["history"])
    assert lab.bridge()["entries"] == [
        {
            "role": ROLE,
            "phrase": TERM,
            "exceptions": [NEGATIVE],
            "add": "rework",
            "remove": "",
        }
    ]


def test_1817_feedback_disagreement_quarantines_even_after_a_pass():
    for trial in (False, True):
        lab = Lab()
        who = "editor" if trial else "other"
        if trial:
            lab.trial()
        else:
            lab.ready()
        lab.act("report", who)
        assert lab.row()["confirmed"] == 1
        if not trial:
            lab.grants["other"] = "new"
            assert lab.row()["confirmed"] == 0 and not lab.row("other")["recorded"]
            lab.act("report", "other")
            assert lab.row()["confirmed"] == 1
        lab.reject(lab.command("report", who, verdict="私有文字"), who)
        lab.act("report", who, verdict="类别不对")
        assert not lab.bridge() and lab.row()["phase"] == "reported"
        assert lab.row()["history"][-1]["reason"] == "类别不对"
        lab.act("revise", sanitized=True)
        assert not lab.bridge() and lab.row()["phase"] == "draft"


def test_1818_disable_and_lift_never_reactivate():
    lab = Lab()
    lab.ready()
    cmd = lab.command("disable", "admin")
    lab.reject({**cmd, "stamp": lab.row()["stamp"]})
    before = lab.command("revise", sanitized=True)
    lab.send("admin", cmd)
    assert not lab.bridge()
    lab.reject({**before, "stamp": lab.row()["stamp"]})
    lab.reject(lab.command("feedback", phrase=TERM, sanitized=True))
    lab.act("lift", "admin")
    assert not lab.bridge() and lab.row()["phase"] == "withdrawn"


def test_1819_withdrawal_and_archive():
    lab = Lab()
    lab.ready()
    cmd = lab.command("withdraw")
    lab.reject({**cmd, "stamp": lab.row("other")["stamp"]}, "other")
    lab.send("editor", cmd)
    assert not lab.bridge()
    lab.act("retire", "admin")
    assert not lab.get()["state"]["retired"]
    (receipt,) = lab.get("admin")["state"]["retired"]
    assert TERM not in str(receipt) and receipt["phase"] == "withdrawn"
    assert lab.propose() == "fix-2"


def test_1820_expiry_and_renewal_require_a_fresh_review():
    lab = Lab()
    for expiry in (NOW, "2033-03-03T12:00:00Z", "January", "2032-04-10T12:00:00"):
        lab.reject(lab.command("feedback", expires=expiry, phrase=TERM, sanitized=True))
    lab.trial(expires=END)
    lab.now = END
    assert not lab.bridge() and lab.row()["phase"] == "expired"
    lab.act("revise", sanitized=True)
    assert not lab.bridge() and "check" not in lab.row()


def test_1821_author_regrant_discloses_neither_draft_nor_prior_receipts():
    lab = Lab()
    lab.ready()
    revise = lab.command("revise", sanitized=True)
    withdraw = lab.command("withdraw")
    del lab.grants["editor"]
    assert not lab.bridge("admin")
    lab.grants["editor"] = "new"
    assert not lab.bridge() and not lab.get()["state"]["rows"]
    for cmd in (revise, withdraw):
        lab.reject(cmd)
    lab.act("retire", "admin")
    assert lab.propose() == "fix-2" and not lab.row()["samples"]


def test_1822_reviewer_regrant_blocks_old_decision_and_notes():
    lab = Lab()
    lab.submit()
    old = lab.command("decide", "admin")
    lab.grants["admin"] = "renewed"
    assert lab.row()["phase"] == "stale" and TERM not in str(lab.row("admin"))
    lab.reject(old, "admin")
    lab.act("revise", sanitized=True)
    assert not lab.row()["samples"] and len(lab.row("admin")["history"]) == 1
    lab.samples()
    lab.act("check")
    lab.act("submit")
    lab.reject(old, "admin")
    lab.act("decide", "admin")
    assert lab.bridge()
    lab.admins.clear()
    assert not lab.bridge()


def test_1823_transient_inspection_readonly_clock_and_evidence_integrity():
    lab = Lab()
    lab.ready()
    before = deepcopy(lab.s)
    withdrawal = lab.command("withdraw")
    lab.readonly = True
    lab.reject(withdrawal)
    question = "先找白鹭折返的经验"
    result = lab.act("inspect", "other", text=question)["result"]
    assert result == {"action": "inspect", **DELTA} and question not in str(result)
    assert lab.act("replay")["result"]["evaluation"]["passed"] == 4
    assert before == lab.s
    for key, value in (
        ("role", "服务"),
        ("expected", "stable"),
        ("phrase", "偷换说法"),
        ("scope", "moved"),
        ("trial", {}),
    ):
        state = deepcopy(lab.s)
        state["rows"]["fix-1"][key] = value
        assert not cal.bridge(lab.ctx(), state)
    lab.now = "2031-12-31T23:59:59Z"
    assert not lab.bridge() and not lab.get()["examples"]


def test_1824_new_basis_needs_explicit_admin_reset():
    lab = Lab()
    lab.ready()
    lab.basis = "v2"
    assert not lab.bridge() and not lab.get()["state"]["rows"]
    cmd = lab.command("reset", "admin")
    lab.reject(cmd)
    lab.basis = "v3"
    lab.reject(cmd, "admin")
    lab.act("reset", "admin")
    assert lab.get("admin")["state"]["archives"][0]["count"] == 1
    assert lab.propose() == "fix-2"
    lab.reject(cmd, "admin")
