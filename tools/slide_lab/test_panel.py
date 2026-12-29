"""All fixtures here are synthetic, and never candidates for the personal journal."""

from __future__ import annotations

import io
from collections import Counter
from copy import deepcopy

import numpy as np
import pytest
from PIL import Image, ImageDraw

from . import panel, panel_eval
from .decision import recall, withdraw
from .panel_render import _intact, briefs, digest
from .rhythm import apply, plan


def _image(i):
    im = Image.new("RGB", (384, 216), "white")
    ImageDraw.Draw(im).rectangle(
        (10 + i * 13, 10, 125 + i * 16, 190), fill=(30, 25 + i * 8, 150)
    )
    out = io.BytesIO()
    im.save(out, format="PNG")
    return out.getvalue()


@pytest.fixture
def sample(tmp_path):
    public = tmp_path / "bench"
    root = tmp_path / "private"
    root.mkdir()
    (public / "assets").mkdir(parents=True)
    cases = list(briefs())
    rows = []
    for i, item in enumerate([cases[0], cases[1], cases[12], cases[80], cases[92]]):
        q = f"Q{i + 1:03d}"
        data = [_image(i * 2 + j) for j in [0, 1]]
        for tag, b in zip("AB", data, strict=True):
            (public / "assets" / f"{q}-{tag}.png").write_bytes(b)
        rows.append(
            {
                **item,
                "images": [digest(b) for b in data],
                "q": q,
                "left": 0,
                "partition": panel.split(item),
            }
        )
    key = {"batch": panel._identity(rows), "rows": rows}
    receipt = {
        "format": panel.FORMAT,
        "batch": key["batch"],
        "confirmed": True,
        "votes": [
            {"q": r["q"], "choice": "A", "revision": 1, "reasons": ["tone", "icon"]}
            for r in rows
        ],
    }
    return key, receipt, public, root


OP = {"owner": "robot", "space": "fixtures"}


def record(key, receipt, public, root):
    return panel.import_votes(key, receipt, public, root, **OP, confirmed=True)


def test_cohorts_preassigned_and_order():
    rows = list(briefs())
    assert len({r["title"] for r in rows}) == len(rows) == 240
    assert Counter(map(panel.split, rows)) == {
        "train": 128,
        "both": 16,
        "client": 64,
        "topic": 32,
    }
    assert len({r["industry"] for r in rows}) == 6
    ordered = panel._order(rows, 135)
    for start in range(0, len(rows), 20):
        assert len({r["family"] for r, _ in ordered[start : start + 20]}) == 20
    assert sum(side for _, side in ordered) == 120
    for k in ("client", "family"):
        held = {"client": "client", "family": "topic"}[k]
        assert {r[k] for r in rows if panel.split(r) == "train"}.isdisjoint(
            {r[k] for r in rows if panel.split(r) in (held, "both")}
        )


def test_resuming_and_changing_vote(sample):
    key, receipt, _public, root = sample
    assert record(*sample)["partitions"] == {
        "train": 2,
        "both": 1,
        "topic": 1,
        "client": 1,
    }
    receipt["votes"][0]["reasons"].reverse()
    assert record(*sample)["changed"] == 0
    for r in key["rows"]:
        sc = panel.scope_for("robot", "fixtures", r)
        assert bool(recall(root, sc)) == (r["partition"] == "train")
    scope = panel.scope_for("robot", "fixtures", key["rows"][0])
    first = recall(root, scope)[0]
    receipt["votes"][0].update(choice="B", revision=2)
    assert record(*sample)["changed"] == 1
    second = recall(root, scope)[0]
    assert (
        second["supersedes"] == first["id"] and second["selected"] == first["rejected"]
    )
    receipt["votes"][0].update(choice="tie", revision=3, reasons=[])
    assert record(*sample)["decisive"] == 4
    assert recall(root, scope) == []
    receipt["votes"][0].update(choice="A", revision=4)
    assert record(*sample)["decisive"] == 5
    assert len(recall(root, scope)) == 1


