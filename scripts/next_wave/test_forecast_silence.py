import json
import subprocess
import sys
from pathlib import Path
from uuid import UUID

import pytest
from forecast_io import load
from forecast_silence import silence
from handoff import demo


def uid(i):
    return str(UUID(int=i))


def args():
    data = demo()["contacts"]
    data["plans"] = []
    data["rows"] = data["rows"][:1]
    return {
        "pipeline": {
            "business_day": "2026-04-17",
            "items": [
                {
                    "opportunity_id": uid(2),
                    "stage": "lead",
                    "title": "private",
                    "revision": 44,
                }
            ],
        },
        "contacts": data,
        "space": uid(1),
        "projects": [uid(2)],
        "captured_at": "2026-04-17T18:00:00+08:00",
    }


def test_elapsed_not_reset_by_internal_revision_or_private_edit():
    a = args()
    rows = a["contacts"]["rows"]
    rows.extend(
        [
            {
                **rows[0],
                "channel": "internal",
                "confirmed_at": "2026-04-17T09:00:00Z",
                "sha256": "d" * 64,
            },
            rows[0],
        ]
    )
    state = silence(**a)
    assert state["ignored"] == {"internal_or_service": 1, "duplicate": 1}
    assert state["items"][0]["status"] == "review_due"
    assert state["items"][0]["elapsed_seconds"] == 48 * 3600
    a["pipeline"]["items"][0].update(revision=82, title="changed", followup="scheduled")
    assert silence(**a) == state
    assert "private" not in str(state) and uid(2) not in str(state)
    assert (
        silence(**a, thresholds={"lead": 49})["items"][0]["status"] == "within_window"
    )


@pytest.mark.parametrize(
    "patch",
    [
        {"state": "failed"},
        {"audience": "internal"},
        {"verified_by": uid(3)},
        {"verified_at": "2026-04-18T01:00:00Z"},
        {"current_revision": 5},
        {"state": "draft"},
    ],
)
def test_unknown_not_zero(patch):
    a = args()
    a["contacts"]["rows"][0].update(patch)
    result = silence(**a)["items"][0]
    assert result["status"] == "no_verified_contact"
    assert result["elapsed_seconds"] is result["review_at"] is None


def test_revoked_evidence_invalidates_all_copies():
    a = args()
    rows = a["contacts"]["rows"]
    rows.append({**rows[0], "state": "revoked"})
    assert silence(**a)["ignored"]["revoked"] == 2


def test_elapsed_hours_on_dst_and_closed_projects():
    a = args()
    a["pipeline"]["business_day"] = "2026-03-29"
    a["contacts"]["rows"][0].update(
        confirmed_at="2026-03-28T01:30:00Z", verified_at="2026-03-28T02:30:00Z"
    )
    a["captured_at"] = "2026-03-29T02:30:00+01:00"
    state = silence(**a, zone="Europe/London", thresholds={"lead": 24})
    assert state["items"][0]["review_at"] == "2026-03-29T02:30:00+01:00"
    assert state["items"][0]["elapsed_seconds"] == 86400
    a["pipeline"]["items"][0]["stage"] = "lost"
    assert silence(**a)["items"][0]["status"] == "closed"


@pytest.mark.parametrize(
    "changes",
    [
        {"zone": "Asia/Missing"},
        {"space": uid(5)},
        {"projects": []},
        {"projects": [uid(4)]},
        {"thresholds": {"lead": True}},
        {"captured_at": "2026-04-17T18:00:00"},
    ],
)
def test_invalid_fields(changes):
    with pytest.raises(ValueError):
        silence(**{**args(), **changes})


def test_reject_duplicate_fields_and_redact_cli_errors(tmp_path):
    path = tmp_path / "private"
    path.write_text('{"id":1,"id":2}')
    with pytest.raises(ValueError):
        load(path)
    cmd = [sys.executable, str(Path(__file__).with_name("forecast_silence.py"))]
    bad = subprocess.run(
        cmd + ["--credentials", "private"], check=False, capture_output=True, text=True
    )
    assert bad.returncode == 2 and "private" not in bad.stdout + bad.stderr
    a = args()
    path.write_text(json.dumps(a["pipeline"]))
    ledger = tmp_path / "ledger"
    ledger.write_text(json.dumps(a["contacts"]))
    out = subprocess.check_output(
        cmd
        + [
            "--pipeline",
            str(path),
            "--contacts",
            str(ledger),
            "--space",
            a["space"],
            "--project",
            uid(2),
            "--captured-at",
            a["captured_at"],
        ]
    )
    assert json.loads(out)["counts"]["review_due"] == 1
