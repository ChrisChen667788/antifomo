"""No holdout or project observations in these development tests."""

from copy import deepcopy

import pytest
from enterprise_context_transfer import suggest
from enterprise_context_trial import SOURCES, Source, compare, peers


def test_transfer_trial():
    report = compare()
    for row in report.values():
        assert row["V20"] == {"correct": 5, "wrong": 0, "missing": 0}
    for name in ("alias", "paraphrase"):
        assert report[name]["V19"]["missing"] == 5


@pytest.mark.parametrize(("role", "phrase", "cause"), SOURCES)
def test_exact_and_spacing(role, phrase, cause):
    data = peers()
    assert suggest(data, phrase, role) == [cause]
    assert suggest(data, "项目" + " ".join(phrase), role) == [cause]
    assert not suggest(data, "项目别查" + phrase, role)
    assert not suggest(data, phrase + "演练", role)
    assert not suggest(data, phrase, "售前" if role == "交付" else "交付")
    assert data == peers()


def test_no_majority_override_or_stable():
    a, b = peers()
    q = "项目要回炉"
    assert suggest([a, b], q, "交付") == ["rework"]
    third = deepcopy(a)
    third["source"] = "third"
    third["entries"][0]["add"] = "scope"
    for data in ([a], [a, a], [a, b] * 16, [a, b, third], [a, None]):
        assert not suggest(data, q, "交付")
    b["entries"][0]["exceptions"].append("白鹭折返样板房")
    assert not suggest([a, b], "项目样板房要回炉", "交付")
    assert not suggest([a, b], "项目回炉后等闸", "交付")
    for row in (a, b):
        row["entries"][0]["add"] = "stable"
    assert not suggest([a, b], q, "交付")


@pytest.mark.parametrize(
    "change", ["unshare", "role", "region", "basis", "expiry", "withdraw"]
)
def test_rebuild_after_grant_or_scope_change(change):
    source = Source("third")
    source.release(*SOURCES[0])
    other = peers()[0]
    q = "交付需要重走流程"
    assert suggest([other, source.snapshot()], q, "交付") == ["rework"]
    if change == "role":
        source.grants.pop("other")
    elif change == "region":
        from enterprise_calibration import shared

        assert not shared(dict(source.ctx("other"), region="south"), source.s)
        return
    elif change == "basis":
        source.basis = "v2"
    elif change == "expiry":
        source.now = source.row()["expires"]
    else:
        source.act(change)
    assert not source.snapshot()
    assert not suggest([other], q, "交付")


def test_negative_outside_anchor_prevents_expansion_without_copying_sample():
    from enterprise_calibration import _shared_entry

    role, term, _ = SOURCES[0]
    src = Source("demo")
    key = src.release(*SOURCES[0])
    row = deepcopy(src.s["rows"][key])
    row["samples"]["extra"] = {"positive": False, "phrase": "交付回炉冷却"}
    older = _shared_entry(dict(src.ctx(), _generation=19), row)
    entry = _shared_entry(src.ctx(), row)
    assert entry == dict(older, literal_only=True)
    assert "冷却" not in str(entry)
    data = peers()
    data[0]["entries"][0] = entry
    assert not suggest(data, "交付回炉冷却", role)
    assert suggest(data, term, role) == ["rework"]
