"""Offline tests. No network, model weights, user preferences or provider needed."""

from __future__ import annotations

import pytest

from . import evolution, evolution_runtime
from .evolution_cases import (
    DIMENSIONS,
    PHASES,
    SCOPE,
    TOPICS,
    active,
    ids_for_day,
    projection,
    stream,
    visible,
)


def test_default_experiment_has_no_external_inputs(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        pytest.fail("external dependency")

    monkeypatch.setattr(evolution, "isolated_worker", fail)
    monkeypatch.setattr(evolution, "_vectors", fail)
    report, items = evolution.evaluate(tmp_path)
    assert list(items) == ["local"]
    assert len(items["local"]) == 84
    assert report["facts"]["foreign"] == 60
    assert report["distinct_prompts"] == 24
    assert report["synthetic_only"] and not list(tmp_path.iterdir())
    assert [v["active"] for v in report["snapshots"]] == [12, 12, 6, 12]
    assert [v["questions"] for v in report["snapshots"]] == [24, 24, 12, 24]
    assert report["summary"]["local"]["first"] == sum(
        v["expected"] == v["selected"] for v in items["local"]
    )
    with pytest.raises(ValueError, match="opt-in"):
        evolution.evaluate(tmp_path, models=tmp_path)


@pytest.mark.parametrize("day", PHASES)
def test_replay_is_order_invariant_and_follows_effective_decisions(day):
    rows = visible(
        active(reversed(list(stream())), day), dict(SCOPE, project="new", transfer=True)
    )
    assert {r["cue"]: r["id"] for r in rows} == ids_for_day(day)
    by_cue = {r["cue"]: r for r in rows}
    for i, topic in enumerate(TOPICS):
        if day == 180 and not i % 2:
            assert topic.cue not in by_cue
        else:
            row = by_cue[topic.cue]
            answer = (
                topic.first if day == 0 or (day == 365 and not i % 2) else topic.second
            )
            assert row["selected"] == answer and not row["withdraw"]
            assert row["rejected"] != answer and row["change"] == answer
            assert "demo-" not in projection(row) and row["id"] not in projection(row)


@pytest.mark.parametrize("field", [*DIMENSIONS, "cue"])
def test_wrong_owner_or_context_cannot_overwrite(field):
    event = next(stream())
    other = dict(event, id="bad", at=event["at"] + 2, supersedes=event["id"])
    other[field] = "other"
    with pytest.raises(ValueError):
        active([event, other], 1)
    if field != "cue":
        assert visible([other], dict(SCOPE, project="new", transfer=True)) == []


def test_stale_duplicate_and_future_events():
    first = next(stream())
    assert not active([first], -1)
    assert not visible([first], first)
    for bad in (
        first,
        dict(first, id="bad", supersedes=first["id"]),
        dict(first, id="bad", supersedes="missing", at=first["at"] + 1),
    ):
        with pytest.raises(ValueError):
            active([first, bad], 1)
    with pytest.raises(ValueError):
        active([dict(first, withdraw=True)], 1)


def test_unsafe_snapshot_and_unpaired_evidence_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(
        evolution,
        "isolated_worker",
        lambda *a, **kw: {"snapshots": {"0": {"ids": []}}, "purged": True},
    )
    with pytest.raises(RuntimeError, match="different"):
        evolution.evaluate(tmp_path, memos=True)
    with pytest.raises(RuntimeError, match="misaligned"):
        evolution._paired(
            [{"day": 0, "cue": "test", "prompt": "test", "position": 0}], []
        )


def test_trial_process_inherits_no_credentials(monkeypatch, tmp_path):
    monkeypatch.setenv("DUMMY_SECRET", "test-sentinel")
    env = evolution_runtime._clean(tmp_path)
    assert "DUMMY_SECRET" not in env
    assert env["HOME"] == env["XDG_CACHE_HOME"] == env["TMPDIR"] == str(tmp_path)
    assert env["HF_HUB_OFFLINE"] == "1" and env["WECHAT_AGENT_AUTO_START"] == "false"


def test_same_instant_reactivation_after_withdrawal_fails_closed():
    first = next(stream())
    withdraw = dict(
        first, id="withdraw", supersedes=first["id"], at=first["at"] + 1, withdraw=True
    )
    revive = dict(first, id="revive", at=withdraw["at"])
    with pytest.raises(ValueError):
        active([first, withdraw, revive], 1)


def test_schema_constraints_do_not_hint_at_correct_decisions(tmp_path):
    import json

    from .evolution_worker import schema_for

    assert schema_for("extract")["type"] == "array"
    fields = schema_for("trace")["properties"]["trace"]["items"]["properties"]
    assert set(fields["type"]["enum"]) == {"ADD", "UPDATE", "DELETE"}
    assert "null" in fields["target_id"]["type"]
    schema = json.dumps(fields, ensure_ascii=False)
    assert "old" not in schema and not any(t.second in schema for t in TOPICS)
    with pytest.raises(ValueError, match="inference"):
        evolution.evaluate(tmp_path, structured=True)


def test_synthetic_transfer_requires_both_opt_ins():
    first = next(stream())
    target = dict(SCOPE, project="new")
    assert not visible([first], target)
    target["transfer"] = True
    assert not visible([dict(first, shared=False)], target)
    assert visible([first], target) == [first]
