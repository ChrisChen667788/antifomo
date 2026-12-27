import json
import subprocess
import sys
from copy import deepcopy

import pytest
import upgrade_chain as c


def test_exercises_all_and_removes_private_copy(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    data = c.demo()
    prior = deepcopy(data)
    result = c.exercise(*data)
    assert data == prior
    assert not list(tmp_path.iterdir())
    assert result["completed"] == [
        "3.40.0",
        "4.0.0",
        "4.49.0",
        "5.0.0",
        "5.49.0",
        "6.0.0",
    ]
    assert result["counts"] == {
        "legacy_rows": 3,
        "excluded_from_partner": 2,
        "explicit_addresses": 1,
        "plugins_roundtripped": 1,
    }
    assert result["index_rolled_back"] and result["input_unchanged"]
    assert not any(
        result[k]
        for k in (
            "plugin_executed",
            "production_approved",
            "access_granted",
            "native_database_upgraded",
            "blocked_at",
        )
    )
    assert "PRIVATE" not in str(result)


@pytest.mark.parametrize(
    ("issue", "stage"),
    [
        ("stale", "3.40.0"),
        ("duplicate", "4.0.0"),
        ("revision", "4.49.0"),
        ("expired", "4.49.0"),
        ("other_lot", "4.49.0"),
        ("escalation", "5.49.0"),
        ("missing_permission", "5.49.0"),
        ("unconfirmed", "5.49.0"),
        ("unobserved", "5.49.0"),
        ("changed_rollback", "6.0.0"),
    ],
)
def test_block_on_first_failure_and_revert_shadow(issue, stage, monkeypatch, tmp_path):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    raw, case, tools = c.demo()
    row = tools["plugins"][0]
    if issue == "stale":
        raw["projects"][0]["ledger"]["entries"][0]["text"] = "Changed"
    elif issue == "duplicate":
        raw["legacy"].append(raw["legacy"][0])
    elif issue == "revision":
        case["inventory"][1]["revision"] = "a" * 64
    elif issue == "expired":
        case["as_of"] = "2031-05-22T00:00:00Z"
    elif issue == "other_lot":
        case["allowed"].append(case["inventory"][2])
    elif issue == "escalation":
        row["observed"]["effects"].pop()
    elif issue == "missing_permission":
        row["observed"]["effects"].append("issue.send")
    elif issue == "unconfirmed":
        row["observed"]["human_confirmation"] = False
    elif issue == "unobserved":
        row["observed"] = None
    elif issue == "changed_rollback":
        rollback = c.guarded.rollback
        monkeypatch.setattr(
            c.guarded,
            "rollback",
            lambda payload: rollback({**payload, "fingerprint": "0" * 64}),
        )
    result = c.exercise(raw, case, tools)
    assert result["blocked_at"] == stage
    assert stage not in result["completed"]
    assert result["index_rolled_back"] == (stage != "3.40.0")
    assert result["input_unchanged"] and not list(tmp_path.iterdir())
    assert not result["production_approved"]


def test_local_input_explicit_exit_code_and_no_pii(tmp_path):
    inputs = c.demo()
    paths = [tmp_path / f"input-{i}" for i in range(3)]
    for code in (0, 1, 2):
        for path, data in zip(paths, inputs, strict=True):
            path.write_text(json.dumps(data))
        if code == 2:
            paths[1].write_text('{"secret":')
        cmd = [sys.executable, "-B", c.__file__, "check", *paths]
        res = subprocess.run(
            cmd, cwd=tmp_path, capture_output=True, check=False, timeout=12
        )
        assert res.returncode == code
        assert not res.stderr and b"PRIVATE" not in res.stdout
        assert "secret" not in str(json.loads(res.stdout))
        assert set(tmp_path.iterdir()) == set(paths)
        inputs[2]["plugins"][0]["observed"] = None
