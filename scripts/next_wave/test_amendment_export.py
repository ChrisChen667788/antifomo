"""Explicit opt-in for an isolated, generated PDF and SQLite HTTP workspace."""

import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

if os.getenv("AF_AMENDMENT_EXPORT_TEST") != "1":
    pytest.skip("requires isolated backend fixtures", allow_module_level=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend" / "tests"))

from amendment import fixture
from amendment_impact import ImpactPlan, evaluate, sha
from test_commercial_v3_volumes import channel, desk, reader, team  # noqa: F401


def test_live_approved_row_becomes_uncovered_when_deadline_changes(reader):  # noqa: F811
    reader.new("A-1 commercial terms", "TECH-09 must provide a certificate")
    reader.proof("Synthetic", end="2027-01-31")
    pid = reader.data["proofs"][0]["id"]
    reader.respond(index=1, rule={"kind": "licence"}, proofs=[pid])
    reader.review(index=1)
    view = reader.read()
    vol = view["volumes"][0]
    a, b = vol["rows"]
    d = fixture()
    for k in ("ledger", "plan"):
        d[k].update(basis=view["basis"], revision=view["revision"])
    d["ledger"]["entries"][0].update(
        volume=vol["id"],
        ref=b["ref"],
        proof=pid,
        reviewer=b["review"]["actor"],
        digest=view["proofs"][0]["digest"],
    )
    d["books"]["items"][0]["volume"] = vol["id"]
    pin = d["plan"]["answers"][0]
    pin["volume"] = vol["id"]
    for target, row in zip(pin["targets"], (a, b), strict=True):
        target.update(ref=row["ref"], text_sha256=sha(row["text"]))
    d["plan"]["owners"] = [dict(d["plan"]["owners"][1], actor=b["owner"])]
    result = evaluate(
        view,
        d["ledger"],
        d["answers"],
        ImpactPlan.model_validate(d["plan"]),
        datetime(2026, 10, 2, tzinfo=UTC),
        d["books"],
    )
    row = result["extensions"][0]["rows"][0]
    assert row["periods"][0]["before"] == []
    assert "deadline" in row["periods"][0]["new_gaps"]
    assert result["targets"][0]["quote_row"] == 1
    assert result["targets"][1]["page"] == 2
    assert len(result["pending_notifications"]) == 1
    assert result["sent"] == 0
