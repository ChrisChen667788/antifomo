"""Real, isolated application package. The test supplies synthetic data only."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

if os.getenv("AF_ARCHIVE_EXPORT_TEST") != "1":
    pytest.skip("requires isolated backend fixtures", allow_module_level=True)
root = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(root / "backend"),
    str(root / "backend/tests"),
    str(root / "scripts"),
]
import test_commercial_response_collaboration as flow
from app.services import commercial_response_delivery as delivery
from release_archive import freeze, restore, seal
from test_r5_commercial_journey import team  # noqa:F401


def test_delivery_rebuilt_from_native_office_files(team, monkeypatch, tmp_path):  # noqa:F811
    observations = {}
    send = flow.Joint.send
    download = delivery.download

    def send_and_capture(self, action, *args, **kwargs):
        value = send(self, action, *args, **kwargs)
        if action == "approve_release" and kwargs.get("expected", 200) == 200:
            observations["view"] = value
        return value

    def capture(*args, **kwargs):
        result = download(*args, **kwargs)
        observations["package"] = result.body
        observations["manifest"] = result.headers["X-Manifest-Digest"]
        return result

    monkeypatch.setattr(flow.Joint, "send", send_and_capture)
    monkeypatch.setattr(delivery, "download", capture)
    flow.test_three_format_pairs_independent_delivery_and_page_limit(team, monkeypatch)
    view = observations["view"]
    ids = [r["id"] for r in view["sections"]]
    assert len(ids) >= 2
    terms = {
        "lot": view["lot"],
        "receipt": view["receipt"]["id"],
        "scope": ids[:1],
        "exclusions": [],
        "acceptance": ids[-1:],
    }
    now = datetime.now(UTC)
    expected = freeze(view, terms, observations["manifest"], now)
    frozen, exact = restore(
        observations["package"],
        view,
        terms,
        observations["manifest"],
        seal(expected),
        now,
    )
    assert frozen == expected and exact == observations["package"]

    # An independent interpreter can recover solely from the three supplied artifacts.
    (tmp_path / "view.json").write_text(json.dumps(view))
    (tmp_path / "terms.json").write_text(json.dumps(terms))
    (tmp_path / "input.zip").write_bytes(observations["package"])
    entry = Path(__file__).with_name("release_archive.py").resolve()
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(entry),
            "view.json",
            "terms.json",
            "--manifest",
            observations["manifest"],
            "--package",
            "input.zip",
            "--expected",
            seal(expected),
            "--restore-to",
            "output.zip",
        ],
        cwd=tmp_path,
        env={"HOME": str(tmp_path)},
        capture_output=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")[-600:]
    assert json.loads(result.stdout)["files"] == 7
    restored = tmp_path / "output.zip"
    assert restored.read_bytes() == observations["package"]
    if os.name == "posix":
        assert restored.stat().st_mode & 0o077 == 0
    duplicate = subprocess.run(
        result.args,
        check=False,
        cwd=tmp_path,
        env={"HOME": str(tmp_path)},
        capture_output=True,
        timeout=60,
    )
    assert (
        duplicate.returncode != 0 and restored.read_bytes() == observations["package"]
    )