@pytest.mark.parametrize(
    "bad",
    [
        "batch",
        "confirmation",
        "choice",
        "duplicate",
        "revision",
        "reasons",
        "label",
        "tamper",
        "scope",
    ],
)
def test_invalid_ballots_fail_before_import(sample, bad):
    key, receipt, pub, root = sample
    v = receipt["votes"][-1]
    if bad == "tamper":
        (pub / "assets/Q005-A.png").write_bytes(_image(0))
    if bad == "batch":
        receipt["batch"] = "other"
    if bad == "confirmation":
        receipt["confirmed"] = 1
    if bad == "choice":
        v["choice"] = "X"
    if bad == "duplicate":
        v["q"] = "Q001"
    if bad == "revision":
        v["revision"] = True
    if bad == "reasons":
        v["reasons"] = ["personal text"]
    if bad == "label":
        v["choice"] = "skip"
    if bad == "scope":
        key["rows"][0]["client"] = "changed"
    with pytest.raises(ValueError):
        record(*sample)
    assert not list(root.rglob("decisions.v1"))


def test_private_paths_and_stale_register(sample):
    key, _receipt, pub, root = sample
    with pytest.raises(ValueError):
        panel.separate(pub, pub / "private")
    with pytest.raises(ValueError):
        panel.separate(pub, pub.parent)
    with pytest.raises(ValueError):
        panel.import_votes(*sample, **OP, confirmed=False)
    record(*sample)
    result = panel_eval.evaluate(key, pub, root, **OP)
    assert (result["training"], result["test"]) == (2, 3)
    assert result["scores"]["n"] == 3
    assert not result["enabled_in_production"]
    scope = panel.scope_for("robot", "fixtures", key["rows"][0])
    withdraw(root, scope, recall(root, scope)[0]["id"])
    with pytest.raises(ValueError, match="consent"):
        panel_eval.evaluate(key, pub, root, **OP)


def test_resume_interrupted_revision_before_replay(sample, monkeypatch):
    key, receipt, public, root = sample
    record(*sample)
    old = deepcopy(receipt)
    receipt["votes"][0].update(choice="B", revision=2)
    original = panel.save

    def fail_register(path, data):
        if path.suffix == ".json":
            raise OSError("interrupted")
        original(path, data)

    monkeypatch.setattr(panel, "save", fail_register)
    with pytest.raises(OSError):
        record(*sample)
    with pytest.raises(ValueError, match="pending"):
        panel_eval.evaluate(key, public, root, **OP)
    monkeypatch.setattr(panel, "save", original)
    with pytest.raises(ValueError, match="stale"):
        record(key, old, public, root)
    assert record(*sample)["changed"] == 0
    assert panel_eval.evaluate(key, public, root, **OP)["coverage"]["decisive"] == 5


def test_no_claim_with_insufficient_data():
    assert panel_eval.score([])["status"] == "insufficient_choices"
    a, b = np.ones(2), np.zeros(2)
    base = {"partition": "train", "family": "x"}
    assert panel_eval.score([(base, 1, a, b)] * 25)["status"] == "insufficient_choices"


def test_render_cache_invalidated_by_damage(tmp_path):
    trace = tmp_path / "cache.json"
    trace.write_text('{"bad')
    item = [({"id": "row"}, None, None)]
    assert not _intact(trace, "version", item, 1)
    trace.with_suffix(".pptx").write_bytes(b"deck")
    panel.save(
        trace,
        {
            "pptx": digest(b"deck"),
            "source": "version",
            "rows": {"row": {"sha": digest(b"proof")}},
        },
    )
    png = tmp_path / "row-1.png"
    png.write_bytes(b"proof")
    assert _intact(trace, "version", item, 1)
    png.write_bytes(b"changed")
    assert not _intact(trace, "version", item, 1)


