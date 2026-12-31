"""Opt-in cold-copy verification of real V17/V18 revisions in disposable PostgreSQL."""

import argparse
import json
import os
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine, select


def snapshot(url):
    from app.models.commercial_work_record import WorkRecord, WorkRecordRevision

    engine = create_engine(url)
    try:
        with engine.connect() as db:
            rows = db.execute(
                select(
                    WorkRecord.kind,
                    WorkRecord.id,
                    WorkRecord.revision,
                    WorkRecordRevision.revision,
                    WorkRecordRevision.actor_id,
                    WorkRecordRevision.data,
                )
                .join(WorkRecordRevision, WorkRecord.id == WorkRecordRevision.record_id)
                .order_by(WorkRecord.kind, WorkRecord.id, WorkRecordRevision.revision)
            ).all()
            return [tuple(row) for row in rows]
    finally:
        engine.dispose()


def run(url, restore):
    from collections import Counter

    from pytest import MonkeyPatch
    from test_enterprise_semantic_team import test_1848_feedback_to_trial_and_restore
    from test_r5_commercial_journey import migrated_team

    # No externally supplied server or credentials. Keep session data off the receipt.
    with (
        MonkeyPatch.context() as patch,
        closing(
            migrated_team(url.render_as_string(hide_password=False), patch)
        ) as temp,
    ):
        test_1848_feedback_to_trial_and_restore(next(temp))
    before = snapshot(url)
    counts = Counter(r[0] for r in before if r[0].startswith("enterprise_"))
    for name in (
        "fieldcheck",
        "calibration",
        "practicum",
        "scope",
        "estimate",
        "signoff",
        "variance",
    ):
        series = [r for r in before if r[0] == "enterprise_" + name]
        if not series or [r[3] for r in series] != list(range(1, series[0][2] + 1)):
            raise ValueError("incomplete_revision_series")
        if len({r[4] for r in series}) < 2:
            raise ValueError("missing_peer_revision")
    if before != snapshot(restore()):
        raise ValueError("cold_copy_mismatch")
    return {
        "synthetic": True,
        "enterprise_revisions": dict(counts),
        "cold_copy_equal": True,
        "multi_node": False,
        "production_approved": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    args = parser.parse_args()
    if (
        os.environ.get("AF_ENTERPRISE_TEST") != "1"
        or os.environ.get("WECHAT_AGENT_AUTO_START") != "false"
        or not __debug__
    ):
        raise SystemExit("requires isolated testing with assertions enabled")
    from r5_migration_rehearsal import pg_rehearsal

    with TemporaryDirectory(prefix="af-pg-") as folder:
        result = pg_rehearsal(Path(folder), args.pg_bin.resolve(), run)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
