"""Rehearse a PostgreSQL history migration across independent crash/restart processes."""

import argparse
import json
import multiprocessing
import os
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "output/acceptance/history-pg.json"
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
os.environ.update(
    DATABASE_URL="sqlite:///:memory:",
    WECHAT_AGENT_AUTO_START="false",
    COMMERCIAL_REFERENCE_REHEARSAL="true",
    LLM_PROVIDER="mock",
    STRATEGY_LLM_PROVIDER="mock",
    PENDING_ITEM_RECOVERY_ENABLED="false",
    RESEARCH_JOB_WORKER_ENABLED="false",
)

from app.api.commercial_reference_preview import HistoryBatch
from app.models.commercial_business import (
    CommercialAccount as Account,
)
from app.models.commercial_business import (
    CommercialOpportunity as Opportunity,
)
from app.models.commercial_identity import CommercialCredential
from app.models.commercial_intelligence import (
    IntelligenceSignal as Signal,
)
from app.models.commercial_intelligence import (
    IntelligenceSignalRevision as Edition,
)
from app.models.commercial_intelligence import (
    SourceConfigRevision as Config,
)
from app.models.commercial_intelligence import (
    SourceRegistration as Source,
)
from app.models.commercial_migration import MigrationItem, MigrationManifest
from app.models.commercial_playbook import PlaybookRevision as Playbook
from app.models.commercial_signal_evidence import SignalAttachmentRevision as Attachment
from app.models.commercial_work_record import WorkRecord as Record
from app.models.commercial_work_record import WorkRecordRevision as Revision
from app.models.commercial_workspace import (
    CommercialDraft as Draft,
)
from app.models.commercial_workspace import (
    CommercialDraftRevision as DraftRevision,
)
from app.models.commercial_workspace import OrganizationProfileRevision as Profile
from app.models.decision_studio_entities import KnowledgeSpace
from app.models.entities import User
from app.schemas.commercial_intelligence import ManualImport, SourceCreate
from app.services import commercial_intelligence as intel
from app.services import commercial_space_history as history
from app.services.commercial_identity import Principal
from fastapi import HTTPException
from r5_migration_rehearsal import pg_rehearsal, upgrade
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session


def save(data):
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    tmp = REPORT.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    tmp.replace(REPORT)


def checksum(value):
    return sha256(
        json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            default=str,
        ).encode()
    ).hexdigest()


def add_signal_fixture(db, owner, space, label):
    actor = Principal(owner)
    source = intel.create_source(
        db,
        actor,
        SourceCreate(
            space_id=space,
            name="Offline capture",
            entry_url="https://policy.example/",
            approved_domains=["policy.example"],
            kind="policy",
            status="active",
            authorization_ref="isolated fixture",
            idempotency_key="manual",
            collection_method="authorized_import",
            readable_scope="body_and_attachments",
        ),
    )
    captured = intel.manual_import(
        db,
        actor,
        UUID(str(source["id"])),
        ManualImport(
            title="Synthetic policy",
            url="https://policy.example/isolated",
            body=f"Independent offline history sample {label}.",
            authorization_ref="isolated fixture",
            idempotency_key="manual",
        ),
    )
    signal = captured["signals"][0]
    sid = UUID(str(signal["id"]))
    payload = {"sample": label}
    content = ("Isolated / " + label).encode()
    db.add(
        Attachment(
            signal_id=sid,
            revision_id=UUID(str(signal["revision_id"])),
            actor_id=owner,
            url_key=checksum("attachment"),
            version=1,
            sha256=sha256(content).hexdigest(),
            request_digest=checksum(payload),
            content=content,
            details=payload,
        )
    )
    account = Account(
        id=uuid4(),
        space_id=space,
        name="Synthetic",
        owner_id=owner,
        idempotency_key="account",
        request_digest=checksum(label),
    )
    manifest = MigrationManifest(
        id=uuid4(),
        space_id=space,
        actor_id=owner,
        purpose="synthetic",
        idempotency_key="test",
        request_digest=checksum(label),
        snapshot_digest=checksum(payload),
        status="applied",
    )
    db.add_all([account, manifest])
    db.flush()
    opportunity = Opportunity(
        id=uuid4(),
        space_id=space,
        account_id=account.id,
        signal_id=sid,
        title="Isolated",
        owner_id=owner,
        next_action="Review",
        idempotency_key="opp",
        request_digest=checksum(payload),
    )
    item = MigrationItem(
        id=uuid4(),
        manifest_id=manifest.id,
        source_kind="report",
        source_id=uuid4(),
        source_digest=checksum(payload),
        status="applied",
        snapshot=payload,
    )
    db.add_all([opportunity, item])
    db.flush()
    db.add(
        Playbook(
            opportunity_id=opportunity.id,
            migration_item_id=item.id,
            actor_id=owner,
            request_key="trial",
            request_digest=checksum(payload),
            revision=1,
            content=payload,
        )
    )
    db.flush()


