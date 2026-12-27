"""Exercise a controlled PostgreSQL handoff with a disconnected replication link.
Only new, disposable, Unix-socket-only clusters are supported. No live failover.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import URL, create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def may_promote(*, fenced, caught_up, in_recovery):
    require(
        fenced is True and caught_up is True and in_recovery is True, "unsafe_handoff"
    )


def verify_response(original, replay, revision):
    require(
        replay.status_code == 200
        and replay.json()["revision"] == revision
        and replay.content == original,
        "replay_response_changed",
    )


def expect_refusal(standby, source, target):
    try:
        standby.promote(source, target)
    except ValueError as exc:
        if str(exc) != "unsafe_handoff":
            raise
    else:
        raise RuntimeError("unsafe_promotion")


def wait_for(check):
    start = time.monotonic()
    while not check():
        if time.monotonic() - start > 65:
            raise TimeoutError("replication condition unmet")
        time.sleep(0.15)


class Node:
    """Never target a caller-supplied data directory."""

    def __init__(self, bins, directory, name):
        self.bins = bins
        self.folder = directory / name
        self.folder.mkdir(mode=0o700)
        self.db = self.folder / "cluster"
        self.socket = self.folder / ".s.PGSQL.55476"
        self.url = URL.create(
            "postgresql+pg8000",
            username="r5_actor",
            database="postgres",
            query={"unix_sock": str(self.socket)},
        )
        self.engine = create_engine(self.url, poolclass=NullPool)
        self.active = False

    def run(self, *args):
        subprocess.run(
            [str(x) for x in args],
            check=True,
            capture_output=True,
            timeout=160,
            env={
                "PATH": os.environ.get("PATH", ""),
                "HOME": str(self.folder),
                "LC_ALL": "C",
                "PGCONNECT_TIMEOUT": "5",
            },
            cwd=self.folder,
        )

    def ctl(self, *options):
        self.run(self.bins / "pg_ctl", "-D", self.db, *options)

    def init(self):
        self.run(
            self.bins / "initdb",
            "-D",
            self.db,
            "-U",
            "r5_actor",
            "--auth-local=trust",
            "--auth-host=reject",
            "--no-locale",
            "-E",
            "UTF8",
        )
        with (self.db / "postgresql.conf").open("a") as stream:
            stream.write(
                "\nlisten_addresses=''\nwal_level=replica\nwal_keep_size='96MB'\nhot_standby=on\nwal_retrieve_retry_interval='500ms'\n"
            )

    def copy_of(self, source):
        require(source.stopped and self.stopped, "copy_only_fenced")
        shutil.copytree(source.db, self.db)
        (self.db / "standby.signal").touch()
        self.follow(source.folder)

    def follow(self, socket_dir):
        require(
            socket_dir.parent == self.folder.parent and "'" not in str(socket_dir),
            "invalid_peer",
        )
        with (self.db / "postgresql.conf").open("a") as stream:
            stream.write(
                f"\nprimary_conninfo='host={socket_dir} port=55476 user=r5_actor application_name=review_receiver connect_timeout=3'\n"
            )
        if self.active:
            self.ctl("reload")

    def start(self):
        self.ctl(
            "-l",
            self.folder / "node.log",
            "-o",
            f"-h '' -k '{self.folder}' -p 55476",
            "-w",
            "-t",
            "90",
            "start",
        )
        self.active = True
        require(
            self.scalar("SHOW listen_addresses") == ""
            and Path(self.scalar("SHOW data_directory")).samefile(self.db),
            "unexpected_postgres",
        )

    @property
    def stopped(self):
        return (
            not self.active
            and not (self.db / "postmaster.pid").exists()
            and not self.socket.exists()
        )

    def stop(self):
        self.engine.dispose()
        if self.active or (self.db / "postmaster.pid").exists():
            self.ctl("-m", "fast", "-w", "stop")
            self.active = False
        require(self.stopped, "fence_failed")

    def scalar(self, statement, **params):
        with self.engine.connect() as db:
            return db.scalar(text(statement), params)

    def streaming(self):
        return (
            self.scalar(
                "SELECT count(*) FROM pg_stat_wal_receiver WHERE status='streaming'"
            )
            == 1
        )

    def reached(self, target):
        return self.scalar(
            "SELECT pg_last_wal_replay_lsn() >= CAST(:target AS pg_lsn)", target=target
        )

    def promote(self, old, target):
        may_promote(
            fenced=old.stopped,
            caught_up=self.reached(target),
            in_recovery=self.scalar("SELECT pg_is_in_recovery()"),
        )
        self.ctl("-w", "promote")
        require(
            self.scalar("SELECT pg_is_in_recovery()") is False, "promotion_incomplete"
        )


def run_exercise(bins, folder):
    import test_r5_commercial_journey as fixture
    from pytest import MonkeyPatch

    with ExitStack() as stack:
        source, standby, rejoin = (
            Node(bins, folder, name) for name in ("a", "b", "repaired-a")
        )
        for node in (source, standby, rejoin):
            stack.callback(node.stop)
        source.init()
        source.start()
        fixture._upgrade(str(source.url))
        # Independent write marker for the pause test. Never modify the application's rows.
        with source.engine.begin() as db:
            db.execute(text("CREATE TABLE af_switch_probe (id integer PRIMARY KEY)"))
        source.stop()
        standby.copy_of(source)
        source.start()
        standby.start()
        wait_for(standby.streaming)
        require(
            standby.scalar("SELECT pg_is_in_recovery()") is True, "standby_not_readonly"
        )
        patch = stack.enter_context(MonkeyPatch.context())
        # Do not retain an idle pool on the primary we intentionally stop.
        patch.setattr(
            fixture,
            "create_engine",
            lambda *a, **kw: create_engine(*a, poolclass=NullPool, **kw),
        )
        generator = stack.enter_context(
            closing(fixture._team_rows(str(source.url), patch))
        )
        request, ids = next(generator)
        signal, _ = fixture.sample_opportunity((request, ids))
        path = f"/api/commercial/signal-inbox/{signal['id']}/triage"

        def assign(step, reason=None):
            return request(
                "admin",
                "POST",
                path,
                {
                    "expected_revision": step - 1,
                    "owner_id": ids["editor"],
                    "reason": reason or f"派工-{step}",
                    "status": "assigned",
                    "idempotency_key": f"move-{step}",
                    "due_at": "2027-01-01T10:00:00+08:00",
                },
            )

        def stream_sync():
            target = source.scalar("SELECT pg_current_wal_flush_lsn()::text")
            wait_for(lambda: standby.reached(target))
            return target

        def events(node):
            with node.engine.connect() as db:
                return [
                    tuple(row)
                    for row in db.execute(
                        text(
                            "SELECT revision,request_key,reason,owner_id::text FROM commercial_signal_triage_events ORDER BY revision"
                        )
                    )
                ]

        first = assign(1)
        require(
            first.status_code == 200 and first.json()["revision"] == 1,
            "first_not_recorded",
        )
        stream_sync()
        standby.follow(folder / "isolated")
        wait_for(
            lambda: (
                standby.scalar(
                    "SELECT count(*) FROM pg_stat_wal_receiver WHERE status='streaming'"
                )
                == 0
                and source.scalar("SELECT count(*) FROM pg_stat_replication") == 0
            )
        )
        # Only the observer keeps response bytes. The retry uses just the original request.
        observed = assign(2)
        require(
            observed.status_code == 200 and observed.json()["revision"] == 2,
            "write_unconfirmed",
        )
        observed_body = observed.content
        del observed
        target = source.scalar("SELECT pg_current_wal_flush_lsn()::text")
        require(
            len(events(standby)) == 1
            and len(events(source)) == 2
            and standby.reached(target) is not True,
            "lag_not_exercised",
        )
        expect_refusal(standby, source, target)
        # Establish streaming before pausing replay. The startup process must
        # be able to start its WAL receiver after the connection interruption.
        standby.follow(source.folder)
        wait_for(standby.streaming)
        caught_up = stream_sync()
        before = events(source)
        require(events(standby) == before, "event_catchup_failed")
        expect_refusal(standby, source, caught_up)
        standby.scalar("SELECT pg_wal_replay_pause()")
        wait_for(lambda: standby.scalar("SELECT pg_is_wal_replay_paused()"))
        with source.engine.begin() as db:
            db.execute(text("INSERT INTO af_switch_probe VALUES (1)"))
        require(
            source.scalar("SELECT count(*) FROM af_switch_probe") == 1, "missing_probe"
        )
        # The synthetic primary receives no further application writes.

        target = source.scalar("SELECT pg_current_wal_flush_lsn()::text")
        wait_for(
            lambda: standby.scalar(
                "SELECT pg_last_wal_receive_lsn() >= CAST(:target AS pg_lsn)",
                target=target,
            )
        )
        wait_for(
            lambda: standby.scalar("SELECT pg_get_wal_replay_pause_state()") == "paused"
        )
        start = time.monotonic()
        source.stop()
        require(
            source.stopped
            and standby.scalar("SELECT pg_is_in_recovery()") is True
            and standby.reached(target) is False
            and standby.scalar("SELECT count(*) FROM af_switch_probe") == 0,
            "fenced_lag_not_observed",
        )
        expect_refusal(standby, source, target)
        standby.scalar("SELECT pg_wal_replay_resume()")
        wait_for(lambda: standby.reached(target))
        require(
            events(standby) == before
            and standby.scalar("SELECT count(*) FROM af_switch_probe") == 1,
            "catchup_failed",
        )
        standby.promote(source, target)

        def session():
            with Session(standby.engine) as db:
                yield db

        patch.setitem(fixture.app.dependency_overrides, fixture.get_db, session)
        verify_response(observed_body, assign(2), 2)
        require(assign(2, "变更").status_code == 409, "changed_replay_accepted")
        verify_response(first.content, assign(1), 1)
        require(assign(3).json()["revision"] == 3, "post_handoff_write_failed")
        duration = time.monotonic() - start
        expected = [
            (i, "move-" + str(i), "派工-" + str(i), ids["editor"]) for i in range(1, 4)
        ]
        require(events(standby) == expected, "duplicate_event")
        # Quarantine the old primary. A new copy, never that old cluster, rejoins read-only.
        standby.stop()
        rejoin.copy_of(standby)
        standby.start()
        rejoin.start()
        wait_for(rejoin.streaming)
        require(assign(4).json()["revision"] == 4, "post_rejoin_write_failed")
        latest = standby.scalar("SELECT pg_current_wal_flush_lsn()::text")
        wait_for(lambda: rejoin.reached(latest))
        expected.append((4, "move-4", "派工-4", ids["editor"]))
        require(
            source.stopped
            and rejoin.scalar("SELECT pg_is_in_recovery()") is True
            and rejoin.scalar("SHOW transaction_read_only") == "on"
            and events(standby) == events(rejoin) == expected,
            "rejoin_failed",
        )
        return {
            "postgresql": standby.scalar("SHOW server_version"),
            "captured_utc": datetime.now(UTC).isoformat(),
            "synthetic": True,
            "single_host": True,
            "private_unix_sockets": True,
            "replication_interrupted": True,
            "lagging_replica_refused": True,
            "fenced_primary_lagging_replica_refused": True,
            "probe_received_before_fence_replayed_after": True,
            "active_primary_caught_up_replica_refused": True,
            "full_body_matches_after_handoff": 2,
            "promoted_after_fence_and_catchup": True,
            "lost_response_replayed": True,
            "conflicting_retry_status": 409,
            "confirmed_events": 4,
            "replica_events": 4,
            "primary_retired": True,
            "rebuilt_standby_read_only": True,
            "controlled_handoff_seconds": round(duration, 3),
            "automatic_failover": False,
            "external_delivery_verified": False,
            "production_approved": False,
        }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--pg-bin", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    bins = args.pg_bin.resolve(strict=True)
    if (
        not __debug__
        or args.output.exists()
        or args.output.is_symlink()
        or not all((bins / name).is_file() for name in ("initdb", "postgres", "pg_ctl"))
    ):
        cli.error("Require assertions, local binaries and a new receipt path")
    os.environ.update(
        DATABASE_URL="sqlite://",
        COMMERCIAL_TEAM_MODE="false",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        LLM_PROVIDER="mock",
        STRATEGY_LLM_PROVIDER="mock",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
    with tempfile.TemporaryDirectory(prefix="af-rejoin-", dir="/tmp") as temp:
        receipt = run_exercise(bins, Path(temp))
    with args.output.open("x", encoding="utf8") as out:
        json.dump(receipt, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
