"""Never runs a scheduler or examines a live observation directory."""

import json
from datetime import datetime, UTC, timedelta
from uuid import uuid4
from app.services import commercial_cycle_audit as clock
from app.services import commercial_pilot_capacity as pilot


def series(values, segments=None):
    for i, at in enumerate(values):
        fault = clock.FAULTS.get(i % 12, "")
        status = ("failed", "failed", "succeeded", "cancelled")[i]
        yield (
            i,
            at,
            segments[i] if segments else 0,
            json.dumps(
                [
                    {"status": status, "fault": fault},
                    {"status": "succeeded", "fault": "", "resumed": i == 1},
                ]
            ),
        )


def test_four_cycles_do_not_qualify_and_gaps_never_join():
    row = clock.audit(series([0, 60, 120, 180]))
    assert (
        row["observed_max_gap_seconds"],
        row["continuous_seconds"],
        row["jobs"],
        row["other_progress"],
    ) == (60, 180, 7, 3)
    assert (row["injected_failures"], row["verified_cancellations"], row["successful_jobs"]) == (2, 1, 4)
    broken = clock.audit(series([0, 60, 186, 246]))
    assert broken["observed_max_gap_seconds"] == 126 and broken["longest_seconds"] == 60
    assert broken["breakpoint"] == {"cycle": 2, "reason": "heartbeat_gap"}
    assert clock.audit(series([0, 60, 120, 180], [0, 0, 120, 120]))["longest_seconds"] == 60
    assert clock.audit(series([0, 60, 59, 119]))["breakpoint"]["reason"] == "reversed"
    assert clock.audit(list(series([0, 60, 120, 180]))[::2])["breakpoint"]["reason"] == "missing_cycle"


def test_wrong_version_and_missing_cycles(tmp_path, monkeypatch):
    monkeypatch.setenv("COMMERCIAL_CAPACITY_EVIDENCE_DIR", str(tmp_path))
    sid, pid = uuid4(), uuid4()
    assert pilot.readiness(sid, pid)["checks"]["2.20"]["status"] == "deferred"
    data = json.loads((pilot.BASELINE / "2.21-capacity-30m.json").read_bytes())
    start = datetime.now(UTC) - timedelta(days=2)
    data.update(
        status="passed",
        target_seconds=86400,
        continuous_observed_seconds=86400,
        max_heartbeat_gap_seconds=125,
        updated_at=(start + timedelta(days=1)).isoformat(),
        segment_started_at=start.isoformat(),
        total_cycles=1441,
        continuous_cycles=1441,
        jobs=2882,
        successful_jobs=2520,
        injected_failures=242,
        verified_cancellations=120,
    )
    data["deployment"].update(duration_seconds=86400, interval_seconds=60, workers=2, max_gap_seconds=125)
    for version in clock.MANIFESTS:
        (tmp_path / f"{version}-capacity-24h.json").write_text(json.dumps(data))
    out = pilot.readiness(sid, pid)
    assert not out["ready"] and [out["checks"][v]["status"] for v in clock.MANIFESTS] == [
        "invalid",
        "missing",
    ]


def test_readonly_snapshot_and_forged_elapsed(tmp_path):
    import sqlite3
    import hashlib
    from contextlib import closing

    folder=tmp_path/"2.20"
    folder.mkdir()
    db=folder/"observations.sqlite"
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("create table cycles(id integer primary key, at real,segment real,rows_json text)")
        conn.executemany("insert into cycles values(?,?,?,?)",series([0,60,186,246]))
        conn.commit()
    before=db.read_bytes()
    digest=hashlib.sha256(before).hexdigest()
    info={"version":"2.20","frozen_manifest_sha256":clock.MANIFESTS["2.20"],
        "observations_sha256":digest,"receipt_sha256":"e"*64}
    (folder/"manifest.json").write_text(json.dumps(info))
    summary={"segment_started_at":datetime.fromtimestamp(0,UTC).isoformat(),
        "updated_at":datetime.fromtimestamp(86400,UTC).isoformat(),"total_cycles":4,"continuous_cycles":4}
    result=clock.inspect(tmp_path,"2.20",summary,"e"*64)
    assert result["status"]=="invalid" and result["observed_max_gap_seconds"]==126
    assert db.read_bytes()==before
