"""Run from the repository root with backend/.venv311/bin/python -B scripts/acceptance/volume_transactions.py."""

import argparse
import json
import os
import shutil
import sqlite3
import sys
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "output/acceptance/volume.json"
sys.path[:0] = [
    str(ROOT / "backend"),
    str(ROOT / "backend/tests"),
    str(ROOT / "scripts"),
]
os.environ.update(
    DATABASE_URL="sqlite:///:memory:",
    LLM_PROVIDER="mock",
    STRATEGY_LLM_PROVIDER="mock",
    PENDING_ITEM_RECOVERY_ENABLED="false",
    RESEARCH_JOB_WORKER_ENABLED="false",
    WECHAT_AGENT_AUTO_START="false",
)
import pytest
from r5_migration_rehearsal import pg_rehearsal
from sqlalchemy import create_engine
from test_commercial_v3_volumes import channel, desk, part, pdf, reader  # noqa: F401
from test_r5_commercial_journey import migrated_team


class Cluster:
    # Passing a URL through the plugin keeps tests off existing user databases.
    def __init__(self, url, restricted):
        self.url = url
        self.restricted = restricted

    @pytest.fixture
    def restricted_lots(self):
        return self.restricted

    @pytest.fixture
    def cluster_url(self):
        return self.url


@pytest.fixture
def team(tmp_path, monkeypatch, cluster_url, restricted_lots):
    global REPORT
    REPORT = report_file(cluster_url is not None, restricted_lots)
    database = (
        str(cluster_url) if cluster_url else f"sqlite:///{tmp_path / 'r5.sqlite'}"
    )
    yield from migrated_team(database, monkeypatch)


class Postgres:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=()):
        return self.conn.exec_driver_sql(sql.replace("?", "%s"), params)


@contextmanager
def independent(path, url):
    if url is None:
        assert path.is_file()
        with closing(
            sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, isolation_level=None)
        ) as conn:
            yield conn
        return
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("set default_transaction_read_only=on")
            yield Postgres(conn)
    finally:
        engine.dispose()


def pg_summary(verifier):
    return tuple(
        verifier.execute(
            "select count(*), count(distinct r.xmin::text), max(r.revision), sum(octet_length(r.data::text)) "
            "from commercial_work_record_revisions r join commercial_work_records w on w.id=r.record_id where w.kind='v3_bid_volumes'"
        ).fetchone()
    )


def metrics(latencies):
    ordered = sorted(latencies)
    return {
        **{
            f"p{q}_ms": round(ordered[ceil(len(ordered) * q / 100) - 1], 3)
            for q in (50, 95, 99, 100)
        },
        "count": len(ordered),
        "mean_ms": round(sum(ordered) / len(ordered), 3),
    }


def save(data):
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    temporary = REPORT.with_suffix(".partial")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(REPORT)


def check(api, expected):
    api.data = api.read()
    assert api.book["counts"]["reviewed"] == expected
    assert api.book["ready"] is (expected == 600)


