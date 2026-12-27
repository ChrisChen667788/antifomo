"""Native commercial tenant test. Synthetic teams in a new private PG cluster only."""

import argparse
import json
import os
import secrets
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from threading import Barrier
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
INBOX = "/api/commercial/signal-inbox"


def require(ok, label):
    if not ok:
        raise ValueError(label)


def actor_for(step):
    # Owner and editor both exceed the reviewer minimum of the triage endpoint.
    return "admin" if step % 2 else "editor"


def validate(code, data, own, peers, revision, kind):
    if kind in ("outside_read", "outside_write"):
        require(code in (403, 404), "expected_scope_denial")
        require(
            not any(val in str(data) for peer in peers for val in peer.values()),
            "denial_leaked_project",
        )
    elif kind == "conflict":
        require(code == 409, "accepted_stale_request")
    else:
        require(code == 200, "authorized_action_failed")
        if kind == "queue":
            require(len(data["items"]) == 1, "unexpected_queue_size")
            data = data["items"][0]
        require(
            data.get("signal_id") == own["signal"]
            and data.get("owner_id") == own["editor"]
            and data.get("revision") == revision
            and data.get("reason") == own["code"] + "-" + str(revision),
            "wrong_scope_or_revision",
        )


def checked_history(rows, teams, rounds):
    expected = {
        (
            t["signal"],
            t[actor_for(i)],
            t["editor"],
            i,
            "move-" + str(i),
            t["code"] + "-" + str(i),
        )
        for t in teams
        for i in range(1, rounds + 1)
    }
    require(
        len(expected) == len(rows) == rounds * len(teams) and set(rows) == expected,
        "divergent_history",
    )


def percentile(samples):
    require(len(samples) > 0, "no_timings")
    return round(sorted(samples)[ceil(len(samples) * 0.95) - 1], 3)


