"""Opt-in isolated HTTP test using a fresh SQLite workspace and generated PDFs."""

import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

if os.getenv("AF_CLAUSES_EXPORT_TEST") != "1":
    pytest.skip("requires isolated backend fixtures", allow_module_level=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend" / "tests"))
from clauses import review
from clauses_lots import audit
from test_commercial_v3_volumes import (  # noqa: F401
    channel,
    desk,
    part,
    pdf,
    reader,
    team,
)


def test_generated_pdf_across_two_parts(reader):  # noqa: F811
    raw1 = pdf("T1 | 5 | supply switches continued on next page")
    raw2 = pdf("T1 | 5 | continued from previous page and adapters")
    reader.register([part(raw1), part(raw2, 2, 2)])
    reader.parse(raw1)
    reader.parse(raw2, part=2)
    view = reader.read()
    vol = view["volumes"][0]
    plan = {
        "basis": view["basis"],
        "revision": view["revision"],
        "groups": [
            {
                "volume": vol["id"],
                "lot": "A",
                "column": 3,
                "refs": [row["ref"] for row in vol["rows"]],
            }
        ],
    }
    report = review(view, plan, now=datetime.now(UTC))
    assert report["manual"] == 0, report
    row = report["items"][0]
    assert row["joined"] == "supply switches and adapters"
    assert [(p["page"], p["part"], p["physical_page"]) for p in row["pages"]] == [
        (1, 1, 1),
        (2, 2, 1),
    ]


def test_live_row_approval_alone_does_not_grant_any_other_lot(reader):  # noqa: F811
    reader.new("We must provide a certificate for A")
    reader.proof("Shared", lots=["A", "B"])
    pid = reader.data["proofs"][0]["id"]
    reader.respond(rule={"kind": "licence"}, proofs=[pid])
    reader.review()
    reader.new("We must provide a certificate for B", lot="B")
    reader.respond(rule={"kind": "licence"}, proofs=[pid])
    reader.review()
    view = reader.read()
    a = view["volumes"][0]
    row = a["rows"][0]
    now = datetime.now(UTC)
    grant = {
        "id": str(uuid4()),
        "volume": a["id"],
        "ref": row["ref"],
        "lot": a["lot"],
        "proof": pid,
        "digest": view["proofs"][0]["digest"],
        "reviewer": row["review"]["actor"],
        "expires": (now + timedelta(days=2)).isoformat(),
        "decision": "confirm",
    }
    ledger = {"basis": view["basis"], "revision": view["revision"], "entries": [grant]}
    report = audit(view, ledger, now=now)
    assert report["counts"] == {"matched": 1, "needs_review": 1}, report
    assert report["items"][1]["issues"] == ["missing_lot_ack"]
