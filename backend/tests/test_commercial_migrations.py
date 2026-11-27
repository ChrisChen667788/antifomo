"""Actual Alembic upgrade and SQLite backup/restore; never opens the live DB."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import uuid4

from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from app.models.entities import User, KnowledgeEntry
from app.models.research_entities import ResearchTrackingTopic, ResearchReportVersion
from app.db.base import Base

BACKEND = Path(__file__).resolve().parents[1]


def migrate(url, revision):
    env = dict(os.environ, DATABASE_URL=url, PENDING_ITEM_RECOVERY_ENABLED='false', RESEARCH_JOB_WORKER_ENABLED='false')
    result = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', revision], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)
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
