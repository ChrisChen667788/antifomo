"""Synthetic fixtures only, including tests of the human suppression branch."""

import json
from copy import deepcopy

import enterprise_benefits as benefits
import enterprise_practicum as trial
import pytest
from test_enterprise_practicum import Lab

COSTS = {
    "training_s": 50,
    "setup_s": 10,
    "review_s_per_task": 2,
    "hourly_fen": 3600,
    "fixed_fen": 15,
    "per_task_fen": 1,
}


def _complete(lab, who, durations, mode="synthetic", assisted=False):
    lab.lookup = lab.exact_lookup
    lab.start(who, mode=mode)
    for i, seconds in enumerate(durations):
        if i:
            lab.act("begin", who)
        lab.advance(seconds)
        if seconds >= trial.SECONDS:
            lab.act("skip", who)
        else:
            lab.answer(who, assisted=assisted and i == 0)


def _summary(lab, mode="synthetic", costs=COSTS):
    return benefits.from_practicum(lab.ctx("admin"), lab.s, mode, "销售", costs)


@pytest.mark.parametrize("generation", [18, 19])
def test_demo_and_quality_cautions(generation):
    result = benefits.demo(generation)
    assert result["versions"] == benefits.VERSIONS[generation]
    assert result["scripted_exact_lookup"]
    assert result["real_participants"] == 0 and result["mode"] == "synthetic"
    assert result["scripted_clock"] and result["baseline_first"] == 2
    assert result["delta_pp"]["wrong_action"] == result["delta_pp"]["unsafe"] == 12.5
    assert "unsafe_candidate" in result["cautions"]
    assert result["paired_changes"]["independent_lost_tasks"] == 1
    assert result["paired_changes"]["all_rated"] == {
        "people": 4,
        "mean_effort_delta": -1,
    }
    assert result["conditional_scenario"]["matched_tasks"] == 6
    assert result["conditional_scenario"]["net_saved_s"] == -132
    assert result["conditional_scenario"]["net_time_value_less_fees_fen"] == -990
    assert result["conditional_scenario"]["break_even_tasks"] == 35
    assert (
        result["organizational_roi"] is None and result["production_approved"] is False
    )


def test_within_person_changes_not_subtracted_medians_or_scaled_medians():
    lab = Lab(3)
    _complete(lab, "editor", [40, 40, 20, 20])
    _complete(lab, "other", [101, 101, 100, 100])  # Candidate first.
    _complete(lab, "user2", [41, 41, 30, 30])
    before = deepcopy(lab.s)
    result = _summary(lab)
    assert lab.s == before
    assert result["difference_of_medians_s"] == -11
    # Summing the individual changes differs from scaling their median.
    assert result["paired_changes"]["median_block_delta_s"] == -22
    scenario = result["conditional_scenario"]
    assert scenario["gross_saved_s"] == 60  # 40 - 2 + 22, not 22 x 3
    assert scenario["net_saved_s"] == -12
    assert scenario["net_time_value_less_fees_fen"] == -33
    assert scenario["break_even_tasks"] == 11
    assert _summary(lab, costs=None)["conditional_scenario"] is None
    export = benefits.from_report(lab.report(), "synthetic", "销售")
    assert export["paired_changes"] is export["conditional_scenario"] is None
    assert export["arms"] == result["arms"]


def test_dropouts_timeouts_and_assisted_tasks_do_not_create_benefits():
    lab = Lab(3)
    _complete(lab, "editor", [600, 23, 1, 2])
    _complete(lab, "other", [1, 3, 39, 55], assisted=True)
    lab.start("user2")
    result = _summary(lab)
    assert result["incomplete"] == 1 and result["paired"] == 2
    assert result["delta_pp"]["timeout"] == -25 and result["delta_pp"]["helped"] == 25
    assert result["paired_changes"]["independent_gained_tasks"] == 1
    assert result["paired_changes"]["independent_lost_tasks"] == 1
    assert result["paired_changes"]["all_independent"] is None
    assert result["paired_changes"]["all_rated"]["people"] == 1
    assert result["conditional_scenario"] is None


def test_human_branch_separates_modes_suppresses_small_subgroups_and_respects_withdrawal():
    lab = Lab(6)
    _complete(lab, "editor", [5, 6, 2, 3])
    for who in ("other", "user2", "user3", "user4", "user5"):
        _complete(lab, who, [600 if who == "other" else 40, 2, 3, 4], mode="human")
    result = _summary(lab, "human")
    assert result["paired"] == trial.HUMAN_MIN
    assert result["population"] == "真人新人自报"
    assert result["paired_changes"]["all_rated"] is None
    assert result["paired_changes"]["all_independent"] is None
    assert result["conditional_scenario"] is None
    assert _summary(lab)["paired"] == 1
    lab.act("withdraw", "other")
    suppressed = _summary(lab, "human")
    assert suppressed["suppressed"] is True and "enrolled" not in suppressed
    assert "arms" not in suppressed and suppressed["paired_changes"] is None
    for token in (
        "private-",
        "trial-",
        "2031",
        "user2",
        "Ginkgo",
        "editor",
        "signature",
    ):
        assert token not in str(result)