def _page():
    return {
        "scene": "focus",
        "target": "evidence",
        "selected": 0,
        "protected": False,
        "judge": None,
        "alternatives": [
            {"score": 99.0},
            {
                "scene": "diagnosis",
                "layout": "evidence",
                "score": 98.5,
                "treatment": "auto",
                "flags": [],
                "visual": [],
                "rejected": [],
            },
        ],
    }


def test_global_selection_minimizes_edits():
    trace = [_page() for _ in range(5)]
    assert plan(trace) == (0, 0, 1, 0, 0)
    assert list(apply(trace)) == [2]
    assert trace[2]["single_page_pick"] == 0
    assert trace[2]["revision"]["loss"] == 0.5


def test_protected_opinion_semantics_and_quality():
    trace = [_page() for _ in range(5)]
    trace[0]["protected"] = True
    trace[1]["judge"] = {"status": "ok"}
    trace[2]["scene"] = "datePairs"
    trace[3]["alternatives"][1]["rejected"] = ["relation"]
    trace[4]["alternatives"][1]["score"] = 97
    assert list(apply(trace)) == []


def test_calibration_refits_without_test_examples_and_respects_revocation(sample):
    key, receipt, _pub, root = sample
    record(*sample)
    w, n = panel_eval.calibration(key, root, **OP)
    assert n == 2
    receipt["votes"][-1].update(choice="B", revision=2)
    record(*sample)
    assert np.allclose(w, panel_eval.calibration(key, root, **OP)[0])
    sc = panel.scope_for("robot", "fixtures", key["rows"][0])
    withdraw(root, sc, recall(root, sc)[0]["id"])
    with pytest.raises(ValueError, match="stale"):
        panel_eval.calibration(key, root, **OP)


def test_one_explanation_is_never_another_vote(sample):
    from .panel_notes import annotate, read

    key, receipt, _pub, root = sample
    record(*sample)
    args = {**OP, "finish": "porcelain", "reason": "rim_highlight"}
    with pytest.raises(ValueError):
        annotate(key, root, **args, confirmed=False)
    assert annotate(key, root, **args, confirmed=True)
    assert not annotate(key, root, **args, confirmed=True)
    note = read(key, root, **OP)
    assert note["training_references"] == 1
    assert note["additional_votes"] == 0
    assert note["suggested_test"] == "rims"
    receipt["votes"][1].update(choice="withdraw", revision=2, reasons=[])
    record(*sample)
    assert read(key, root, **OP) is None


def test_material_studies_do_not_mix_two_axes():
    from .layers import LIGHTS, RIMS, _pair

    assert _pair(True, False) == LIGHTS
    assert _pair(False, True) == RIMS
    with pytest.raises(ValueError):
        _pair(True, True)


def test_study_requires_confirmation_and_exact_renders(sample):
    from .panel_notes import annotate, complete, read

    key, _receipt, _pub, root = sample
    record(*sample)
    annotate(
        key, root, **OP, finish="porcelain", reason="rim_highlight", confirmed=True
    )
    study = root / "rig"
    study.mkdir()
    report = {}
    for idx, finish in enumerate(("satin", "polish")):
        blob = _image(idx)
        (study / (finish + ".png")).write_bytes(blob)
        report[finish] = {
            "recipe": {"finish": finish},
            "files": {finish + ".png": digest(blob)},
        }
    panel.save(study / "verification.json", report)
    args = {**OP, "study": study, "outcome": "polish"}
    with pytest.raises(ValueError):
        complete(key, root, **args, confirmed=False)
    assert not read(key, root, **OP)["adopted"]
    assert complete(key, root, **args, confirmed=True)
    assert not complete(key, root, **args, confirmed=True)
    assert read(key, root, **OP)["adopted"]
    assert read(key, root, **OP)["final_sha256"] == digest(_image(1))
    (study / "polish.png").write_bytes(b"edited")
    with pytest.raises(ValueError):
        complete(key, root, **args, confirmed=True)
