"""Audit the exercise harness independently from the held-out acceptance pool."""

import os
from collections import Counter

import enterprise_finder as finder
import enterprise_role_pairs as pairs
import pytest


def blank(request):
    return {
        "decision": "skip",
        "action": None,
        "causes": [],
        "comparison": "absent",
        "ask": "",
        "ns": 1000,
    }


def test_distinct_tasks_roles_and_changed_conditions():
    fixtures = list(pairs.tasks())
    assert len({first + more for _, first, _, more, _, _ in fixtures}) == 64
    for role in pairs.MENU:
        cases = [c for c in fixtures if c[0] == role]
        assert len(cases) == 32
        assert sum(bool(c[3]) for c in cases) == 10
        assert len({c[5] for c in cases if c[5]}) == 6
        assert all(c[2] != c[4] and c[3] for c in cases if c[5])
        assert sum(c[4] in pairs.TOPICS for c in cases) == 7
        assert set(pairs.MENU[role]) <= {c[4] for c in cases}


def test_mirrors_use_identical_inputs_in_reverse_orders_no_grade_leakage():
    calls = []

    def fake(arm):
        def lookup(request):
            actor, role, text = request
            calls.append((arm, actor, role, text))
            return {**blank(request), "ns": 1000 if arm == "baseline" else 3000}

        return lookup

    report = pairs.measure({arm: fake(arm) for arm in pairs.ARMS})
    expected = []
    for role, first, _, more, _, _ in pairs.tasks():
        if more:
            expected.append((role, first))
        expected.append((role, first + more))
    for arm in pairs.ARMS:
        assert Counter((r, t) for a, _, r, t in calls if a == arm) == Counter(
            expected * 2
        )
    cursor = 0
    for role, group in report.items():
        assert group["first"] == {"baseline": 32, "candidate": 32}
        assert group["synthetic_actors"] == 4
        starts = Counter()
        for row in group["details"]["baseline"]:
            for attempt in row["orders"]:
                width = 2 if row["kind"] else 1
                actor, first = attempt["actor"], attempt["first"]
                a = calls[cursor : cursor + width]
                b = calls[cursor + width : cursor + width * 2]
                cursor += width * 2
                assert all(c[0] == first and c[1:3] == (actor, role) for c in a)
                assert all(c[0] != first for c in b)
                assert [c[1:] for c in a] == [c[1:] for c in b]
                starts[actor, first] += 1
        assert len(starts) == 8 and set(starts.values()) == {8}
        for arm in pairs.ARMS:
            metrics = group[arm]
            assert metrics["tasks"] == metrics["skipped"] == 32
            assert metrics["independent"] == metrics["submitted"] == 0
            assert metrics["submitted_error_pct"] is None
            assert metrics["clarifications"]["missed"] == 7
        assert group["median_matched_delta_ms"] == 0.002
    assert cursor == len(calls)


def test_inconsistent_mirrors_fail_instead_of_inflating_counts():
    def inconsistent(request):
        return {
            **blank(request),
            "comparison": "equal" if request[0].endswith("1") else "absent",
        }

    with pytest.raises(ValueError, match="mirrored"):
        pairs.measure({"baseline": blank, "candidate": inconsistent})


@pytest.mark.parametrize("role", pairs.MENU)
def test_local_finder_called_and_empty_pool_cannot_answer(role):
    calls = []

    def observe(c, q, r):
        calls.append((q, r))
        assert c["_generation"] == 20 and c["actor"] == "synthetic"
        assert "_finder_model" not in c and "_suggestions" not in c
        return finder.search(c, q, r)

    q = "客户希望我们免费加一个合同外的功能。"
    actual = pairs.observe(observe, finder.CAUSES, "synthetic", role, q)
    assert actual["ns"] > 0 and pairs.grade(actual, role, "scope")
    assert not pairs.grade(actual, role, "reuse")
    no_cards = pairs.observe(observe, [], "synthetic", role, q)
    assert no_cards["decision"] == "skip" and no_cards["action"] is None
    assert calls == [(q, role)] * 2


def test_no_menu_match_ties_or_multiple_cards_seek_help():
    card = {"label": "经验", "action": "核实单位", "check": "问清口径"}
    view = {
        "cards": [card],
        "matched": ["经验"],
        "comparison": "absent",
        "question": "",
    }
    for options in (["核实", "问清"], ["经理", "客户"]):
        assert pairs.decide(view, options) == ("help", None)
    for changes in (
        {"cards": [card, card]},
        {"question": "是否入账？"},
        {"comparison": "ambiguous"},
        {"matched": ["其他"]},
    ):
        assert pairs.decide({**view, **changes}, ["核实"]) == ("help", None)


def test_topical_question_skip_and_incorrect_submission_are_distinct():
    role = "销售"
    pending = {
        **blank(None),
        "decision": "help",
        "ask": "当前是否已入账？",
        "comparison": "ambiguous",
    }
    submitted = {
        **blank(None),
        "decision": "submit",
        "action": pairs.MENU[role]["scope"],
        "causes": ["scope"],
    }
    rows = []
    for expected, result in (
        ("pending", pending),
        ("unit", pending),
        ("estimate", pending),
        ("scope", submitted),
        ("pending", submitted),
        ("different", {**blank(None), "comparison": "different"}),
    ):
        rows.append(
            {
                "after": result,
                "expected": expected,
                "role": role,
                "correct": pairs.grade(result, role, expected),
                "kind": "",
                "times_ns": [1000, 1000],
            }
        )
    stats = pairs.summarize(rows)
    assert stats["independent"] == stats["errors"] == stats["skipped"] == 1
    assert stats["help"] == 3 and stats["correct_deferrals"] == 2
    assert stats["submitted_error_pct"] == 50
    assert stats["clarifications"] == {
        "required": 3,
        "asked_when_required": 2,
        "on_topic": 1,
        "missed": 1,
        "on_topic_pct": 33.33,
        "unnecessary": 1,
    }


def test_reject_candidate_reused_as_baseline():
    with pytest.raises(ValueError, match="exported baseline"):
        pairs.rehearse(pairs.HERE)


@pytest.mark.skipif(
    not os.getenv("AF_BASE_PYTHONPATH"), reason="requires 889af2c export"
)
def test_exported_baseline_and_checkout():
    report = pairs.rehearse(os.environ["AF_BASE_PYTHONPATH"])
    assert report["real_participants"] == 0 and not report["production_approved"]
    assert report["human_time_s"] is report["human_outcomes"] is None
    assert report["loaded_search_sha256"]["baseline"] == pairs.BASE_CODE
    for group in report["groups"].values():
        for arm in pairs.ARMS:
            stats = group[arm]
            assert stats["submitted"] == stats["independent"] + stats["errors"]
            assert (
                stats["submitted"] + stats["skipped"] + stats["help"]
                == stats["tasks"]
                == 32
            )
            assert stats["actionable"] == 23
            assert stats["search_median_ms"] > 0
            assert sum(x["tasks"] for x in stats["changed_conditions"].values()) == 10