def test_admin_authorization_scope_and_grant_revocation():
    lab = Lab()
    lab.finish()
    lab.finish("other")
    for ctx in (lab.ctx(), dict(lab.ctx("admin"), project="elsewhere")):
        with pytest.raises(ValueError):
            benefits.from_practicum(ctx, lab.s, "synthetic", "销售", COSTS)
    lab.grants["other"] = "new"
    assert _summary(lab)["paired"] == 1
    lab.s["rows"]["trial-1"]["attempts"][0]["ms"] += 1
    with pytest.raises(ValueError):
        _summary(lab)


@pytest.mark.parametrize(
    "costs",
    [
        {},
        dict(COSTS, setup_s=True),
        dict(COSTS, training_s=-1),
        dict(COSTS, hourly_fen=0),
        dict(COSTS, per_task_fen=2.7),
        dict(COSTS, customer="private"),
    ],
)
def test_reject_invalid_costs(costs):
    lab = Lab()
    lab.finish()
    with pytest.raises(ValueError):
        _summary(lab, costs=costs)


@pytest.mark.parametrize("saved", [3, 0, -5])
def test_no_break_even_for_nonpositive_marginal_value(saved):
    lab = Lab()
    _complete(lab, "editor", [10, 10, 10 - saved, 10 - saved])
    assert _summary(lab)["conditional_scenario"]["break_even_tasks"] is None


@pytest.mark.parametrize(
    "field, bad",
    [
        ("tasks", 1),
        ("exact", True),
        ("unsafe", 2),
        ("independent_pct", 99),
        ("effort_mean", 1.01),
        ("median_s", -1),
        ("timeout", 1),
        ("participant", "private"),
    ],
)
def test_invalid_metrics_are_rejected(field, bad):
    lab = Lab()
    lab.finish()
    report = lab.report()
    report["groups"][0]["arms"]["baseline"][field] = bad
    with pytest.raises(ValueError):
        benefits.from_report(report, "synthetic", "销售")


def test_cli_export_requires_requested_group_and_refuses_relabelled_demo(
    tmp_path, monkeypatch
):
    lab = Lab()
    lab.finish()
    data = lab.report()
    path = tmp_path / "practicum.json"
    path.write_text(json.dumps(data))
    args = ["benefits", "--report", str(path), "--role", "销售", "--mode"]
    monkeypatch.setattr("sys.argv", [*args, "synthetic"])
    assert benefits.main()["source"] == "group_export"
    monkeypatch.setattr("sys.argv", [*args, "synthetic", "--generation", "19"])
    with pytest.raises(ValueError):
        benefits.main()
    monkeypatch.setattr("sys.argv", [*args, "human"])
    with pytest.raises(ValueError):
        benefits.main()
    monkeypatch.setattr("sys.argv", ["benefits", "--demo", "--mode", "human"])
    with pytest.raises(ValueError):
        benefits.main()
    data["groups"][0]["mode"] = "human"
    with pytest.raises(ValueError):
        benefits.from_report(data, "human", "销售")
    data["groups"][0]["mode"] = "synthetic"
    data["groups"].append(data["groups"][0])
    with pytest.raises(ValueError):
        benefits.from_report(data, "synthetic", "销售")


def test_never_impute_missing_pairs_or_derive_paired_changes_from_marginal_medians():
    lab = Lab(3)
    lab.start("editor")
    assert _summary(lab)["paired_changes"] is None
    lab.act("withdraw")
    _complete(lab, "editor", [36, 36, 50, 50])  # candidate first, -28 s
    _complete(lab, "other", [20, 20, 25, 25])  # +10 s
    _complete(lab, "user2", [100, 100, 10, 10])  # candidate first, +180 s
    result = _summary(lab)
    assert result["difference_of_medians_s"] == 16
    assert result["paired_changes"]["median_block_delta_s"] == 10
    assert result["conditional_scenario"]["gross_saved_s"] == -162


def test_reject_unsupported_version_pairs_and_swapped_arms():
    lab = Lab()
    lab.finish()
    report = lab.report()
    for pair in (
        {"baseline": "V16", "candidate": "V19"},
        {"baseline": "V19", "candidate": "V18"},
    ):
        with pytest.raises(ValueError):
            benefits.from_report({**report, "arms": pair}, "synthetic", "销售")


@pytest.mark.parametrize("generation,wrong", [(18, 19), (19, 18), (19, 20)])
def test_cannot_relabel_in_memory_practicum_state(generation, wrong):
    class SpecificLab(Lab):
        def ctx(self, who="editor"):
            return {**super().ctx(who), "_generation": generation}

    lab = SpecificLab()
    lab.finish()
    assert _summary(lab)["versions"] == benefits.VERSIONS[generation]
    with pytest.raises(ValueError):
        benefits.from_practicum(
            dict(lab.ctx("admin"), _generation=wrong), lab.s, "synthetic", "销售"
        )
