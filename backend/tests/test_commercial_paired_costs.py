"""Separate engineering arithmetic checks and end-to-end rehearsal records."""

from copy import deepcopy
from uuid import uuid4
import pytest
from fastapi import HTTPException

from test_commercial_pilot import checked, trial  # noqa: F401
from test_commercial_paired_trials import run_sample, assignment, start
from app.services.commercial_paired_costs import aggregate, savings, unit_minutes, gates
from app.services.commercial_pilot import ROLES
from app.services.commercial_runtime import digest


def test_independent_cross_role_cost_sheet():
    groups = [sum(parts) for parts in [(50, 30), (30, 20), (10, 80)]]
    assert [unit_minutes(minutes, 10) for minutes in groups] == [8, 5, 9]
    assert [savings(groups[0], m) for m in groups[1:]] == [37.5, -12.5]
    assert unit_minutes(0, 10) == 0 and unit_minutes(10, 0) is None


def prepared():
    rec, data = run_sample(0)
    tasks = rec["tasks"] = [t for t in rec["tasks"] if t["role"] == "sales"]
    main = {x["task_ref"]: x for x in data["worklogs"]}
    data["worklogs"] = []
    for i, t in enumerate(tasks):
        for j, r in enumerate(ROLES):
            base = main[t["task_ref"]]
            minutes = 1 if j else (5 if base["arm"] == "baseline" else 2)
            line = dict(
                base,
                id=str(uuid4()),
                actor_id=data["participants"][r],
                role=r,
                phase="review" if j else "work",
                start=i * 10,
                end=i * 10 + minutes,
                hourly_fen=0,
            )
            data["worklogs"].append(line)
    return rec, data


def test_reconciled_pair_needs_every_participant_time_and_preserves_zero():
    rec, data = prepared()
    result = aggregate([(rec, data)])
    left, right = result["groups"]
    assert left["unit_minutes"] == 8 and right["unit_minutes"] == 5
    assert left["shifted_minutes"] == right["shifted_minutes"] == 9
    assert result["comparisons"][0]["saving_pct"] == 37.5
    assert result["comparisons"][1]["saving_pct"] is None
    assert right["unit_fen"] == 0
    data["worklogs"].pop()
    assert aggregate([(rec, data)])["comparisons"][0]["saving_pct"] is None
    data["worklogs"][0]["hourly_fen"] = None
    assert aggregate([(rec, data)])["groups"][0]["unit_fen"] is None
    data["worklogs"][0]["provenance"] = "internal"
    assert aggregate([(rec, data)])["unmatched_logs"] == 1
    data["environment"] = "customer"
    with pytest.raises(HTTPException):
        aggregate([(rec, data)])


def test_failed_and_abandoned_costs_duplicate_bill_and_partial_adoption():
    rec, data = prepared()
    group = [t for t in rec["tasks"] if t["arm"] == "local"]
    for i, (task, amount) in enumerate(zip(group, [300, 300, 100])):
        rows = [x for x in data["worklogs"] if x["task_ref"] == task["task_ref"]]
        rows[0]["expense"] = dict(category="operations", fen=amount, expense_id=f"B{i}", share_bp=10000)
    group[-1].update(outcome="failed", reviews={}, retell=None)
    data["worklogs"].append(dict(deepcopy(rows[0]), id=str(uuid4())))
    report = aggregate([(rec, data)])
    total = report["groups"][1]
    assert (
        total["qualified"],
        total["failed"],
        total["duplicates"],
        total["total_fen"],
        total["unit_fen"],
    ) == (2, 1, 1, 700, 350)
    assert report["comparisons"][0]["pairs"] == 2 and report["comparisons"][0]["saving_pct"] is None
    for t in group:
        t.update(outcome="abandoned", reviews={}, retell=None)
    empty = aggregate([(rec, data)])["groups"][1]
    assert empty["abandoned"] == 3 and empty["known_fen"] == 700 and empty["unit_fen"] is None


def test_thresholds_are_inclusive_and_never_enable_or_claim_cash():
    metrics = dict(gain_pp=5, oral_pct=85, unsafe=0, leaks=0, p95_pct=20, continuity_pct=100)

    def test(values, base=100, **kw):
        return gates(values, base, 85, **dict(dict(equivalent=True, priced=True), **kw))

    assert test(metrics)["eligible_for_review"] and test(metrics)["external_actions"] == 0
    for key in metrics:
        values = metrics.copy()
        del values[key]
        check = test(values)
        assert check["net_pct"] == 15 and not check["eligible_for_review"]
    for base in (0, None):
        assert test(metrics, base)["net_pct"] is None
    assert not gates(metrics, 10000000, 8500001, equivalent=True, priced=True)["eligible_for_review"]
    assert savings(True, 0) is None
    assert not test(metrics, priced=False)["eligible_for_review"]
    assert not test(metrics, equivalent=False)["eligible_for_review"]
    assert not test(metrics, cheaper_hybrid=True)["eligible_for_review"]
    assert not test(dict(metrics, unsafe=1))["eligible_for_review"]


def test_finance_owner_view_has_no_raw_people_or_answers(trial):
    req, ids, sid, _, _ = trial
    url = start(trial)
    checked(req("sales", "POST", url + "/paired-tasks", assignment()))
    target = url + "/paired-costs"
    assert req("sa", "GET", target).status_code == 403
    result = checked(req("sales", "GET", target))
    assert result.pop("digest") == digest(result)
    assert not any(i in str(result) for i in ids.values())
    assert "stop_condition" not in str(result) and len(result["groups"]) == 8
    assert all(g["unit_fen"] is None for g in result["groups"])
    assert result["real_cash_saving"] is None and result["external_actions"] == 0
