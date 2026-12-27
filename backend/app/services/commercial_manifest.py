"""Join a frozen, already authorized manifest to dated subscription receipts."""

from collections import Counter
from datetime import datetime, time, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_runtime import CommercialRun
from app.models.entities import User
from app.services import commercial_track_subscriptions as tracks
from app.services.commercial_track_scan import granted_cursor, granted_url

BEIJING = timezone(timedelta(hours=8))


def _receipts(db, actor, source, manifest):
    # No arbitrary most-recent sample: the period defines the query boundary.
    start = datetime.combine(datetime.fromisoformat(manifest["start"]), time.min, BEIJING)
    end = datetime.combine(datetime.fromisoformat(manifest["end"]), time.max, BEIJING)
    run = CommercialRun
    sid = str(source.id)
    query = select(
        run.id, run.created_at, run.input_payload["track_id"].as_string(),
        run.input_payload["source_revisions"], run.output_payload[tracks.STAGE]["sources"],
    ).where(
        run.workflow_key == tracks.FLOW, run.space_id == source.space_id,
        run.status == "succeeded", run.created_at >= start.astimezone(timezone.utc),
        run.created_at <= end.astimezone(timezone.utc),
        run.input_payload["source_revisions"][sid].as_integer() == manifest["source_revision"],
    ).order_by(run.created_at, run.id)
    grants = {sid: source.revision}
    for job, created, tid, revisions, receipts in db.execute(query.execution_options(yield_per=64)):
        for source_id in revisions:
            if source_id in grants:
                continue
            try:
                grants[source_id] = tracks._source(
                    db, actor, source.space_id, source_id, active=False
                ).revision
            except HTTPException:
                grants[source_id] = None
        if any(grants[key] != rev for key, rev in revisions.items()):
            continue
        for receipt in receipts or ():
            if receipt.get("source_id") == sid:
                yield str(job), tid, tracks._utc_timestamp(created).isoformat(), receipt


def reconcile(db, actor, source, item, rows):
    manifest = item["data"]
    by_url = {r["url"]: r for r in rows}
    by_rev = {r["revision_id"]: r for r in rows if r.get("revision_id")}
    # Each track owns a separate cursor. Its latest successful window supersedes
    # that track only. Dedupe by canonical URL when several tracks are waiting.
    queues, first, failures = {}, {}, {}
    observed = False
    for job, tid, stamp, receipt in _receipts(db, actor, source, manifest):
        task = {"run_id": job, "track_id": tid}
        if receipt["status"] in ("succeeded", "partial"):
            observed |= "examined" in receipt
            cursor = granted_cursor(receipt.get("cursor"), source.config) or {}
            queues[tid] = {}
            for url, kind in cursor.get("pending", []):
                first.setdefault(url, stamp)
                queues[tid][url] = {
                    **task, "url": url, "page_kind": kind, "first_queued_at": first[url]
                }
        for entry in receipt.get("review", ()):
            url = granted_url(entry.get("url"), source.config)
            if url in by_url:
                failures[url] = {
                    **task, "error_code": entry["error_code"], "last_attempt_at": entry.get("at", stamp)
                }
        for revision_id, verdict in receipt.get("examined", {}).items():
            row = by_rev.get(revision_id)
            if row and verdict in {"matched", "unmatched"}:
                row.update(**task, match_state=verdict, last_attempt_at=stamp)
                failures.pop(row["url"], None)

    pending = {url: entry for queue in queues.values() for url, entry in queue.items()}
    categories = manifest.get("categories", [])
    counts = Counter()
    distribution = {}
    for pos, row in enumerate(rows):
        url = row["url"]
        row.setdefault("page_kind", "detail")
        row.setdefault("match_state", "unverified" if row.get("revision_id") else "not_read")
        if url in first:
            row["first_queued_at"] = first[url]
        if row.get("revision_id"):
            state = row["match_state"]
            row.setdefault("last_attempt_at", row.get("captured_at"))
        else:
            row.update(pending.get(url, {}))
            row.update(failures.get(url, {}))
            state = "failed" if url in failures else "queued" if url in pending else (
                "not_queued" if observed else "unknown"
            )
        row["stage"] = state
        row["manual"] = row.get("method") == "authorized_manual"
        if categories and categories[pos] != "unknown":
            row["category"] = categories[pos]
        category = row.setdefault("category", "unknown")
        counts[state] += 1
        bucket = distribution.setdefault(category, {"expected": 0, "covered": 0, "manual": 0, "expired": 0})
        bucket["expected"] += 1
        bucket["covered"] += int(row["status"] == "covered")
        bucket["manual"] += int(row["manual"])
        bucket["expired"] += int(row.get("expired", False))

    owner = UUID(str(source.config.get("operator_id") or source.owner_id))
    return {
        "source_owner_id": str(owner),
        "source_owner_name": db.scalar(select(User.name).where(User.id == owner)),
        "manifest_revision": item["revision"],
        "manifest_complete": manifest.get("manifest_complete", True),
        "manual_count": sum(row["manual"] for row in rows),
        "stage_counts": dict(counts), "categories": distribution,
        "pending": {
            "lists": [p for p in pending.values() if p["page_kind"] != "detail"],
            "details": [p for p in pending.values() if p["page_kind"] == "detail"],
        },
    }
