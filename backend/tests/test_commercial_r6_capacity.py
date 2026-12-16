"""Schema-level validation using fixture receipts only; this test starts no workloads."""

import json
from datetime import timedelta, datetime, timezone
from uuid import uuid4

from app.services import commercial_pilot_capacity as cap


def test_capacity_receipt_profile_duration_and_target_identity(tmp_path, monkeypatch):
    sid, pid = uuid4(), uuid4()
    monkeypatch.setenv("COMMERCIAL_CAPACITY_EVIDENCE_DIR", str(tmp_path))
    monkeypatch.setenv("COMMERCIAL_TARGET_DEPLOYMENT_ID", "test-deployment")
    assert not cap.readiness(sid, pid)["ready"]
    for version in ("2.20", "2.21"):
        data = json.loads((cap.BASELINE / f"{version}-capacity-30m.json").read_text())
        path = tmp_path / f"{version}-capacity-24h.json"
        path.write_text(json.dumps(data))
        assert cap.readiness(sid, pid)["checks"][version]["status"] == "invalid"
        data["segment_started_at"] = (
            datetime.now(timezone.utc) - timedelta(days=2)
        ).isoformat()
        data.update(
            target_seconds=86400,
            continuous_observed_seconds=86400,
            max_heartbeat_gap_seconds=125,
            updated_at=(
                datetime.fromisoformat(data["segment_started_at"]) + timedelta(days=1)
            ).isoformat(),
        )
        data["deployment"].update(
            duration_seconds=86400, interval_seconds=60, workers=2, max_gap_seconds=125
        )
        path.write_text(json.dumps(data))
        # Merely relabelling the old 30-minute observations cannot cover the 24-hour span.
        assert cap.readiness(sid, pid)["checks"][version]["status"] == "invalid"
        data.update(
            continuous_cycles=1441,
            total_cycles=1441,
            jobs=2882,
            successful_jobs=2520,
            injected_failures=242,
            verified_cancellations=120,
        )
        path.write_text(json.dumps(data))
        # A plausible summary still lacks the raw cycles and their version binding.
        assert cap.readiness(sid, pid)["checks"][version]["status"] == "missing"
    target = dict(
        space_id=str(sid),
        pilot_id=str(pid),
        deployment_id="test-deployment",
        status="passed",
        environment="target",
        measured_at=datetime.now(timezone.utc).isoformat(),
        reviewed_by="fixture",
        requests=120,
        concurrency=4,
        requested_concurrency=4,
        p95_ms=300,
        budget_p95_ms=500,
        unexpected_failures=0,
    )
    file = tmp_path / f"target-{sid}-{pid}.json"
    file.write_text(json.dumps({**target, "space_id": str(uuid4())}))
    assert cap.readiness(sid, pid)["checks"]["target"]["status"] == "invalid"
    file.write_text(json.dumps({**target, "p95_ms": 700}))
    assert cap.readiness(sid, pid)["checks"]["target"]["status"] == "invalid"
    file.write_text(json.dumps(target))
    checked = cap.readiness(sid, pid)
    assert not checked["ready"]
    assert len(checked["checks"]["target"]["sha256"])==64


def test_target_receipt_uses_each_endpoints_actual_overlapping_readers(
    tmp_path, monkeypatch
):
    from pathlib import Path
    import pytest

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import r6_target_load_receipt as calc

    sid, pid = uuid4(), uuid4()
    scope = dict(
        space_id=str(sid),
        pilot_id=str(pid),
        environment="target",
        deployment_id="fixture",
        registered_at="2025-01-01T11:55:00+00:00",
        requests_per_endpoint=2,
        requested_concurrency=2,
        budget_p95_ms=500,
    )
    rows = [
        dict(
            endpoint=k,
            request_id=k + str(i),
            reader="actor" + str(i),
            status_code=200,
            started_at="2025-01-01T12:00:00+00:00",
            finished_at="2025-01-01T12:00:00.4+00:00",
            scope_and_content_verified=True,
        )
        for k in calc.ENDPOINTS
        for i in range(2)
    ]
    log = {**{k: scope[k] for k in calc.SCOPE}, "observations": rows}
    receipt = calc.summarize(scope, log, "fixture")
    monkeypatch.setenv("COMMERCIAL_TARGET_DEPLOYMENT_ID", "fixture")
    assert cap.target_load(receipt, sid, pid)
    # A passed summary must agree with both endpoints before the UI can approve expansion.
    for patch in ({"passed": False}, {"requests": 1}, {"concurrency": 1}, {"p95_ms": 600},
                  {"unexpected_failures": 1}, {"requests": True}):
        bad_rows = {**receipt["endpoints"], "quality": {**receipt["endpoints"]["quality"], **patch}}
        assert not cap.target_load({**receipt, "endpoints": bad_rows}, sid, pid)
    for patch in ({"requests": 5}, {"p95_ms": 399}, {"requests_per_endpoint": 3},
                  {"registered_at": "2025-01-02T00:00:00+00:00"},
                  {"endpoints": {"quality": receipt["endpoints"]["quality"]}}):
        assert not cap.target_load({**receipt, **patch}, sid, pid)
    legacy_details = {k: v for k, v in receipt.items() if k != "requests_per_endpoint"}
    assert cap.target_load(legacy_details, sid, pid)
    rows[-1]["reader"] = rows[-2]["reader"]
    assert calc.summarize(scope, log, "fixture")["status"] == "failed"
    rows[-1]["reader"] = "actor1"
    rows[-1]["finished_at"] = "2025-01-01T12:00:00.6+00:00"
    assert calc.summarize(scope, log, "fixture")["status"] == "failed"
    rows[-1]["status_code"] = 0
    assert calc.summarize(scope, log, "fixture")["unexpected_failures"] == 1
    rows[-1]["request_id"] = rows[0]["request_id"]
    with pytest.raises(ValueError, match="duplicate"):
        calc.summarize(scope, log, "fixture")