def commands(teams, step):
    for n, own in enumerate(teams):
        offset = 1 + ((step - 1) // 2) % (len(teams) - 1)
        other = teams[(n + offset) % len(teams)]
        for kind, t in (
            ("assign", own),
            ("outside_write", other),
            ("outside_read", other),
        ):
            yield n, kind, t, step
    for n, own in enumerate(teams):
        for kind in ("replay", "queue", "conflict"):
            yield n, kind, own, step


def verify_receipt(original, replay):
    # Compare the entire JSON response body including fields not used in validate().
    require(bool(original) and original == replay, "replay_body_changed")


def matrix(observed, count, rounds):
    expected = Counter()
    for step in range(1, rounds + 1):
        for j in range(count):
            target = (j + 1 + (step - 1) // 2 % (count - 1)) % count
            for mode in ("outside_read", "outside_write"):
                expected[actor_for(step), j, target, mode] += 1
    require(expected == observed, "matrix_mismatch")
    result = {}
    pairs = count * (count - 1)
    for role in ("admin", "editor"):
        read = {(a, b) for r, a, b, k in observed if r == role and k == "outside_read"}
        write = {
            (a, b) for r, a, b, k in observed if r == role and k == "outside_write"
        }
        complete = len(read & write) == pairs
        if rounds >= 2 * (count - 1):
            require(complete, "incomplete_matrix")
        result[role] = {
            "all_directed_pairs_checked": complete,
            "directed_pairs_with_both_denials": len(read & write),
            "possible_pairs": pairs,
            "denied_reads": sum(
                q
                for (r, _, _, k), q in observed.items()
                if r == role and k == "outside_read"
            ),
            "denied_writes": sum(
                q
                for (r, _, _, k), q in observed.items()
                if r == role and k == "outside_write"
            ),
            "observations": [
                {
                    "from": j + 1,
                    "to": i + 1,
                    "reads": observed[role, j, i, "outside_read"],
                    "writes": observed[role, j, i, "outside_write"],
                }
                for j, i in sorted(read | write)
            ],
        }
    return result


def exercise(url, restore, count, rounds, fixture):
    from app.models.commercial_triage import CommercialSignalTriage as Triage
    from app.models.commercial_triage import CommercialSignalTriageEvent as Event
    from pytest import MonkeyPatch
    from sqlalchemy import create_engine, select, text
    from sqlalchemy.orm import Session

    require(
        url.query.get("unix_sock") and url.host is None and url.database == "postgres",
        "socket_required",
    )
    fixture._upgrade(str(url))
    engine = create_engine(url, pool_size=count * 3, max_overflow=0)
    teams = []
    timings = {}
    observed = Counter()
    validated = Counter()
    responses = {}

    def session():
        with Session(engine) as db:
            yield db

    def history():
        with Session(engine) as db:
            events = db.scalars(select(Event)).all()
            checked_history(
                [
                    (
                        str(e.signal_id),
                        str(e.actor_id),
                        str(e.owner_id),
                        e.revision,
                        e.request_key,
                        e.reason,
                    )
                    for e in events
                ],
                teams,
                rounds,
            )
            require(
                {
                    (str(e.signal_id), str(e.owner_id), e.revision)
                    for e in db.scalars(select(Triage))
                }
                == {(t["signal"], t["editor"], rounds) for t in teams},
                "state_mismatch",
            )
            require(
                db.scalar(text("SHOW listen_addresses")) == "", "tcp_is_not_disabled"
            )

    with MonkeyPatch.context() as patch:
        patch.setattr(fixture.get_settings(), "commercial_team_mode", True)
        patch.setitem(fixture.app.dependency_overrides, fixture.get_db, session)
        try:
            with fixture.TestClient(fixture.app) as client:
                auth = {}
                for n in range(count):
                    code = "scope-" + str(n)
                    pw = secrets.token_urlsafe(30)
                    with Session(engine) as db:
                        admin, space = fixture.bootstrap_identity(
                            db,
                            username=code + ".admin",
                            password=pw,
                            name="采购经理",
                            space_name="隔离工作区",
                        )
                        editor, _ = fixture.bootstrap_identity(
                            db,
                            username=code + ".editor",
                            password=pw,
                            name="售前",
                            space_id=space.id,
                            role="editor",
                            persona="sa",
                        )
                        team = {
                            "code": code,
                            "space": str(space.id),
                            "admin": str(admin.id),
                            "editor": str(editor.id),
                        }
                    for actor in ("admin", "editor"):
                        response = client.post(
                            "/api/commercial/auth/login",
                            json={"username": code + "." + actor, "password": pw},
                        )
                        require(response.status_code == 200, "fixture_login_failed")
                        auth[n, actor] = {
                            "Authorization": "Bearer " + response.json()["access_token"]
                        }

                    def invoke(actor, method, path, body=None, index=n):
                        return client.request(
                            method, path, headers=auth[index, actor], json=body
                        )

                    signal, opportunity = fixture.sample_opportunity((invoke, team))
                    team.update(
                        signal=signal["id"],
                        source=signal["source_id"],
                        revision=signal["revision_id"],
                        opportunity=opportunity["id"],
                        account=opportunity["account_id"],
                    )
                    require(
                        all(isinstance(v, str) and v for v in team.values()),
                        "missing_marker",
                    )
                    teams.append(team)
                require(
                    len({t["signal"] for t in teams}) == count,
                    "unexpected_deduplication",
                )

                def perform(job, gate):
                    n, kind, target, step = job
                    actor = actor_for(step)
                    get = kind in ("queue", "outside_read")
                    path = INBOX + (
                        "?space_id=" + target["space"]
                        if get
                        else "/" + target["signal"] + "/triage"
                    )
                    body = (
                        None
                        if get
                        else {
                            "expected_revision": step - 1,
                            "owner_id": target["editor"],
                            "reason": target["code"] + "-" + str(step),
                            "status": "assigned",
                            "idempotency_key": (
                                "late-" if kind == "conflict" else "move-"
                            )
                            + str(step),
                            "due_at": "2027-01-01T10:00:00+08:00",
                        }
                    )
                    gate.wait(timeout=45)
                    start = perf_counter()
                    response = client.request(
                        "GET" if get else "POST",
                        path,
                        headers=auth[n, actor],
                        json=body,
                    )
                    elapsed = (perf_counter() - start) * 1000
                    validate(
                        response.status_code,
                        response.json(),
                        teams[n],
                        [t for j, t in enumerate(teams) if j != n],
                        step,
                        kind,
                    )
                    return (
                        kind,
                        elapsed,
                        n,
                        teams.index(target),
                        actor,
                        response.content,
                    )

                started = perf_counter()
                width = count * 3
                with ThreadPoolExecutor(max_workers=width) as pool:
                    for step in range(1, rounds + 1):
                        tasks = list(commands(teams, step))
                        for batch in (tasks[:width], tasks[width:]):
                            gate = Barrier(width)
                            pending = [pool.submit(perform, job, gate) for job in batch]
                            for task in pending:
                                k, elapsed, n, dest, actor, body = task.result()
                                if k.startswith("outside_"):
                                    observed[actor, n, dest, k] += 1
                                elif k == "assign":
                                    responses[n, actor, step] = body
                                elif k == "replay":
                                    verify_receipt(
                                        responses.pop((n, actor, step)), body
                                    )
                                    validated[actor] += 1
                                timings.setdefault(k, []).append(elapsed)
                total = perf_counter() - started
                require(
                    not responses and sum(validated.values()) == count * rounds,
                    "missing_replay",
                )
                coverage = matrix(observed, count, rounds)
                history()
        finally:
            engine.dispose()
    restored = restore()
    engine = create_engine(restored)
    try:
        history()
    finally:
        engine.dispose()
    return {
        "tenants": count,
        "rounds": rounds,
        "concurrent_clients": width,
        "elapsed_seconds": round(total, 3),
        "migrations": True,
        "physical_restore_verified": True,
        "created_events": count * rounds,
        "logical_actions": count * rounds,
        "denied_cross_scope": sum(observed.values()),
        "replays_matching_full_body": dict(validated),
        "cross_scope_matrix": coverage,
        "denial_markers_checked": sorted(teams[0]),
        "requests": sum(len(v) for v in timings.values()),
        "operations": {
            k: {"count": len(v), "p95_ms": percentile(v)} for k, v in timings.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--teams", type=int, choices=range(2, 9), default=4)
    parser.add_argument("--rounds", type=int, default=12)
    args = parser.parse_args()
    if (
        not __debug__
        or not 1 <= args.rounds <= 100
        or args.output.exists()
        or args.output.is_symlink()
    ):
        parser.error("Use a new output, 1-100 rounds, and enable assertions.")
    bins = args.pg_bin.resolve(strict=True)
    if not all((bins / p).is_file() for p in ("initdb", "postgres", "pg_ctl")):
        parser.error("Missing PostgreSQL binary")
    os.environ.update(
        DATABASE_URL="sqlite://",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        COMMERCIAL_TEAM_MODE="false",
        LLM_PROVIDER="mock",
        STRATEGY_LLM_PROVIDER="mock",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    sys.path[:0] = [str(ROOT / p) for p in ("scripts", "backend", "backend/tests")]
    import r5_migration_rehearsal as migration
    import test_r5_commercial_journey as fixture

    with tempfile.TemporaryDirectory(prefix="af-tenants-", dir="/tmp") as temp:
        report = migration.pg_rehearsal(
            Path(temp),
            bins,
            exercise=lambda url, restore: exercise(
                url, restore, args.teams, args.rounds, fixture
            ),
        )
    report.update(
        utc=datetime.now(UTC).isoformat(),
        synthetic=True,
        production_approved=False,
        scope="FastAPI TestClient, one process, one PG cluster on a private socket, identical public project numbers",
    )
    with args.output.open("x", encoding="utf8") as out:
        json.dump(report, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
