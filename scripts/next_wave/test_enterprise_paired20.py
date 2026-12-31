"""Offline synthetic coverage of paired trials, reporting and search routing."""

from collections import Counter
from copy import deepcopy

import enterprise_benefits as benefits
import enterprise_fieldcheck as check
import enterprise_paired20 as paired
import enterprise_practicum as trial
import pytest
from test_enterprise_practicum import Lab


class V20(Lab):
    generation = 20

    def ctx(self, who="editor"):
        return dict(super().ctx(who), _generation=self.generation)


@pytest.mark.parametrize("older", (18, 19))
def test_grants_and_ids_cannot_carry_older_commands_receipts_or_reports(older):
    old, new = V20(), V20()
    old.generation = older
    for lab in old, new:
        lab.lookup = lab.exact_lookup
        lab.invite()
    new.reject(old.command("consent", agree=True))
    for lab in old, new:
        lab.act("consent", agree=True)
        lab.act("begin")
    proof = old.act("lookup")["result"]["proof"]
    new.reject(new.command("answer", proof=proof, cause="scope", decision=1, effort=1))
    old.reject({"action": "export"}, "admin", _generation=20)
    new.reject({"action": "export"}, "admin", _generation=older)
    legacy = old.report()
    assert legacy["schema"] == "af.practicum.1"
    with pytest.raises(ValueError):
        benefits.from_report(dict(legacy, arms=trial.VERSIONS[20]), "synthetic", "销售")
    assert not new.report()["groups"][0]["paired"]


def test_overlapping_errors_count_once_and_abandonment_is_not_an_answer():
    lab = V20()
    lab.lookup = lab.exact_lookup
    lab.start()
    wrong = trial.CASES["销售"][0][2][-1]
    choices = lab.get()["state"]["rows"][0]["choices"]
    lab.answer(cause="reuse", decision=choices.index(wrong) + 1)
    lab.act("begin")
    lab.answer()
    for seconds in (1, 601):
        lab.act("begin")
        lab.advance(seconds)
        lab.act("skip")
    report = lab.report()
    summary = benefits.from_report(report, "synthetic", "销售")
    assert summary["submitted_error_pct"] == {"baseline": 50, "candidate": None}
    assert summary["arms"]["candidate"]["independent_pct"] == 0
    assert summary["paired_changes"] == {"median_block_delta_s": 601}
    for key, value in (
        ("median_block_delta_ms", 1200001),
        ("median_block_delta_ms", True),
        ("errors", {"baseline": 2, "candidate": 0}),
    ):
        altered = deepcopy(report)
        altered["groups"][0]["paired_changes"][key] = value
        with pytest.raises(ValueError):
            benefits.from_report(altered, "synthetic", "销售")


def test_pair_before_taking_medians_with_reverse_order_and_suppression():
    lab = V20(size=4)
    lab.lookup = lab.exact_lookup
    for who, durations in (
        ("editor", [36, 36, 50, 50]),
        ("other", [20, 20, 25, 25]),
        ("user2", [100, 100, 10, 10]),
    ):
        lab.start(who)
        for index, seconds in enumerate(durations):
            if index:
                lab.act("begin", who)
            lab.advance(seconds)
            lab.answer(who)
    lab.finish("user3", mode="human")
    report = lab.report()
    assert report["groups"][0] == {"role": "销售", "mode": "human", "suppressed": True}
    result = benefits.from_report(report, "synthetic", "销售")
    assert result["difference_of_medians_s"] == -16
    assert result["paired_changes"]["median_block_delta_s"] == -10
    assert result["baseline_first"] == 2
    assert result["paired"] == 3
    assert (
        benefits.from_practicum(lab.ctx("admin"), lab.s, "synthetic", "销售")[
            "paired_changes"
        ]["median_block_delta_s"]
        == -10
    )


def test_automatic_same_question_both_orders_and_real_search(monkeypatch):
    calls = Counter()
    actual = paired.search

    def record(ctx, question, role):
        assert "_finder_model" not in ctx
        calls[ctx["_generation"], role, question] += 1
        return actual(ctx, question, role)

    monkeypatch.setattr(paired, "search", record)
    result = benefits.demo(20)
    assert result["real_participants"] == 0
    assert not result["scripted_exact_lookup"] and not result["production_approved"]
    assert result["human_time_s"] is result["human_outcomes"] is None
    assert result["versions"] == {"baseline": "V19", "candidate": "V20"}
    assert calls == Counter(
        {
            (generation, role, text): 4
            for generation in (19, 20)
            for role, cases in trial.CASES.items()
            for text, _, _ in cases
        }
    )
    for role in trial.ROLES:
        group = result["with_cards"][role]
        assert group["paired"] == 2 and group["baseline_first"] == 1
        for arm in trial.ARMS:
            a = group[arm]
            assert a["tasks"] == a["submitted"] + a["skipped"] == 4
            assert a["independent_pct"] == 25 * a["independent"]
            assert a["search_median_ms"] > 0
            blank = result["without_cards"][role][arm]
            assert blank["submitted_error_pct"] is None and blank["skipped"] == 4


def test_search_failure_is_not_scored_from_answer_key(monkeypatch):
    actual = paired.search

    def empty_candidate(ctx, question, role):
        if ctx["_generation"] == 20:
            return {"cards": [], "routes": {}, "matched": []}
        return actual(ctx, question, role)

    monkeypatch.setattr(paired, "search", empty_candidate)
    groups = paired.Paired(True).measure()
    assert any(g["baseline"]["independent"] for g in groups.values())
    assert all(g["candidate"]["independent"] == 0 for g in groups.values())


def test_fieldcheck_identifies_version_pair_and_validates_the_window_stamp():
    lab = V20()
    admin = lab.ctx("admin")
    peer = lab.ctx()
    state = {}
    check.run(
        admin,
        state,
        {"action": "open", "reviewer": "editor", "kind": check.KINDS[0], "hours": 1},
    )
    old = check.visible(dict(peer, _generation=19), state)
    consent = {"action": "confirm", "consent": True, "stamp": old["stamp"]}
    with pytest.raises(ValueError):
        check.run(peer, state, consent)
    check.run(peer, state, dict(consent, stamp=check.visible(peer, state)["stamp"]))
    peer["_practice_search"] = lambda *_: {"routes": [], "model": "off"}
    result = check.run(
        peer,
        state,
        {
            "action": "compare",
            "question": "工单",
            "expected": [],
            "redacted": True,
            "role": "服务",
            "stamp": check.visible(peer, state)["stamp"],
        },
    )
    assert result["versions"] == {"baseline": "V19", "candidate": "V20"}
    assert "工单" not in str(result)
