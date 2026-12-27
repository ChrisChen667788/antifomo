import json
import sys
from uuid import uuid4

import pytest
from onboard import BANK, execute, main


def assignment(task, mode="independent"):
    return {"task": task, "role": BANK[task][0], "mode": mode}


def submission(task, answers=None):
    form = execute("practice", assignment(task))
    return {
        "role": form["role"],
        "task": task,
        "paper": form["paper"],
        "answers": answers
        if answers is not None
        else sorted(i + 1 for i in BANK[task][4]),
        "seconds": 60,
    }


def timestamp(n):
    return f"2026-12-01T12:{n:02d}:00Z"


def attempt(task, n, answers=None, actor="u1"):
    return {**submission(task, answers), "actor": actor, "at": timestamp(n)}


@pytest.mark.parametrize("role", ["销售", "售前", "交付", "服务"])
def test_five_day_plan_stays_in_role(role):
    path = execute("plan", {"role": role})
    assert [d["day"] for d in path["days"]] == list(range(1, 6))
    assert all(BANK[d["task"]][0] == role for d in path["days"])


@pytest.mark.parametrize("task", list(BANK))
def test_no_demo_material_or_answers_in_independent_sheet(task):
    demo = execute("practice", assignment(task, "demo"))
    assert "handoff" in demo and "paper" not in demo
    sheet = execute("practice", assignment(task))
    assert set(sheet) == {
        "mode",
        "role",
        "task",
        "prompt",
        "choices",
        "form_version",
        "selection",
        "paper",
    }
    assert demo["walkthrough"] not in str(sheet) and "standard" not in sheet
    right = execute("grade", submission(task))
    assert right["passed"] and set(right) == {
        "passed",
        "errors",
        "dimension_scores",
        "standard",
        "synthetic_task",
    }
    assert not execute("grade", submission(task, []))["passed"]


@pytest.mark.parametrize(
    ("task", "answers", "errors"),
    [
        ("s1", [1, 2], {"missed_lead": 1, "false_positive": 1}),
        ("p1", [1, 3, 4], {"missing_mandatory": 1, "incorrect_commitment": 2}),
        ("m2", [1, 2, 3], {"missed_clarification": 1, "unsupported_commitment": 1}),
        ("d2", [1, 4], {"missing_return": 1, "wrong_route": 1}),
        ("c1", [1, 3, 5], {"handoff_gap": 1, "handoff_error": 1}),
    ],
)
def test_blind_grading_by_dimension(task, answers, errors):
    result = execute("grade", submission(task, answers))
    assert result["errors"] == errors and not result["passed"]


@pytest.mark.parametrize(
    "patch",
    [
        {"answers": [0]},
        {"answers": [6]},
        {"answers": [True]},
        {"answers": [1, 1]},
        {"task": "p2"},
        {"role": "服务"},
        {"paper": "0" * 64},
        {"mode": "demo"},
        {"seconds": 0},
    ],
)
def test_invalid_sheet_and_stale_paper_rejected(patch):
    with pytest.raises(ValueError):
        execute("grade", {**submission("p1"), **patch})


def test_cli_does_not_echo_input_or_candidate_codes(tmp_path, monkeypatch):
    path = tmp_path / "sample.json"
    data = submission("d1")
    path.write_text(json.dumps(data))
    monkeypatch.setattr(sys, "argv", ["onboard", "grade", str(path)])
    report = main()
    assert data["paper"] not in str(report) and "answers" not in report


def progress(rows, feedback=None):
    return execute(
        "progress",
        {"origin": "simulated", "attempts": rows, "feedback": feedback or []},
    )


def note(source_at, given_at, issue="missing_return"):
    return {
        "actor": "u1",
        "mentor": "u2",
        "source_at": timestamp(source_at),
        "given_at": timestamp(given_at),
        "issue": issue,
    }


def test_learning_uses_per_actor_matched_retests_and_untouched_new_projects():
    first = attempt("d1", 1, [])
    repeat = {**attempt("d1", 4), "seconds": 20}
    other = attempt("d2", 5)
    report = progress([other, repeat, first], [note(1, 2)])
    assert report["origin"] == "simulated"
    exposure, again = report["curves"]
    assert exposure["attempts"] == 2 and exposure["paired_people"] == 1
    assert exposure["paired_start"]["pass_rate"] == 0
    assert exposure["paired_end"]["pass_rate"] == 1
    assert again["attempts"] == 1 and again["paired_end"] is None
    pair = report["matched_retests"][0]
    assert (
        pair["first"]["median_seconds"] == 60
        and pair["last_repeat"]["median_seconds"] == 20
    )
    assert report["transfer_after_feedback"] == {"corrected": 1}
    assert "u1" not in str(report) and timestamp(1) not in str(report)


