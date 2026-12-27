import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "tool,argv",
    [
        ("next_wave/office_review", ["--help"]),
        ("next_wave/radar_recheck", ["--help"]),
        ("next_wave/regions", ["--help"]),
        ("acceptance/v5_audit", ["--help"]),
        ("next_wave/office_review", ["positions", "missing.json", "missing.pdf"]),
        (
            "acceptance/v5_audit",
            [
                "--organization",
                "00000000-0000-0000-0000-000000000000",
                "--plan",
                "missing.json",
                "roi",
            ],
        ),
    ],
)
def test_does_not_open_configured_database(tmp_path, tool, argv):
    path = tmp_path / "configured.sqlite"
    script = Path(__file__).resolve().parents[1] / (tool + ".py")
    env = dict(
        os.environ,
        DATABASE_URL="sqlite:///" + str(path),
        WECHAT_AGENT_AUTO_START="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
    )
    proc = subprocess.run(
        [sys.executable, "-B", script, *argv],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        check=False,
        timeout=60,
    )
    assert not path.exists()
    if argv == ["--help"]:
        assert proc.returncode == 0 and b"usage:" in proc.stdout
    else:
        assert proc.returncode != 0 and b"Traceback" not in proc.stderr
