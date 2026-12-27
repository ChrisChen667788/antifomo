"""Rehearse SQLite shadow-reference recovery with isolated synthetic team fixtures.

Run this script in its own Python process. No database or backup path is accepted.
"""

import argparse
import json
import os
import socket
import sqlite3
import sys
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

BACKEND = Path(__file__).resolve().parents[2] / "backend"
TABLES = (
    "commercial_work_records",
    "commercial_work_record_revisions",
    "commercial_reference_mappings",
)


def require(condition, step):
    if not condition:
        raise RuntimeError(step)


def isolate(directory):
    """Set the database before importing anything which constructs an app engine."""
    source = directory / "synthetic.sqlite"
    url = f"sqlite:///{source}"
    require(
        "app.db.session" not in sys.modules and "app.core.config" not in sys.modules,
        "fresh_process_required",
    )
    # Import-time SQLite compatibility setup can create legacy tables. Keep
    # that bootstrap engine out of the pristine Alembic migration target.
    # migrated_team passes the synthetic URL to its Alembic child explicitly.
    bootstrap = f"sqlite:///{directory / 'bootstrap.sqlite'}"
    os.environ.update(
        DATABASE_URL=bootstrap,
        COMMERCIAL_TEAM_MODE="true",
        COMMERCIAL_REFERENCE_REHEARSAL="true",
        WECHAT_AGENT_AUTO_START="false",
        PYTHONDONTWRITEBYTECODE="1",
    )
    sys.dont_write_bytecode = True

    def guard(event, args):
        if event == "sqlite3.connect":
            path = os.fsdecode(args[0])
            if path != ":memory:":
                require(
                    Path(path).resolve().parent == directory, "outside_scratch_database"
                )
        elif event == "socket.connect" and args[0].family in (
            socket.AF_INET,
            socket.AF_INET6,
        ):
            raise RuntimeError("external_connection")

    sys.addaudithook(guard)
    sys.path[:0] = [str(BACKEND), str(BACKEND / "tests")]
    return source, url, bootstrap


def backup(source, target):
    require(source.is_file() and not source.is_symlink(), "missing_source")
    # Never replace an existing path, even during a retry. The backup API
    # includes committed WAL data without touching the original file in place.
    target.touch(mode=0o600, exist_ok=False)
    with (
        closing(sqlite3.connect(source)) as reader,
        closing(sqlite3.connect(target)) as writer,
    ):
        reader.execute("PRAGMA query_only=ON")
        reader.backup(writer)


def inspect(path):
    require(path.is_file() and not path.is_symlink(), "missing_snapshot")
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        require(
            db.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
            "sqlite_integrity",
        )
        require(
            not db.execute("PRAGMA foreign_key_check").fetchall(), "sqlite_foreign_keys"
        )
        versions = db.execute(
            "SELECT version_num FROM alembic_version ORDER BY version_num"
        ).fetchall()
        require(versions, "unversioned_fixture")
        output = {"schema": versions}
        for table in TABLES:
            rows = db.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
            raw = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
            output[table] = (len(rows), sha256(raw).hexdigest())
        return output


class SnapshotMismatch(Exception):
    pass


def reconcile(path, expected):
    actual = inspect(path)
    if actual != expected:
        raise SnapshotMismatch("snapshot_mismatch")
    return actual


@contextmanager
def bind_copy(path):
    """Temporarily redirect only the in-process fixture's request dependency."""
    import pytest
    from app.db.session import configure_sqlite_connection, get_db
    from app.main import app
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import Session

    require(
        path.is_file() and get_db in app.dependency_overrides,
        "missing_fixture_override",
    )
    engine = create_engine(
        f"sqlite:///{path}", connect_args={"check_same_thread": False}
    )
    event.listen(engine, "connect", configure_sqlite_connection)

    def session():
        with Session(engine) as db:
            yield db

    try:
        with pytest.MonkeyPatch.context() as local:
            local.setitem(app.dependency_overrides, get_db, session)
            yield
    finally:
        engine.dispose()


