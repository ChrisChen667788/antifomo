"""Focused checks for isolated backup boundaries; no use of DATABASE_URL."""

import sqlite3
import sys
from contextlib import closing
from uuid import uuid4

import pytest
import upgrade_trial as trial


def schema(path, revision):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE alembic_version(version_num text)")
        db.execute("INSERT INTO alembic_version VALUES (?)", (revision,))
        db.execute("CREATE TABLE synthetic(id integer primary key,source text)")
        db.execute("INSERT INTO synthetic VALUES(1,'before')")


def contents(path):
    with closing(sqlite3.connect(path)) as db:
        return (
            db.execute("SELECT version_num FROM alembic_version").fetchall(),
            db.execute("SELECT * FROM synthetic").fetchall(),
        )


@pytest.mark.parametrize("revision", ["20261118_0048", "20261213_0052"])
def test_preimage_survives_head_changes_and_fresh_upgrade(tmp_path, revision):
    primary = tmp_path / "original"
    schema(primary, revision)
    before = contents(primary)
    backup = tmp_path / "pre-upgrade"
    trial.clone(primary, backup, "sqlite")
    with closing(sqlite3.connect(primary)) as db, db:
        db.execute("UPDATE alembic_version SET version_num=?", (trial.HEAD,))
        db.execute("UPDATE synthetic SET source='newer'")
    copy = tmp_path / "after"
    trial.clone(primary, copy, "sqlite")
    assert contents(copy) == contents(primary) != before
    destination = tmp_path / "restored"
    trial.clone(backup, destination, "sqlite")
    assert contents(destination) == before
    with closing(sqlite3.connect(destination)) as db, db:
        db.execute("UPDATE alembic_version SET version_num=?", (trial.HEAD,))
    assert contents(destination) == ([(trial.HEAD,)], [(1, "before")])
    assert contents(backup) == before
    assert contents(primary) == contents(copy)


def test_no_existing_or_symlink_destinations(tmp_path):
    path = tmp_path / "fixture"
    schema(path, "old")
    original = contents(path)
    linked = tmp_path / "alias"
    linked.symlink_to(path)
    dangling = tmp_path / "dangling"
    dangling.symlink_to(tmp_path / "missing")
    for out in (path, linked, dangling):
        with pytest.raises(ValueError):
            trial.clone(path, out, "sqlite")
    with pytest.raises(ValueError):
        trial.clone(linked, tmp_path / "new", "sqlite")
    assert contents(path) == original and not (tmp_path / "missing").exists()


def test_running_postgresql_never_copied_or_started(tmp_path):
    cluster = tmp_path / "cluster"
    cluster.mkdir()
    (cluster / "PG_VERSION").write_text("16")
    (cluster / "postmaster.pid").write_text("1")
    with pytest.raises(ValueError):
        trial.clone(cluster, tmp_path / "copy", "postgresql")
    with pytest.raises(ValueError), trial.active(cluster, "postgresql", None):
        pytest.fail("running database opened")
    assert not (tmp_path / "copy").exists()


def test_multiple_version_heads_rejected_before_any_fixture_reads(tmp_path):
    path = tmp_path / "split"
    schema(path, "old")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO alembic_version VALUES('second')")
    with trial.active(path, "sqlite", None) as url, pytest.raises(AssertionError):
        trial.capture(url, [str(uuid4()) for _ in range(3)], "old")


def test_marker_detects_copying_upgraded_database(tmp_path):
    path = tmp_path / "head"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE commercial_inference_hosts(id text primary key,serial int,state text)"
        )
    with trial.active(path, "sqlite", None) as url:
        trial.marker(url, False)
        trial.marker(url, True)
    wrong = tmp_path / "wrong"
    trial.clone(path, wrong, "sqlite")
    with trial.active(wrong, "sqlite", None) as url, pytest.raises(AssertionError):
        trial.marker(url, False)


def test_explicit_output_cannot_overwrite_prior_receipt(tmp_path, monkeypatch):
    path = tmp_path / "receipt.json"
    path.write_text("previous")
    monkeypatch.setattr(
        sys,
        "argv",
        ["upgrade_trial.py", "--pg-bin", str(tmp_path), "--output", str(path)],
    )
    with pytest.raises(SystemExit) as exc:
        trial.main()
    assert exc.value.code == 2
    assert path.read_text() == "previous"
