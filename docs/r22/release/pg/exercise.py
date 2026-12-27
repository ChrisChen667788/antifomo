"""Replay only the following HTTP exercises with fresh databases from run.sh."""

import hashlib
import json
import re
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
import test_r5_commercial_journey as journey
import test_r21_promises as offices
from sqlalchemy import create_engine, text

CASES = {
    "bids": [
        "test_253_probe_rate_limit_and_retry",
        "test_255_atomic_replacement_and_retry",
        "test_264_internal_bundle_and_access",
    ],
    "deals": [
        "test_265_seat_reference_access_and_retry",
        "test_273_issued_terms_required_for_commit",
        "test_276_redacted_reuse_with_current_review",
    ],
    "service": [
        "test_278_native_case_revocation_and_retry",
        "test_284_failed_test_requires_rollback_then_success",
        "test_289_sales_receipt_and_replay",
    ],
    "practice": [
        "test_291_escalation_enters_worklist",
        "test_300_revoked_authority_does_not_revive",
        "test_302_metrics_follow_withdrawal",
    ],
}


def main():
    root = Path.cwd().parent
    assert re.fullmatch(r"/(?:private/)?tmp/af-r22-test\.[a-zA-Z0-9]{6}", str(root))
    assert (root / "pg/postmaster.pid").is_file()

    def uri(name):
        return f"postgresql+pg8000://r22@/{name}?unix_sock={root}/.s.PGSQL.54852"

    admin = create_engine(uri("postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as db:
        pg = db.scalar(text("show server_version"))
        assert db.scalar(text("show listen_addresses")) == ""
        assert db.scalar(text("select inet_server_addr() is null"))
        assert Path(db.scalar(text("show data_directory"))).resolve() == root / "pg"

    entries = []

    @pytest.fixture
    def team(request, monkeypatch):
        name = f"probe_{len(entries)}"
        with admin.connect() as db:
            db.exec_driver_sql(f"CREATE DATABASE {name}")
        url = uri(name)

        # This helper normally opens the SQLite path for synthetic staff bootstrap only.
        def bootstrap(url_in):
            assert str(url_in).startswith("sqlite:///") and str(url_in).endswith("r5.sqlite")
            return create_engine(url)

        monkeypatch.setattr(offices, "create_engine", bootstrap)
        with contextmanager(journey.migrated_team)(url, monkeypatch) as fixture:
            yield fixture
        verify = create_engine(url)
        with verify.connect() as db:
            rows = db.execute(
                text("""SELECT r.kind, count(*) FROM commercial_work_records r
                JOIN commercial_work_record_revisions v ON v.record_id = r.id
                WHERE r.kind LIKE 'r22%' OR r.kind = 'service_case'
                GROUP BY r.kind ORDER BY r.kind""")
            ).all()
            entries.append(
                {
                    "test": request.node.name,
                    "revisions": dict(rows),
                    "migration": db.scalar(text("SELECT version_num FROM alembic_version")),
                }
            )
        verify.dispose()

    journey.team = team
    paths = [f"tests/test_r22_{suite}.py::{name}" for suite, names in CASES.items() for name in names]
    files = [Path(f"tests/test_r22_{suite}.py") for suite in CASES]
    files += [
        Path(f"app/services/commercial_{service}.py")
        for service in ("bidroom", "bidroom_fts", "dealroom", "fulfilment", "practice")
    ]
    files += [
        Path(f"app/api/commercial_{service}.py")
        for service in ("bidroom", "dealroom", "fulfilment", "practice")
    ]
    files += [Path("app/main.py"), Path("app/schemas/commercial_bidroom.py")]
    for file in files[:4]:
        assert not re.search("wechat|weixin|公众号|微信", file.read_text(), re.IGNORECASE)

    class Results:
        def __init__(self):
            self.passed = []

        def pytest_runtest_logreport(self, report):
            if report.when == "call" and report.passed:
                self.passed.append(report.nodeid.split("::")[-1])

    result = Results()
    saved = sys.stdout
    sys.stdout = sys.stderr
    code = pytest.main(["-p", "no:cacheprovider", "-q", "-x", "--tb=short", *paths], plugins=[result])
    sys.stdout = saved
    admin.dispose()
    if code:
        raise SystemExit(code)
    assert len(entries) == len(paths) == len(result.passed)
    assert {entry["test"] for entry in entries} == set(result.passed)
    assert {"r22_bidroom", "r22_deals", "r22_service", "r22_practice", "service_case"} <= set().union(
        *(e["revisions"] for e in entries)
    )
    print(
        json.dumps(
            {
                "at_utc": datetime.now(UTC).isoformat(),
                "engine": pg,
                "transport": "private unix socket, TCP disabled",
                "mode": "synthetic API integration, empty database and migrations for each test",
                "passed": len(result.passed),
                "entries": entries,
                "source_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
