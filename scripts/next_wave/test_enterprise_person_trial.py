"""Entirely fabricated rows, including inputs to minimum-cohort privacy checks."""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import enterprise_person_trial as pilot
import enterprise_practicum as trial
import pytest

A, B = trial.ARMS


def evaluate(data):
    return pilot.evaluate(data, "synthetic", "销售")


def test_scripted_example_counts_errors_once_and_keeps_failed_assignments():
    data = pilot.example()
    original = deepcopy(data)
    out = evaluate(data)
    assert data == original
    assert out["real_participants"] == 0 and not out["production_approved"]
    assert not out["human_outcome_verified"]
    assert out["enrolled"] == 16 and out["paired"] == 12
    assert out["withdrawn"] == out["seen_before"] == out["invalid_people"] == 1
    assert out["incomplete"] == out["missing_assignments"] == 1
    assert all(p["id"] not in json.dumps(out) for p in data["people"])
    pair = out["paired_changes"]
    assert pair[A]["tasks"] == pair[B]["tasks"] == 24
    assert pair[A]["submitted"] == 22 and pair[A]["skipped"] == 2
    assert pair[A]["timeout"] == 1 and pair[A]["unsafe"] == 1
    assert pair[A]["errors"] == pair[A]["wrong_cause"] == pair[A]["wrong_action"] == 2
    assert pair[A]["submitted_error_pct"] == 9.09
    assert pair[B]["helped"] == pair[B]["recovered"] == 1
    assert pair[A]["independent"] == 20 and pair[B]["independent"] == 21
    assert pair["independent_delta_pp"] == 4.17
    assert pair["independent_gained_tasks"] == 4
    assert pair["independent_lost_tasks"] == 3
    assert "exact_card" not in pair[A]


def test_counterbalancing_and_exposure_are_not_version_deltas():
    out = evaluate(pilot.example())
    assert out["orders"] == {
        "baseline_first": 6,
        "candidate_first": 6,
        "both_orders": True,
        "balanced": True,
    }
    assert out["paired_changes"]["median_block_delta_s"] == -6
    assert out["by_order"]["baseline_first"]["median_block_delta_s"] == -6
    assert out["by_order"]["candidate_first"]["median_block_delta_s"] == 18
    assert out["all_independent"] == {"people": 5, "median_block_delta_s": 18}
    assert out["practice"]["independent_delta_pp"] == 12.5
    assert out["practice"]["first"]["tasks"] == 24
    easy, hard = out["by_difficulty"]
    assert [easy["difficulty"], hard["difficulty"]] == ["easy", "hard"]
    assert easy[A]["tasks"] == hard[B]["tasks"] == 12
    assert easy["independent_delta_pp"] == -16.67
    assert hard["independent_delta_pp"] == 25


def test_no_submit_no_error_rate_or_effort_and_missing_order_flagged():
    data = pilot.example()
    data["people"] = data["people"][:1]
    for t in data["people"][0]["attempts"]:
        for key in pilot.SCORES:
            del t[key]
        t["outcome"] = "skip"
    out = evaluate(data)
    assert out["by_order"] is None and "missing_order" in out["cautions"]
    assert out["all_independent"] is None
    for arm in trial.ARMS:
        stats = out["paired_changes"][arm]
        assert stats["submitted_error_pct"] is stats["effort_mean"] is None
        assert stats["independent_pct"] == 0 and stats["independent_median_s"] is None


def test_repeated_alias_and_withdrawal_remove_all_copies_even_if_reordered():
    data = pilot.example()
    rows = data["people"]
    rows.extend(
        [
            deepcopy(rows[0]),
            deepcopy(rows[0]),
            dict(rows[1], authorized=False, attempts=[]),
        ]
    )
    out = evaluate(data)
    assert out["enrolled"] == 16 and out["duplicate_people"] == 1
    assert out["withdrawn"] == 2 and out["invalid_people"] == 2
    assert out["paired"] == 10
    rows.reverse()
    assert out == evaluate(data)


@pytest.mark.parametrize(
    "changes",
    [
        {"arm": B},
        {"task": 2},
        {"ms": -1},
        {"ms": 0},
        {"ms": 600001},
        {"ms": 600000},
        {"unsafe": True},
        {"effort": 0},
        {"outcome": "timeout"},
        {"outcome": "skip"},
    ],
)
def test_invalid_person_not_a_valid_pair_or_a_dropout(changes):
    data = pilot.example()
    data["people"][0]["attempts"][0].update(changes)
    out = evaluate(data)
    assert out["invalid_people"] == 2 and out["incomplete"] == 1
    assert out["paired"] == 11


