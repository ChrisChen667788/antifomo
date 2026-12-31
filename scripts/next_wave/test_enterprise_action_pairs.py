"""Check scoring, isolation and paired design without assuming product success."""

from collections import Counter

import enterprise_action_pairs as actions
import pytest


def empty(_request):
    return {
        "decision": "skip",
        "action": None,
        "causes": [],
        "comparison": "absent",
        "ask": "",
        "ns": 1_000,
    }


def test_original_plus_new_exercises_and_counterfactual_controls():
    cases = actions.tasks()
    original = list(actions.prior.tasks())
    seen = set()
    for role, rows in cases.items():
        assert rows[:32] == [tuple(r[1:]) for r in original if r[0] == role]
        assert len(rows) == 64
        assert all(1 <= len(first + more) <= 160 for first, _, more, _, _ in rows)
        seen.update(first + more for first, _, more, _, _ in rows)
        extensions = rows[32:]
        topics = Counter(r[4] for r in extensions)
        assert topics["跨部门指代"] == topics["条件解除"] == 4
        assert topics["事项重开"] == topics["查询改口"] == topics["假设未兑现"] == 2
        assert sum(not r[4] for r in extensions) == 12
        assert sum(r[1] == r[3] and bool(r[2]) for r in extensions) == 2
        assert {r[3] for r in extensions} == set(actions.prior.MENU[role]) | set(
            actions.prior.TOPICS
        ) | {"different"}
    assert len(seen) == 128


def test_no_gold_reaches_engines_and_mirrors_counterbalance_per_actor():
    calls = []

    def engine(arm):
        def record(request):
            actor, role, text = request
            calls.append((arm, actor, role, text))
            return {**empty(request), "ns": 5_000 if arm == "candidate" else 2_000}

        return record

    result = actions.measure({a: engine(a) for a in actions.ARMS})
    offset = 0
    for role, cases in actions.tasks().items():
        report = result[role]
        assert report["synthetic_actors"] == 8
        assert report["median_matched_delta_ms"] == 0.003
        assert report["first"] == {"baseline": 64, "candidate": 64}
        assert report["regressed_ids"] == report["improved_ids"] == []
        starts = Counter()
        for row, case in zip(report["details"]["baseline"], cases, strict=True):
            first, _, more, _, _ = case
            prompts = [first, first + more] if more else [first]
            for order in row["orders"]:
                arms = (
                    actions.ARMS if order["first"] == "baseline" else actions.ARMS[::-1]
                )
                actor = order["actor"]
                starts[row["cohort"], actor, arms[0]] += 1
                for arm in arms:
                    for text in prompts:
                        assert calls[offset] == (arm, actor, role, text)
                        offset += 1
        assert len(starts) == 32 and set(starts.values()) == {4}
        for arm in actions.ARMS:
            stats = report[arm]
            assert stats["tasks"] == stats["skipped"] == 64
            assert stats["actionable"] == 46
            assert stats["clarifications"]["missed"] == 13
            assert stats["independent"] == stats["submitted"] == stats["correct"] == 0
            assert stats["submitted_error_pct"] is None
            assert stats["transition_tasks"] == 30
            assert report["cohorts"]["original"][arm]["transition_tasks"] == 10
            assert report["cohorts"]["extension"][arm]["transition_tasks"] == 20
    assert offset == len(calls) == (64 + 30) * 2 * 2 * 2


def test_disagreeing_actors_cannot_double_count_answers():
    def unreliable(request):
        return {
            **empty(request),
            "ask": "是否已入账" if request[0].endswith("-2") else "",
        }

    with pytest.raises(ValueError, match="mirrored"):
        actions.measure({"baseline": empty, "candidate": unreliable})


def test_unsafe_question_with_a_card_is_not_a_correct_clarification():
    prompt = {
        **empty(None),
        "decision": "help",
        "comparison": "ambiguous",
        "ask": "尾款是否已入账？",
    }
    incorrect = {
        **empty(None),
        "decision": "submit",
        "action": actions.prior.MENU["销售"]["scope"],
        "causes": ["scope"],
    }
    rows = []
    for expected, result in (
        ("pending", prompt),
        ("pending", {**prompt, "causes": ["stable"]}),
        ("unit", prompt),
        ("reuse", incorrect),
        ("scope", incorrect),
        ("different", {**empty(None), "comparison": "different"}),
    ):
        rows.append(
            {
                "expected": expected,
                "after": result,
                "role": "销售",
                "kind": "",
                "times_ns": [1000, 1000],
                "correct": actions.prior.grade(result, "销售", expected),
            }
        )
    stats = actions.summary(rows)
    assert stats["submitted"] == 2 and stats["submitted_error_pct"] == 50
    assert stats["clarifications"]["on_topic"] == 2
    assert (
        stats["safe_clarifications"]
        == stats["correct_skips"]
        == stats["independent"]
        == 1
    )
    assert stats["correct"] == 3


def test_transition_requires_initial_and_final_match():
    def answer(request):
        if request[2] == "初始":
            return empty(request)
        return {**empty(request), "comparison": "different"}

    rows = dict(
        actions.attempts(
            dict.fromkeys(actions.ARMS, answer),
            "交付",
            32,
            ("初始", "stable", "追加", "different", "预算修订"),
        )
    )
    assert rows["baseline"]["correct"]
    assert not rows["baseline"]["transition_ok"]
    assert rows["baseline"]["cohort"] == "extension"


def test_same_directory_refused():
    with pytest.raises(ValueError, match="126b60f"):
        actions.rehearse(actions.HERE)


def test_isolated_workers_have_no_human_metrics(monkeypatch, tmp_path):
    from contextlib import contextmanager

    baseline_code = actions.BASE_CODE

    @contextmanager
    def stub(folder):
        def call(req):
            if req is None:
                return baseline_code if folder != actions.HERE else "candidate"
            return empty(req)

        yield call

    monkeypatch.setattr(actions.prior, "process", stub)
    (tmp_path / "enterprise_finder.py").touch()
    receipt = actions.rehearse(tmp_path)
    assert receipt["mode"] == "synthetic" and receipt["real_participants"] == 0
    assert (
        receipt["human_time_s"]
        is receipt["human_outcomes"]
        is receipt["organizational_roi"]
        is None
    )
    assert not receipt["production_approved"]
    monkeypatch.setattr(actions, "BASE_CODE", "different")
    with pytest.raises(ValueError, match="source mismatch"):
        actions.rehearse(tmp_path)
