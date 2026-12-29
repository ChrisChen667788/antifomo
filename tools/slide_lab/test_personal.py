"""Synthetic-only votes. No user library or optional inference runtime required."""

import json
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from . import personal, recall
from .catalog import save
from .personal import adapt, entries, forget, library, record, suggest
from .trials import audit, deteriorated
from .visual_reference import neighbours

STYLE = {
    "format": "af-style-1",
    "decks": 10,
    "pages": 100,
    "accent": "3C77A4",
    "assets": 3,
    "points": [[0] * 5 for _ in range(3)],
}
BATCH = "3e" * 12


def vote(choice="A", axis="layout"):
    prefs = ["layers", "evidence"]
    if choice == "B":
        prefs.reverse()
    if choice in ("tie", "skip"):
        prefs = [None, None]
    key = {
        "format": "af-duel-key-1",
        "pages": [
            {
                "page": 1,
                "bin": 1,
                "layouts": ["layers", "evidence"],
                "arms": ["first", "second"],
            }
        ],
        "batch": BATCH,
    }
    votes = {
        "format": "af-duel-1",
        "batch": BATCH,
        "votes": [
            {
                "page": 1,
                "bin": 1,
                "axis": axis,
                "choice": choice,
                "winner": prefs[0],
                "loser": prefs[1],
            }
        ],
    }
    return key, votes, ["architecture"]


@pytest.mark.parametrize(
    ("choice", "axis"),
    [("skip", "layout"), ("tie", "layout"), ("A", "overall"), ("B", "overall")],
)
def test_import_replaces_withdrawn_or_nonvisual_votes(tmp_path, choice, axis):
    with library(tmp_path, "demo", "project", "review") as f:
        record(f, *vote(), confirmed=True)
        assert record(f, *vote(choice, axis), confirmed=True) == 0
        assert entries(f) == [] and adapt(f, STYLE, "architecture")[0] == STYLE


def test_consent_duplicates_isolation_revision_and_deletion(tmp_path):
    with library(tmp_path, "demo", "project", "review") as f:
        with pytest.raises(ValueError):
            record(f, *vote(), confirmed=False)
        for _ in range(2):
            record(f, *vote(), confirmed=True)
        assert len(entries(f)) == 1
        assert adapt(f, STYLE, "architecture")[0]["points"][1] == [0, 0, -1, 0, 1]
        record(f, *vote("B"), confirmed=True)
        assert adapt(f, STYLE, "architecture")[0]["points"][1] == [0, 0, 1, 0, -1]
        assert adapt(f, STYLE, "tender")[0] == STYLE
        for u, s, a in [
            ("x", "project", "review"),
            ("demo", "x", "review"),
            ("demo", "project", "sales"),
        ]:
            with library(tmp_path, u, s, a) as separate:
                assert not entries(separate)
        forget(f, BATCH)
        assert not entries(f)
        assert suggest(f, "怎么排版", "memos")["suggestions"] == []


def test_no_names_vote_or_location_in_worker(tmp_path, monkeypatch):
    def substitute(docs, queries, _):
        assert docs == [personal.CUES["architecture"]]
        assert queries == ["检索组件"]
        return {"ranks": [[0]], "after_purge": 0}

    monkeypatch.setattr(recall, "memos", substitute)
    with library(tmp_path, "user", "prj", "sales") as f:
        record(f, *vote(), confirmed=True)
        assert suggest(f, "检索组件", "memos", strict=True)["suggestions"] == [
            "architecture"
        ]


def test_memos_failure_opt_in_only(monkeypatch, tmp_path):
    monkeypatch.delenv("AF_TRIAL_MEMOS_SRC", raising=False)
    with library(tmp_path, "user", "prj", "sales") as f:
        record(f, *vote(), confirmed=True)
        assert suggest(f, "检索")["used"] == "local"
        assert suggest(f, "检索", "memos")["used"] == "local"
        with pytest.raises(RuntimeError):
            suggest(f, "检索", "memos", strict=True)
        with pytest.raises(ValueError):
            suggest(f, "检索", "dense")


def test_malformed_and_scope_escape(tmp_path):
    with pytest.raises(ValueError), library(tmp_path, "../private", "team", "review"):
        pass
    (tmp_path / "foo").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError), library(tmp_path, "foo", "team", "review"):
        pass
    with library(tmp_path, "demo", "project", "review") as f:
        key, receipt, cues = vote()
        receipt["votes"][0]["winner"] = "brief"
        with pytest.raises(ValueError):
            record(f, key, receipt, cues, confirmed=True)
        with pytest.raises(ValueError):
            forget(f, "../a")
        save(f / (BATCH + ".json"), [{"raw": "unknown"}])
        with pytest.raises(ValueError):
            entries(f)


def test_profile_clamp_and_balance():
    _, x, _ = vote()
    _, y, _ = vote("B")
    assert personal.estimate(STYLE, x["votes"] + y["votes"]) == STYLE
    assert personal.estimate(STYLE, x["votes"] * 200)["points"][1] == [0, 0, -3, 0, 3]


def test_cli_uses_intended_action(tmp_path, monkeypatch, capsys):
    key, votes, cues = vote()
    for k, v in (
        ("key", key),
        ("votes", votes),
        ("cues", cues),
        ("question", "检索方案"),
        ("style.json", STYLE),
        ("metrics.json", {}),
    ):
        save(tmp_path / k, v)

    def invoke(*args):
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "personal",
                "--library",
                str(tmp_path),
                "--owner",
                "demo",
                "--space",
                "demo",
                "--audience",
                "review",
                *list(map(str, args)),
            ],
        )
        personal.main()
        return json.loads(capsys.readouterr().out)

    assert (
        invoke(
            "record",
            "--votes",
            tmp_path / "votes",
            "--key",
            tmp_path / "key",
            "--cues",
            tmp_path / "cues",
            "--confirm-human",
        )["batch_votes"]
        == 1
    )
    assert invoke("suggest", "--question", tmp_path / "question")["suggestions"] == [
        "architecture"
    ]
    assert (
        invoke(
            "profile",
            "--fit",
            tmp_path,
            "--cue",
            "architecture",
            "--out",
            tmp_path / "fresh",
        )["eligible"]
        == 1
    )
    assert invoke("forget", "--batch", BATCH)["remaining"] == 0


def test_ranking_without_evidence_and_ties():
    assert recall.ranks(recall.lexical(["技术架构"], ["xyz"])) == [[]]
    assert recall.fuse([[2, 1]], [[1, 2]]) == [[2, 1]]
    assert recall.fuse([[]], [[2]]) == [[2]]
    with pytest.raises(ValueError):
        recall.retrieve([], ["x"], None)


def test_visual_neighbours_not_autogrades():
    match = neighbours(np.eye(2), ["journey", "brief"], np.array([[0.7, 0.71]]))[0]
    assert match["ambiguous"] and match["nearest"][0]["layout"] == "brief"
    with pytest.raises(ValueError):
        neighbours(np.eye(2), ["brief"], np.eye(2))
    with pytest.raises(ValueError):
        audit(SimpleNamespace(preview="file:///sensitive"))
    old = {"score": 98, "issues": []}
    assert deteriorated(old, {"score": 98, "issues": ["margin"]})
    assert not deteriorated(old, {"score": 97.9, "issues": []})
    assert deteriorated(old, {"score": 95, "issues": []})
