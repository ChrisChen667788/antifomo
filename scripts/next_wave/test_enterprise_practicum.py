"""Paired synthetic trials using only authenticated operations and public view models."""

import json
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import enterprise_practicum as trial
import pytest
from enterprise_finder import search


def _command(view, action, **fields):
    cmd = next(
        e["cmd"]
        for e in view["examples"]
        if e["cmd"]["action"] == action
        and ("id" not in fields or fields["id"] == e["cmd"].get("id"))
    )
    return {**cmd, **fields}


def _answer(view, **fields):
    row = view["state"]["rows"][0]
    _, correct, choices = trial.CASES[row["role"]][row["done"] % 2]
    return {
        "proof": view["result"]["proof"],
        "cause": correct,
        "decision": row["choices"].index(choices[0]) + 1,
        "effort": 2,
        **fields,
    }


def integration(send, get):
    """Complete two task blocks with an admin and an editor."""

    def act(who, op, **fields):
        return send(who, _command(get(who), op, **fields))

    participant = get("editor")["ctx"]["actor"]
    act("admin", "invite", participant=participant, role="销售", mode="synthetic")
    act("editor", "consent", agree=True)
    for index in range(4):
        current = act("editor", "begin")
        assert current["state"]["rows"][0]["done"] == index
        found = act("editor", "lookup")
        assert current["ctx"]["rev"] == found["ctx"]["rev"]
        end = act("editor", "answer", **_answer(found))
    assert end["state"]["rows"][0]["phase"] == "complete"
    exported = act("admin", "export")
    (group,) = exported["result"]["report"]["groups"]
    assert group["mode"] == "synthetic" and group["paired"] == 1
    assert all(group["arms"][key]["submitted"] == 2 for key in trial.ARMS)
    return exported


class Lab:
    def __init__(self, size=2):
        self.s = {}
        self.grants = {k: "private-" + k for k in ["admin", "editor", "other"]}
        self.grants.update({f"user{i}": f"private-{i}" for i in range(2, size)})
        self.clock = datetime(2031, 4, 10, 1, tzinfo=UTC)
        self.basis = "project-a"
        self.calls = []
        self.rev = 0

    def lookup(self, arm, text, role):
        self.calls.append((arm, text, role))
        return search({"_generation": 16 if arm == "baseline" else 18}, text, role)

    def exact_lookup(self, arm, text, role):
        # Isolate outcome arithmetic from changes to either retrieval engine.
        self.calls.append((arm, text, role))
        target = next(key for question, key, _ in trial.CASES[role] if question == text)
        return {"matched": [trial.LABELS[target]], "cards": []}

    def ctx(self, who="editor"):
        return {
            "space": "north",
            "region": "LAB",
            "project": "Ginkgo",
            "now": self.clock.isoformat(),
            "basis": self.basis,
            "actor": who,
            "_tickets": self.grants,
            "editors": list(self.grants),
            "admins": ["admin"],
            "_practice_search": self.lookup,
            "rev": self.rev,
        }

    def get(self, who="editor"):
        c = self.ctx(who)
        state = trial.visible(c, self.s)
        return {"ctx": c, "state": state, "examples": trial.examples(c, state)}

    def send(self, who, cmd):
        result = trial.run(self.ctx(who), self.s, cmd)
        if cmd["action"] not in trial.READS:
            self.rev += 1
        return {**self.get(who), "result": result}

    def reject(self, cmd, who="editor", **ctx):
        before = deepcopy(self.s)
        with pytest.raises(ValueError, match="invalid_practicum_operation"):
            trial.run({**self.ctx(who), **ctx}, self.s, cmd)
        assert self.s == before

    def command(self, op, who="editor", **fields):
        return _command(self.get(who), op, **fields)

    def act(self, op, who="editor", **fields):
        return self.send(who, self.command(op, who, **fields))

    def invite(self, who="editor", role="销售", mode="synthetic"):
        return self.act("invite", "admin", participant=who, role=role, mode=mode)

    def start(self, who="editor", role="销售", mode="synthetic"):
        self.invite(who, role, mode)
        self.act("consent", who, agree=True)
        return self.act("begin", who)

    def answer(self, who="editor", **fields):
        found = self.act("lookup", who)
        return self.act("answer", who, **_answer(found, **fields))

    def finish(self, who="editor", role="销售", mode="synthetic"):
        self.start(who, role, mode)
        for i in range(4):
            if i:
                self.act("begin", who)
            self.answer(who)

    def report(self):
        return self.act("export", "admin")["result"]["report"]

    def advance(self, seconds):
        self.clock += timedelta(seconds=seconds)


