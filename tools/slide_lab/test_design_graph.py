import json
from dataclasses import replace
from io import BytesIO

import pytest
from PIL import Image

from .catalog import save
from .decision import recall, vote, withdraw
from .design_graph import query
from .design_graph_trial import SOURCE, TARGET, _sample, stages
from .personal import library


def _render(color):
    data = BytesIO()
    Image.new("RGB", (320, 180), color).save(data, "PNG")
    return data.getvalue()


def _cast(root, **fields):
    return vote(
        root,
        SOURCE,
        **{
            "selected": _render("green"),
            "rejected": _render("white"),
            "family": "f",
            "cue": "handover",
            "confirmed": True,
            "shared": True,
            **fields,
        },
    )


def _journal(root, *rows):
    with library(root, SOURCE.owner, SOURCE.space, SOURCE.audience) as d:
        save(d / "decisions.v1", rows)


def test_actual_intake_uses_explicit_final_and_last_decision(tmp_path):
    first = _cast(tmp_path, reason=["icon"], change="reflow", final=_render("blue"))
    graph = query(tmp_path, SOURCE)
    assert graph["summary"]["adopted"] == 1
    assert (
        graph["stories"][0]["adopted"] != graph["stories"][0]["history"][0]["selected"]
    )
    assert graph["summary"]["actions"] == {"reflow": 1}
    second = _cast(
        tmp_path,
        supersedes=first,
        selected=_render("white"),
        rejected=_render("green"),
        reason=["tone"],
    )
    after = query(tmp_path, TARGET, transfer=True, cue="handover", reason="tone")
    (story,) = after["stories"]
    assert [r["id"] for r in story["history"]] == [first, second]
    assert story["adopted"] is None
    assert after["summary"]["adopted"] == 0
    assert after["summary"]["reasons"] == {"tone": 1}
    assert after["summary"]["actions"] == {}
    assert not query(tmp_path, SOURCE, reason="icon")["stories"]
    assert not query(tmp_path, SOURCE, cue="architecture")["stories"]
    assert not query(tmp_path, SOURCE, change="reflow")["stories"]
    assert all(e["type"] != "ADOPTED" for e in after["edges"])
    assert sum(e["type"] == "SUPERSEDES" for e in after["edges"]) == 1
    assert "pixels" not in json.dumps(after) and "delta" not in json.dumps(after)
    withdraw(tmp_path, SOURCE, second)
    assert not query(tmp_path, SOURCE)["nodes"]
    assert not query(tmp_path, TARGET, transfer=True)["stories"]


def test_only_opted_in_transfer_and_no_retained_snapshots(tmp_path):
    first = _cast(tmp_path)
    assert not query(tmp_path, TARGET)["stories"]
    assert query(tmp_path, TARGET, transfer=True)["stories"]
    for k, value in (
        ("owner", "other"),
        ("space", "other"),
        ("client", "other"),
        ("industry", "other"),
        ("audience", "sales"),
    ):
        assert not query(tmp_path, replace(TARGET, **{k: value}), transfer=True)[
            "nodes"
        ]
    withdraw(tmp_path, SOURCE, first, erase=True)
    assert not query(tmp_path, TARGET, transfer=True)["nodes"]
    assert not query(tmp_path, SOURCE)["stories"]


def test_partial_time_replay_and_regrant_does_not_restore_prefix(tmp_path):
    a = _sample("same", 1)
    b = _sample("same", 2, prior=a, shared=False)
    c = _sample("same", 3, prior=b)
    d = _sample("same", 4, prior=c, reason=["balance"], change="layout")
    future = _sample("same", 2**50, prior=d, reason=["brand"])
    _journal(tmp_path, a, b, c, d, future)
    for at in range(6):
        for scope in (SOURCE, TARGET):
            graph = query(tmp_path, scope, at=at, transfer=True)
            assert {s["history"][-1]["id"] for s in graph["stories"]} == {
                r["id"] for r in recall(tmp_path, scope, at=at, transfer=True)
            }
    full = query(tmp_path, TARGET, transfer=True, at=2**51)
    assert [r["id"] for r in full["stories"][0]["history"]] == [c["id"], d["id"]]
    assert all(row["id"] not in json.dumps(full) for row in (a, b, future))