def seed(engine):
    owners = []
    with Session(engine) as db:
        for label in ("primary", "other"):
            owner, space = uuid4(), uuid4()
            owners.append((owner, space))
            db.add(User(id=owner, name="Synthetic " + label))
            db.flush()
            db.add(
                CommercialCredential(
                    user_id=owner,
                    username=f"test-{label}",
                    password_hash="disabled-rehearsal",
                )
            )
            db.add(KnowledgeSpace(id=space, owner_user_id=owner, name="Test " + label))
            db.flush()
            draft = Draft(
                id=uuid4(),
                space_id=space,
                owner_id=owner,
                title="Trial",
                kind="draft",
                content={"v": 5},
                revision=5,
                content_digest=checksum({"v": 5}),
                idempotency_key="trial",
                request_digest=checksum(label),
            )
            source = Source(
                id=uuid4(),
                space_id=space,
                owner_id=owner,
                idempotency_key="trial",
                name="Offline",
                status="disabled",
                revision=6,
                config={"v": 6},
                request_digest=checksum(label),
            )
            db.add_all([draft, source])
            db.flush()
            for n in range(1, 6):
                db.add(
                    DraftRevision(
                        draft_id=draft.id,
                        revision=n,
                        actor_id=owner,
                        content={"v": n},
                        content_digest=checksum({"v": n}),
                    )
                )
            for n in range(1, 7):
                db.add(
                    Config(
                        source_id=source.id, revision=n, actor_id=owner, config={"v": n}
                    )
                )
            add_signal_fixture(db, owner, space, label)
            for index in range(17):
                r = Record(
                    id=uuid4(),
                    space_id=space,
                    kind="history_fixture",
                    object_key=f"sample-{index}",
                    revision=13,
                )
                db.add(r)
                db.flush()
                for n in range(1, 14):
                    payload = {
                        "actor_space": label,
                        "item": index,
                        "note": "历史版本",
                        "v": n,
                    }
                    db.add(
                        Revision(
                            record_id=r.id,
                            revision=n,
                            actor_id=owner,
                            request_key=f"v{n}",
                            request_digest=checksum(payload),
                            data=payload,
                        )
                    )
            for n in range(1, 21):
                payload = {"actor_space": label, "policy": n}
                db.add(
                    Profile(
                        space_id=space,
                        revision=n,
                        actor_id=owner,
                        idempotency_key=f"p{n}",
                        payload=payload,
                        request_digest=checksum(payload),
                    )
                )
        db.commit()
    return owners


