"""Preview the actual child cursor and bind explicit continuation to its source grants."""
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_runtime import CommercialRun
from app.services import commercial_track_subscriptions as tracks
from app.services.commercial_runtime import digest
from app.services.commercial_track_scan import granted_cursor


def preview(db, actor, sid, tid, record, config, sources):
    now = tracks.intel.now()
    active = db.scalar(tracks.run_query(sid, tid).where(
        CommercialRun.status.in_(("running", "queued", "reconcile_required"))
    ).limit(1))
    rows = []
    for key, source in sources.items():
        job = CommercialRun
        from app.services.commercial_v3_radar_rules import restore_boundary
        boundary = restore_boundary(db, sid, tid, key)
        last = db.execute(select(
            job.id, job.input_payload["source_revision"].as_integer(),
            job.output_payload["intelligence_fetch"]["cursor"],
            job.output_payload["intelligence_fetch"]["review"], job.updated_at,
        ).where(
            job.workflow_key == "intelligence.source", job.space_id == sid,
            boundary if boundary is not None else True,
            job.input_payload["track_id"].as_string() == str(tid),
            job.input_payload["source_id"].as_string() == key, job.status == "succeeded",
        ).order_by(job.created_at.desc(), job.id.desc()).limit(1)).first()
        if not last:
            continue
        child, revision, old, review, updated = last
        cursor = granted_cursor(old, source.config) or {}
        pending = cursor.get("pending", [])
        removed = len((old or {}).get("pending", [])) - len(pending)
        if not pending and not removed:
            continue
        due = tracks._utc_timestamp(source.next_due_at)
        retry_at = cursor.get("retry_at", {})
        if pending and all(url in retry_at for url, _ in pending):
            earliest = min(datetime.fromisoformat(retry_at[url]) for url, _ in pending)
            due = max(due, earliest) if due else earliest
        blocked = (
            "track_paused" if not config["enabled"] else
            "paused" if source.status != "active" else
            "access_blocked" if tracks.intel.access_blocked(source) else
            "source_changed" if revision != source.revision else
            "busy" if active else
            "backoff" if due and due > now else None
        )
        errors = {r["url"]: r["error_code"] for r in review or []}
        oldest = min(cursor.get("queued_at", {}).values(), default=tracks._utc_timestamp(updated).isoformat())
        rows.append({
            "source_id": key, "name": source.name, "source_revision": source.revision,
            "child_id": str(child), "remaining": len(pending), "removed": removed,
            "retry_count": sum(url in errors or url in retry_at for url, _ in pending), "reason": blocked,
            "next_allowed_at": due.isoformat() if due else None, "oldest": oldest,
            "max_bytes": source.config["max_bytes"], "max_items": source.config["max_items"],
            "max_pages": source.config["max_pages"], "interval_minutes": source.config["interval_minutes"],
            "cursor_hash": digest(cursor),
        })
    rows.sort(key=lambda r: (bool(r["reason"]), r["next_allowed_at"] or "", r["oldest"], r["source_id"]))
    return {
        "items": rows,
        "token": digest([str(actor.user_id), str(sid), str(tid), record.revision, rows]),
    }


def confirm(db, actor, sid, tid, request):
    from app.services.commercial_r11_coverage import configuration
    record, config, sources = configuration(db, actor, sid, tid)
    current = preview(db, actor, sid, tid, record, config, sources)
    selected = {str(key) for key in request.source_ids}
    rows = {
        row["source_id"]: row["cursor_hash"] for row in current["items"]
        if row["source_id"] in selected and not row["reason"] and row["remaining"]
    }
    if current["token"] != request.token or set(rows) != selected or len(selected) != len(request.source_ids):
        raise HTTPException(409, "续扫范围、来源授权或可采时间已变化，请刷新后再确认")
    return rows
