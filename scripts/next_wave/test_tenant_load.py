"""Functional invariants for the native team exercise. No external database."""

from collections import Counter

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
    subject.validate(200, result, a, [b], 1, "assign")
    subject.validate(200, {"items": [result]}, a, [b], 1, "queue")
    with pytest.raises(ValueError):
        subject.validate(200, {"items": [result, result]}, a, [b], 1, "queue")
    with pytest.raises(ValueError):
        subject.validate(200, {**result, changed: "other"}, a, [b], 1, "replay")


def test_reject_denials_with_other_tenant_data_and_divergent_replays():
    a, b = team(1), team(2)
    subject.validate(403, {}, a, [b], 1, "outside_write")
    with pytest.raises(ValueError):
        subject.validate(403, {"details": [b["editor"]]}, a, [b], 1, "outside_read")
    with pytest.raises(ValueError):
        subject.validate(200, {}, a, [b], 1, "conflict")
    rows = [
        (t["signal"], t["admin"], t["editor"], 1, "move-1", t["code"] + "-1")
        for t in (a, b)
    ]
    subject.checked_history(rows, [a, b], 1)
    for sample in (rows[:1], rows * 2, rows[:1] * 2):
        with pytest.raises(ValueError):
            subject.checked_history(sample, [a, b], 1)
    assert subject.percentile(list(range(1, 101))) == 95


@pytest.mark.parametrize("count", [2, 5, 8])
def test_each_role_rotates_across_all_other_spaces(count):
    teams = [team(n) for n in range(count)]
    observed = Counter()
    rounds = 2 * (count - 1)
    for step in range(1, rounds + 1):
        for j, kind, target, _ in subject.commands(teams, step):
            if kind.startswith("outside_"):
                observed[subject.actor_for(step), j, teams.index(target), kind] += 1
    report = subject.matrix(observed, count, rounds)
    for role in ("admin", "editor"):
        assert report[role]["all_directed_pairs_checked"]
        assert len(report[role]["observations"]) == count * (count - 1)
        assert all(
            r["reads"] == r["writes"] == 1 and r["from"] != r["to"]
            for r in report[role]["observations"]
        )
    observed.popitem()
    with pytest.raises(ValueError, match="matrix_mismatch"):
        subject.matrix(observed, count, rounds)


def test_short_run_cannot_claim_full_matrix():
    counts = Counter()
    teams = [team(n) for n in range(3)]
    for j, kind, target, _ in subject.commands(teams, 1):
        if kind.startswith("outside_"):
            counts["admin", j, teams.index(target), kind] += 1
    report = subject.matrix(counts, len(teams), 1)
    assert not any(role["all_directed_pairs_checked"] for role in report.values())


def test_stray_identifier_and_replay_metadata():
    a, b, c = team(1), team(2), team(3)
    with pytest.raises(ValueError, match="denial_leaked_project"):
        subject.validate(404, {"unexpected": c["admin"]}, a, [b, c], 1, "outside_write")
    with pytest.raises(ValueError, match="expected_scope_denial"):
        subject.validate(200, {}, a, [b, c], 1, "outside_read")
    with pytest.raises(ValueError, match="authorized_action_failed"):
        subject.validate(403, {}, a, [b, c], 2, "assign")
    subject.verify_receipt(b'{"due":"a"}', b'{"due":"a"}')
    with pytest.raises(ValueError, match="replay_body_changed"):
        subject.verify_receipt(b'{"due":"a"}', b'{"due":"b"}')


def test_event_author_reflects_role_rotation():
    t = team(1)
    first = (t["signal"], t["admin"], t["editor"], 1, "move-1", "team-1-1")
    second = (t["signal"], t["editor"], t["editor"], 2, "move-2", "team-1-2")
    subject.checked_history([first, second], [t], 2)
    with pytest.raises(ValueError, match="divergent_history"):
        subject.checked_history([first, (t["signal"], t["admin"], *second[2:])], [t], 2)
