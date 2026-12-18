"""A local capacity report must not publish opaque fixture data or hide failed observations."""
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import json
import pytest


@pytest.fixture
def rehearsal(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import r17_capacity_report as verifier

    base = datetime(2025, 1, 1, tzinfo=UTC)
    meta = dict(deployment_id="isolated-postgres-asgi", environment="rehearsal",
                space_id=str(uuid4()), pilot_id=str(uuid4()), build_digest="f" * 64)
    registration = dict(**meta, batch_path="bundle", requested_concurrency=4, batch_files=2,
                        requests_per_endpoint=20, budget_p95_ms=500, readers=list(verifier.ACTORS),
                        attachment_bytes=123, registered_at=base.isoformat(),
                        until=(base + timedelta(minutes=15)).isoformat())
    checks = {
        "other_space": dict.fromkeys(verifier.DENIALS, 403),
        "after_revocation": dict.fromkeys(verifier.DENIALS, 404),
        "editor_after_revocation": dict.fromkeys(verifier.DENIALS[:4], True),
    }
    raw = dict(server="postgres (PostgreSQL) 16.15", scope=registration.copy(), rounds=[],
               access=checks, raw_notes="must-not-export")
    for _ in range(3):
        rows = []
        for group in verifier.GROUPS:
            for wave in range(5):
                for i, role in enumerate(verifier.ACTORS):
                    part = group if group != "mixed" else verifier.GROUPS[(i + wave) % 3]
                    rows.append(dict(request_id=str(uuid4()), endpoint=group, reader=role, operation=part,
                                     started_at=base.isoformat(),
                                     finished_at=(base + timedelta(milliseconds=200)).isoformat(),
                                     file_count=2 if group == "batch" else 0, status_code=200,
                                     scope_and_content_verified=True, note="must-not-export"))
                base += timedelta(seconds=1)
        raw["rounds"].append(dict(**meta, observations=rows, run_id=str(uuid4()),
                                  rss_peak_mb=33, cpu_seconds=4.5))
    return verifier, registration, raw


def test_2166_1_public_report_and_nearest_rank_95(rehearsal):
    verifier, registration, data = rehearsal
    entries = data["rounds"][0]["observations"]
    for row in entries[:2]:
        row["finished_at"] = "2025-01-01T00:00:00.500+00:00"
    entries[0]["finished_at"] = "2025-01-01T00:00:00.950+00:00"
    result = verifier.groups(data, registration)
    assert result["passed"]
    target = result["rounds"][0]["endpoints"]["service-cases"]
    assert target["p95_ms"] == 500 and target["peak_distinct"] == 4 and target["over_budget"] == 1
    for token in ("must-not-export", registration["space_id"], entries[0]["request_id"]):
        assert token not in json.dumps(result)
    entries[1]["finished_at"] = "2025-01-01T00:00:00.501+00:00"
    assert not verifier.groups(data, registration)["passed"]


@pytest.mark.parametrize("issue", ["missing", "duplicate", "mixed", "scope", "threshold", "wave", "build"])
def test_2166_1_rejects_mismatched_scope_and_unreplayable_load(rehearsal, issue):
    verifier, registration, data = rehearsal
    rows = data["rounds"][2]["observations"]
    if issue == "missing":
        rows.pop()
    elif issue == "duplicate":
        rows[0]["request_id"] = data["rounds"][0]["observations"][0]["request_id"]
    elif issue == "mixed":
        rows[60]["operation"] = "quality"
    elif issue == "scope":
        data["scope"]["registered_at"] = "2024-12-31T00:00:00Z"
    elif issue == "threshold":
        data["scope"]["budget_p95_ms"] = registration["budget_p95_ms"] = 600
    elif issue == "wave":
        rows[4]["started_at"] = rows[0]["started_at"]
    else:
        data["rounds"][0]["build_digest"] = "0" * 64
    with pytest.raises(ValueError):
        verifier.groups(data, registration)


@pytest.mark.parametrize("issue", ["acl", "forbidden", "wrong", "lost", "transport", "concurrency"])
def test_2166_1_checks_denials_overlap_and_content(rehearsal, issue):
    verifier, registration, data = rehearsal
    rows = data["rounds"][1]["observations"]
    if issue == "acl":
        data["access"]["other_space"]["docx"] = 200
    elif issue == "forbidden":
        data["access"]["after_revocation"]["batch"] = 500
    elif issue == "wrong":
        rows[-1]["file_count"] = 1
    elif issue == "lost":
        rows[40]["scope_and_content_verified"] = False
    elif issue == "transport":
        rows[39]["status_code"] = 0
    elif issue == "concurrency":
        for row in rows[:20:4]:
            start = datetime.fromisoformat(row["started_at"])
            row["started_at"] = (start + timedelta(milliseconds=210)).isoformat()
            row["finished_at"] = (start + timedelta(milliseconds=310)).isoformat()
    result = verifier.groups(data, registration)
    assert not result["passed"]
    if issue == "concurrency":
        assert result["rounds"][1]["endpoints"]["service-cases"]["peak_distinct"] == 3
    if issue in ("wrong", "lost", "transport"):
        assert sum(g["unexpected_errors"] for g in result["rounds"][1]["endpoints"].values()) == 1