def test_stale_chains_and_untrusted_filters_rejected(tmp_path):
    for kwargs in (
        {"transfer": 1},
        {"at": True},
        {"at": -2},
        {"reason": "client"},
        {"change": "raw"},
        {"cue": "private"},
    ):
        with pytest.raises(ValueError):
            query(tmp_path, SOURCE, **kwargs)
    _journal(tmp_path, _sample("a", 1), _sample("a", 2))
    with pytest.raises(ValueError, match="broken history"):
        query(tmp_path, SOURCE)


def test_synthetic_transcript_and_graph_closure(tmp_path):
    records = dict(stages(tmp_path))
    assert records["clear"]["nodes"] == []
    before = records["correction"]
    assert before["summary"]["projects"] == 2
    assert before["summary"]["reasons"] == {"tone": 2, "balance": 1}
    assert before["summary"]["adopted"] == 1
    for graph in records.values():
        ids = {n["id"] for n in graph["nodes"]}
        assert len(ids) == len(graph["nodes"])
        assert all(e["source"] in ids and e["target"] in ids for e in graph["edges"])
        assert sum(e["type"] == "CURRENT" for e in graph["edges"]) == len(
            graph["stories"]
        )
        assert (
            sum(e["type"] == "ADOPTED" for e in graph["edges"])
            == graph["summary"]["adopted"]
        )


def test_compare_current_permission_and_revised_vs_new(tmp_path):
    from .design_graph import compare

    a = _sample("a", 1)
    correction = _sample(
        "a",
        3,
        prior=a,
        selected=a["rejected"],
        rejected=a["selected"],
        final="a" * 32,
        reason=["tone"],
        change="reflow",
    )
    b = _sample("b", 2)
    _journal(tmp_path, a, b, correction)
    report = compare(tmp_path, TARGET, before=1, after=3, transfer=True)
    assert report["transitions"] == {
        "new": 1,
        "reversed": 1,
        "revised": 1,
        "reason_changed": 1,
        "action_changed": 1,
        "adoption_changed": 1,
    }
    assert report["before"]["subjects"] == 1 and report["after"]["subjects"] == 2
    _journal(
        tmp_path, a, b, correction, _sample("a", 4, prior=correction, shared=False)
    )
    now = compare(tmp_path, TARGET, before=1, after=3, transfer=True)
    assert now["transitions"] == {"new": 1}
    assert now["before"]["subjects"] == 0 and now["after"]["subjects"] == 1
    for before, after in ((-1, 2), (1, 1), (3, 2), (True, 3), (0, "4")):
        with pytest.raises(ValueError):
            compare(tmp_path, TARGET, before=before, after=after)


def test_demo_checks_native_receipt_and_never_embeds_extra_fields(tmp_path):
    from .design_graph_demo import page

    seq = dict(stages(tmp_path))
    seq["restart"] = seq["correction"]
    payload = {
        "synthetic_only": True,
        "memos": "2.0.36",
        "tcp": False,
        "example": seq["correction"],
        "counts": {"reason_queries": 21},
        "postgres": "demo",
        "pgvector": "test",
        "stages": {
            k: {**g["summary"], "nodes": len(g["nodes"]), "edges": len(g["edges"])}
            for k, g in seq.items()
        },
        "other": "do-not-embed",
    }
    html = page(payload, tmp_path)
    assert "do-not-embed" not in html and "采用 C 稿" in html
    assert html.count("<button ") == 7
    payload["stages"]["restart"]["nodes"] = 0
    with pytest.raises(ValueError, match="counts differ"):
        page(payload, tmp_path)


def test_local_summary_cli_is_read_only(tmp_path, monkeypatch, capsys):
    import sys

    from .design_graph import main

    _journal(tmp_path, _sample("a", 1))
    journal = next(tmp_path.rglob("decisions.v1"))
    before = journal.read_bytes()
    args = ["graph", "--root", str(tmp_path)]
    for key in SOURCE.__annotations__:
        args.extend(["--" + key, getattr(SOURCE, key)])
    monkeypatch.setattr(sys, "argv", [*args, "--summary"])
    main()
    result = json.loads(capsys.readouterr().out)
    assert result["subjects"] == 1 and "stories" not in result
    monkeypatch.setattr(sys, "argv", [*args, "--at", "2", "--compare-from", "0"])
    main()
    assert json.loads(capsys.readouterr().out)["transitions"] == {"new": 1}
    assert journal.read_bytes() == before
