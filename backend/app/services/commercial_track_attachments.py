"""Capture a bounded selection of links from the exact notices in a successful source batch."""

import base64
import time
from datetime import UTC, datetime
from hashlib import sha256
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import defer

from app.models.commercial_signal_evidence import SignalAttachmentRevision
from app.schemas.commercial_signal_evidence import AttachmentCapture
from app.services import commercial_attachment_capture as capture
from app.services import commercial_intelligence as intel
from app.services import commercial_signal_evidence as evidence
from app.services import commercial_track_attachment_io as network

FILE_LIMIT = 2
NETWORK_SECONDS = 18
MAX_FILE_BYTES = 5 * 1024 * 1024


def collect(ctx, actor, source_id, source_revision, refs, receipt, started, *, guard):
    if not refs:
        return
    with ctx.factory() as db:
        source = intel.source_for(db, actor, UUID(source_id), "editor")
        config = dict(source.config)
        if (
            source.status != "active"
            or source.revision != source_revision
            or config.get("readable_scope") != "body_and_attachments"
            or config.get("collection_method") == "authorized_import"
        ):
            return
    budget = max(0, config["max_bytes"] - receipt["bytes"])
    # The existing run ledger reserves the whole bounded source pass before the first
    # download. Recovery reuses its receipt, or requires reconciliation after a crash.
    result = ctx.call_tool(
        "track.notice.attachments",
        idempotency_key="attachments:" + source_id,
        input_payload={
            "source": source_id,
            "revision": source_revision,
            "budget": budget,
            "notices": sorted(ref["revision_id"] for ref in refs.values()),
        },
        call=lambda: _capture_batch(
            ctx, actor, source_id, source_revision, refs, budget, started, guard
        ),
    )
    used = result["used"]
    receipt.update(
        attachment_count=result["count"],
        attachment_network_bytes=used,
        bytes=receipt["bytes"] + used,
    )
    if issues := result["review"]:
        receipt["review"] = [*receipt.get("review", []), *issues]
        receipt["status"] = "partial"
        receipt["error_code"] = receipt.get("error_code") or "attachment_needs_evidence"


def _capture_batch(
    ctx, actor, source_id, source_revision, refs, budget, started, guard
):
    deadline = started + NETWORK_SECONDS
    used = attempted = 0
    issues = []
    attached = 0

    def read(url, cfg):
        nonlocal used
        ctx.check_active()
        guard()
        allowance = min(budget - used, MAX_FILE_BYTES)
        result = network.timed_download(url, cfg, allowance, deadline)
        used += result["used"]
        if result.get("error"):
            intel.fail(result["error"], 422)
        raw = base64.b64decode(result["content"], validate=True)
        if len(raw) > result["used"] or used > budget:
            intel.fail("attachment_source_byte_limit", 413)
        ctx.check_active()
        guard()
        return raw

    def issue(url, code):
        issues.append(
            {"url": url, "error_code": code, "at": datetime.now(UTC).isoformat()}
        )

    for ref in refs.values():
        ctx.check_active()
        with ctx.factory() as db:
            signal_id = UUID(ref["signal_id"])
            sig = intel.get_signal(db, actor, signal_id)
            if (
                sig["source_id"] != source_id
                or sig["revision_id"] != ref["revision_id"]
            ):
                continue
            host = urlsplit(sig["url"]).netloc.casefold()
            for url in dict.fromkeys(item["url"] for item in sig["attachments"]):
                # No foreign attachment host, even when the column permits multiple origins.
                try:
                    dest = urlsplit(url)
                except ValueError:
                    issue(url, "attachment_outside_notice_origin")
                    continue
                if dest.scheme != "https" or dest.netloc.casefold() != host:
                    issue(url, "attachment_outside_notice_origin")
                    continue
                if attempted >= FILE_LIMIT:
                    issue(url, "attachment_count_budget")
                    continue
                attempted += 1
                try:
                    current = evidence.attachment_source(db, actor, signal_id, "editor")
                    if (
                        current.revision != source_revision
                        or current.status != "active"
                    ):
                        intel.fail("source_revision_changed")
                    canonical = intel.column_url(url, current.config)
                    key = sha256(canonical.encode()).hexdigest()
                    previous = db.scalar(
                        select(SignalAttachmentRevision)
                        .options(defer(SignalAttachmentRevision.content))
                        .where(
                            SignalAttachmentRevision.signal_id == signal_id,
                            SignalAttachmentRevision.url_key == key,
                        )
                        .order_by(SignalAttachmentRevision.version.desc())
                        .limit(1)
                    )
                    if previous and not evidence.file_visible(
                        previous, current, actor, db
                    ):
                        intel.fail("attachment_reader_not_authorized", 403)
                    if previous and str(previous.revision_id) == sig["revision_id"]:
                        if (
                            previous.details.get("parse_status")
                            == "needs_manual_review"
                        ):
                            issue(
                                url,
                                previous.details.get("review_reason")
                                or "attachment_text_unavailable",
                            )
                        continue
                    if used >= budget:
                        intel.fail("attachment_source_byte_limit", 413)
                    if time.monotonic() >= deadline:
                        intel.fail("attachment_time_budget", 422)
                    cmd = AttachmentCapture(
                        revision_id=sig["revision_id"],
                        url=url,
                        expected_version=previous.version if previous else 0,
                    )
                    record = capture.capture(db, actor, signal_id, cmd, reader=read)
                    attached += 1
                    if (
                        record.get("parse_status") == "needs_manual_review"
                        or not record.get("text", "").strip()
                    ):
                        issue(
                            url,
                            record.get("review_reason")
                            or "attachment_text_unavailable",
                        )
                except HTTPException as exc:
                    db.rollback()
                    code = (
                        exc.detail.get("code") if isinstance(exc.detail, dict) else None
                    )
                    issue(url, code or "attachment_origin_unavailable")
    return {"count": attached, "used": used, "review": issues}