def exercise(directory):
    source, url, bootstrap = isolate(directory)
    import pytest
    from app.core.config import get_settings
    from app.db.session import engine
    from app.services import commercial_reference_preview as preview_service
    from test_bid_documents_api import original, payload, preview, submit
    from test_commercial_reference_preview import get, post
    from test_r5_commercial_journey import migrated_team
    from test_r21_channels import channel, ok
    from test_r22_bids import desk

    settings = get_settings()
    require(
        settings.database_url == bootstrap and settings.commercial_team_mode,
        "unsafe_db_settings",
    )
    require(
        not settings.wechat_agent_auto_start
        and settings.commercial_reference_rehearsal,
        "unsafe_mode",
    )
    require(preview_service.LIMIT == 80, "review_batch_size_before_rehearsal")
    saved, restored, damaged = (
        directory / f"{name}.sqlite" for name in ("saved", "restored", "damaged")
    )
    try:
        with (
            pytest.MonkeyPatch.context() as patch,
            closing(migrated_team(url, patch)) as fixture,
        ):
            d = desk.__wrapped__(channel.__wrapped__(next(fixture), patch), patch)
            d.edition(
                text="\n".join(
                    f"Review synthetic requirement {n}" for n in range(1, 81)
                )
            )
            args = payload(d, [original("Synthetic annex requirement")])
            submit(d, args, preview(d, args), lot="B")
            baseline = d.refresh()
            business = inspect(source)
            require(business[TABLES[2]][0] == 0, "nonempty_fixture")
            first = get(d)
            require(
                first["eligible"] == 81 and first["blocked"] == first["mapped"] == 0,
                "source_count",
            )
            denied = post(d, first, actor="editor")
            require(denied.status_code == 403, "role_check")
            partial = ok(post(d, first))
            require(partial["mapped"] == 80 and not partial["blocked"], "first_batch")
            before = inspect(source)
            require(before[TABLES[2]][0] == 80, "first_count")
            require(
                all(before[t] == business[t] for t in TABLES[:2]), "business_written"
            )
            backup(source, saved)
            reconcile(saved, before)
            backup(saved, restored)
            reconcile(restored, before)
            try:
                backup(saved, restored)
            except FileExistsError:
                reconcile(restored, before)
            else:
                raise RuntimeError("restore_overwrote_existing_path")

            with bind_copy(restored):
                require(get(d) == partial, "restored_plan")
                replayed = ok(post(d, first))
                require(replayed == partial, "retry_advanced_batch")
                reconcile(restored, before)
                stale = post(d, partial, expected_revision=partial["revision"] - 1)
                require(stale.status_code == 409, "stale_plan_accepted")
                reconcile(restored, before)
                final = ok(post(d, partial))
                require(
                    final["mapped"] == final["eligible"] == 81 and not final["blocked"],
                    "resume_count",
                )
                ids = {row["reference_id"] for row in final["entries"]}
                require(len(ids) == 81 and None not in ids, "reference_identity")
                complete = inspect(restored)
                require(complete[TABLES[2]][0] == 81, "restored_count")
                require(
                    all(complete[t] == business[t] for t in TABLES[:2]),
                    "business_mutated",
                )
                for plan in (first, partial, final):
                    require(ok(post(d, plan)) == final, "replay_changed_plan")
                    reconcile(restored, complete)
                after = d.refresh()
                require(
                    all(
                        after[k] == baseline[k]
                        for k in ("revision", "basis", "books", "events")
                    ),
                    "v2_drift",
                )

            # Intentionally affect only an extra copy, never the verified restore.
            backup(restored, damaged)
            reconcile(damaged, complete)
            with closing(sqlite3.connect(damaged)) as db:
                changed = db.execute(
                    "UPDATE commercial_reference_mappings SET text_digest=? WHERE id=?",
                    ("0" * 64, min(ids)),
                )
                require(changed.rowcount == 1, "fault_injection")
                db.commit()
            try:
                reconcile(damaged, complete)
            except SnapshotMismatch:
                pass
            else:
                raise RuntimeError("damaged_snapshot_accepted")
            damaged_before = inspect(damaged)
            with bind_copy(damaged):
                check = get(d)
                rejected = [item for item in check["entries"] if item["reason"]]
                require(
                    check["mapped"] == 80 and check["blocked"] == len(rejected) == 1,
                    "blocked_count",
                )
                require(rejected[0]["reason"] == "conflict_document", "conflict_reason")
                require(
                    rejected[0]["reference_id"] is None, "damaged_reference_exposed"
                )
                # A successful HTTP response can still be a blocked no-op.
                require(ok(post(d, check)) == check, "damaged_record_overwritten")
                reconcile(damaged, damaged_before)
            reconcile(source, before)
            reconcile(saved, before)
            reconcile(restored, complete)
            require(get(d) == partial, "fixture_binding_not_restored")
            return {
                "status": "synthetic_rehearsal_passed",
                "scope": "temporary_sqlite_in_process_http",
                "versions": [row[0] for row in before["schema"]],
                "eligible": first["eligible"],
                "backup_mapped": partial["mapped"],
                "after_replay_first": replayed["mapped"],
                "non_owner_http": denied.status_code,
                "after_resume": final["mapped"],
                "replayed_full_plans": 3,
                "business_rows_and_revisions_unchanged": True,
                "stale_revision_http": stale.status_code,
                "existing_restore_protected": True,
                "damaged_copy_rejected": True,
                "damaged_copy_blocked": check["blocked"],
                "damaged_copy_reason": rejected[0]["reason"],
                "damaged_copy_unchanged_after_post": True,
                "production_cutover_performed": False,
            }
    finally:
        engine.dispose()


def main():
    argparse.ArgumentParser(description=__doc__, allow_abbrev=False).parse_args()
    # The repository's HTTP fixtures use assertions to validate their steps.
    require(__debug__, "run_without_python_optimization")
    with TemporaryDirectory(prefix="af-reference-restore-") as tmp:
        result = exercise(Path(tmp).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