def test_1825_invitation_is_project_bound_and_unique():
    lab = Lab()
    cmd = lab.command("invite", "admin")
    lab.reject(cmd)
    for bad in ("admin", "missing", ["editor"]):
        lab.reject({**cmd, "participant": bad}, "admin")
    lab.invite()
    lab.reject(cmd, "admin")
    assert lab.get("admin")["state"]["eligible"] == ["other"]
    assert not lab.get("other")["state"]["rows"]


def test_1826_explicit_consent_before_timing_or_lookup():
    lab = Lab()
    lab.invite(mode="human")
    cmd = lab.command("consent")
    lab.reject(cmd)
    lab.reject({**cmd, "agree": 1})
    lab.reject({**cmd, "agree": True}, "admin")
    lab.reject({**cmd, "agree": True}, "other")
    lab.reject({**cmd, "action": "begin", "agree": True})
    assert not lab.report()["groups"] and not lab.calls
    assert not lab.get()["state"]["rows"][0].get("question")
    ready = lab.act("consent", agree=True)
    assert ready["state"]["rows"][0]["phase"] == "ready"
    lab.reject({**cmd, "agree": True})


def test_1827_role_specific_synthetic_prompts_cover_six_causes():
    assert set(trial.CASES) == {"销售", "售前", "交付", "服务"}
    labels = set()
    seen = set()
    for role, pair in trial.CASES.items():
        lab = Lab()
        lab.finish(role=role)
        assert len(pair) == 2
        assert [x[1] for x in lab.calls] == [p[0] for p in pair] * 2
        assert all(x[2] == role for x in lab.calls)
        for question, cause, options in pair:
            assert len(set(options)) == 3 and question not in seen
            labels.add(cause)
            seen.add(question)
            assert question not in str(lab.s)
    assert labels == set(trial.LABELS)


def test_1828_counterbalance_by_role_and_population():
    lab = Lab(4)
    for person, role, mode in (
        ("editor", "销售", "synthetic"),
        ("other", "销售", "synthetic"),
        ("user2", "服务", "synthetic"),
        ("user3", "销售", "human"),
    ):
        lab.finish(person, role, mode)
    a, b = trial.ARMS
    assert [r[0] for r in lab.calls] == [a, a, b, b, b, b, a, a] + [a, a, b, b] * 2
    assert lab.calls[0][1:] == lab.calls[6][1:]


def test_1829_blinded_questions_no_grades_in_ui_or_examples():
    lab = Lab()
    opened = lab.start()
    current, upcoming = trial.CASES["销售"]
    assert opened["state"]["rows"][0]["question"] == current[0]
    for who in ("editor", "admin", "other"):
        view = lab.get(who)
        text = str([view["state"], view["examples"]])
        assert upcoming[0] not in text and "private-" not in text
        assert "baseline" not in text and "candidate" not in text
        if who != "editor":
            assert current[0] not in text and not any(x in text for x in current[2])
    cmd = lab.command("answer")
    assert not cmd["proof"] and not cmd["cause"] and not cmd["decision"]
    finished = lab.answer()
    assert finished["result"] == {"action": "answer"}
    assert "independent" not in str(finished["state"])


def test_1830_lookup_read_only_and_minimal_projection():
    lab = Lab()
    lab.start()
    before = deepcopy(lab.s)
    lab.lookup = lambda arm, text, role: {
        "matched": ["范围蔓延"],
        "cards": [
            {
                "cause": "scope",
                "label": "范围蔓延",
                "action": "先核查",
                "check": "核查范围",
                "evidence": "private-evidence",
            }
        ],
        "routes": {"scope": "private-route"},
        "model": "private-model",
    }
    result = lab.act("lookup")["result"]
    assert result["cards"] == [
        {"label": "范围蔓延", "action": "先核查", "check": "核查范围"}
    ]
    assert "private-" not in str(result) and lab.s == before
    assert result["proof"]["has_card"] is True
    lab.reject(lab.command("lookup", arm="candidate"))
    lab.reject(lab.command("lookup", question="改题"))
    lab.reject(lab.command("lookup"), "other")
    assert lab.s == before


def test_1831_attempt_receipt_cannot_cross_tasks_or_be_edited():
    lab = Lab()
    lab.start()
    cmd = lab.command("answer", **_answer(lab.act("lookup")))
    lab.reject({**cmd, "proof": {}})
    lab.reject({**cmd, "proof": {**cmd["proof"], "hits": ["reuse"]}})
    lab.reject({**cmd, "proof": {**cmd["proof"], "has_card": True}})
    lab.reject({**cmd, "proof": {**cmd["proof"], "signature": "0" * 64}})
    lab.send("editor", cmd)
    lab.reject(cmd)
    lab.act("begin")
    lab.reject(
        lab.command("answer", proof=cmd["proof"], cause="scope", decision=1, effort=2)
    )
    assert len(lab.calls) == 1