def baseline(db, sid):
    # Independently enumerate authoritative fixture tables for all seven families.
    expected = {}
    for model, query in (
        (Profile, select(Profile.__table__).where(Profile.space_id == sid)),
        (
            Edition,
            select(Edition.__table__)
            .join(Signal, Signal.id == Edition.signal_id)
            .where(Signal.space_id == sid),
        ),
        (
            Attachment,
            select(Attachment.__table__)
            .join(Signal, Signal.id == Attachment.signal_id)
            .where(Signal.space_id == sid),
        ),
        (
            Playbook,
            select(Playbook.__table__)
            .join(Opportunity, Opportunity.id == Playbook.opportunity_id)
            .where(Opportunity.space_id == sid),
        ),
        (
            DraftRevision,
            select(DraftRevision.__table__)
            .join(Draft, Draft.id == DraftRevision.draft_id)
            .where(Draft.space_id == sid),
        ),
        (
            Config,
            select(Config.__table__)
            .join(Source, Source.id == Config.source_id)
            .where(Source.space_id == sid),
        ),
        (
            Revision,
            select(
                Revision.__table__,
                Record.kind,
                Record.object_key,
                Record.opportunity_id,
            )
            .join(Record, Record.id == Revision.record_id)
            .where(Record.space_id == sid, Record.kind == "history_fixture"),
        ),
    ):
        for row in db.execute(query).mappings():
            uid = checksum(
                ["history-v1", str(sid), model.__tablename__, str(row["id"])]
            )
            assert uid not in expected
            expected[uid] = checksum(dict(row))
    assert len(expected) == 256
    return expected


def mapped(db, sid):
    rows = db.execute(
        select(Record.object_key, Record.revision, Revision.revision, Revision.data)
        .join(Revision, Revision.record_id == Record.id)
        .where(Record.space_id == sid, Record.kind == history.KIND)
    ).all()
    result = {}
    sizes = []
    for key, head, n, page in rows:
        assert n == head == 1 and page["space"] == str(sid) and checksum(page) == key
        links = page["links"]
        assert 1 <= len(links) <= history.LIMIT and result.keys().isdisjoint(links)
        sizes.append(len(links))
        result.update(links)
    return result, sorted(sizes)


def step(engine, owner, space, cmd=None):
    with Session(engine) as db:
        return history.advance(db, Principal(owner), space, cmd)


def rejected(fn, status):
    try:
        fn()
    except HTTPException as exc:
        assert exc.status_code == status, exc.status_code
        return status
    raise AssertionError(f"expected HTTP {status}")


def command(plan):
    return HistoryBatch(plan_id=plan["plan_id"], idempotency_key=uuid4().hex)


def crash_worker(url, owner, space, cmd, stage, ready, release):
    # Each process opens its own engine. Exit bypasses Python cleanup so the
    # uncommitted transaction is abandoned through an abrupt connection loss.
    engine = create_engine(url)
    with Session(engine) as db:
        if stage == "flushed":

            @event.listens_for(db, "before_commit")
            def forced_exit(session):
                session.flush()
                links, _ = mapped(session, space)
                assert len(links) == history.LIMIT
                ready.set()
                assert release.wait(150)
                os._exit(71)
        else:

            @event.listens_for(db, "after_commit")
            def dropped_ack(session):
                os._exit(72)

        history.advance(db, Principal(owner), space, cmd)
        raise AssertionError("Crash hook was never called")


def collide(url, engine, owner, space, cmd):
    ctx = multiprocessing.get_context("spawn")
    ready, release = ctx.Event(), ctx.Event()
    processes = [
        ctx.Process(
            target=crash_worker, args=(url, owner, space, cmd, stage, ready, release)
        )
        for stage in ("flushed", "committed")
    ]
    first, second = processes
    try:
        first.start()
        until = monotonic() + 150
        while not ready.wait(0.2):
            assert first.is_alive() and monotonic() < until, ("worker", first.exitcode)
        second.start()
        until = monotonic() + 130
        while True:
            with engine.connect() as conn:
                waiters = conn.execute(
                    text(
                        "SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND NOT granted"
                    )
                ).scalar_one()
            if waiters:
                break
            assert second.is_alive() and monotonic() < until, (
                "worker",
                second.exitcode,
            )
            sleep(0.3)
        with Session(engine) as db:
            assert mapped(db, space) == ({}, [])
        release.set()
        first.join(60)
        second.join(90)
        codes = [p.exitcode for p in processes]
        assert codes == [71, 72], codes
        return {
            "workers": 2,
            "simultaneous_waiters": waiters,
            "visible_before_commit": 0,
            "exit_after_flush": 71,
            "exit_after_commit": 72,
        }
    finally:
        release.set()
        for worker in processes:
            if worker.pid and worker.is_alive():
                worker.terminate()
                worker.join(10)


