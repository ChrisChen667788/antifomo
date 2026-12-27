"""Existing CRM reader and independent synthetic SQLite ledger. No HTTP listener."""

import os
import sys
from pathlib import Path

import pytest

if os.getenv("AF_CRM_EXPORT_TEST") != "1" or os.getenv("DATABASE_URL") != "sqlite://":
    pytest.skip("requires isolated CRM fixtures", allow_module_level=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/tests"))
from app.services.commercial_crm_match import granted
from crm import execute
from test_commercial_crm_loopback import Ledger
from test_commercial_r15_crm_match import Reader, candidate


def test_fixture_reader_and_lost_write_receipt(tmp_path):
    sid = "b762fce2-c347-469d-8cc5-7b7ed94ae17c"
    reader = Reader(sid)
    assert granted(reader, sid)
    s = {"space_id": sid, "system": reader.system, "environment": reader.environment}
    reader.items = [candidate()]
    rows = reader.candidates(
        sid,
        dict.fromkeys(
            [
                "account_name",
                "identifier_scheme",
                "identifier_value",
                "opportunity_title",
                "lots",
            ]
        ),
    )
    result = execute(
        "inspect",
        {
            "scope": s,
            "object_type": "account",
            "expected": {"name": "text", "amount": "number"},
            "permissions": ["account_lookup"],
            "samples": rows,
        },
    )
    assert not result["samples"][0]["issues"] and reader.writes == 0
    assert rows[0]["contact"] not in str(result) and rows[0]["name"] not in str(result)
    ledger = Ledger(tmp_path / "synthetic.sqlite")
    request = {
        "space_id": sid,
        "field": "case_status",
        "value": "waiting",
        "request_id": "original-request",
        "external_id": "test-ticket",
        "expected_revision": "1",
    }
    data = {"scope": s, "request": request}
    # Simulate a pre-existing transaction whose client missed the response.
    ledger.invoke("write", request)
    assert execute("retry", data)["action"] == "query_original"
    looked_up = ledger.invoke("lookup", request)
    matched = execute("retry", {**data, "lookup": looked_up, "lookup_scope": s})
    assert matched["action"] == "settled" and not matched["automatic_retry"]
    assert ledger.state() == ("waiting", 2, 1)
