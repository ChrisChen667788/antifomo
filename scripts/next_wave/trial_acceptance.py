"""Offline regression of accounting and paired-arm validity. Never starts a provider."""

import memory_crossover as memory
import model_duel as duel
import pytest


def test_refusal_missing_and_negative():
    cases = (("abc", "sales", "synthetic", (), ()),)
    one, two = [name for name, _ in duel.MODELS]
    rows = [
        {
            "model": model,
            "case": "abc",
            "status": "refusal" if model == one else "invalid",
            "ms": 23,
        }
        for model in (one, two)
    ]
    summary = duel.measure(cases, rows)
    assert summary[one]["explicit_refusals"] == 1 and summary[one]["exact_all"] == 0
    assert summary[two]["unavailable"] == 1 and summary[two]["explicit_refusals"] == 0
    rows[0].update(status="ok", topics=[])
    assert duel.measure(cases, rows)[one]["exact_all"] == 1
    with pytest.raises(ValueError):
        duel.measure(cases, rows + rows[:1])
    with pytest.raises(ValueError):
        duel.pin(one, 9999)


def test_paired_arms():
    rows = [
        {
            "case": "a",
            "arm": arm,
            "correct": arm != "plugin",
            "role": "服务",
            "unsafe": False,
            "ms": 12.1,
        }
        for arm in memory.order("a")
    ]
    assert set(memory.order("a")) == set(memory.ARMS)
    report = memory.score(rows, ["a"])
    assert report["plugin"]["evaluation_ms_per_correct"] is None
    for bad in (rows[:-1], rows + rows[:1], [{**r, "ms": float("nan")} for r in rows]):
        with pytest.raises(ValueError):
            memory.score(bad, ["a"])
