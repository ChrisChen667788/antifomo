"""Synthetic-only checks, with neither paid calls nor Office interactions."""

from __future__ import annotations

import json
from collections import Counter

import pytest

from . import contest
from . import contest_render as render


def _answer(system, text):
    layout = "brief" if system == contest.BASIC else "layers"
    return json.dumps(dict.fromkeys(json.loads(text), layout))


def test_reference_set_is_balanced_and_frozen():
    rows = contest.cases()
    assert len(rows) == len({row["title"] for row in rows.values()}) == 100
    assert len({row["topic"] for row in rows.values()}) == 20
    assert len({row["domain"] for row in rows.values()}) == 5
    assert Counter(row["reference"] for row in rows.values()) == dict.fromkeys(
        contest.LAYOUTS, 20
    )
    assert (
        contest.contract("test")["case_sha256"]
        == "99f62b88045134e8ab29543a3dea31c5815ad574758aec868e3e2a9e1227a169"
    )
    for _, ids in contest.batches(rows):
        slides = render._deck(rows, ids, {k: rows[k]["reference"] for k in ids})[
            "slides"
        ]
        assert all(
            slide["body"] == rows[k]["body"]
            for k, slide in zip(ids, slides, strict=True)
        )


def test_same_blind_inputs_alternating_first_arm_and_offline_replay(tmp_path):
    calls = []

    def ask(system, text):
        calls.append((system, text))
        return _answer(system, text)

    run = contest.collect(tmp_path, "fake", ask)
    assert len(calls) == 20 and run == contest.collect(tmp_path, "fake", ask)
    assert len(calls) == 20 and run == contest.collect(tmp_path, "fake")
    for i in range(0, 20, 2):
        assert calls[i][1] == calls[i + 1][1]
        assert calls[i][0] != calls[i + 1][0]
        assert (calls[i][0] == contest.BASIC) == (i % 4 == 0)
        for row in json.loads(calls[i][1]).values():
            assert set(row) == {"body", "title", "audience"}
    with pytest.raises(ValueError):
        contest.collect(tmp_path, "changed", ask)
    scores = contest.score(run)
    assert scores["human_votes"] is None and scores["changed"] == 100
    assert scores["paired"] == {"gain": 20, "loss": 20, "both": 0, "neither": 60}
    p = tmp_path / "00-basic.json"
    p.write_text((tmp_path / "00-guided.json").read_text())
    with pytest.raises(ValueError):
        contest.collect(tmp_path, "fake", ask)
    assert len(calls) == 20


@pytest.mark.parametrize(
    "reply",
    [
        "",
        None,
        "x" * 5000,
        "[]",
        '{"Q001":"unsafe"}',
        '{"Q001":"brief","Q001":"journey"}',
        '{"Q001":true}',
        '{"Q001":"brief","metadata":"brief"}',
        '{"Q002":"brief"}',
    ],
)
def test_reject_extra_wrong_or_duplicated_output(reply):
    with pytest.raises(ValueError, match="invalid answer"):
        contest.parse(reply, ["Q001"])


def test_no_retry_or_persisted_provider_text_on_failure(tmp_path):
    calls = []

    def fail(*args):
        calls.append(1)
        return "uncontrolled provider output"

    with pytest.raises(ValueError, match="invalid answer"):
        contest.collect(tmp_path, "fake", fail)
    assert calls == [1]
    assert [p.name for p in tmp_path.iterdir()] == ["contract.json"]
    assert "uncontrolled" not in (tmp_path / "contract.json").read_text()
    with pytest.raises(ValueError, match="missing batch"):
        contest.collect(tmp_path, "fake")


def test_blind_ballot_excludes_blocked_and_unchanged_pairs(tmp_path):
    rows = {k: v for k, v in list(contest.cases().items())[:3]}
    a, b, c = rows
    guided = {a: "brief", b: "layers", c: "journey"}
    choices = {
        "basic": dict.fromkeys(rows, "brief"),
        "guided": guided,
        "reference": guided,
    }
    images = {
        name: {
            k: "data:image/png;base64," + ("YQ==" if name == "basic" else "Yg==")
            for k in rows
        }
        for name in choices
    }
    checks = {name: {k: {"fail": k == c} for k in rows} for name in choices}
    pairs = render._save_ballots(rows, choices, checks, images, tmp_path)
    assert len(pairs) == 1 and pairs[0]["items"] == [b]
    public = (tmp_path / "blind-01.html").read_text()
    assert "guided" not in public and '"arms"' not in public
    assert "__DATA__" not in public and "const axes=cards.map(()=>'layout')" in public
    key = json.loads((tmp_path / "private" / "01" / "key.json").read_text())
    assert len(key["pages"]) == 1
    assert sorted(key["pages"][0]["arms"]) == ["first", "second"]


def test_conditional_route_experiment_reports_layout_risk_separately():
    rows = {
        "Q1": {"topic": "dates", "reference": "evidence"},
        "Q2": {"topic": "inference", "reference": "layers"},
    }

    def record(layout, recipe, blocked, effective):
        return {
            "recipe": recipe,
            "layout": layout,
            "fail": blocked,
            "office": {
                "blocked": blocked,
                "effectiveLayout": effective,
                "collisions": 0,
                "score": 60 if blocked else 100,
                "issues": [],
            },
            "optical": {"issues": ["off_center"], "score": 91.25},
        }

    checks = {
        "Q1": record("journey", "journey", False, "journey"),
        "Q2": record("layers", "brief", True, "brief"),
    }
    summary = render._summary(rows, checks)
    assert summary["failed"] == ["Q2"]
    assert summary["date_flow_review"] == ["Q1"]
    assert summary["reference_agreement"] == summary["fallback"] == 1
    assert summary["mean_office"] == 80 and summary["mean_pixels"] == 91.25
    assert summary["pixel_flags"] == {"off_center": 2}
