"""Upgrade an existing frozen task contract and exercise its database-level guard."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import pytest
from app.services.task_envelope_service import create_envelope
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_task_envelope_service import _create_user, _request

BACKEND = Path(__file__).resolve().parents[1]
OLD = "20261118_0048"
FIX = "20261201_0049"


def upgrade(url, revision):
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", revision],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": str(url)},
        check=True,
        capture_output=True,
        text=True,
    )


def exercise(url):
    upgrade(url, OLD)
    engine = create_engine(url)
    try:
        identifier = uuid4()
        _create_user(engine, identifier)
        with Session(engine) as db:
            task = create_envelope(db, user_id=identifier, request=_request())["envelope"]["task_id"]
        key = {"id": task.hex}
        with engine.connect() as conn:
            original = tuple(
                conn.execute(
                    text(
                        "SELECT request_digest, CAST(request_payload AS TEXT),"
                        "CAST(budget_payload AS TEXT), CAST(required_scope_payload AS TEXT) FROM task_envelopes WHERE task_id=:id"
                    ),
                    key,
                ).one()
            )
        upgrade(url, FIX)
        with engine.begin() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == FIX
            result = conn.execute(
                text(
                    "UPDATE task_envelopes SET state='running', revocation_epoch=revocation_epoch+1,"
                    "request_payload=request_payload WHERE task_id=:id"
                ),
                key,
            )
            assert result.rowcount == 1
        for assignment in (
            "budget_payload='{}'",
            "required_scope_payload='[]'",
            "request_payload='{}'",
            "rollback_ref=NULL",
        ):
            with (
                pytest.raises(DBAPIError, match="Task envelope frozen fields cannot change"),
                engine.begin() as conn,
            ):
                conn.execute(text(f"UPDATE task_envelopes SET {assignment} WHERE task_id=:id"), key)
        if engine.dialect.name == "postgresql":
            # A representation-only change must not weaken the frozen original signed input.
            with (
                pytest.raises(DBAPIError, match="Task envelope frozen fields cannot change"),
                engine.begin() as conn,
            ):
                conn.execute(
                    text(
                        "UPDATE task_envelopes SET request_payload = CAST(' ' || CAST(request_payload AS TEXT) AS JSON)"
                        " WHERE task_id=:id"
                    ),
                    key,
                )
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT request_digest, CAST(request_payload AS TEXT), CAST(budget_payload AS TEXT),"
                    "CAST(required_scope_payload AS TEXT), state, revocation_epoch FROM task_envelopes WHERE task_id=:id"
                ),
                key,
            ).one()
            assert tuple(row[:4]) == original
            assert tuple(row[4:]) == ("running", 1)
    finally:
        engine.dispose()
    return {"migration": FIX}


def test_upgrading_sqlite_preserves_task_binding(tmp_path):
    exercise(f"sqlite:///{tmp_path / 'envelopes.sqlite'}")


@pytest.mark.skipif(
    not os.environ.get("ANTIFOMO_TEST_PG_BIN"), reason="requires disposable local PostgreSQL binaries"
)
def test_upgrading_postgres_enforces_frozen_json(monkeypatch):
    monkeypatch.syspath_prepend(str(BACKEND.parent / "scripts"))
    # The historical rehearsal module sets process defaults at import time.
    with patch.dict(os.environ):
        from r5_migration_rehearsal import pg_rehearsal

    with TemporaryDirectory(prefix="af-pgt-", dir="/tmp") as directory:
        pg_rehearsal(
            Path(directory), Path(os.environ["ANTIFOMO_TEST_PG_BIN"]), lambda url, _restore: exercise(url)
        )
