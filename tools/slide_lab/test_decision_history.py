"""Synthetic histories only. No external journal, model or user files."""

from __future__ import annotations

import json
from dataclasses import replace
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from . import decision
from .decision import Scope, evaluate, fit, recall, vector, vote, withdraw


def image(hexcode, compression=6):
    out = BytesIO()
    Image.new("RGB", (320, 180), hexcode).save(out, "PNG", compress_level=compression)
    return out.getvalue()


A = image("#143973")
B = image("#e0eff8")
C = image("#fea920")
D = image("#2ac797")
S = Scope("operator", "sandbox", "initial", "ac", "infra", "review")
OTHER = replace(S, project="new")


def choose(root, scope=S, **overrides):
    args = {
        "family": "case1",
        "cue": "handover",
        "selected": A,
        "rejected": B,
        "confirmed": True,
    }
    return vote(root, scope, **{**args, **overrides})


def test_final_features_drive_fit_and_ambiguous_final_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="rejected"):
        choose(tmp_path, final=image("#e0eff8", 0))
    choose(tmp_path, final=C, change="palette")
    [row] = recall(tmp_path, S)
    expected = np.array(vector(C)) - vector(B)
    assert np.allclose(row["final_delta"], expected)
    assert not np.allclose(row["final_delta"], row["delta"])
    baseline = {**row, "delta": expected.tolist(), "final": ""}
    baseline.pop("pixels")
    baseline.pop("final_delta")
    assert np.allclose(fit([row]), fit([baseline]), atol=1e-6)
    assert float(fit([row]) @ expected) > 0


def test_time_travel_across_revised_renders_retains_consent_barriers(
    tmp_path, monkeypatch
):
    tick = 10
    monkeypatch.setattr(decision.time, "time", lambda: tick)
    first = choose(tmp_path, shared=True)
    tick = 30
    second = choose(tmp_path, selected=C, supersedes=first, shared=True)
    assert recall(tmp_path, S, at=9) == []
    assert recall(tmp_path, S, at=15)[0]["id"] == first
    assert recall(tmp_path, S, at=30)[0]["id"] == second
    assert not recall(tmp_path, OTHER, at=15)
    assert recall(tmp_path, OTHER, transfer=True, at=15)[0]["id"] == first
    tick = 40
    third = choose(tmp_path, selected=D, supersedes=second, shared=False)
    assert recall(tmp_path, S, at=15)[0]["id"] == first
    assert not recall(tmp_path, OTHER, transfer=True, at=15)
    tick = 50
    fourth = choose(tmp_path, supersedes=third, shared=True)
    assert not recall(tmp_path, OTHER, transfer=True, at=15)
    assert recall(tmp_path, OTHER, transfer=True)[0]["id"] == fourth
    tick = 60
    tombstone = withdraw(tmp_path, S, fourth)
    assert not recall(tmp_path, S, at=30)
    assert not recall(tmp_path, OTHER, transfer=True, at=55)
    tick = 70
    latest = choose(tmp_path, supersedes=tombstone, shared=True)
    assert not recall(tmp_path, S, at=15)
    assert recall(tmp_path, S)[0]["id"] == latest
    withdraw(tmp_path, S, latest, erase=True)
    assert not recall(tmp_path, S, at=70)


def test_revision_is_bound_to_its_scope_and_current_head(tmp_path):
    original = choose(tmp_path)
    for scope, extra in [
        (OTHER, {}),
        (S, {"family": "other"}),
        (replace(S, client="diff"), {}),
    ]:
        with pytest.raises(ValueError, match="stale"):
            choose(tmp_path, scope, supersedes=original, selected=C, **extra)
    choose(tmp_path, supersedes=original, selected=C)
    with pytest.raises(ValueError, match="stale"):
        choose(tmp_path, supersedes=original, selected=D)
    assert len(recall(tmp_path, S)) == 1


def test_family_swap_or_reencoding_never_adds_a_vote(tmp_path):
    first = choose(tmp_path, final=C)
    for selected, rejected in [(A, B), (B, A), (image("#143973", 0), B), (B, C)]:
        with pytest.raises(ValueError, match="duplicate"):
            choose(tmp_path, family="other", selected=selected, rejected=rejected)
    assert [r["id"] for r in recall(tmp_path, S)] == [first]


def test_no_fold_leakage_from_transitively_shared_renderings(tmp_path):
    choose(tmp_path)
    choose(tmp_path, family="case2", selected=C, rejected=image("#e0eff8", 0))
    choose(tmp_path, family="case3", selected=D, rejected=C)
    report = evaluate(recall(tmp_path, S))
    assert report["families"] == 3
    assert report["independent_folds"] == 1
    assert report["abstain"] == 3


def test_legacy_nine_votes_without_render_aliases_are_read_only_and_deduplicated(
    tmp_path,
):
    choose(tmp_path, final=A)
    path = next(tmp_path.rglob("decisions.v1"))
    [old] = json.loads(path.read_text())
    old.pop("final_delta")
    old.pop("pixels")
    rows = [
        {
            **old,
            "id": f"{i + 1:032x}",
            "subject": f"{i + 100:032x}",
            "family": f"{i + 201:032x}",
        }
        for i in range(9)
    ]
    path.write_text(json.dumps(rows))
    before = path.read_bytes()
    loaded = recall(tmp_path, S)
    assert len(loaded) == 9 and evaluate(loaded)["pairs"] == 1
    assert np.allclose(fit(loaded), fit(loaded[-1:]))
    assert path.read_bytes() == before
    assert np.allclose(fit([{**old, "final": old["rejected"]}]), 0)
    with pytest.raises(ValueError, match="mixed"):
        evaluate([old, {**old, "client": "another"}])