def test_transactions(reader, tmp_path, cluster_url, restricted_lots):  # noqa: F811
    path = tmp_path / "r5.sqlite"
    raws = [
        pdf(*(f"Section {i} must provide item {j}" for j in range(150)))
        for i in range(4)
    ]
    reader.register(
        [part(raw, n * 150 + 1, n * 150 + 150) for n, raw in enumerate(raws)]
    )
    for index, raw in enumerate(raws, 1):
        reader.parse(raw, index)
    reader.send("assign", start=1, end=600, owner=reader.member)
    if restricted_lots:
        payload = {
            "action": "lot_access",
            "basis": reader.data["basis"],
            "expected_revision": reader.data["revision"],
            "idempotency_key": uuid4().hex,
            "reason": "Restrict to assigned volume",
            "grants": [
                {
                    "user_id": reader.member,
                    "lots": ["A"],
                    "expires": "2026-11-29T00:00:00Z",
                }
            ],
        }
        changed = reader.desk.req("admin", "POST", reader.url, payload)
        assert changed.status_code == 200
        reader.data = changed.json()
        assert reader.data["lot_access"]["grants"][0]["active"]
        assert reader.read("editor")["lot_access"]["restricted"]
    assert [r["page"] for r in reader.rows] == list(range(1, 601))
    assert len({r["ref"] for r in reader.rows}) == 600
    start_revision = reader.data["revision"]
    ids = reader.desk.c["ids"]
    data = {
        "status": "in_progress",
        "started": datetime.now(UTC).isoformat(),
        "pages": 600,
        "restricted_lots": restricted_lots,
        "setup_revisions": start_revision,
        "engine": "PostgreSQL" if cluster_url else "SQLite",
        "scope": "Synthetic PDF, isolated migrated database, two authenticated users, one serial TestClient writer, independent read-only connection",
    }
    save(data)
    with independent(path, cluster_url) as verifier:
        rid, rev = verifier.execute(
            "select id,revision from commercial_work_records where kind='v3_bid_volumes'"
        ).fetchone()
        assert rev == start_revision
        if cluster_url:
            for setting in (
                "server_version",
                "fsync",
                "synchronous_commit",
                "full_page_writes",
            ):
                data[setting] = verifier.execute("show " + setting).fetchone()[0]
            assert all(
                data[k] == "on"
                for k in ("fsync", "synchronous_commit", "full_page_writes")
            )
        else:
            data["sqlite_version"] = sqlite3.sqlite_version
            data["journal_mode"] = verifier.execute("pragma journal_mode").fetchone()[0]
        latencies = []
        started = perf_counter()
        for page in range(1, 601):
            for action, who in (("respond", "editor"), ("review", "admin")):
                key = uuid4().hex
                ref = reader.rows[page - 1]["ref"]
                payload = (
                    {"note": f"Response for page {page}"}
                    if who == "editor"
                    else {"approve": True, "reason": "Independent synthetic review"}
                )
                before = perf_counter()
                reader.send(action, who, ref=ref, idempotency_key=key, **payload)
                latency = (perf_counter() - before) * 1000
                rev += 1
                assert reader.data["revision"] == rev
                row = verifier.execute(
                    "select actor_id, request_key from commercial_work_record_revisions where record_id=? and revision=?",
                    (rid, rev),
                ).fetchone()
                assert row and UUID(str(row[0])) == UUID(ids[who]) and row[1] == key
                latencies.append(latency)
                if page == 600 and who == "editor":
                    check(reader, 599)
                if len(latencies) in (1, 10) or len(latencies) % 50 == 0:
                    assert shutil.disk_usage(path.parent).free > 1_500_000_000
                    data.update(
                        verified_commits=len(latencies),
                        elapsed_s=round(perf_counter() - started, 3),
                        size_bytes=verifier.execute(
                            "select pg_database_size(current_database())"
                        ).fetchone()[0]
                        if cluster_url
                        else path.stat().st_size,
                        request=metrics(latencies),
                    )
                    save(data)
                    print(json.dumps(data), flush=True)
        assert len(latencies) == rev - start_revision == 1200
        assert verifier.execute(
            "select count(*), count(distinct request_key), min(revision), max(revision) from commercial_work_record_revisions "
            "where record_id=? and revision>?",
            (rid, start_revision),
        ).fetchone() == (1200, 1200, start_revision + 1, rev)
        data.update(
            respond=metrics(latencies[::2]),
            review=metrics(latencies[1::2]),
            failed_writes=0,
        )
        if cluster_url:
            data["distinct_transaction_ids"] = verifier.execute(
                "select count(distinct xmin::text) from commercial_work_record_revisions where record_id=? and revision>?",
                (rid, start_revision),
            ).fetchone()[0]
            assert data["distinct_transaction_ids"] == 1200
        check(reader, 600)
        checksum = reader.book["checksum"]
        assert checksum and not reader.book["frozen"]
        reader.send(
            "review", ref=ref, idempotency_key=key, expected_revision=rev - 1, **payload
        )
        reader.send(
            "review",
            ref=ref,
            idempotency_key=key,
            expected_revision=rev - 1,
            approve=True,
            reason="Changed",
            code=409,
        )
        reader.send("freeze", checksum="0" * 64, code=409)
        assert reader.read()["revision"] == rev
        reader.send("freeze", checksum=checksum)
        assert reader.book["frozen"]
        reader.send(
            "assign",
            start=301,
            end=301,
            owner=reader.member,
            arbitration="Border needs review",
        )
        check(reader, 599)
        assert [r["page"] for r in reader.rows if r["status"] != "approved"] == [301]
        assert not reader.book["frozen"]
        reader.send("freeze", checksum=checksum, code=409)
        reader.respond(300)
        reader.review(300)
        check(reader, 600)
        assert reader.book["checksum"] != checksum
        reader.send("freeze", checksum=reader.book["checksum"])
        assert reader.book["frozen"]
        if cluster_url:
            data["revision_summary"] = pg_summary(verifier)
            assert tuple(data["revision_summary"][:3]) == (rev + 5,) * 3
            data["integrity"] = "distinct xmin for every stored revision"
        else:
            assert verifier.execute("pragma quick_check").fetchall() == [("ok",)]
            assert not verifier.execute("pragma foreign_key_check").fetchall()
            data["integrity"] = "quick_check ok, foreign_key_check clean"
    # Reopen after the verifier has closed, including the post-freeze change.
    if not cluster_url:
        with independent(path, None) as reopened:
            current, payload_json = reopened.execute(
                "select w.revision, r.data from commercial_work_records w "
                "join commercial_work_record_revisions r "
                "on r.record_id=w.id and r.revision=w.revision where w.id=?",
                (rid,),
            ).fetchone()
            assert current == reader.data["revision"] == rev + 5
            book = next(iter(json.loads(payload_json)["volumes"].values()))
            approved = [
                r["page"] for r in book["rows"] if r.get("review", {}).get("approve")
            ]
            assert approved == list(range(1, 601))
            assert reopened.execute(
                "select count(*), count(distinct request_key) "
                "from commercial_work_record_revisions "
                "where record_id=? and revision>? and revision<=?",
                (rid, start_revision, rev),
            ).fetchone() == (1200, 1200)
            data.update(reopened_revision=current, reopened_approved=len(approved))
    data.update(
        status="pending_restore" if cluster_url else "passed",
        checkpoints=[599, 600, 599, 600],
        replay="no extra revision",
        changed_input_same_key=409,
        forged_checksum=409,
        stale_checksum=409,
        final_revision=reader.data["revision"],
        finished=datetime.now(UTC).isoformat(),
    )
    save(data)


