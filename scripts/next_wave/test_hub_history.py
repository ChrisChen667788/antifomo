import json

import hub_history as h
import pytest


def sample():
    return h.tasks()["historical"]["sample"]


def test_real_historical_aggregate_never_contains_source_text():
    result = h.run(sample())
    assert "4.5" in result["headline"]
    assert result["rows"][:2] == [
        ["首筛", 31, 23, 2, 2, "163.20"],
        ["含补筛", 34, 25, 3, 0, "172.20"],
    ]
    assert "4.50" in result["notes"][1]
    assert set(h.cohort()[0]) == {"day", "verdict", *h.STAGES}
    assert "http" not in json.dumps(result)
    assert (
        sum(h.run({**sample(), h.PERIOD: d})["rows"][0][2] for d in h.days()[1:]) == 23
    )


@pytest.mark.parametrize(
    "field,value",
    [
        (h.PERIOD, "今天"),
        (h.RATE, True),
        (h.COST, -1),
        (h.SECONDS, 86401),
        ("url", "anything"),
        ("permissions", "yes"),
    ],
)
def test_historical_limits(field, value):
    with pytest.raises(ValueError):
        h.run({**sample(), field: value})


def test_assumptions_affect_cost_only():
    before = h.run(sample())
    after = h.run({**sample(), h.SECONDS: 0, h.COST: 0})
    assert [r[:-1] for r in before["rows"]] == [r[:-1] for r in after["rows"]]
    assert all(r[-1] == "0.00" for r in after["rows"])
