"""Functional invariants for the native team exercise. No external database."""

import pytest
import tenant_load as subject


def team(n):
    return {
        "signal": f"notice-{n}",
        "editor": f"owner-{n}",
        "admin": f"user-{n}",
        "code": f"team-{n}",
        "space": f"s{n}",
    }


@pytest.mark.parametrize("n", [2, 4, 8])
def test_every_workspace_faces_a_distinct_peer(n):
    spaces = [team(i) for i in range(n)]
    jobs = list(subject.commands(spaces, 4))
    assert len(jobs) == n * 6
    for actor, kind, target, step in jobs:
        assert step == 4
        assert (target != spaces[actor]) == kind.startswith("outside_")
    assert (
        len(
            {target["signal"] for _, kind, target, _ in jobs if kind == "outside_write"}
        )
        == n
    )


@pytest.mark.parametrize("changed", ["signal_id", "owner_id", "reason", "revision"])
def test_authorized_results_do_not_mix(changed):
    a, b = team(1), team(2)
    result = {
        "signal_id": a["signal"],
        "owner_id": a["editor"],
        "reason": "team-1-1",
        "revision": 1,
    }
    subject.validate(200, result, a, b, 1, "assign")
    subject.validate(200, {"items": [result]}, a, b, 1, "queue")
    with pytest.raises(ValueError):
        subject.validate(200, {"items": [result, result]}, a, b, 1, "queue")
    with pytest.raises(ValueError):
        subject.validate(200, {**result, changed: "other"}, a, b, 1, "replay")


def test_reject_denials_with_other_tenant_data_and_divergent_replays():
    a, b = team(1), team(2)
    subject.validate(403, {}, a, b, 1, "outside_write")
    with pytest.raises(ValueError):
        subject.validate(403, {"details": [b["editor"]]}, a, b, 1, "outside_read")
    with pytest.raises(ValueError):
        subject.validate(200, {}, a, b, 1, "conflict")
    rows = [
        (t["signal"], t["admin"], t["editor"], 1, "move-1", t["code"] + "-1")
        for t in (a, b)
    ]
    subject.checked_history(rows, [a, b], 1)
    for sample in (rows[:1], rows * 2, rows[:1] * 2):
        with pytest.raises(ValueError):
            subject.checked_history(sample, [a, b], 1)
    assert subject.percentile(list(range(1, 101))) == 95
