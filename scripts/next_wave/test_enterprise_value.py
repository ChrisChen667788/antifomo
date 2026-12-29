from copy import deepcopy

import enterprise_value as value
import pytest
from guarded import digest


def context(actor="author"):
    return {
        "actor": actor,
        "admins": ["reviewer"],
        "space": "space",
        "region": "SG",
        "project": "one",
        "basis": "version",
        "_tickets": {"author": "ticket-a", "reviewer": "ticket-b"},
        "now": "2027-01-15T00:00:00+00:00",
    }


def test_648_observed_acquisition_cost():
    options = {"seconds": 90, "hourly_fen": 12000, "capture_fen": 20}
    r = value.replay(options)
    a, b = r["all"]["first"], r["all"]["first_and_rescue"]
    assert a["total"] == 351 and a["excluded"] == 58 and a["tp"] == 23 and b["tp"] == 25
    assert (
        b["fp"] == 3
        and b["fn"] == 0
        and b["review_minutes"] - a["review_minutes"] == 4.5
    )
    assert a["estimated_cny"] == "163.20" and b["estimated_cny"] == "172.20"
    assert (
        value.replay({**options, "seconds": 180})["all"]["first"]["estimated_cny"]
        == "256.20"
    )
    assert r["organizational_roi"] is None


def test_648_must_match_and_no_sample_relabel():
    w = value.sample()
    assert value.compare(w, context()["now"])["scenario_pct"] == "33.33"
    w["population"] = "reported"
    with pytest.raises(ValueError):
        value.compare(w, context()["now"])


@pytest.mark.parametrize(
    "key,bad",
    [
        ("valid", 13),
        ("settled_fen", -1),
        ("observed", 44),
        ("direct_cost_fen", True),
        ("timesheet", "-"),
    ],
)
def test_648_reject_mismatch(key, bad):
    w = value.sample()
    w["pilot"][key] = bad
    with pytest.raises(ValueError):
        value.compare(w, context()["now"])


def test_648_unjudged_or_no_cost_denominator():
    w = value.sample()
    w["pilot"]["verified"] = 10
    assert value.compare(w, context()["now"])["scenario_pct"] is None
    w["pilot"].update(verified=12, tool_fen=0)
    assert value.compare(w, context()["now"])["scenario_pct"] is None


def test_648_attestation_does_not_survive_regrant():
    state = {"kind": "reported"}
    w = value.sample()
    w.update(population="reported", matching=digest(0))
    for i, k in enumerate(("pilot", "baseline")):
        for n in ("judgements", "timesheet", "settlement"):
            w[k][n] = digest([n, i])
    value.run(context(), state, {"action": "compare_period", "window": w})
    original = deepcopy(state)
    cmd = {
        "action": "attest_period",
        "receipt": "d" * 64,
        "stamp": state["value_observation"]["stamp"],
    }
    with pytest.raises(ValueError):
        value.run(context(), state, cmd)
    assert state == original
    assert value.run(context("reviewer"), state, cmd)["organizational_roi"] == "33.33"
    ctx = context("reviewer")
    ctx["_tickets"]["reviewer"] = "new-grant"
    view = deepcopy(state)
    value.project(ctx, view)
    obs = view["value_observation"]
    assert (
        obs["can_attest"]
        and not obs["reviewed"]
        and obs["summary"]["organizational_roi"] is None
    )
    assert "ticket" not in obs
    with pytest.raises(ValueError):
        value.run(ctx, state, cmd)
    value.run(ctx, state, {**cmd, "receipt": "f" * 64})
    assert not state["value_observation"]["review"].get("production_approved")
    ctx["_tickets"]["author"] = "new-grant"
    value.project(ctx, state)
    assert not state["value_observation"]["reviewed"]