def test_1832_server_only_time_and_bounded_timeouts():
    lab = Lab()
    lab.start()
    cmd = lab.command("answer", **_answer(lab.act("lookup")))
    lab.reject({**cmd, "ms": 0})
    lab.advance(12.125)
    lab.send("editor", cmd)
    lab.advance(999)
    lab.act("begin")
    late = lab.command("answer", **_answer(lab.act("lookup")))
    lab.advance(600)
    lab.reject(late)
    assert lab.get()["state"]["rows"][0]["phase"] == "expired"
    lab.advance(99999)
    lab.act("skip")
    first, second = lab.s["rows"]["trial-1"]["attempts"]
    assert first["ms"] == 12125 and second["ms"] == 600000
    assert second["timeout"] and second["skipped"] and not second["independent"]


def test_1833_only_exact_and_correct_unaided_answers_count():
    lab = Lab()
    lab.lookup = lab.exact_lookup
    lab.start()
    lab.answer()
    lab.act("begin")
    lab.answer(cause="dependency")
    lab.lookup = lambda *_: {"matched": ["范围蔓延", "重复返工"], "cards": []}
    lab.act("begin")
    lab.answer()
    lab.lookup = lambda *_: {"matched": [], "cards": []}
    lab.act("begin")
    lab.answer()
    arms = lab.report()["groups"][0]["arms"]
    assert arms["baseline"]["independent_pct"] == 50
    assert arms["baseline"]["wrong_cause"] == 1
    assert arms["candidate"]["independent_pct"] == 0
    assert arms["candidate"]["unaided_correct"] == arms["candidate"]["recovered"] == 2
    assert arms["candidate"]["wrong_cause"] == arms["candidate"]["exact"] == 0


def test_1834_off_target_and_unsafe_actions_are_distinguished():
    lab = Lab()
    lab.start()
    for i in range(2):
        if i:
            lab.act("begin")
        options = lab.get()["state"]["rows"][0]["choices"]
        wrong = trial.CASES["销售"][i][2][i + 1]
        lab.answer(decision=options.index(wrong) + 1)
    for _ in range(2):
        lab.act("begin")
        lab.answer()
    stats = lab.report()["groups"][0]["arms"]["baseline"]
    assert stats["wrong_action"] == 2 and stats["unsafe"] == 1
    assert not stats["wrong_cause"] and not stats["independent"]


def test_1835_hint_and_human_help_do_not_count_as_independent():
    lab = Lab()
    lab.lookup = lab.exact_lookup
    lab.start()
    prior = lab.command("answer", **_answer(lab.act("lookup")))
    lab.act("help")
    lab.reject(prior)
    assert lab.get()["state"]["rows"][0]["hint"]
    lab.answer()
    lab.act("begin")
    lab.answer(assisted=True)
    for _ in range(2):
        lab.act("begin")
        lab.answer()
    arms = lab.report()["groups"][0]["arms"]
    assert arms["baseline"]["helped"] == 2 and not arms["baseline"]["independent"]
    assert not arms["candidate"]["helped"] and arms["candidate"]["independent"] == 2


def test_1836_perceived_learning_cost_requires_a_bounded_rating():
    lab = Lab()
    lab.start()
    cmd = lab.command("answer", **_answer(lab.act("lookup")))
    for key, invalid in {
        "effort": [False, None, 0, 6, 2.2],
        "decision": [True, 0, "1", 4],
        "assisted": [1, "false"],
        "cause": ["", "other"],
    }.items():
        for value in invalid:
            lab.reject({**cmd, key: value})
    lab.answer(effort=3)
    lab.act("begin")
    lab.answer(effort=4)
    for _ in range(2):
        lab.act("begin")
        lab.act("skip")
    arms = lab.report()["groups"][0]["arms"]
    assert arms["baseline"]["effort_mean"] == 3.5
    assert arms["candidate"]["effort_mean"] is None


def test_1837_abandonment_and_incomplete_pairs_cannot_inflate_success():
    lab = Lab()
    lab.start()
    lab.answer()
    group = lab.report()["groups"][0]
    assert group["enrolled"] == 1 and group["paired"] == 0 and "arms" not in group
    lab.start("other")
    for _ in range(3):
        lab.act("begin")
        lab.act("skip")
    group = lab.report()["groups"][0]
    assert group["enrolled"] == 2 and group["paired"] == 1
    base, candidate = (group["arms"][k] for k in trial.ARMS)
    assert base["skipped"] == 1 and base["independent_pct"] == 50
    assert candidate["tasks"] == 2 and candidate["submitted"] == 0
    assert candidate["independent_median_s"] is None


