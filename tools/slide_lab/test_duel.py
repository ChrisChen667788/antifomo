"""No provider or desktop dependencies. All tasks and votes here are synthetic."""

from __future__ import annotations

import json

import pytest

from . import duel

PROMPT = {
    "pages": [
        {
            "page": 1,
            "audience": "复验",
            "question": "是否可关闭？",
            "body": ["保留记录", "重新核查"],
        }
    ]
}
X = {"page": 1, "layout": "evidence", "title": "记录须复核"}
Y = {"page": 1, "layout": "brief", "title": "复核后再确认"}


def fake(monkeypatch, first=X, second=Y, swap=0):
    monkeypatch.setattr(duel.secrets, "randbelow", lambda n: swap)
    decks = [duel.prepare(PROMPT, [x]) for x in (first, second)]
    return duel.pair(
        PROMPT, decks, [["full1"], ["full2"]], [["neutral1"], ["neutral2"]]
    )


def vote(key, **change):
    row = {
        "page": 1,
        "bin": 0,
        "winner": "evidence",
        "loser": "brief",
        "choice": "A",
        "axis": "layout",
    }
    return {"format": "af-duel-1", "batch": key["batch"], "votes": [{**row, **change}]}


@pytest.mark.parametrize(
    "edit",
    [
        {"page": 2},
        {"page": True},
        {"layout": "exec"},
        {"source": "private"},
        {"title": "\n"},
        {"title": "t" * 65},
    ],
)
def test_no_overrides(edit):
    with pytest.raises(ValueError):
        duel.prepare(PROMPT, [{**X, **edit}])


def test_control_uses_question_and_locked_copy():
    a, b = (duel.prepare(PROMPT, [item], neutral=True)["slides"][0] for item in (X, Y))
    assert {**a, "layout": b["layout"]} == b and a["title"] == "是否可关闭？"
    assert a["body"] == PROMPT["pages"][0]["body"]


def test_tally_random_order_and_strict_control(monkeypatch):
    public, key = fake(monkeypatch, swap=1)
    assert public["cards"][0]["overall"] == ["full2", "full1"]
    assert public["cards"][0]["layout"] == ["neutral2", "neutral1"]
    assert "arms" not in json.dumps(public)
    assert key["pages"][0]["arms"] == ["second", "first"]
    result = duel.tally(key, vote(key, choice="B"))
    assert result["counts"] == {"layout_first": 1}
    assert result["feedback"] == [{"bin": 0, "winner": "evidence", "loser": "brief"}]
    assert not duel.tally(key, vote(key, axis="overall", choice="B"))["feedback"]
    for choice in ("tie", "skip"):
        assert not duel.tally(key, vote(key, choice=choice, winner=None, loser=None))[
            "feedback"
        ]


def test_same_layout_never_creates_training_signal(monkeypatch):
    public, key = fake(monkeypatch, second={**Y, "layout": "evidence"})
    assert public["cards"][0]["layout"] is None
    with pytest.raises(ValueError):
        duel.tally(key, vote(key, loser="evidence"))
    result = duel.tally(key, vote(key, loser="evidence", axis="overall"))
    assert not result["feedback"]
    with pytest.raises(ValueError):
        fake(monkeypatch, second=X)


@pytest.mark.parametrize(
    "edit",
    [
        {"page": True},
        {"page": 2},
        {"choice": "skip"},
        {"choice": "B"},
        {"bin": 1},
        {"loser": "evidence"},
        {"winner": "brief"},
        {"axis": "copy"},
        {"note": "secret"},
    ],
)
def test_tally_rejects_invalid_receipt(monkeypatch, edit):
    _, key = fake(monkeypatch)
    with pytest.raises(ValueError):
        duel.tally(key, vote(key, **edit))


def test_no_duplicate_or_foreign_ballot(monkeypatch):
    _, key = fake(monkeypatch)
    receipt = vote(key)
    with pytest.raises(ValueError):
        duel.tally(key, {**receipt, "votes": receipt["votes"] * 2})
    with pytest.raises(ValueError):
        duel.tally(key, {**receipt, "batch": "another"})


def test_offline_page_does_not_leak_identity_or_allow_injection(tmp_path, monkeypatch):
    monkeypatch.setattr(
        duel, "render", lambda d, dest, full=True: ["data:image/png;base64,AAAA"]
    )
    monkeypatch.setattr(duel.sys, "path", list(duel.sys.path))
    attack = "</script><img src=x>"
    prompt = {
        "system": "private-brief",
        "pages": [{**PROMPT["pages"][0], "question": attack}],
    }
    duel.build(prompt, [X], [Y], tmp_path / "case")
    html = (tmp_path / "case" / "duel.html").read_text()
    assert attack not in html and "private-brief" not in html
    assert '"arms"' not in html and "http:" not in html and "https:" not in html
    assert "__DATA__" not in html and "data:image/png" in html
    assert (tmp_path / "case" / "private" / "key.json").is_file()
