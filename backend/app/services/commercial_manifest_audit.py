"""Current disposition of a dated source manifest, separate from first-read SLA."""
from collections import Counter

from app.services import commercial_intelligence as intel


def audit_manifest(source, data, rows, latest):
    # Duplicates require the same title AND complete extracted body in the same
    # authorized source revision. Never infer identity from a customer name.
    unique = {}
    counts = Counter(dict.fromkeys(("read", "missed", "duplicate", "expired", "pending"), 0))
    for row in sorted(rows, key=lambda r: latest[r["url"]][0] if r["url"] in latest else float("inf")):
        capture = latest.get(row["url"])
        if capture:
            _, fingerprint, revision, when, expired, kind = capture
            row.update(current_revision_id=str(revision), current_capture_at=when, expired=expired, event=kind)
            original = unique.setdefault(fingerprint, row["url"])
            if original != row["url"]:
                row["duplicate_of"] = original
                bucket = "duplicate"
            else:
                bucket = "expired" if expired else "read"
        else:
            bucket = "missed" if row["stage"] in ("not_queued", "failed") else "pending"
        counts[bucket] += 1
        row["audit_bucket"] = bucket
    changed = source.revision != data["source_revision"]
    freeze = (
        "source_changed" if changed else
        "paused" if source.status != "active" else
        "manual_only" if source.config.get("collection_method") == "authorized_import" else
        source.error_code if intel.access_blocked(source) else None
    )
    verified = max(latest.values(), key=lambda v: v[0], default=None)
    return {
        "counts": dict(counts), "frozen_reason": freeze,
        "last_read_at": verified[3] if verified else None,
        "manual_allowed": not changed and source.status != "draft"
        and source.config.get("collection_method") != "registered_http",
    }
