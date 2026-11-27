"""Exercise real upgrades and physical restores on isolated synthetic databases.

Run with backend/.venv311/bin/python, optionally --pg-bin /path/to/postgresql/bin.
The PostgreSQL cluster lives under a private TemporaryDirectory on a Unix socket.
No existing database, container engine or desktop application is contacted.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from time import monotonic
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import URL, create_engine, text
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
os.environ.update(DATABASE_URL="sqlite://", WECHAT_AGENT_AUTO_START="false", RESEARCH_JOB_WORKER_ENABLED="false")
from app.models.commercial_identity import CommercialCredential
from app.models.decision_studio_entities import KnowledgeSpace
from app.models.entities import User, KnowledgeEntry
from app.models.research_entities import ResearchReportVersion, ResearchTrackingTopic
from app.schemas.commercial_migration import ApplyRequest, GrantRequest, PreviewRequest
from app.services.commercial_identity import Principal
from app.services import commercial_migration as migration

FIXTURES = BACKEND / "tests/fixtures/commercial_legacy"


def run(command, *, cwd=BACKEND, env=None):
    proc = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=180)
    if proc.returncode:
        raise RuntimeError(proc.stderr[-5000:] or proc.stdout[-5000:])
    return proc.stdout.strip()


def upgrade(url, revision):
    run([sys.executable, "-m", "alembic", "upgrade", revision], env={**os.environ, "DATABASE_URL": str(url)})


def fixture_id(label):
    return uuid5(NAMESPACE_URL, "urn:antifomo:synthetic:migration:" + label)


def seed(url):
    engine = create_engine(url)
    focus = json.loads((FIXTURES / "focus-reference.json").read_text())
    owner, space, report_id = UUID(focus.pop("user_id")), fixture_id("space"), fixture_id("report")
    focus_id = UUID(focus.pop("id"))
    outsider = fixture_id("outsider")
    report = json.loads((FIXTURES / "formal-report.json").read_text())
    with Session(engine) as db:
        db.add_all([User(id=owner, name="Synthetic owner"), User(id=outsider, name="Synthetic outsider")])
        db.flush()
        for uid in (owner, outsider):
            db.add(CommercialCredential(user_id=uid, username=str(uid), password_hash="disabled-rehearsal"))
        db.add(KnowledgeSpace(id=space, owner_user_id=owner, name="Synthetic space"))
        topic = ResearchTrackingTopic(
            id=fixture_id("topic"), user_id=owner, name="Migration fixture", keyword=report["keyword"]
        )
        db.add(topic)
        db.add(KnowledgeEntry(id=focus_id, user_id=owner, **focus))
        db.flush()
        db.add(
            ResearchReportVersion(
                id=report_id, topic_id=topic.id, report_title=report["report_title"], report_payload=report
            )
        )
        db.commit()
    engine.dispose()
    return (
        owner,
        outsider,
        space,
        [dict(source_kind="report", source_id=report_id), dict(source_kind="focus_reference", source_id=focus_id)],
    )


def import_batch(url, fixture):
    actor_id, _, space, refs = fixture
    engine = create_engine(url)
    with Session(engine) as db:
        actor = Principal(actor_id)
        request = PreviewRequest(space_id=space, items=refs)
        assert migration.preview(db, actor, request)["counts"] == {"permission_required": 2}
        for ref in refs:
            migration.authorize(db, actor, GrantRequest(space_id=space, **ref))
        preview = migration.preview(db, actor, request)
        assert preview["counts"] == {"ready": 2}
        apply = ApplyRequest(
            **request.model_dump(), snapshot_digest=preview["snapshot_digest"], idempotency_key="restore-batch"
        )
        batch = migration.apply(db, actor, apply)
        assert migration.apply(db, actor, apply)["id"] == batch["id"]
        batch_id = UUID(batch["id"])
    engine.dispose()
    return batch_id


def verify(url, fixture, batch_id):
    actor_id, outsider, _, _ = fixture
    engine = create_engine(url)
    with Session(engine) as db:
        actor = Principal(actor_id)
        batch = migration.batch(db, actor, batch_id)
        snapshots = [migration.read_item(db, actor, UUID(item["id"])) for item in batch["items"]]
        assert len(snapshots) == 2
        assert {item["source_kind"] for item in snapshots} == {"report", "focus_reference"}
        for item in snapshots:
            assert migration.fingerprint(item["snapshot"]) == item["source_digest"]
        try:
            migration.batch(db, Principal(outsider), batch_id)
        except HTTPException as exc:
            assert exc.status_code == 403
        else:
            raise AssertionError("Unrelated member could read restored manifest")
        hashes = sorted(item["source_digest"] for item in snapshots)
        version = db.scalar(text("SELECT version_num FROM alembic_version"))
        assert version == "20261118_0046"
    engine.dispose()
    return dict(
        revision=version,
        counts={"source": 2, "imported": 2, "batches": 1},
        restored_outsider_status=403,
        source_hashes=hashes,
    )


def rehearse(url, physical_restore):
    upgrade(url, "20261030_0045")
    fixture = seed(url)
    upgrade(url, "20261118_0046")
    batch_id = import_batch(url, fixture)
    before = verify(url, fixture, batch_id)
    started = monotonic()
    restored = physical_restore()
    after = verify(restored, fixture, batch_id)
    assert before == after
    return {**after, "restore_and_verify_seconds": round(monotonic() - started, 3), "result": "passed"}


def sqlite_rehearsal(folder):
    source, target = folder / "source.sqlite", folder / "restored.sqlite"

    def restore():
        with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
            src.backup(dst)
            assert dst.execute("pragma integrity_check").fetchone() == ("ok",)
            assert not dst.execute("pragma foreign_key_check").fetchall()
        return f"sqlite:///{target}"

    return rehearse(f"sqlite:///{source}", restore)


def pg_rehearsal(folder, bindir, exercise=rehearse):
    data, restored = folder / "pg", folder / "restored"
    version = run([bindir / "postgres", "--version"])
    run(
        [
            bindir / "initdb",
            "-D",
            data,
            "-U",
            "r5_actor",
            "--auth-local=trust",
            "--auth-host=reject",
            "--no-locale",
            "-E",
            "UTF8",
        ]
    )
    socket = folder / ".s.PGSQL.55493"
    url = URL.create(
        "postgresql+pg8000", username="r5_actor", database="postgres", query={"unix_sock": str(socket)}
    )
    active = []

    def start(path):
        run(
            [
                bindir / "pg_ctl",
                "-D",
                path,
                "-l",
                folder / "pg.log",
                "-o",
                f"-h '' -k '{folder}' -p 55493",
                "-w",
                "start",
            ]
        )
        active.append(path)

    def stop():
        if active:
            run([bindir / "pg_ctl", "-D", active[-1], "-m", "fast", "-w", "stop"])
            active.pop()

    def restore():
        stop()
        shutil.copytree(data, restored)
        start(restored)
        return url

    try:
        start(data)
        return {"server": version, **exercise(url, restore)}
    finally:
        stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, help="Use these local PostgreSQL server binaries for a second run")
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="af-r5-") as tmp:
        folder = Path(tmp)
        results = {"sqlite": sqlite_rehearsal(folder)}
        if args.pg_bin:
            results["postgresql"] = pg_rehearsal(folder, args.pg_bin.resolve())
            assert results["sqlite"]["source_hashes"] == results["postgresql"]["source_hashes"]
    report = (
        json.dumps(
            {"milestone": "2.12", "scope": "independent local databases, synthetic records", **results}, indent=2
        )
        + "\n"
    )
    print(report, end="")
    if args.receipt:
        args.receipt.write_text(report)


if __name__ == "__main__":
    main()
