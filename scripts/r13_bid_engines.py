"""Compare scoped picker behavior over the HTTP application with fresh, disposable engine instances."""

import argparse
from contextlib import contextmanager
from datetime import UTC, datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

import pg8000.dbapi
import pytest
from sqlalchemy.engine import URL

from r13_bid_probe import measure
from test_commercial_bid_recovery_r13 import (
    test_fields_revisions_and_idempotent_recovery,
    test_historical_picker_scopes_version_pages_and_consent,
)
from test_r5_commercial_journey import migrated_team


@contextmanager
def database(kind, port):
    if kind == "sqlite":
        import sqlite3

        with TemporaryDirectory(prefix="bid-engine-") as temp:
            yield f"sqlite:///{Path(temp) / 'isolated.sqlite'}", sqlite3.sqlite_version
        return
    admin = pg8000.dbapi.connect(
        host="127.0.0.1", port=port, database="postgres", user="postgres", timeout=10
    )
    admin.autocommit = True
    name = "af_bid_" + uuid4().hex
    try:
        sql = admin.cursor()
        sql.execute("SHOW server_version")
        version = sql.fetchone()[0]
        if not version.startswith("16."):
            raise ValueError("This acceptance probe expects PostgreSQL 16.")
        sql.execute(f'CREATE DATABASE "{name}"')
        try:
            url = URL.create(
                "postgresql+pg8000",
                username="postgres",
                host="127.0.0.1",
                port=port,
                database=name,
            )
            yield url.render_as_string(), version
        finally:
            sql.execute(f'DROP DATABASE "{name}"')
    finally:
        admin.close()


def run(kind, port):
    results = {}
    for label, exercise in [
        (
            "historical_pagination_and_consent",
            test_historical_picker_scopes_version_pages_and_consent,
        ),
        (
            "field_feedback_and_revision_conflict",
            test_fields_revisions_and_idempotent_recovery,
        ),
        ("read_cost_comparison", measure),
    ]:
        with (
            database(kind, port) as (url, version),
            pytest.MonkeyPatch.context() as patch,
        ):
            with contextmanager(migrated_team)(url, patch) as team:
                started = perf_counter()
                measurements = exercise(team)
                result = {
                    "outcome": "passed",
                    "sample_wall_seconds": round(perf_counter() - started, 3),
                }
                if measurements is not None:
                    result["requests"] = measurements
                results[label] = result
    return {"version": version, "cases": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pg-port",
        type=int,
        required=True,
        help="Loopback port of a disposable, trusted PostgreSQL 16 cluster",
    )
    args = parser.parse_args()
    record = {
        "scope": "Authenticated FastAPI HTTP calls, synthetic identities, 3 separately migrated databases per engine",
        "checks": [
            "101 newer notices",
            "same timestamp for 3 revisions",
            "missing project number",
            "other project excluded",
            "historical preview",
            "revoked source",
            "foreign workspace",
            "409 recovery and replay",
        ],
    }
    record["engines"] = {
        kind: run(kind, args.pg_port) for kind in ("sqlite", "postgresql")
    }
    record["finished_utc"] = datetime.now(UTC).isoformat()
    destination = Path(__file__).resolve().parents[1] / "docs/r13/bid-engines.json"
    destination.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    print(destination)