def exercise(url, restore):
    upgrade(url, "head")
    engine = create_engine(url)
    (owner, sid), (other, other_sid) = seed(engine)
    with Session(engine) as db:
        expected = baseline(db, sid)
        foreign = baseline(db, other_sid)
        assert expected.keys().isdisjoint(foreign)
    plan = step(engine, owner, sid)
    assert plan["history"] == 256 and plan["verified"] == 0
    assert (
        len(plan["families"]) == 7 and plan["projects"] == 1 and not plan["blocked"]
    ), plan
    original = command(plan)
    data = {
        "fixture": "synthetic",
        "families": plan["families"],
        "expected": len(expected),
        "other_space": len(foreign),
        "owner_scope": rejected(lambda: step(engine, other, sid), 403),
        "status": "workers",
    }
    save(data)
    data.update(collide(url, engine, owner, sid, original))
    data["stale_after_ack_loss"] = rejected(
        lambda: step(engine, owner, sid, original), 409
    )
    plan = step(engine, owner, sid)
    assert plan["verified"] == history.LIMIT
    data["verified_after_restart"] = [plan["verified"]]
    save(data)
    while plan["state"] == "pending":
        previous = plan["verified"]
        plan = step(engine, owner, sid, command(plan))
        assert plan["verified"] == min(previous + history.LIMIT, len(expected))
        data["verified_after_restart"].append(plan["verified"])
    assert plan["state"] == "verified" and plan["verified"] == len(expected)
    assert step(engine, owner, sid, command(plan)) == plan
    data["complete_noop"] = True
    with Session(engine) as db:
        actual, sizes = mapped(db, sid)
        assert actual == expected and mapped(db, other_sid) == ({}, [])
        data.update(
            page_sizes=sizes,
            foreign_links=len(actual.keys() & foreign.keys()),
            digest_before=checksum(expected),
            digest_after=checksum(actual),
        )
        row = db.scalar(
            select(Revision)
            .join(Record, Revision.record_id == Record.id)
            .where(
                Record.space_id == sid,
                Record.kind == "history_fixture",
                Revision.revision == 3,
            )
        )
        for action in ("update", "delete"):
            if action == "update":
                row.data = {"changed": True}
            else:
                db.delete(row)
            try:
                db.flush()
            except DBAPIError as err:
                assert "R3 history is append-only" in str(err.orig)
                data["db_rejected_" + action] = True
            else:
                raise AssertionError("Expected database append-only protection")
            finally:
                db.rollback()
        parent = db.get(Record, row.record_id)
        parent.object_key = "drift"
        db.flush()
        data["parent_key_drift_detected"] = rejected(
            lambda: history.advance(db, Principal(owner), sid), 409
        )
        db.rollback()
        parent.revision += 1
        db.flush()
        data["revision_gap_detected"] = rejected(
            lambda: history.advance(db, Principal(owner), sid), 409
        )
        db.rollback()
    engine.dispose()
    save({**data, "status": "restoring"})
    restore()
    engine = create_engine(url)
    try:
        assert step(engine, owner, sid) == plan
        with Session(engine) as db:
            restored, restored_sizes = mapped(db, sid)
            assert sizes == restored_sizes and restored == baseline(db, sid) == expected
            assert baseline(db, other_sid) == foreign and mapped(db, other_sid) == (
                {},
                [],
            )
            data.update(
                status="passed",
                cold_restore=True,
                digest_restored=checksum(restored),
                missing=0,
                duplicates=0,
                content_changes=0,
            )
    finally:
        engine.dispose()
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--pg-bin", required=True, type=Path)
    args = cli.parse_args()
    save({"status": "setup"})
    with TemporaryDirectory(prefix="af-hist-pg-", dir="/tmp") as scratch:
        save(pg_rehearsal(Path(scratch), args.pg_bin.resolve(), exercise))
