"""Read historical reports without writing to the selected SQLite database.

Only aggregate counts reach stdout or the optional receipt. The caller explicitly
selects the database. Auditing an active uncheckpointed WAL requires a database
backup made by the owner, so an immutable read cannot silently ignore changes.
"""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sqlite3
import sys

from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.update(DATABASE_URL="sqlite://", WECHAT_AGENT_AUTO_START="false", RESEARCH_JOB_WORKER_ENABLED="false")
from app.schemas.research import ResearchReportResponse
from app.services.research.action_cards import build_research_action_cards
from app.services.research.clarification import require_formal_research_delivery
from app.services.research.delivery_truth import apply_delivery_truth
from app.services.research.report_runtime_dependencies import action_card_dependencies
from app.services.research.report_runtime_owner_factory import build_report_runtime_owner_ports


def audit(path):
    wal = path.with_name(path.name + "-wal")
    if wal.is_file() and wal.stat().st_size:
        raise ValueError("An immutable read needs a consistent copy of the active WAL and database.")
    counts = Counter()
    gates = Counter()
    before = path.stat()
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA query_only=ON")
        counts["knowledge_entries"] = db.execute("select count(*) from knowledge_entries").fetchone()[0]
        reports = db.execute("""select r.id,r.report_payload,k.metadata_payload,k.user_id linked_owner,
              t.user_id topic_owner from research_report_versions r
              join research_tracking_topics t on r.topic_id=t.id
              left join knowledge_entries k on r.knowledge_entry_id=k.id order by r.created_at,r.id""")
        deps = action_card_dependencies(build_report_runtime_owner_ports())
        for row in reports:
            counts["reports_seen"] += 1
            payload = json.loads(row["report_payload"] or "{}")
            if not payload and row["linked_owner"] == row["topic_owner"] and row["metadata_payload"]:
                payload = json.loads(row["metadata_payload"]).get("report") or {}
                if payload:
                    counts["recovered_from_same_owner_metadata"] += 1
            if not payload:
                counts["missing_payload"] += 1
                archives = db.execute(
                    "select count(*) from research_markdown_archives where report_version_id=?", (row["id"],)
                ).fetchone()[0]
                diff = db.execute(
                    "select count(*) from research_compare_snapshots where report_version_id=?", (row["id"],)
                ).fetchone()[0]
                if not archives and not diff and not row["linked_owner"]:
                    counts["missing_all_linked_artifacts"] += 1
                continue
            try:
                model = ResearchReportResponse.model_validate(payload)
            except ValidationError:
                counts["incompatible_schema"] += 1
                continue
            counts["schema_readable"] += 1
            report = apply_delivery_truth(model)
            try:
                require_formal_research_delivery(report)
                counts["formal_allowed"] += 1
            except ValueError:
                counts["formal_rejected"] += 1
                gates.update(set(report.delivery_truth.blocking_gate_keys))
            compiled = build_research_action_cards(report, deps=deps)
            if len(compiled) == 6:
                counts["legacy_rule_six_cards"] += 1
            elif [r.action_type for r in compiled] == ["evidence_recovery"]:
                counts["legacy_rule_recovery_only"] += 1
    finally:
        db.close()
    after = path.stat()
    if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns) or (
        wal.is_file() and wal.stat().st_size
    ):
        raise RuntimeError("Database changed during immutable audit; retry on a consistent backup.")
    counts["formal_allowed"] += 0
    return {
        "scope": "owner-selected legacy SQLite, read-only, aggregate output",
        "milestone": "2.14.x",
        "counts": dict(counts),
        "formal_blocker_counts": dict(sorted(gates.items())),
        "writes": 0,
        "human_signoff": False,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("database", type=Path)
    p.add_argument("--receipt", type=Path)
    args = p.parse_args()
    result = json.dumps(audit(args.database), ensure_ascii=False, indent=2) + "\n"
    print(result, end="")
    if args.receipt:
        args.receipt.write_text(result)