def report_file(pg, restricted):
    suffix = ("-pg" if pg else "") + ("-restricted" if restricted else "")
    directory = Path(os.environ.get("AF_VOLUME_OUTPUT_DIR", ROOT / "output/acceptance"))
    return directory / f"volume{suffix}.json"


def launch(folder, url=None):
    save({"status": "setup"})
    code = pytest.main(
        [
            __file__,
            "-qs",
            "-p",
            "no:cacheprovider",
            "--tb=short",
            f"--basetemp={folder}/run",
        ],
        plugins=[Cluster(url, args.restrict_lots)],
    )
    if code:
        data = json.loads(REPORT.read_text())
        save({**data, "status": "failed", "pytest_exit": int(code)})
        raise SystemExit(code)


def pg_test(url, restore):
    launch(scratch, url)
    data = json.loads(REPORT.read_text())
    assert data["status"] == "pending_restore"
    begin = perf_counter()
    restore()
    with independent(None, url) as verifier:
        assert tuple(data["revision_summary"]) == pg_summary(verifier)
        version, frozen = verifier.execute(
            "select w.revision,r.data from commercial_work_records w join commercial_work_record_revisions r on w.id=r.record_id "
            "and w.revision=r.revision where w.kind='v3_bid_volumes'"
        ).fetchone()
        assert version == data["final_revision"]
        volume = next(iter(frozen["volumes"].values()))
        assert volume["handoff"]["counts"]["reviewed"] == 600
        assert [
            r["page"] for r in volume["rows"] if r.get("review", {}).get("approve")
        ] == list(range(1, 601))
    data.update(
        status="passed",
        cold_restore_s=round(perf_counter() - begin, 3),
        restored_approved=600,
    )
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--pg-bin", type=Path)
    cli.add_argument("--restrict-lots", action="store_true")
    args = cli.parse_args()
    REPORT = report_file(bool(args.pg_bin), args.restrict_lots)
    if os.getenv("AF_VOLUME_OUTPUT_DIR") and (
        REPORT.exists()
        or REPORT.is_symlink()
        or REPORT.with_suffix(".partial").exists()
        or REPORT.with_suffix(".partial").is_symlink()
    ):
        cli.error("choose a new output directory for this trial")
    with TemporaryDirectory(
        prefix="af-vol-", dir="/tmp" if args.pg_bin else None
    ) as scratch:
        if args.pg_bin:
            save(pg_rehearsal(Path(scratch), args.pg_bin.resolve(), pg_test))
        else:
            launch(scratch)
