"""Isolated concurrent receipt, role revocation and bank matching test on PostgreSQL."""

import argparse
import json
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from time import perf_counter
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "output/acceptance/v5-postgres.json"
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
import test_r21_promises
from r5_migration_rehearsal import pg_rehearsal
from sqlalchemy import create_engine
from test_commercial_portfolio import Portfolio, when
from test_commercial_v5_org import lab  # noqa: F401
from test_r5_commercial_journey import migrated_team
from test_r21_promises import office  # noqa: F401


class PG:
    def __init__(self, url):
        self.url = url

    @pytest.fixture
    def cluster_url(self):
        return self.url


@pytest.fixture
def team(cluster_url, monkeypatch):
    # The original office fixture creates secondary role accounts in a hardcoded
    # SQLite database. Here these use the same temporary cluster as the main app.
    monkeypatch.setattr(
        test_r21_promises, "create_engine", lambda unused: create_engine(cluster_url)
    )
    yield from migrated_team(str(cluster_url), monkeypatch)


def save(result):
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(result, indent=2) + "\n")


def db_check(url):
    engine = create_engine(url)
    try:
        with engine.connect() as db:
            db.exec_driver_sql("set transaction read only")
            rows = db.exec_driver_sql(
                "SELECT r.revision, r.xmin::text, r.data FROM commercial_work_record_revisions r JOIN commercial_work_records w ON w.id=r.record_id WHERE w.kind='v5_contract_book' ORDER BY r.revision"
            ).all()
        assert [r[0] for r in rows] == list(range(1, len(rows) + 1))
        assert len({r[1] for r in rows}) == len(rows)
        receipts = rows[-1][2]["contracts"]["A"]["receipts"]
        return {
            "revisions": len(rows),
            "receipts": len(receipts),
            "verified": sum(bool(r.get("bank")) for r in receipts.values()),
            "credited_minor": sum(
                (-1 if r.get("reverse") else 1) * r["amount"] for r in receipts.values()
            ),
        }
    finally:
        engine.dispose()


def test_concurrent_ledger(lab, cluster_url):  # noqa: F811
    h = Portfolio(lab)
    h.verify()
    lab.send("init", org_id=lab.b, name="South")
    h.latest = h.read()
    baseline = h.latest["revision"]
    result = {
        "fixture": "synthetic",
        "isolation": "private Unix socket",
        "baseline": baseline,
        "rounds": [],
        "status": "running",
    }
    save(result)
    workers = 8

    def body(view, action, fields):
        return {
            "organization": view["organization"],
            "contract": "A",
            "action": action,
            "fields": fields,
            "basis": view["basis"],
            "idempotency_key": uuid4().hex,
            "expected_revision": view["revision"],
        }

    def wave(label, person, commands, expected):
        gate = Barrier(len(commands))

        def send(entry):
            gate.wait(timeout=120)
            begin = perf_counter()
            response = lab.request(person, "POST", h.url, entry)
            elapsed = perf_counter() - begin
            return response.status_code, elapsed

        with ThreadPoolExecutor(max_workers=workers) as pool:
            replies = list(pool.map(send, commands))
        status = Counter(r[0] for r in replies)
        result["rounds"].append(
            {
                "label": label,
                "requests": len(commands),
                "status": dict(status),
                "max_ms": round(max(r[1] for r in replies) * 1000, 1),
            }
        )
        save(result)
        assert status == expected
        h.latest = h.read()

    sale = {"receipt": "R01", "phase": 1, "amount": 120000, "currency": "SGD"}
    first = body(h.latest, "receipt", sale)
    wave("same_idempotency_key", "admin", [first] * workers, {200: workers})
    assert h.latest["revision"] == baseline + 1
    changed = {**first, "fields": {**sale, "amount": 110000}}
    wave("same_key_different_amount", "admin", [changed] * workers, {409: workers})
    wave(
        "new_keys_same_receipt",
        "admin",
        [body(h.latest, "receipt", sale) for _ in range(workers)],
        {409: workers},
    )
    second = {**sale, "receipt": "R02", "amount": 30000}
    wave(
        "concurrent_identical_reference",
        "admin",
        [body(h.latest, "receipt", second) for _ in range(workers)],
        {200: 1, 409: workers - 1},
    )
    wave(
        "wrong_organization",
        "admin",
        [
            {**body(h.latest, "receipt", second), "organization": lab.b}
            for _ in range(workers)
        ],
        {403: workers},
    )
    lab.w["grant"]("editor", "finance")
    previous = h.read("editor")
    statement = {
        **sale,
        "bank_reference": "S01",
        "evidence": "d" * 64,
        "booked": when(-2),
    }
    old = body(previous, "reconcile", statement)
    gate = Barrier(workers)

    def overlap(i):
        gate.wait(timeout=120)
        if i == 0:
            lab.w["grant"]("editor", "finance", "revoke")
            return "revoked"
        return "visible" if h.read("editor")["contracts"]["A"]["receipts"] else "hidden"

    with ThreadPoolExecutor(max_workers=workers) as pool:
        result["overlapping_reads_during_revocation"] = dict(
            Counter(pool.map(overlap, range(workers)))
        )
    wave("after_revocation_stale_writer", "editor", [old] * workers, {403: workers})
    no_access = h.read("editor")
    assert (
        not no_access["contracts"]["A"]["receipts"]
        and not no_access["contracts"]["A"]["balances"]
    )
    assert h.latest["revision"] == baseline + 2
    lab.w["grant"]("editor", "finance")
    review = h.read("editor")
    wave(
        "independent_verifier",
        "editor",
        [body(review, "reconcile", statement) for _ in range(workers)],
        {200: 1, 409: workers - 1},
    )
    review = h.read("editor")
    duplicate = {**statement, **second}
    wave(
        "same_bank_reference",
        "editor",
        [body(review, "reconcile", duplicate) for _ in range(workers)],
        {409: workers},
    )
    h.send("reconcile", "editor", **{**duplicate, "bank_reference": "S02"})
    assert h.latest["contracts"]["A"]["balances"][0] == 150000
    result["sql"] = db_check(cluster_url)
    assert result["sql"] == {
        "revisions": baseline + 4,
        "receipts": 2,
        "verified": 2,
        "credited_minor": 150000,
    }
    result["status"] = "pending_restore"
    save(result)


def run(url, restore):
    code = pytest.main(
        [
            __file__,
            "-qs",
            "-p",
            "no:cacheprovider",
            "--tb=short",
            f"--basetemp={scratch}/test",
        ],
        plugins=[PG(url)],
    )
    data = json.loads(REPORT.read_text())
    if code:
        save({**data, "status": "failed", "pytest_exit": int(code)})
        raise SystemExit(code)
    assert data["status"] == "pending_restore"
    restore()
    assert db_check(url) == data["sql"]
    return {**data, "status": "passed", "cold_restore": True}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--pg-bin", required=True, type=Path)
    args = cli.parse_args()
    save({"status": "setup"})
    with TemporaryDirectory(prefix="af-v5-pg-", dir="/tmp") as scratch:
        save(pg_rehearsal(Path(scratch), args.pg_bin.resolve(), run))
