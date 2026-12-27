"""Isolated SQLite concurrency tests. No network or local speech service."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from threading import Barrier, Event
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models import Item, User
from app.models.workflow_entities import DailyBriefSnapshot
from app.services import daily_brief_service as briefs


@pytest.fixture(params=[False, True], ids=["driver-default", "explicit-begin"])
def store(tmp_path, monkeypatch, request):
    engine = create_engine(
        f"sqlite+pysqlite:///{tmp_path / 'briefs.db'}",
        connect_args={"timeout": 0.25, "check_same_thread": False},
    )
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA journal_mode=WAL")
    if request.param:
        # Emulate drivers that start a read transaction on the first SELECT.
        @event.listens_for(engine, "begin")
        def begin(connection):
            connection.exec_driver_sql("BEGIN")

    Base.metadata.create_all(engine)
    first, second = uuid4(), uuid4()
    with Session(engine) as db:
        for uid, name in ((first, "A"), (second, "B")):
            db.add(User(id=uid, name=name))
            db.add(Item(user_id=uid, status="ready", title=f"Project {name}", source_type="text"))
        db.commit()
    monkeypatch.setattr(briefs, "_today_key", lambda: "2026-12-25")
    monkeypatch.setattr(briefs, "AUDIO_ROOT", tmp_path / "audio")
    monkeypatch.setattr(briefs, "subprocess", SimpleNamespace(run=None))
    try:
        yield engine, first, second
    finally:
        engine.dispose()


def read(engine, uid: UUID, force=False):
    with Session(engine, autoflush=False) as db:
        return briefs.serialize_daily_brief(briefs.build_daily_brief_snapshot(db, user_id=uid, force_refresh=force))


def test_two_first_readers_share_text_and_release_writer_during_speech(store, monkeypatch):
    engine, first, second = store
    entered = Event()
    release = Event()
    both_missed = Barrier(2, timeout=5)
    original = briefs._build_brief_payload
    calls = []

    def payload(db, *, user_id):
        result = original(db, user_id=user_id)
        if user_id == first:
            both_missed.wait()
        return result

    def say(args, **kwargs):
        calls.append(args[-1])
        entered.set()
        if not release.wait(5):
            raise TimeoutError()
        Path(args[2]).write_bytes(b"mock audio")

    monkeypatch.setattr(briefs, "_build_brief_payload", payload)
    monkeypatch.setattr(briefs.subprocess, "run", say)
    with ThreadPoolExecutor(max_workers=2) as pool:
        readers = [pool.submit(read, engine, first) for _ in range(2)]
        try:
            assert entered.wait(5)
            # Let the losing insert finish its rollback before the independent
            # read-modify-write probe. Otherwise its failed insert can race the
            # probe's WAL snapshot upgrade even when speech holds no writer.
            done, pending = wait(readers, timeout=2, return_when=FIRST_COMPLETED)
            assert len(done) == len(pending) == 1
            duplicate = next(iter(done)).result()
            assert duplicate["audio_status"] == "pending"
            cached = read(engine, first)
            assert duplicate["snapshot_id"] == cached["snapshot_id"]
            assert cached["headline"] == "Project A"
            assert cached["audio_status"] == "pending"
            assert cached["audio_url"] is None
            # A separate write must finish before speech is allowed to resume.
            with Session(engine) as other:
                other.get(User, second).name = "unrelated update"
                other.commit()
            with Session(engine) as check:
                assert check.get(User, second).name == "unrelated update"
            assert not release.is_set() and not next(iter(pending)).done()
        finally:
            release.set()
        records = [reader.result(timeout=5) for reader in readers]
    assert {row["snapshot_id"] for row in records} == {cached["snapshot_id"]}
    assert len(calls) == 1
    assert read(engine, first)["audio_status"] == "ready"
    with Session(engine) as db:
        assert len(db.scalars(select(DailyBriefSnapshot)).all()) == 1


def test_speech_failure_preserves_text_and_user_isolation(store, monkeypatch):
    engine, first, second = store

    def broken(args, **kwargs):
        Path(args[2]).write_bytes(b"incomplete")
        raise TimeoutError()

    monkeypatch.setattr(briefs.subprocess, "run", broken)
    a = read(engine, first)
    b = read(engine, second)
    assert a["snapshot_id"] != b["snapshot_id"]
    assert a["headline"] == "Project A" and b["headline"] == "Project B"
    assert "Project A" not in b["audio_script"]
    assert a["audio_status"] == "unavailable" and a["audio_url"] is None
    assert not list(briefs.AUDIO_ROOT.iterdir())
    assert read(engine, first) == a


def test_forced_refresh_wins_over_delayed_render_and_keeps_existing_id(store, monkeypatch):
    engine, first, _ = store
    legacy_id = uuid4()
    with Session(engine) as db:
        db.add(DailyBriefSnapshot(id=legacy_id, user_id=first, brief_date=briefs._today_key(),
                                  items_payload={"headline": "legacy"}, audio_status="unavailable"))
        db.commit()
    assert read(engine, first)["headline"] == "legacy"
    entered = Event()
    release = Event()

    def say(args, **kwargs):
        if "Project A" in args[-1]:
            entered.set()
            if not release.wait(5):
                raise TimeoutError()
        Path(args[2]).write_text(args[-1], encoding="utf-8")

    monkeypatch.setattr(briefs.subprocess, "run", say)
    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(read, engine, first, True)
        try:
            assert entered.wait(5)
            with Session(engine) as db:
                db.scalar(select(Item).where(Item.user_id == first)).title = "Revised"
                db.commit()
            fresh = read(engine, first, True)
        finally:
            release.set()
        assert old.result(timeout=5) == fresh
    assert fresh["headline"] == "Revised"
    assert fresh["snapshot_id"] == str(legacy_id)
    assert fresh["audio_url"] == f"/api/mobile/daily-brief/audio/{legacy_id}"
    output = briefs.AUDIO_ROOT / f"{legacy_id}.aiff"
    assert list(briefs.AUDIO_ROOT.iterdir()) == [output]
    assert output.read_text(encoding="utf-8") == fresh["audio_script"]
    assert read(engine, first) == fresh


def test_two_explicit_refreshes_do_not_upgrade_a_stale_read_transaction(store, monkeypatch):
    engine, first, _ = store
    original = briefs._build_brief_payload
    both_read = Barrier(2, timeout=5)
    calls = []

    def say(args, **kwargs):
        calls.append(args[-1])
        Path(args[2]).write_bytes(b"mock audio")

    def payload(db, *, user_id):
        result = original(db, user_id=user_id)
        both_read.wait()
        return result

    monkeypatch.setattr(briefs.subprocess, "run", say)
    initial = read(engine, first)
    monkeypatch.setattr(briefs, "_build_brief_payload", payload)
    with ThreadPoolExecutor(max_workers=2) as pool:
        readers = [pool.submit(read, engine, first, True) for _ in range(2)]
        results = [reader.result(timeout=5) for reader in readers]
    assert len(calls) == 3
    assert all(record["snapshot_id"] == initial["snapshot_id"] for record in results)
    assert read(engine, first)["audio_status"] == "ready"
    assert len(list(briefs.AUDIO_ROOT.iterdir())) == 1