def test_no_transfer_credit_for_prior_exposure_or_repeated_failure():
    rows = [attempt("d1", 1, []), attempt("d2", 2), attempt("d2", 4)]
    assert progress(rows, [note(1, 3)])["transfer_after_feedback"] == {"pending": 1}
    rows = [attempt("d1", 1, []), attempt("d1", 2, []), attempt("d2", 5, [])]
    assert progress(rows, [note(1, 3), note(2, 4)])["transfer_after_feedback"] == {
        "repeated": 1
    }


@pytest.mark.parametrize(
    "feedback",
    [note(1, 1), note(1, 3, "wrong_route"), {**note(1, 3), "mentor": "u1"}, note(0, 2)],
)
def test_mentor_feedback_requires_real_prior_error(feedback):
    with pytest.raises(ValueError):
        progress([attempt("d1", 1, [])], [feedback])


def group(n):
    actors = [str(uuid4()) for _ in range(n)]
    return {
        "authorized": True,
        "at": timestamp(52),
        "origin": "simulated",
        "attempts": [attempt("p1", 1, actor=actor) for actor in actors],
        "consents": [
            {
                "actor": actor,
                "role": "售前",
                "allow_summary": True,
                "expires_at": timestamp(55),
            }
            for actor in actors
        ],
    }


def test_anonymous_summary_per_person_permitted_roles_only():
    data = group(5)
    small = group(3)
    for a in small["attempts"]:
        a.update(submission("c1"))
    for c in small["consents"]:
        c["role"] = "服务"
    for field in ["attempts", "consents"]:
        data[field].extend(small[field])
    result = execute("export", data)
    assert result["cohorts"] == [
        {"role": "售前", "participants": 5, "pass_rate": 1.0, "median_seconds": 60}
    ]
    raw = json.dumps(result, ensure_ascii=False)
    for value in (
        "服务",
        "answers",
        "task",
        "errors",
        "paper",
        "at",
        *[a["actor"] for a in data["attempts"]],
    ):
        assert ('"' + value + '"') not in raw


@pytest.mark.parametrize(
    "patch", [{"allow_summary": False}, {"expires_at": timestamp(52)}, {"role": "服务"}]
)
def test_deny_expired_or_missing_permission_even_after_repeated_attempts(patch):
    data = group(5)
    data["consents"][0].update(patch)
    data["attempts"].extend(
        {**data["attempts"][1], "at": timestamp(i)} for i in range(2, 17)
    )
    assert not execute("export", data)["cohorts"]
    with pytest.raises(ValueError):
        execute("export", {**data, "authorized": False})


def test_duplicate_or_mixed_role_attempts_rejected():
    a = attempt("s1", 1)
    for b in [a, attempt("d1", 2)]:
        with pytest.raises(ValueError):
            progress([a, b])


def test_all_384_selection_patterns_respect_independent_scoring_contract():
    # Expected answer families manually transcribed from each case.
    scoring = {
        "s1": ({1, 4}, set()),
        "s2": ({2, 5}, set()),
        "p1": ({1, 2}, {5}),
        "p2": ({2, 4}, {3}),
        "m1": ({1, 3, 4}, {5}),
        "m2": ({1, 2, 5}, set()),
        "d1": ({2, 4}, set()),
        "d2": ({1, 3}, set()),
        "c1": ({2, 3, 5}, set()),
        "c2": ({1, 4, 5}, set()),
    }
    count = 0
    for task, (required, optional) in scoring.items():
        n = len(execute("practice", assignment(task))["choices"])
        for mask in range(2**n):
            selected = {i + 1 for i in range(n) if mask & (1 << i)}
            result = execute("grade", submission(task, sorted(selected)))
            assert result["passed"] == (required <= selected <= required | optional)
            assert all(
                0 <= score <= 100 for score in result["dimension_scores"].values()
            )
            count += 1
    assert count == 384


def test_sales_topics_never_compared_against_unrelated_skills():
    report = progress([attempt("m1", 1), attempt("s1", 2)])
    assert len(report["curves"]) == 2 and all(
        not item["paired_people"] for item in report["curves"]
    )


def test_assisted_results_never_count_as_independent_or_show_transfer():
    rows = [attempt("d1", 1, []), {**attempt("d2", 4), "assisted": True}]
    result = progress(rows, [note(1, 2)])
    assert result["transfer_after_feedback"] == {"pending": 1}
    assert result["curves"][0]["pass_rate"] == 0
    data = group(5)
    data["attempts"][0]["assisted"] = True
    assert execute("export", data)["cohorts"][0]["pass_rate"] == 0.8
