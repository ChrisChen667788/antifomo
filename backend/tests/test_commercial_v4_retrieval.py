"""Synthetic attachment search; the optional model is a four-token arithmetic fixture."""

import json
from datetime import UTC, datetime

from app.services import commercial_v4_retrieval as search
from test_bid_documents import paragraph, word
from test_commercial_v4_documents import Panel, file
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import channel  # noqa: F401
from test_r22_bids import desk  # noqa: F401


def samples(*items):
    return {
        str(i): {
            "ref": str(i),
            "text": text,
            "negative": bool(search.NEGATIVE.search(text)),
            "volume": "v",
        }
        for i, text in enumerate(items)
    }


def test_432_433_identifiers_amounts_and_time_zone():
    rows = samples("A-001 bid", "A-01", "A001", "A-001/V2")
    result = search.rank(rows, "A-001", "", [], {})
    assert result["top"] == ["0"]
    assert result["approximate"] == ["1", "2"]
    limits, _ = search.conditions(
        "下月前、少于 100 万", datetime(2026, 12, 31, 17, tzinfo=UTC), "Asia/Shanghai"
    )
    assert limits == {"before": "2027-02-01", "below": "1000000", "currency": "CNY"}
    assert search.allowed("2027-01-31 99万元", limits)
    assert not search.allowed("2027-01-31 100万元", limits)
    assert not search.allowed("2027-01-31 USD 12", limits)
    assert not search.allowed("2027-02-01 99万元", limits)


def test_437_438_late_rerank_budget_preserves_order_and_counterexample():
    rows = samples(
        *(f"Training passed {i}" for i in range(16)),
        *("Training failed " + "X" * 1150 for _ in range(8)),
    )
    plain = search.rank(rows, "Training", "", [], {})
    checked = search.rank(rows, "Training", "", [], {}, rerank=True)
    assert checked["reranked"] == 0 and checked["top"] == plain["top"]
    assert checked["conflict"]


