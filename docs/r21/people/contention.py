"""Concurrent stale role updates on a disposable workspace. Invoke via contention.sh."""

import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier
from uuid import uuid4

from pytest import MonkeyPatch
from sqlalchemy import create_engine, inspect

from test_commercial_r7_radar import ok
from test_r5_commercial_journey import migrated_team
from test_r21_people import setup


def contest(team):
    w = setup(team)
    path = w["staff"]
    call, ids = team
    assert call("external", "GET", path).status_code == 403
    assert ok(call("editor", "GET", path))["my_roles"] == ["sa"]
    rounds = []
    workers = 8
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for version in range(6):
            action = "grant" if version % 2 == 0 else "deny"
            barrier = Barrier(workers)

            def write(_n):
                data = dict(
                    action=action,
                    user_id=ids["editor"],
                    role="finance",
                    expected_revision=version,
                    idempotency_key=str(uuid4()),
                )
                barrier.wait(timeout=30)
                r = call("admin", "POST", path, data)
                return r.status_code, data

            results = list(pool.map(write, range(workers)))
            outcomes = Counter(code for code, _ in results)
            assert outcomes == {200: 1, 409: workers - 1}, outcomes
            winner = next(cmd for status, cmd in results if status == 200)
            assert call("admin", "POST", path, winner).status_code == 200
            state = ok(call("editor", "GET", path))
            assert state["revision"] == version + 1
            assert ("finance" in state["my_roles"]) == (action == "grant")
            rounds.append(
                {
                    "action": action,
                    "ok": outcomes[200],
                    "conflict": outcomes[409],
                    "replay_new_revisions": 0,
                }
            )
    assert ok(call("editor", "GET", path))["my_roles"] == ["sa"]
    return rounds


def main():
    folder = Path(os.environ["PROBE_TMP"])
    databases = [
        ("sqlite", "sqlite:///" + str(folder / "roles.sqlite")),
        ("postgresql", os.environ["PROBE_DB"]),
    ]
    audit = {}
    for driver, uri in databases:
        with MonkeyPatch.context() as patch:
            if driver == "postgresql":
                assert uri.startswith("postgresql+pg8000://r21@/postgres?unix_sock=") and str(folder) in uri
            engine = create_engine(uri)
            assert not inspect(engine).get_table_names()
            engine.dispose()
            with contextmanager(migrated_team)(uri, patch) as team:
                audit[driver] = contest(team)
    print(
        json.dumps(
            {
                "scope": "isolated role changes, eight concurrent administrative requests per revision",
                "rounds": audit,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
