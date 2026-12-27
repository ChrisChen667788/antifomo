"""Synthetic OCR payloads in a real isolated attachment workflow."""

from copy import deepcopy

import pytest
from app.services import commercial_v4_documents_extraction as extractor
from app.services import commercial_v4_ocr_guard as guard
from test_bid_documents import pdf
from test_commercial_v3_volumes import part
from test_commercial_v4_documents import Panel, file
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import channel  # noqa: F401
from test_r22_bids import desk  # noqa: F401


def sample(text, corrected):
    return {"id": "d", "digest": "pdf1"}, {
        "ref": "a",
        "location": "OCR 1.1",
        "page": 1,
        "mode": "ocr",
        "engine": "fixture",
        "text": text,
        "confidence": 0.96,
        "bbox": [0.1, 0.2, 0.4, 0.1],
        "correction": {"id": "request1", "value": corrected},
    }


@pytest.mark.parametrize(
    "text",
    [
        "报价 1O00 元",
        "金额：O123元",
        "USD 4l2",
        "2O25年12月1日",
        "日期 2026-02-29",
        "2026/01-12",
        "付款 ２０２６年２月３０日",
    ],
)
def test_ambiguous_glyphs_and_impossible_dates_remain_blocked(text):
    doc, row = sample(text, text)
    assert guard.assess(doc, row)["blocked"]


@pytest.mark.parametrize("confidence", [None, True, -1, 2, float("nan"), "0.9"])
def test_missing_or_invalid_score(confidence):
    assert guard.confidence(confidence) == 0


def test_linkage_and_old_review_do_not_authorise_changed_facts():
    doc, row = sample("报价100元", "报价200元")
    row["correction"]["review"] = {"actor": "second"}
    report = guard.assess(doc, row)
    assert report["needs_resubmit"] and not guard.verified(doc, row)
    row["correction"]["review"]["source_check"] = report["proof"]
    assert guard.verified(doc, row)
    assert not guard.verified({**doc, "digest": "other"}, row)
    assert not guard.verified(doc, {**row, "page": 2})
    assert not guard.verified(doc, {**row, "ref": "b"})
    assert not guard.verified(doc, {**row, "bbox": []})
    changed = deepcopy(row)
    changed["correction"]["value"] = "报价300元"
    assert not guard.verified(doc, changed)


def test_regular_review_unchanged_and_full_width_digit_alignment():
    doc, row = sample("Invoice USD ２３４５", "Confirmed USD 2345")
    assert not guard.assess(doc, row)["required"]
    assert guard.assess(doc, {**row, "confidence": 0.849})["required"]
    assert guard.assess(doc, {**row, "bbox": []})["required"]


def test_scanned_amount_review_replay_and_search(desk, monkeypatch):  # noqa: F811
    raw = pdf("Primary page")
    panel = Panel(desk)
    panel.source.register([part(raw)])
    panel.send("index", **file("1-1.pdf", raw))
    ocr = {
        "version": "synthetic",
        "png": "AA==",
        "lines": [
            {
                "text": "培训 报价 USD 1O00 日期 2026-02-30",
                "confidence": 0.45,
                "bbox": [0.1, 0.1, 0.8, 0.1],
            }
        ],
    }
    monkeypatch.setattr(extractor, "page", lambda *_args: ocr)
    panel.send("ocr", page=1, **file("1-1.pdf", raw))
    row = panel.doc["rows"][-1]
    assert "low" in row["inspection"]["flags"] and not row["usable"]

    def search():
        return panel.send("search", query="培训 under USD 1100")["search"]["groups"][0][
            "top"
        ]

    assert not search()
    ref = row["ref"]
    panel.send("correct", ref=ref, reason="Initial review", value=row["text"])
    old = panel.doc["rows"][-1]
    panel.send(
        "verify",
        "editor",
        ref=ref,
        proposal=old["correction"]["id"],
        reason="Reject impossible date",
        code=422,
    )
    panel.send(
        "correct",
        ref=ref,
        reason="Read the source",
        value="培训 报价 USD 1000 日期 2026-02-28",
    )
    proposed = panel.doc["rows"][-1]
    assert not search()
    fields = {
        "ref": ref,
        "proposal": proposed["correction"]["id"],
        "reason": "Read the PDF",
    }
    panel.send("verify", "editor", **fields, code=422)
    panel.send(
        "verify",
        "editor",
        **fields,
        source_check=old["inspection"]["proof"],
        checked_facts="USD 1000 2026-02-28",
        code=422,
    )
    proof = proposed["inspection"]["proof"]
    panel.send(
        "verify",
        "editor",
        **fields,
        source_check=proof,
        checked_facts="USD 100 2026-02-28",
        code=422,
    )
    panel.send(
        "verify",
        "editor",
        **fields,
        source_check=proof,
        checked_facts="USD 1000 2026-02-28",
    )
    assert panel.doc["rows"][-1]["text"] == row["text"]
    assert search() == [ref]