def test_430_431_434_435_436_439_440_441_442_443_444_project_chain(
    desk,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    monkeypatch.delenv("AF_DOCUMENT_EMBEDDINGS", raising=False)
    panel = Panel(desk)
    panel.source.new("General training")
    raw = word(paragraph("Training") + paragraph("Delivery") + paragraph("行业信息化"))
    panel.send("index", **file("terms.docx", raw))
    target = panel.doc["rows"][0]["ref"]
    panel.send("case", query="Training", expected=target)
    panel.send("case", query="NoSuchItem")
    evaluation = panel.send("evaluate")["evaluation"]
    assert evaluation["runs"]["lexical"]["hits"] == 1
    assert (
        evaluation["runs"]["lexical"]["n"] == 2
        and evaluation["runs"]["lexical"]["refused"] == 1
    )
    panel.send(
        "alias",
        "editor",
        domain="IT",
        term="Digital",
        translation="信息化",
        reason="Term register",
    )
    record = panel.state["retrieval"]["aliases"][0]
    assert not panel.send("search", query="Digital", domain="IT", expand=True)[
        "search"
    ]["groups"][0]["top"]
    panel.send("approve_alias", entry=record["id"])
    assert not panel.send("search", query="Digital", domain="Bank", expand=True)[
        "search"
    ]["groups"][0]["top"]
    found = panel.send("search", query="Digital", domain="IT", expand=True)["search"][
        "groups"
    ][0]
    assert found["top"] and not found["original"]
    assert (
        panel.send("search", query="Training and Delivery and Insurance")["search"][
            "status"
        ]
        == "insufficient"
    )
    assert not panel.send(
        "search", query="Training", historical="2025-01-01T00:00:00Z"
    )["search"]["groups"][0]["top"]
    assert (
        panel.send("search", query="course", hybrid=True)["search"]["path"]
        == "fallback"
    )
    model = tmp_path / "vectors.json"
    model.write_text(
        json.dumps(
            {
                "dimension": 2,
                "vectors": {
                    "training": [1, 0],
                    "course": [1, 0],
                    "delivery": [0, 1],
                    "信息": [0, 1],
                },
            }
        )
    )
    monkeypatch.setenv("AF_DOCUMENT_EMBEDDINGS", str(model))
    panel.send("build")
    panel.send("build")
    assert panel.state["retrieval"]["indices"]["shadow"]["count"] == 3
    panel.send("activate")
    found = panel.send("search", query="course", hybrid=True)["search"]
    assert found["path"] == "hybrid" and found["groups"][0]["top"] == [target]
    panel.send("index", **file("new.docx", word(paragraph("Training extra"))))
    assert (
        panel.send("search", query="course", hybrid=True)["search"]["path"]
        == "fallback"
    )
    panel.source.new("Alternate scope", lot="B")
    panel.send("index", **file("other.docx", word(paragraph("Training both"))))
    assert (
        len(panel.send("search", query="Training")["search"]["groups"][0]["clarify"])
        == 2
    )
    panel.source.new("Withdrawn scope", lot="B", replaces=panel.source.book["id"])
    lookup = panel.send("search", query="Training")["search"]["groups"][0]
    assert not lookup["clarify"] and lookup["count"] == 2
    panel.send("purge")
    assert not panel.state["retrieval"]["indices"]["active"]


def _snapshot(*texts):
    return {
        "documents": [
            {
                "id": "doc",
                "volume": "vol",
                "indexed_at": "2026-01-01T00:00:00+00:00",
                "rows": [
                    dict(
                        row,
                        location=f"document/p.{n}",
                        page=None,
                        mode="text",
                        effective=row["text"],
                        usable=True,
                    )
                    for n, row in enumerate(samples(*texts).values())
                ],
            }
        ]
    }


def test_436_local_windows_free_space_and_preserve_different_origins():
    base = "Training records require independent verification before signoff"
    doc = _snapshot(
        "Sample: " + base,
        base + " for field use",
        base + " failed",
        base + " 30 days",
        base + " 60 days",
        base,
        base,
        base,
    )
    source = doc["documents"][0]["rows"]
    source[6]["page"] = 2
    source[7]["page"] = 2
    source[7]["sheet"] = "Payments"
    rows = search.corpus(doc)
    result = search.rank(rows, "Training", "", [], {})
    assert result["raw_count"] == 8 and result["count"] == 7
    assert result["overlaps"] == [{"anchor": "0", "refs": ["1"]}]
    assert "2" in result["top"] and "4" in result["top"]
    assert result["conflict"]
    # Inverse score order folds the earlier window and keeps its reference.
    assert search._distinct(["1", "0"], rows) == (["1"], {"1": ["0"]})
    rows["1"]["document"] = "other"
    assert search._distinct(["1", "0"], rows)[0] == ["1", "0"]
    source[1]["usable"] = False
    assert search.rank(search.corpus(doc), "Training", "", [], {})["collapsed"] == 0


def test_436_no_transitive_or_cross_table_folds():
    value = "Training requires a manager and an independent quality reviewer"
    doc = _snapshot(value, value, value, value, value)
    rows = doc["documents"][0]["rows"]
    rows[-1]["location"] = "document/tbl.1/tr.1/tc.1"
    visible = search.corpus(doc)
    overlap = search.rank(visible, "Training", "", [], {})
    assert overlap["top"] == ["0", "4"]
    assert overlap["collapsed"] == 3
    rows[1]["usable"] = False
    rows[3]["mode"] = "deleted"
    assert search.rank(search.corpus(doc), "Training", "", [], {})["collapsed"] == 0


def test_439_history_requires_page_access_and_completed_ocr_review():
    source = _snapshot(*["Training"] * 5)
    rows = source["documents"][0]["rows"]
    for row in rows:
        row.update(
            usable=False,
            edge={"action": "supersede", "published": "2026-02-01T00:00:00+00:00"},
        )
    rows[1].update(issue="page_uncertain")
    rows[2].update(mode="hidden")
    rows[3].update(
        mode="ocr",
        verified=True,
        correction={
            "at": "2026-01-02T00:00:00+00:00",
            "review": {"at": "2026-01-12T00:00:00+00:00"},
        },
    )
    rows[4].update(mode="ocr", verified=False)
    assert set(search.corpus(source, datetime(2026, 1, 10, tzinfo=UTC))) == {"0"}
    assert set(search.corpus(source, datetime(2026, 1, 14, tzinfo=UTC))) == {"0", "3"}
    assert not search.corpus(source)


def test_436_443_bad_vector_shape_or_unknown_terms_fall_back(monkeypatch):
    from types import SimpleNamespace

    snapshot = _snapshot("Training and Delivery")
    rows = search.corpus(snapshot)
    model = {"id": "m", "dimension": 2, "vectors": {"training": [1, 0]}}
    index = {
        "id": "m",
        "tokenizer": search.TOKENIZER,
        "dimension": 2,
        "mark": search.mark(rows),
        "vectors": {"0": [1, 0]},
    }
    monkeypatch.setattr(search, "_model", lambda: model)
    cmd = SimpleNamespace(
        volume=None,
        historical=None,
        filters=False,
        hybrid=True,
        expand=False,
        domain="",
        rerank=False,
        query="Training",
    )

    def run():
        return search.query(cmd, {"active": index}, snapshot, None, datetime.now(UTC))

    assert run()["path"] == "hybrid"
    cmd.query = "Training and Delivery"
    assert run()["path"] == "partial"
    cmd.query = "Delivery"
    assert run()["path"] == "fallback"
    cmd.query = "Training"
    for bad in (None, [0, 0], [1], [0, 1, 0], ["bad", 0], [float("nan"), 0]):
        index["vectors"]["0"] = bad
        result = run()
        assert result["path"] == "fallback"
        assert result["groups"][0]["top"] == ["0"]


def test_436_crossing_windows_require_direct_overlap_not_transitive_similarity():
    text = "Training" + "abcdefghij" * 4 + "SomethingImportant"
    doc = _snapshot(text[:40], text[10:50], text[20:60])
    result = search.rank(search.corpus(doc), "", "", [], {})
    assert result["top"] == ["0", "2"]
    assert result["overlaps"] == [{"anchor": "0", "refs": ["1"]}]
    same = "Training records require independent verification"
    for pair in [
        (same, same + " for production"),
        (same + " 1 USD", same + " 1 GBP"),
        (same, same + " 试点"),
    ]:
        assert (
            search.rank(search.corpus(_snapshot(*pair)), "Training", "", [], {})[
                "collapsed"
            ]
            == 0
        )


def test_filter_http_attachment_repair_without_revision_change(desk):  # noqa: F811
    panel = Panel(desk)
    panel.source.new("General training")
    raw = word(
        paragraph("Training USD 80 due 2026-09-20")
        + paragraph("Training GBP 60 due 2026-10-01")
        + paragraph("Training USD 120 due 2027-01-01")
    )
    panel.send("index", **file("terms.docx", raw))
    revision = panel.state["revision"]
    conflict = panel.send("search", query="Training under USD 100 GBP")["search"]
    assert conflict["issue"] == "mixed_currency" and not conflict["groups"]
    result = panel.send(
        "search", query="Training under USD 100 before 2027-01-01"
    )["search"]
    assert result["eligible"] == 1 and result["accessible"] == 3
    assert result["groups"][0]["top"] == [panel.doc["rows"][0]["ref"]]
    relaxed = panel.send("search", query=result["facets"][0]["without"])["search"]
    assert relaxed["groups"][0]["count"] == 2
    assert panel.state["revision"] == revision
