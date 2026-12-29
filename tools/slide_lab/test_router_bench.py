"""Offline checks, independent of any template archive or downloaded model."""

from copy import deepcopy

import numpy as np
import pytest

from . import router_bench as bench
from .test_learning import sample


def test_weighted_original_and_no_geometry_feature():
    decks = sample()
    pilot = {str(i) for i in range(40)}
    modified = deepcopy(decks)
    for d in modified:
        for p in d["data"]:
            p["blocks"] = 17
            p["shapes"] += 100
    assert bench.length(decks, pilot) == bench.length(modified, pilot)
    result, prior = bench.length(decks, pilot)
    assert result["decks"] == [30, 10, 15]
    assert result["pages"] == [360, 120, 180]
    assert result["methods"][1]["parameters"] == 15
    assert all(-8 <= v <= 8 for row in prior["points"] for v in row)
    with pytest.raises(ValueError, match="pilot"):
        bench.length(decks, set())


def test_bin_edges():
    rows = np.array([100, 101, 200, 201]), np.zeros(4, dtype=int), np.ones(4)
    assert bench._counts([100, 200], rows)[:, 0].tolist() == [1, 2, 1]


def test_independent_intents_and_negatives():
    text, y, splits = bench.semantic_data()
    assert [len(text[s]) for s in splits] == [54, 18, 36, 12]
    assert not set(text) & set(bench._CALIBRATION_NEGATIVES)
    for s in splits[:3]:
        assert len(set(np.bincount(y[s]))) == 1


def test_guard_calibrates_only_on_development_examples():
    high = np.array([[0.95, 0.03, 0.02], [0.12, 0.87, 0.01]])
    low = np.array([[0.4, 0.34, 0.26]])
    cutoff, margin = bench._calibrate(high, [0, 1], low)
    assert cutoff > 0.4 or margin > 0.06
    assert cutoff <= 0.87 and margin <= 0.75


def test_lora_updates_only_the_adapter_and_head():
    torch = pytest.importorskip("torch")
    _, y, splits = bench.semantic_data()
    gen = torch.Generator().manual_seed(7)
    raw = torch.randn(120, 8, generator=gen)
    features = torch.randn(120, 16, generator=gen)
    norm = torch.nn.LayerNorm(8).requires_grad_(False)
    parts = features, raw, norm, {}
    snapshot = [x.clone() for x in (raw, features, *norm.parameters())]
    p0, m0 = bench._adapter(parts, y, splits, 0, 17, 3)
    p2, m2 = bench._adapter(parts, y, splits, 2, 17, 3)
    assert m2["parameters"] - m0["parameters"] == 2 * (8 + 16)
    assert not np.allclose(p0, p2)
    assert all(
        torch.equal(a, b)
        for a, b in zip(snapshot, (raw, features, *norm.parameters()), strict=True)
    )
