"""Replay the four environment-dependent commercial checks on a disposable Mac.

The caller supplies the directory containing initdb, postgres and pg_ctl.
No connection parameters, database or credentials are taken from the user.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
CASES = (
    "test_commercial_migrations.py::test_fresh_postgres_migration_when_explicitly_configured",
    "test_pg_task_envelope_frozen_migration.py::test_upgrading_postgres_enforces_frozen_json",
    "test_commercial_v4_documents.py::test_417_421_native_rotation_and_header",
    "test_commercial_v4_documents.py::test_419_420_native_ocr_overlay_separate_reviewer_and_expiry",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", required=True, type=Path)
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("The Vision checks require macOS and swiftc")
    binaries = args.pg_bin.resolve(strict=True)
    for name in ("initdb", "postgres", "pg_ctl"):
        if not os.access(binaries / name, os.X_OK):
            parser.error("Missing PostgreSQL executable " + name)
    sys.path.insert(0, str(ROOT / "scripts"))
    from r5_migration_rehearsal import pg_rehearsal

    with TemporaryDirectory(prefix="af48-", dir="/tmp") as temp:
        d = Path(temp)
        vision = d / "vision"
        junit = d / "results.xml"
        subprocess.run(
            [
                "/usr/bin/swiftc",
                "-O",
                "app/services/commercial_v4_documents_vision.swift",
                "-o",
                vision,
            ],
            cwd=ROOT / "backend",
            check=True,
        )

        def check(url, _restore):
            # pg_rehearsal starts a private socket with TCP disabled. The
            # frozen-envelope test also uses its own newly-created cluster.
            env = dict(
                os.environ,
                DATABASE_URL="sqlite:///" + str(d / "import.sqlite"),
                COMMERCIAL_TEST_POSTGRES_URL=str(url),
                ANTIFOMO_TEST_PG_BIN=str(binaries),
                AF_DOCUMENT_VISION=str(vision),
                AF_DOCUMENT_OCR_TIMEOUT_SECONDS="90",
                WECHAT_AGENT_AUTO_START="false",
                WECHAT_URL_SEARCH_ENABLED="false",
                PENDING_ITEM_RECOVERY_ENABLED="false",
                RESEARCH_JOB_WORKER_ENABLED="false",
                COMMERCIAL_TEAM_MODE="false",
                LANGCHAIN_TRACING_V2="false",
                LANGSMITH_TRACING="false",
            )
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "pytest",
                    "-q",
                    *["tests/" + t for t in CASES],
                    "-p",
                    "no:cacheprovider",
                    "--junitxml=" + str(junit),
                ],
                cwd=ROOT / "backend",
                env=env,
                check=True,
            )
            cases = list(ElementTree.parse(junit).iter("testcase"))
            names = [x.get("name") for x in cases]
            if sorted(names) != sorted(t.split("::")[1] for t in CASES) or any(
                t.tag in ("skipped", "failure", "error") for case in cases for t in case
            ):
                raise RuntimeError("Expected all four optional checks to run and pass")
            return {"passed": len(cases)}

        print(pg_rehearsal(d, binaries, check))


if __name__ == "__main__":
    main()
