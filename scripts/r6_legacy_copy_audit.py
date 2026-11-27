"""Read project SQLite copies for exact historical report versions with missing payloads.

Pass the primary legacy database followed by the local snapshots to check. Only
aggregate counts leave the process. Candidate content needs owner review before
any recovery. Databases with outstanding WAL transactions are read from a private
copy after checking that neither input changed during the copy and audit.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile


@contextmanager
def snapshot(path):
    wal = path.with_name(path.name + "-wal")

    def signature():
        def entry(file):
            stat = file.stat()
            return stat.st_ino, stat.st_size, stat.st_mtime_ns
        return entry(path), entry(wal) if wal.exists() else None

    before = signature()
    with tempfile.TemporaryDirectory(prefix="antifomo-report-audit-") as work:
        if before[1] and before[1][1]:
            private = Path(work) / "snapshot.db"
            shutil.copyfile(path, private)
            shutil.copyfile(wal, private.with_name("snapshot.db-wal"))
            if signature() != before:
                raise RuntimeError("Database or WAL changed while capturing the local snapshot.")
            uri = private.as_uri() + "?mode=ro"
        else:
            uri = path.as_uri() + "?mode=ro&immutable=1"
        db = sqlite3.connect(uri, uri=True)
        try:
            db.execute("PRAGMA query_only=ON")
            yield db
        finally:
            db.close()
    if signature() != before:
        raise RuntimeError("Snapshot changed during the audit.")


def columns(db, table):
    return {r[1] for r in db.execute(f"PRAGMA table_info({table})")}


def normalized_version(db, version, table, field, payload):
    # Table and column names are internal schema constants, never supplied by a caller.
    return db.execute(f"SELECT {payload} FROM {table} WHERE replace(lower({field}), '-', '') = ?", (version,))


def audit(primary, copies):
    with snapshot(primary) as db:
        targets = {str(id_).lower().replace("-", "") for id_, payload in
                   db.execute("SELECT id,report_payload FROM research_report_versions") if not json.loads(payload or "null")}
    counts = Counter(dict.fromkeys(("copies_with_report_table", "exact_version_rows", "exact_version_report_payloads",
                                    "linked_entries_with_content", "linked_markdown_with_content",
                                    "linked_comparisons_with_content"), 0))
    snapshots = list(dict.fromkeys([primary, *copies]))
    for path in snapshots:
        with snapshot(path) as db:
            report_cols = columns(db, "research_report_versions")
            if not {"id", "report_payload"} <= report_cols:
                continue
            counts["copies_with_report_table"] += 1
            for version in targets:
                key_column = "knowledge_entry_id" if "knowledge_entry_id" in report_cols else "NULL"
                for raw, entry_key in normalized_version(db, version, "research_report_versions", "id", "report_payload," + key_column):
                    counts["exact_version_rows"] += 1
                    counts["exact_version_report_payloads"] += bool(json.loads(raw or "null"))
                    if entry_key and "content" in columns(db, "knowledge_entries"):
                        counts["linked_entries_with_content"] += sum(
                            bool(content and content.strip()) for (content,) in normalized_version(
                                db, entry_key.lower().replace("-", ""), "knowledge_entries", "id", "content"))
                for table, payload, count_key in (
                    ("research_markdown_archives", "content", "linked_markdown_with_content"),
                    ("research_compare_snapshots", "rows_payload", "linked_comparisons_with_content"),
                ):
                    if {"report_version_id", payload} <= columns(db, table):
                        for (raw,) in normalized_version(db, version, table, "report_version_id", payload):
                            content = json.loads(raw or "null") if payload == "rows_payload" else (raw or "").strip()
                            counts[count_key] += bool(content)
    return {"checked_at": datetime.now(UTC).isoformat(), "scope": "explicit local project SQLite copies, exact report version or linked keys only",
            "missing_versions_in_primary": len(targets), "unique_database_paths": len(snapshots), **counts, "writes": 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("primary", type=Path)
    parser.add_argument("copies", nargs="*", type=Path)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    result = audit(args.primary.resolve(), [p.resolve() for p in args.copies])
    output = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if args.receipt:
        args.receipt.write_text(output, encoding="utf-8")
    print(output, end="")