def test_empty_or_incomplete_group_is_not_a_zero_efficiency_result():
    data = pilot.example()
    data["people"] = [dict(data["people"][0], attempts=[])]
    out = evaluate(data)
    assert out["paired"] == 0 and out["missing_assignments"] == 4
    assert out["suppressed"] and "paired_changes" not in out


@pytest.mark.parametrize(
    "key,value",
    [
        ("note", "do-not-log"),
        ("task", True),
        ("ms", 42.5),
        ("wrong_cause", 0),
        ("helped", "false"),
        ("arm", "do-not-log"),
        ("outcome", "do-not-log"),
        ("effort", [1]),
        ("exact", None),
    ],
)
def test_no_free_text_or_answer_records_or_implicit_casts(key, value):
    data = pilot.example()
    data["people"][0]["attempts"][0][key] = value
    with pytest.raises(ValueError):
        evaluate(data)


@pytest.mark.parametrize(
    "change",
    [
        {"role": "交付"},
        {"role": "do-not-log"},
        {"mode": "human"},
        {"versions": trial.VERSIONS[19]},
        {"difficulty": ["easy", "unknown"]},
        {"account": "do-not-log"},
        {"schema": "af.practicum.1"},
    ],
)
def test_require_preselected_cohort_and_strict_protocol(change):
    with pytest.raises(ValueError):
        evaluate(dict(pilot.example(), **change))


def test_reject_attempts_supplied_under_withdrawn_alias():
    data = pilot.example()
    data["people"][0]["authorized"] = False
    with pytest.raises(ValueError):
        evaluate(data)


def test_bad_alias_and_mixed_mode_rejected_even_for_excluded_rows():
    data = pilot.example()
    for ident in ("do-not-log", "S0000", "S12345", "P0001", "S１２３４"):
        data["people"][-1]["id"] = ident
        with pytest.raises(ValueError):
            evaluate(data)


def test_fabricated_privacy_boundary_small_group_and_complement_hidden():
    # Local branch coverage only. No human export is read or generated.
    data = pilot.example()
    data["mode"] = "human"
    for row in data["people"]:
        row["id"] = "P" + row["id"][1:]
    for size in (4, 5, 9, 10):
        observed = dict(data, people=data["people"][:size])
        out = pilot.evaluate(observed, "human", "销售")
        assert out["real_participants"] is None and not out["human_outcome_verified"]
        if size < 5:
            assert out["suppressed"] and "enrolled" not in out and "paired" not in out
            assert "paired_changes" not in out
        else:
            assert out["paired"] == size and not out["suppressed"]
            assert (out["by_order"] is None) == (size < 10)
            assert (out["practice"] is None) == (size < 10)
            assert out["all_independent"] is None


def test_existing_group_export_parity_and_explicit_unknowns():
    data = pilot.example()
    _, complete = pilot._collect(data["people"])
    group = trial._group("synthetic", "销售", complete, 20)
    report = {
        "schema": "af.practicum.2",
        "arms": trial.VERSIONS[20],
        "human_min": trial.HUMAN_MIN,
        "limit_s": trial.SECONDS,
        "groups": [group],
        "notice": "合成情境，真人身份与新人经历为自报。仅供内部试用，不代表生产验收。",
    }
    out = evaluate(report)
    pair = evaluate(data)["paired_changes"]
    assert out["source"] == "group_export"
    assert out["practice"] is out["by_order"] is out["by_difficulty"] is None
    assert out["invalid_people"] is None
    assert out["paired_changes"]["median_block_delta_s"] == pair["median_block_delta_s"]
    assert out["submitted_error_pct"][A] == pair[A]["submitted_error_pct"]
    assert out["errors"][B] == pair[B]["errors"]
    group["paired_changes"]["errors"][A] = 0
    with pytest.raises(ValueError):
        evaluate(report)


def test_cli_round_trip_and_opaque_rejection(tmp_path):
    def invoke(*options):
        return subprocess.run(
            [sys.executable, "-B", str(Path(pilot.__file__)), *options],
            text=True,
            capture_output=True,
            check=False,
        )

    sample = invoke("--example")
    assert sample.returncode == 0 and json.loads(sample.stdout) == pilot.example()
    path = tmp_path / "sample.json"
    path.write_text(sample.stdout, encoding="utf-8")
    args = ("--report", str(path), "--mode", "synthetic", "--role", "销售")
    imported = invoke(*args)
    assert imported.returncode == 0 and imported.stdout == invoke("--demo").stdout
    for extra in ('"note":"do-not-log"', '"mode":"synthetic"', '"extra":NaN'):
        path.write_text("{" + extra + "," + sample.stdout[1:], encoding="utf-8")
        error = invoke(*args)
        assert error.returncode == 2 and not error.stderr
        assert json.loads(error.stdout) == {"error": "invalid_or_out_of_scope"}
    assert list(tmp_path.iterdir()) == [path]
