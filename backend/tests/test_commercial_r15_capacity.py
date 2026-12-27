"""Short simulation with independently fixed latency and reader identities."""

import json
from datetime import datetime, UTC, timedelta
from pathlib import Path
from copy import deepcopy
import pytest
from app.services import commercial_capacity_rehearsal as bench
from app.services.commercial_pilot_capacity import readiness


def data():
    root = Path(__file__).resolve().parents[2] / "docs/r15/runs/2.154.1"
    return json.loads((root / "bundle" / "observations.json").read_bytes())


def test_three_parts_separate_wrong_content_and_overlap(tmp_path, monkeypatch):
    log = data()
    scope = log["scope"]
    scope["registered_at"] = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    scope["until"] = datetime.now(UTC).isoformat()
    base = datetime.now(UTC) - timedelta(days=1)
    for n, run in enumerate(log["rounds"]):
        for i, row in enumerate(run["observations"]):
            start = base + timedelta(seconds=100 * n + i // 4)
            row["started_at"] = start.isoformat()
            row["finished_at"] = (start + timedelta(milliseconds=600 if i % 20 == 19 else 400)).isoformat()
    for key, seconds in zip(
        ["backup_at", "last_consistent_at", "started_at", "verified_at"], [301, 301, 302, 303]
    ):
        log["recovery"][key] = (base + timedelta(seconds=seconds)).isoformat()
    out = bench.evaluate(log)
    assert out["passed"] and all(row["p95_ms"] == 400 and row["concurrency"] == 4 for row in out["rounds"])
    assert (
        sum(row["endpoints"][key]["requests"] for row in out["rounds"] for key in bench.ENDPOINTS[:2])
        == 120
    )
    invalid = deepcopy(log)
    for row in invalid["rounds"][0]["observations"]:
        if row["endpoint"] == "quality":
            row["reader"] = "admin"
    result = bench.evaluate(invalid)
    assert result["rounds"][0]["concurrency"] == 1 and not result["passed"]
    wrong = deepcopy(log)
    wrong["rounds"][1]["observations"][23]["scope_and_content_verified"] = False
    result = bench.evaluate(wrong)
    assert result["rounds"][1]["endpoints"]["quality"]["unexpected_failures"] == 1 and not result["passed"]
    assert bench.peak([(0, 1, "A", True), (1, 2, "B", True)]) == 1
    duplicate = deepcopy(log)
    duplicate["rounds"][0]["observations"][0]["request_id"] = log["rounds"][1]["observations"][0][
        "request_id"
    ]
    with pytest.raises(ValueError):
        bench.evaluate(duplicate)
    log["scope"]["rpo_s"] = 0
    assert bench.evaluate(log)["restore"]["checks"] == {"rto": True, "rpo": False, "authorization": True}
    log["scope"]["rto_s"] = 0
    assert not bench.evaluate(log)["restore"]["checks"]["rto"]
    monkeypatch.setenv("COMMERCIAL_CAPACITY_EVIDENCE_DIR", str(tmp_path))
    sid, pid = scope["space_id"], scope["pilot_id"]
    path = tmp_path / f"rehearsal-{sid}-{pid}.json"
    path.write_text(json.dumps(log))
    result = readiness(sid, pid)
    assert (
        not result["ready"]
        and result["rehearsal"]["status"] == "passed"
        and not result["rehearsal"]["passed"]
    )
    log["scope"]["pilot_id"] = sid
    path.write_text(json.dumps(log))
    assert readiness(sid, pid)["rehearsal"]["status"] == "invalid"


def test_quarantine_missing_delta_and_actual_three_round_floor():
    with pytest.raises(ValueError):
        bench.validate_restore({}, None)
    raw = data()
    result = bench.evaluate(raw)
    assert result["passed"]
    raw["recovery"]["revoked_visible"] = 1
    assert not bench.evaluate(raw)["passed"]
    raw["recovery"]["revoked_visible"] = 0
    raw["recovery"]["digests_match"] = False
    assert not bench.evaluate(raw)["passed"]
