from dataclasses import replace
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from .decision import Scope, evaluate, fit, recall, vote, withdraw
from .studio_loop import rank

S = Scope("me", "team", "p1", "c1", "retail", "review")


def render(color):
    out = BytesIO()
    Image.new("RGB", (320, 180), color).save(out, "PNG")
    return out.getvalue()


A = render("#012277")
B = render("#f7f7ff")


def record(root, **edits):
    return vote(
        root,
        S,
        **{
            "cue": "handover",
            "family": "t1",
            "selected": A,
            "rejected": B,
            "confirmed": True,
            "reason": ["balance", "tone"],
            "shared": True,
            **edits,
        },
    )


def test_journal_requires_local_confirmation_and_protects_projects(tmp_path):
    for bad in [
        {"confirmed": 1},
        {"confirmed": False},
        {"reason": ["untrusted"]},
        {"change": "former project name"},
        {"selected": B},
        {"family": "../secret"},
    ]:
        with pytest.raises(ValueError):
            record(tmp_path, **bad)
    record(tmp_path)
    assert not recall(tmp_path, replace(S, project="p2"))
    assert recall(tmp_path, replace(S, project="p2"), transfer=True)
    for k in ("industry", "client", "audience", "owner", "space"):
        assert not recall(tmp_path, replace(S, **{k: "sales"}), transfer=True)
    record(tmp_path, shared=False, family="t2", selected=render("green"))
    assert len(recall(tmp_path, replace(S, project="p2"), transfer=True)) == 1
    assert len(recall(tmp_path, S)) == 2
    data = next(tmp_path.rglob("decisions.v1")).read_bytes()
    assert b"PNG" not in data and b"tone" in data


def test_withdraw_removes_signal_without_reviving_an_old_vote(tmp_path):
    first = record(tmp_path)
    pref = fit(recall(tmp_path, S))
    assert np.linalg.norm(pref) > 0
    with pytest.raises(ValueError):
        record(tmp_path)
    with pytest.raises(ValueError):
        record(tmp_path, selected=B, rejected=A)
    second = record(
        tmp_path, selected=B, rejected=A, supersedes=first, change="icon", final=B
    )
    assert np.allclose(pref, -fit(recall(tmp_path, S)))
    assert evaluate(recall(tmp_path, S))["abstain"] == 1
    with pytest.raises(ValueError):
        withdraw(tmp_path, S, first)
    with pytest.raises(ValueError):
        withdraw(tmp_path, replace(S, project="p2"), second)
    tomb = withdraw(tmp_path, S, second)
    assert not recall(tmp_path, S)
    withdraw(tmp_path, S, tomb, erase=True)
    assert first not in next(tmp_path.rglob("decisions.v1")).read_text()


def test_test_split_and_recency(tmp_path):
    record(tmp_path)
    record(tmp_path, selected=render("blue"), change="palette")
    rows = recall(tmp_path, S)
    assert evaluate(rows)["abstain"] == 2
    assert np.linalg.norm(
        fit(rows, now=rows[-1]["at"] + 2 * 365 * 86400)
    ) < np.linalg.norm(fit(rows))
    record(tmp_path, family="t2", selected=render("green"))
    assert evaluate(recall(tmp_path, S))["families"] == 2


def test_hard_gate_before_style_and_vision():
    g = {"preference": 0, "quality": 99, "rejected": []}
    blocked = {**g, "preference": 50, "rejected": ["relation"]}
    assert rank([blocked, g])[0] == 1
    with pytest.raises(ValueError):
        rank([blocked])
    assert rank([g.copy(), {**g, "quality": 90, "preference": 50}])[0] == 0
    assert (
        rank(
            [g.copy(), g.copy()], lambda *_: {"choice": "right", "status": "unstable"}
        )[0]
        == 0
    )
    assert (
        rank([g.copy(), g.copy()], lambda *_: {"choice": "right", "status": "ok"})[0]
        == 1
    )
    assert rank([g.copy(), {**g, "preference": 2}])[0] == 1
