"""Actual Alembic upgrade and SQLite backup/restore; never opens the live DB."""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from app.db.base import Base
from app.models.entities import KnowledgeEntry, User
from app.models.research_entities import ResearchReportVersion, ResearchTrackingTopic
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

BACKEND = Path(__file__).resolve().parents[1]


def migrate(url, revision):
    env = dict(os.environ, DATABASE_URL=url, PENDING_ITEM_RECOVERY_ENABLED='false', RESEARCH_JOB_WORKER_ENABLED='false')
    result = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', revision], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120, check=False)
    assert result.returncode == 0, result.stderr[-7000:]


def fingerprint(path):
    with sqlite3.connect(path) as db:
        names = sorted(r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"))
        values = {name: sorted(db.execute('SELECT * FROM "' + name.replace('"','""') + '"').fetchall(), key=repr) for name in names}
    return hashlib.sha256(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()


def test_full_migration_preserves_legacy_report_and_backup_restore(tmp_path):
    path = tmp_path / 'migration.sqlite'
    url = f'sqlite:///{path}'
    migrate(url, '20261003_0041')
    engine = create_engine(url)
    report_id = uuid4()
    with Session(engine) as db:
        user = User(id=uuid4(), name='Migration fixture')
        db.add(user); db.flush()
        entry = KnowledgeEntry(id=uuid4(), user_id=user.id, title='Legacy report', content='Preserve this source and manually confirmed content')
        topic = ResearchTrackingTopic(id=uuid4(), user_id=user.id, name='Legacy topic', keyword='synthetic')
        db.add_all([entry, topic]); db.flush()
        db.add(ResearchReportVersion(id=report_id, topic_id=topic.id, knowledge_entry_id=entry.id, report_title='Legacy report', report_payload={'confirmed': 'keep'}, action_cards_payload=[]))
        db.commit()
    migrate(url, '20261030_0045')
    with Session(engine) as db:
        report = db.get(ResearchReportVersion, report_id)
        assert report.report_payload == {'confirmed': 'keep'}
        assert db.scalar(select(KnowledgeEntry.content)) == 'Preserve this source and manually confirmed content'
    assert {'commercial_runs', 'commercial_sessions', 'commercial_review_bindings', 'commercial_opportunities', 'commercial_memory_records'} <= set(inspect(engine).get_table_names())
    engine.dispose()
    backup, restored = tmp_path / 'backup.sqlite', tmp_path / 'restored.sqlite'
    with sqlite3.connect(path) as source, sqlite3.connect(backup) as target:
        source.backup(target)
    with sqlite3.connect(backup) as source, sqlite3.connect(restored) as target:
        source.backup(target)
    assert fingerprint(path) == fingerprint(backup) == fingerprint(restored)
    with sqlite3.connect(restored) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []


def test_fresh_postgres_migration_when_explicitly_configured():
    # CI provides a disposable, empty test service. Never fall back to DATABASE_URL.
    import pytest
    url = os.environ.get('COMMERCIAL_TEST_POSTGRES_URL')
    if not url:
        pytest.skip('Explicit disposable PostgreSQL URL not configured')
    engine = create_engine(url)
    assert not inspect(engine).get_table_names(), 'PostgreSQL test target must be empty'
    engine.dispose()
    migrate(url, '20261030_0045')
    engine = create_engine(url)
    assert {'commercial_runs', 'commercial_graph_checkpoints', 'collector_sources', 'commercial_opportunities', 'commercial_memory_records'} <= set(inspect(engine).get_table_names())
    engine.dispose()


def test_precreated_demo_tables_are_adopted_and_rollback_keeps_history(tmp_path):
    url = f'sqlite:///{tmp_path / "precreated.sqlite"}'
    migrate(url, '20261003_0041')
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    engine.dispose()
    migrate(url, '20261030_0045')
    env = dict(os.environ, DATABASE_URL=url)
    subprocess.run([sys.executable, '-m', 'alembic', 'downgrade', '20261003_0041'], cwd=BACKEND, env=env, capture_output=True, check=True)
    migrate(url, '20261030_0045')
    engine = create_engine(url)
    assert 'commercial_review_bindings' in inspect(engine).get_table_names()
    with engine.connect() as connection:
        names = {row[0] for row in connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='trigger'")}
        assert 'af_r3_commercial_stage_events_update' in names
        assert 'af_r3_commercial_assessments_delete' in names
    engine.dispose()


def test_candidate_checked_source_outside_git_uses_only_expected_members(tmp_path, monkeypatch):
    """A newly created deployment guide is required even before its first commit."""
    from zipfile import ZipFile

    import pytest

    monkeypatch.syspath_prepend(str(BACKEND.parent / "scripts"))
    import r15_handoff_package as package

    root = tmp_path / "source"
    monkeypatch.setattr(package, "ROOT", root)
    revision = "backend/alembic/versions/fixture.py"
    for member in package.REQUIRED | {revision}:
        path = root / member
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("revision='isolated'\ndown_revision=None" if member == revision else "isolated")
    (root / "backend/.env").write_text("must never enter a source archive")
    (root / "backend/app").mkdir(exist_ok=True)
    (root / "backend/app/runtime.db").touch()
    bundle = tmp_path / "candidate.zip"
    checksum, meta = package.package(bundle)
    assert meta["schema_revision"] == "isolated"
    assert package.extract(bundle, checksum, tmp_path / "verified") == meta
    assert {"backend/.env", "backend/app/runtime.db"}.isdisjoint(meta["files"])
    assert set(meta["files"]) == package.REQUIRED | {revision}
    with pytest.raises(ValueError, match="missing_or_linked"):
        package.package(tmp_path / "incomplete.zip", "2.156.2")
    for member in package.RELEASES["2.156.2"]:
        path = root / member
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic")
    (root / "docs/r15/runs/2.156.2-handoff.json").write_text("must never self-reference")
    sealed = tmp_path / "release.zip"
    fingerprint, release = package.package(sealed, "2.156.2")
    assert release["version"] == "2.156.2" and release["build_digest"] != meta["build_digest"]
    assert "docs/r15/runs/2.156.2-handoff.json" not in release["files"]
    assert package.extract(sealed, fingerprint, tmp_path / "verified-release") == release
    with pytest.raises(ValueError, match="unexpected_candidate"):
        package.extract(bundle, "0" * 64, tmp_path / "wrong")
    with ZipFile(bundle, "a") as z:
        z.writestr("../r15-escape", "blocked")
    with pytest.raises(ValueError, match="unsafe_source_member"):
        package.extract(bundle, package.digest(bundle.read_bytes()), tmp_path / "untrusted")
    assert not (tmp_path / "r15-escape").exists()
    (root / package.GUIDE).unlink()
    with pytest.raises(ValueError, match="missing_or_linked"):
        list(package.inventory(root))


def test_candidate_requires_exact_attachments_current_acl_and_writable_backup(tmp_path, monkeypatch):
    import pytest

    monkeypatch.syspath_prepend(str(BACKEND.parent / "scripts"))
    import r15_handoff_store as store

    ids = {k: str(uuid4()) for k in ("member_id", "space_id", "opportunity_id")}
    archive = store.readonly_control(tmp_path, ids, {})
    assert archive["readable"] and archive["write_blocked"] and not archive["business_accepted"]
    files = tmp_path / "files"
    files.mkdir()
    for name in ("issued.docx", "issued.pdf", "business.sqlite"):
        (files / name).write_text(name)
    build = {"build_digest": "build", "schema_revision": "schema", "fixture_digest": "fixture"}
    meta = {
        **build,
        "kind": "writable-business",
        "current_acl": "independent",
        "database_sha256": store.digest(b"business.sqlite"),
        "attachment_manifest": {
            name: store.digest(name.encode()) for name in ("issued.docx", "issued.pdf")
        },
    }
    store.validate_files(files, meta, build)
    with pytest.raises(ValueError, match="wrong_release"):
        store.validate_files(files, meta, dict(build, schema_revision="old"))
    with pytest.raises(ValueError, match="untrusted_backup_manifest"):
        store.recover(
            files, tmp_path / "restored", dict(meta, current_acl="stale"), build, ids, store.stamp(meta)
        )
    (files / "issued.pdf").write_text("changed")
    with pytest.raises(ValueError, match="digest_mismatch:issued.pdf"):
        store.recover(files, tmp_path / "restored", meta, build, ids, store.stamp(meta))
    assert not (tmp_path / "restored").exists()


def test_candidate_wal_copy_is_self_contained_after_readback(tmp_path, monkeypatch):
    """A copied WAL-mode database must not sprout sidecars in its sealed inventory."""
    from contextlib import closing

    monkeypatch.syspath_prepend(str(BACKEND.parent / "scripts"))
    import r15_handoff_store as store

    live = tmp_path / "operational.sqlite"
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    result = bundle / "business.sqlite"
    with closing(sqlite3.connect(live)) as current:
        assert current.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        current.execute("CREATE TABLE sample(id INTEGER PRIMARY KEY)")
        current.execute("INSERT INTO sample VALUES(42)")
        current.commit()
        store.copy_db(live, result)
        assert current.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    with store.reader(result) as db:
        assert db.execute("SELECT id FROM sample").fetchall() == [(42,)]
    assert list(bundle.iterdir()) == [result]


def test_candidate_engineering_observations_never_claim_an_independent_operator(monkeypatch):
    import pytest

    monkeypatch.syspath_prepend(str(BACKEND.parent / "scripts"))
    import r15_handoff as handoff

    entry = {
        "operator_role": "synthetic_engineering",
        "steps_passed": 7,
        "approved_downloads": 2,
        "issued_version": 5,
        "issued": {"book_revision": 5},
        "attachment_manifest": {"issued.docx": "a", "issued.pdf": "b"},
        "revoked_downloads": 0,
        "previous_files": None,
        "network_connects": 0,
        "memory_requests": 0,
        "help_count": 0,
    }
    paths = {k: dict(entry, path=k) for k in ["empty", "restored", "rollback"]}
    paths["restored"].update(previous_files={"revoked_downloads": 1})
    result = handoff.engineering_observations(paths)
    assert set(result) == {"empty", "restored"}
    assert result["empty"]["evidence_sha256"] != result["restored"]["evidence_sha256"]
    assert all(
        not row["values"]["independent"] and row["provenance"] == "rehearsal" for row in result.values()
    )
    assert result["empty"]["values"]["denied_downloads"] == 0
    assert result["restored"]["values"]["denied_downloads"] == 1
    with pytest.raises(ValueError, match="invalid_engineering_route"):
        handoff.engineering_observations(dict(paths, restored=paths["empty"]))

def test_native_candidate_includes_synthetic_inputs_and_frozen_capacity_baselines(monkeypatch):
    import hashlib
    import json

    monkeypatch.syspath_prepend(str(BACKEND.parent / "scripts"))
    import r15_handoff_package as package

    files = dict(package.inventory(BACKEND.parent, "2.156.2"))
    for key in (
        "docs/r3/business-route-golden.synthetic.json",
        "docs/r14/questions.json",
        "docs/r15/questions.tsv",
        "docs/r15/holdout.tsv",
        "docs/r15/runs/2.154.1/bundle/observations.json",
        "docs/r5/2.20-capacity-30m.json",
        "docs/r5/2.21-capacity-30m.json",
    ):
        assert files[key]
    for row in json.loads(files["docs/r5/legacy-fixture-manifest.json"])["samples"]:
        assert hashlib.sha256(files[row["path"]]).hexdigest() == row["sha256"]