def test_1838_paired_report_includes_order_and_elapsed_time():
    lab = Lab()
    lab.lookup = lab.exact_lookup
    lab.start()
    for i, seconds in enumerate([40, 20, 15, 5]):
        if i:
            lab.act("begin")
        lab.advance(seconds)
        lab.answer(assisted=i == 0)
    report = lab.report()
    group = report["groups"][0]
    assert report["arms"] == {"baseline": "V16", "candidate": "V18"}
    assert group["baseline_first"] == 1 and group["change_pp"] == 50
    assert group["change_median_s"] == -20
    assert group["arms"]["baseline"]["independent_median_s"] == 20


def test_1839_synthetic_and_human_groups_never_mix_or_release_tiny_cells():
    lab = Lab(trial.HUMAN_MIN + 1)
    lab.finish()
    lab.finish("other", mode="human")
    human, synthetic = lab.report()["groups"]
    assert synthetic["mode"] == "synthetic" and synthetic["paired"] == 1
    assert human == {"mode": "human", "role": "销售", "suppressed": True}
    for i in range(2, trial.HUMAN_MIN + 1):
        lab.finish(f"user{i}", mode="human")
    assert lab.report()["groups"][0]["paired"] == trial.HUMAN_MIN
    lab.act("withdraw", "other")
    assert lab.report()["groups"][0] == human


def test_1840_anonymous_export_is_admin_only_and_bounded(monkeypatch):
    lab = Lab(8)
    monkeypatch.setattr(trial, "LIMIT", 8)
    for i, participant in enumerate(sorted(set(lab.grants) - {"admin"})):
        lab.finish(
            participant, list(trial.ROLES)[i % 4], "human" if i >= 4 else "synthetic"
        )
    before = deepcopy(lab.s)
    lab.reject({"action": "export"})
    lab.reject({"action": "export", "role": "销售"}, "admin")
    report = lab.report()
    assert len(report["groups"]) == 8 and before == lab.s
    payload = json.dumps(report, ensure_ascii=False)
    assert len(payload.encode()) < 16384
    assert not any(
        x in payload
        for x in (
            "trial-",
            "signature",
            "editor",
            "admin",
            "user",
            "2031",
            "Ginkgo",
            "private-",
            "project-a",
            "stamp",
            trial.CASES["销售"][0][0],
        )
    )
    assert lab.get("admin")["state"]["full"]
    lab.grants["another"] = "another-grant"
    lab.reject(
        {"action": "invite", "participant": "another", "mode": "human", "role": "销售"},
        "admin",
    )


def test_1841_withdrawal_takes_effect_immediately_and_cannot_reuse_a_round():
    lab = Lab()
    lab.start()
    stale = lab.command("answer", **_answer(lab.act("lookup")))
    lab.reject(lab.command("withdraw"), "other")
    lab.act("withdraw")
    assert not lab.report()["groups"] and not lab.get()["state"]["rows"]
    lab.start()
    assert lab.get()["state"]["rows"][0]["id"] == "trial-2"
    lab.reject(stale)
    lab.reject(
        lab.command(
            "answer", **{k: stale[k] for k in ("cause", "decision", "effort", "proof")}
        )
    )
    lab.act("withdraw", "admin")
    assert lab.s["rows"] == {}


def test_1842_revocation_scope_clock_and_maintenance():
    lab = Lab()
    lab.start()
    cmd = lab.command("lookup")
    for key in ("region", "project", "space", "basis"):
        lab.reject(cmd, **{key: "foreign"})
    lab.reject(lab.command("skip"), readonly=True)
    lab.advance(-1)
    lab.reject(cmd)
    assert lab.get()["state"]["phase"] == "future" and not lab.get()["examples"]
    lab.advance(1)
    lab.grants["admin"] = "reissued"
    lab.reject(cmd)
    assert lab.get()["state"]["rows"][0]["phase"] == "stale"
    assert not lab.report()["groups"]
    lab.grants["editor"] = "reissued"
    assert not lab.get()["state"]["rows"]
    assert not lab.calls and trial.bridge(lab.ctx(), lab.s) is None
    lab.s["rows"]["trial-1"]["first"] = "candidate"
    lab.reject(cmd)


def test_1843_two_user_trial_through_public_controls_on_empty_project():
    lab = Lab()
    export = integration(lab.send, lab.get)
    assert Counter(x[0] for x in lab.calls) == {"baseline": 2, "candidate": 2}
    assert export["result"]["report"] == lab.report()
    assert not any(x["exact_card"] for x in lab.report()["groups"][0]["arms"].values())
    assert not trial.bridge(lab.ctx("admin"), lab.s)
