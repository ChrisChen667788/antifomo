"""Synthetic clocks and locked records only; no external service or employee data."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from test_commercial_portfolio import Portfolio
from test_commercial_v5_assurance import sample
from test_commercial_v5_org import lab  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_promises import office  # noqa: F401

from app.services.commercial_portfolio_metrics import Measure, Protocol, paired
from app.services.commercial_portfolio_timing import (
    POLICY,
    participant_clocks,
    work_time,
)
from app.services.commercial_v5_assurance import OrganizationStudy, organization_roi

START = datetime(2026, 6, 1, tzinfo=UTC)
P1 = "a" * 64
P2 = "b" * 64
P3 = "c" * 64


def at(s):
    return (START + timedelta(seconds=s)).isoformat()


def run(person, a, b, stage="active"):
    return {
        "participant": person,
        "segments": [{"start": at(a), "end": at(b), "stage": stage}],
    }


def proto(**extra):
    return {
        "reference": "review",
        "metric": "work",
        "period": "June",
        "denominator": "all",
        "exclude": "none",
        "direction": "lower",
        "unit": "seconds",
        "min_tasks": 3,
        "population": "employee",
        "target": 90,
        "window_start": at(0),
        "window_end": at(2000),
        "planned_tasks": 3,
        "min_people": 3,
    } | extra


def person_clock(*items):
    return participant_clocks(
        {str(i): {"runs": {"native": run}} for i, run in enumerate(items)}
    )


def test_simultaneous_work_tie_is_stable_and_scoped_to_participant():
    duplicate = run(P1, 0, 60)
    duplicate["segments"].append(run(P1, 30, 60)["segments"][0])
    tasks = {
        "a": {"runs": {"native": duplicate}},
        "b": {"runs": {"native": run(P1, 30, 90)}},
        "c": {"runs": {"native": run(P2, 0, 60)}},
    }
    clocks, conflicts, audit = participant_clocks(tasks)
    assert not conflicts
    assert [work_time(clocks[key, "native"]) for key in tasks] == [45, 45, 60]
    assert audit["observed_us"] == 180_000_000
    assert audit["removed_us"] == 30_000_000
    assert audit["participants"] == 2 and audit["credited_seconds"] == 150
    assert participant_clocks(dict(reversed(tasks.items()))) == (
        clocks,
        conflicts,
        audit,
    )


def test_review_beats_active_and_wait_is_not_labor():
    clocks, conflicts, audit = person_clock(
        run(P1, 0, 70),
        run(P1, 10, 50, "review"),
        run(P1, 20, 40, "rework"),
        run(P1, 0, 100, "wait"),
    )
    assert not conflicts
    assert clocks["0", "native"]["active"] == 30
    assert clocks["1", "native"]["review"] == 20
    assert clocks["2", "native"]["rework"] == 20
    assert clocks["3", "native"]["wait"] == 30
    assert audit["credited_seconds"] == 70 and audit["removed_us"] == 60_000_000


def test_fragment_rounding_and_missing_ids_do_not_create_fake_savings():
    _, _, audit = person_clock(run(None, 0, 2.75), run(None, 0, 2.75))
    assert audit["unlinked_runs"] == 2 and audit["removed_us"] == 0
    assert audit["rounding_us"] == 1_500_000
    _, _, audit = person_clock(run(P1, 0, 1.4), run(P1, 0, 1.4), run(P1, 0, 1.4))
    assert audit["observed_us"] == 4_200_000 and audit["removed_us"] == 2_800_000
    assert audit["credited_seconds"] == 0 and audit["rounding_us"] == 1_400_000


def employee_book(org, ref, overlap=0):
    book = sample(org, ref, "sales")
    p = book.protocol
    p.update(proto(reference=ref), clock_policy=POLICY)
    for index, task in enumerate(p["tasks"].values()):
        person = (P1, P2, P3)[index]
        task["runs"]["native"].update(run(person, overlap, 50 + overlap))
        task["runs"]["local"].update(run(person, 300 + overlap, 320 + overlap))
    p["published"]["result"] = paired(p)
    return book


@pytest.mark.parametrize(
    "args",
    [
        {"window_end": None},
        {"window_start": at(2000)},
        {"planned_tasks": 2},
        {"min_people": 4},
    ],
)
def test_bad_protocol_boundaries(args):
    with pytest.raises(ValidationError):
        Protocol.model_validate(proto(**args))


def test_coverage_lower_and_upper_are_bounds_not_inferred_outcomes():
    p = employee_book(uuid4(), "a").protocol
    assert paired(p)["eligible_for_decision"]
    p["planned_tasks"] = 5
    p["tasks"]["a0"]["runs"]["local"]["outcome"] = "wrong"
    result = paired(p)
    sample_info = result["coverage"]
    assert sample_info["methods"]["local"] == {
        "observed": 3,
        "independent": 2,
        "unobserved": 2,
        "lower_rate": 0.4,
        "upper_rate": 0.8,
    }
    assert sample_info["missing_tasks"] == 2 and sample_info["weak_groups"] == 1
    assert (
        result["pairs"]["local"]["failures"] == 1
        and not result["eligible_for_decision"]
    )
    assert all(h not in json.dumps(result) for h in (P1, P2, P3))


def test_pseudonyms_limit_independent_sample_and_cross_method_conflicts_are_excluded():
    p = employee_book(uuid4(), "a").protocol
    for method in ("native", "local"):
        p["tasks"]["a1"]["runs"][method]["participant"] = P1
    result = paired(p)
    assert result["pairs"]["local"]["usable"] == 3
    assert result["coverage"]["issues"] == ["insufficient_strata"]
    assert not result["eligible_for_decision"]
    p["tasks"]["a2"]["runs"]["local"].update(run(P3, 40, 60))
    result = paired(p)
    assert result["pairs"]["local"]["exclusion_reasons"] == {"simultaneous_methods": 1}
    assert "simultaneous_methods" in result["coverage"]["issues"]


def test_missing_optional_memory_timing_does_not_block_local_comparison():
    p = employee_book(uuid4(), "a").protocol
    p["tasks"]["a1"]["runs"]["memory"] = dict(
        p["tasks"]["a1"]["runs"]["native"], **run(P2, 600, 700, "wait")
    )
    result = paired(p)
    assert result["eligible_for_decision"]
    assert result["pairs"]["memory"]["exclusion_reasons"] == {
        "missing_run": 2,
        "no_active_time": 1,
    }


def plan(org, offset=30):
    return OrganizationStudy(
        currency="SGD",
        rate_card="synthetic",
        hourly_minor={"sales": 3600},
        books=[employee_book(org, "a"), employee_book(org, "b", offset)],
    )


def test_cross_book_union_breakdown_and_amortization_are_reversible():
    org = uuid4()
    study = plan(org)
    original = study.model_dump_json()
    report = organization_roi(study, org)
    assert report["seconds_saved"] == 120
    assert report["organization_clock"]["removed_us"] == 60_000_000
    assert report["organization_clock"]["credited_seconds"] == 360
    assert report["role_breakdown"] == [
        {
            "role": "sales",
            "pairs": 6,
            "native_seconds": 240,
            "local_seconds": 120,
            "delta_seconds": 120,
            "hourly_minor": 3600,
            "value_minor": 120,
        }
    ]
    assert report["cash_roi"] is None and report["modelled_roi_percent"] == "0.00"
    assert not report["automatic_rollout"] and not report["external_reporting"]
    assert P1 not in json.dumps(report)
    scenario = {"category": "hardware", "period_months": 1, "life_months": 4}
    variant = OrganizationStudy(**{**study.model_dump(), "amortization": [scenario]})
    alt = organization_roi(variant, org)
    assert alt["booked_delta_minor"] == 120 and alt["incremental_cost_minor"] == 105
    assert (
        alt["modelled_roi_percent"] == "14.29"
        and alt["unamortized_roi_percent"] == "0.00"
    )
    assert study.model_dump_json() == original
    duplicate = OrganizationStudy(
        **{**study.model_dump(), "amortization": [scenario, scenario]}
    )
    with pytest.raises(ValueError, match="invalid_horizon"):
        organization_roi(duplicate, org)


def test_cross_book_concurrent_methods_do_not_yield_a_ratio():
    org = uuid4()
    with pytest.raises(ValueError, match="simultaneous_methods"):
        organization_roi(plan(org, 290), org)


def test_frozen_pseudonym_changes_rejected_even_with_same_aggregate():
    org = uuid4()
    study = plan(org)
    study.books[1].protocol["tasks"]["b0"]["runs"]["native"]["participant"] = "d" * 64
    with pytest.raises(ValueError, match="snapshot_drift"):
        organization_roi(study, org)


def test_employee_legacy_snapshot_stays_readable_but_cannot_claim_organization_roi():
    org = uuid4()
    study = plan(org)
    p = study.books[0].protocol
    for k in [
        "clock_policy",
        "min_people",
        "window_end",
        "window_start",
        "planned_tasks",
    ]:
        p.pop(k)
    for t in p["tasks"].values():
        for r in t["runs"].values():
            r.pop("participant")
    p["published"]["result"] = paired(p)
    assert "timing" not in p["published"]["result"]
    with pytest.raises(ValueError, match="unverified_employee_sample"):
        organization_roi(study, org)


def test_api_locks_sample_window_and_pseudonyms(lab):  # noqa: F811
    h = Portfolio(lab)
    h.send("protocol", status=422, **proto(min_people=None))
    h.send("protocol", **proto())
    h.send("approve_metric", "editor", reference="review", evidence="test")
    fields = {
        "reference": "review",
        "participant": P1,
        "task": "0" * 64,
        "role": "sales",
        "difficulty": "basic",
        "method": "native",
        "configuration": "lab",
        "entry": "new",
        "population": "employee",
        "outcome": "independent",
        "origin": "manual",
        "start": at(10),
        "end": at(40),
        "stage": "active",
        "evidence": "test",
        "rating": 4,
    }
    with pytest.raises(ValidationError):
        Measure.model_validate({**fields, "participant": "John"})
    h.send("measure", status=422, **{**fields, "participant": None})
    h.send("measure", status=409, **{**fields, "start": at(-1)})
    h.send("measure", status=409, **{**fields, "end": at(2001)})
    h.send("measure", **fields)
    h.send(
        "measure",
        status=409,
        **{**fields, "start": at(40), "end": at(50), "participant": P2},
    )
    for n in "12":
        h.send("measure", **{**fields, "task": n * 64})
    h.send("measure", status=409, **{**fields, "task": "3" * 64})
    result = h.latest["metrics"]["protocols"]["review"]["result"]
    assert result["timing"]["credited_seconds"] == 30
    assert result["coverage"]["methods"]["local"]["unobserved"] == 3
    assert P1 not in json.dumps(h.latest)


def test_import_rechecks_window_and_person_format():
    org = uuid4()
    study = plan(org)
    p = study.books[0].protocol
    p["tasks"]["a0"]["runs"]["native"].update(run(P1, -1, 10))
    p["published"]["result"] = paired(p)
    with pytest.raises(ValueError, match="out_of_period"):
        organization_roi(study, org)
    p["tasks"]["a0"]["runs"]["native"].update(run("not-a-token", 1, 10))
    with pytest.raises(ValueError, match="invalid_participant"):
        organization_roi(study, org)


def test_nonpositive_and_negative_savings_not_hidden():
    org = uuid4()
    study = plan(org)
    for i, book in enumerate(study.books):
        p = book.protocol
        for item in p["costs"].values():
            item["split"].update(native=15, local=15)
        for task in p["tasks"].values():
            r = task["runs"]["local"]
            r.update(run(r["participant"], 500 + i * 120, 590 + i * 120))
        p["published"]["result"] = paired(p)
    report = organization_roi(study, org)
    assert report["time_value_minor"] < 0
    assert (
        report["modelled_roi_percent"] is None
        and report["ratio_status"] == "nonpositive_increment"
    )
    assert report["cash_roi"] is None


def test_many_tabs_match_an_independent_discrete_clock():
    # Independent reference: set union at 1s precision. All spans align to
    # 60s and at most four same-person tasks tie, so no rounding is needed.
    from random import Random

    rng = Random(321)
    tasks = {}
    expected = set()
    for i in range(12):
        person = (P1, P2, P3)[i // 4]
        spans = []
        for _ in range(100):
            start = 60 * rng.randrange(600)
            end = start + 60 * rng.randrange(1, 9)
            stage = rng.choice(["active", "review", "rework", "wait", "background"])
            if stage not in {"background", "wait"}:
                expected.update((person, second) for second in range(start, end))
            spans.append({"stage": stage, "start": at(start), "end": at(end)})
        tasks[str(i)] = {"runs": {"local": {"participant": person, "segments": spans}}}
    clocks, conflicts, audit = participant_clocks(tasks)
    assert not conflicts
    assert audit["rounding_us"] == 0
    assert audit["credited_seconds"] == len(expected)
    assert sum(work_time(clock) for clock in clocks.values()) == len(expected)
