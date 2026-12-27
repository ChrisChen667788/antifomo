"""Only synthetic responses. Real inference is opt in through shape_trial.py."""

import json

import pytest
import shape_trial as trial


def fake(data):
    return {
        "model": "local",
        "done": True,
        "done_reason": "stop",
        "message": {"content": json.dumps(data)},
    }


@pytest.fixture
def values():
    return {k: k in {"payment", "acceptance"} for k in trial.TOPICS}


def test_strict_flags(values):
    assert trial.decode(fake(values), "local") == {"payment", "acceptance"}
    assert trial.decode(fake(dict.fromkeys(trial.TOPICS, False)), "local") == set()


@pytest.mark.parametrize(
    "bad",
    [
        {"other": True},
        {"scope": None},
        {"payment": 0},
        {"acceptance": "true"},
        {"scope": []},
        {"scope": {}},
    ],
)
def test_reject_untyped_and_unknown_flags(values, bad):
    with pytest.raises(ValueError):
        trial.decode(fake({**values, **bad}), "local")


def test_duplicate_or_missing_topic(values):
    data = fake(values)
    content = data["message"]["content"]
    data["message"]["content"] = '{"scope":true,' + content[1:]
    with pytest.raises(ValueError):
        trial.decode(data, "local")
    values.pop("scope")
    with pytest.raises(ValueError):
        trial.decode(fake(values), "local")


def test_incomplete_or_unexpected_replies(values):
    record = fake(values)
    for changes in [
        {"done": False},
        {"done_reason": "length"},
        {"model": "other"},
        {"message": {"content": "x" * 3000}},
        {"message": {**record["message"], "tool_calls": [1]}},
    ]:
        with pytest.raises(ValueError):
            trial.decode({**record, **changes}, "local")


def test_missing_result_is_not_scored_as_a_correct_empty_prediction():
    cases = [("a", "role", "a", [], []), ("b", "role", "b", ["payment"], ["payment"])]
    out = trial.compare_cases(
        cases,
        lambda x: None if x == "a" else set(),
        lambda x: {"payment"} if x == "b" else set(),
    )
    assert out["schema_valid"] == 1 and out["model_exact"] == 0
    assert out["critical_misses_valid_only"] == 1 and out["native_exact"] == 2
    assert not out["automatic_use"]
