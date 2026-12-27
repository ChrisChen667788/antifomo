"""Bounded, resumable polling of registered notice columns using the existing source lease."""

import re
from datetime import timedelta
from functools import partial
from itertools import takewhile
from xml.etree import ElementTree

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_runtime import CommercialRun
from app.services import commercial_intelligence as intel
from app.services.commercial_source_parsers import SITE_PROFILES, parse_site_page


def backoff_minutes(db, source, run_id):
    """Back off consecutive origin failures; preserve the configured minimum cadence."""
    attempts = intel.SourceFetchAttempt
    failures = db.scalars(
        select(attempts.status)
        .where(attempts.source_id == source.id, attempts.run_id != run_id)
        .order_by(attempts.created_at.desc(), attempts.id.desc())
        .limit(4)
    )
    streak = 1 + sum(1 for _ in takewhile(lambda state: state in ("failed", "partial"), failures))
    base = source.config["interval_minutes"]
    return max(base, min(1440, base * 2**streak))


def granted_url(url, config):
    if not isinstance(url, str):
        return None
    try:
        return intel.column_url(url, config)
    except HTTPException:
        return None


def granted_cursor(cursor, config):
    """Filter every saved URL before either enqueueing a child run or publishing its next cursor."""
    if not cursor:
        return None
    pending = []
    for pair in cursor.get("pending", []):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            continue
        url, kind = pair
        if kind not in ("entry", "listing", "detail"):
            continue
        approved = granted_url(url, config)
        if approved and [approved, kind] not in pending:
            pending.append([approved, kind])
    overlap = granted_url(cursor.get("overlap"), config)
    size = cursor.get("overlap_bytes")
    times = cursor.get("queued_at") or {}
    retries = cursor.get("retry_at") or {}
    return {
        "queued_at": {u: times[u] for u, _ in pending if u in times},
        "retry_at": {u: retries[u] for u, _ in pending if u in retries},
        "pending": pending,
        "visited_pages": [valid for url in cursor.get("visited_pages", []) if (valid := granted_url(url, config))],
        "overlap": overlap,
        "overlap_bytes": size if overlap and type(size) is int and size >= 0 else None,
    }


def previous_cursor(db, source, track_id):
    query = (
        select(CommercialRun)
        .where(
            CommercialRun.space_id == source.space_id,
            CommercialRun.workflow_key == "intelligence.source",
            CommercialRun.status == "succeeded",
            CommercialRun.input_payload["source_id"].as_string() == str(source.id),
            CommercialRun.input_payload["source_revision"].as_integer() == source.revision,
            CommercialRun.input_payload["track_id"].as_string() == track_id,
        )
        .order_by(CommercialRun.created_at.desc(), CommercialRun.id.desc())
        .limit(1)
    )
    from app.services.commercial_v3_radar_rules import restore_boundary
    boundary = restore_boundary(db, source.space_id, track_id, str(source.id))
    previous = db.scalar(query.where(boundary) if boundary is not None else query)
    return granted_cursor(previous.output_payload["intelligence_fetch"].get("cursor"), source.config) if previous else None


def scan(ctx, stage_input, transport):
    req = stage_input["request"]
    cfg, keywords = intel._source_from_ctx(ctx, req)
    entry, parser = cfg["entry_url"], cfg["parser_key"]
    if parser in SITE_PROFILES and transport is intel.http_read:
        transport = partial(transport, robots_cache={})
    old = granted_cursor(req.get("track_cursor"), cfg) or {}
    pending = list(old.get("pending", [[entry, "entry"]]))
    queued_at = old.get("queued_at", {})
    retry_at = old.get("retry_at", {})
    start = intel.now().isoformat()
    for url, _ in pending:
        queued_at.setdefault(url, start)
    # Keep stable order for equally old notices. Explicit retry dates never
    # bypass the live source cadence checked at queue reservation.
    pending.sort(key=lambda pair: (retry_at.get(pair[0], ""), queued_at[pair[0]]))
    overlap_size = old.get("overlap_bytes")
    overlap = old.get("overlap") if cfg["max_items"] > 1 and overlap_size is not None else None
    last_detail = None
    last_size = None
    seen, visited_pages = set(), set(old.get("visited_pages", []))
    docs, review = [], []
    deferred = []
    pages = total = 0
    while (pending or overlap) and total < cfg["max_bytes"] and len(docs) < cfg["max_items"]:
        # Drain newly discovered pages before spending remaining bytes or requests on a replay.
        replay = not pending
        if replay:
            if overlap in seen or overlap_size > cfg["max_bytes"] - total:
                break
            url, kind = overlap, "detail"
            overlap = None
        else:
            url, kind = pending[0]
            if retry_at.get(url, "") > start:
                break
        if len(seen) >= cfg["max_items"] + cfg["max_pages"]:
            break
        if kind != "detail" and pages >= cfg["max_pages"]:
            break
        if not replay:
            pending.pop(0)
        if url in seen or (kind != "detail" and url in visited_pages):
            continue
        seen.add(url)
        intel._source_from_ctx(ctx, req)
        remaining = cfg["max_bytes"] - total
        try:
            intel.column_url(url, cfg)
            response = ctx.call_tool(
                "intelligence.http.read",
                idempotency_key=intel.sha(url),
                input_payload={"url": url, "remaining": remaining},
                call=partial(transport, url, cfg, remaining),
            )
            if response.get("error"):
                # Metered track HTTP includes bytes already read from robots/error bodies.
                total = min(cfg["max_bytes"], total + response.get("bytes", 0))
                raise ValueError(response["error"])
            actual = intel.column_url(response["url"], cfg)
            total += response["bytes"]
            if total > cfg["max_bytes"]:
                raise ValueError("source_byte_budget_exceeded")
            if parser in SITE_PROFILES:
                parsed = parse_site_page(response["body"], actual, parser, expected=kind)
                doc = parsed["document"]
                links = [[v, "detail"] for v in parsed["links"]]
                if parsed.get("detail_target"):
                    links.append([parsed["detail_target"], "detail"])
                if parsed["next"]:
                    links.append([parsed["next"], "listing"])
            elif parser == "rss" and kind == "entry":
                doc, links = None, [[v, "detail"] for v in intel._rss(response["body"], actual)]
            else:
                doc, nxt = intel._html(response["body"], actual)
                links = [[nxt, "listing"]] if nxt else []
            if doc:
                docs.append(doc)
                if not replay:
                    last_detail, last_size = doc["url"], response["bytes"]
            if replay:
                continue
            if kind != "detail":
                pages += 1
                visited_pages.add(url)
            for link, target_kind in links:
                approved = granted_url(link, cfg)
                if approved is None:
                    continue
                pair = [approved, target_kind]
                if approved not in seen and approved not in visited_pages and pair not in pending:
                    if len(pending) + len(deferred) >= 1000:
                        raise ValueError("source_cursor_capacity_exceeded")
                    pending.append(pair)
                    queued_at.setdefault(approved, intel.now().isoformat())
        except (ValueError, HTTPException, ElementTree.ParseError) as exc:
            reason = str(exc) if not isinstance(exc, HTTPException) else "source_scope_changed"
            reason = reason if re.fullmatch(r"[a-z0-9_]{1,100}", reason) else "source_parse_failed"
            if reason == "source_byte_budget_exceeded" and (replay or remaining < cfg["max_bytes"]):
                # An individually affordable page can exceed the remainder of this window.
                if not replay:
                    pending.insert(0, [url, kind])
                break
            review.append({"url": url, "error_code": reason, "at": intel.now().isoformat()})
            if reason == "source_byte_budget_exceeded" and kind == "detail":
                # This page exceeded a full fresh window. Keep its authorized review reference
                # and process the next notice as soon as any byte/request budget remains.
                continue
            # The failing detail is retained once. Never continue past a
            # source-wide throttle, denial or site failure.
            if not replay and kind == "detail" and reason in {
                "source_timeout", "source_parse_failed", "source_detail_failed", "source_http_404"
            }:
                deferred.append([url, kind])
                retry_at[url] = (intel.now() + timedelta(minutes=cfg.get("interval_minutes", 5))).isoformat()
                continue
            # Transport or site failures stop this origin; retry this URL, keeping completed material.
            if not replay:
                pending.insert(0, [url, kind])
            break
    pending.extend(deferred)
    cursor = None
    if pending:
        cursor = {
            "queued_at": {u: queued_at[u] for u, _ in pending},
            "retry_at": {u: retry_at[u] for u, _ in pending if u in retry_at},
            "pending": pending,
            "visited_pages": sorted(visited_pages)[-256:],
            "overlap": last_detail,
            "overlap_bytes": last_size,
        }
    return {
        "documents": docs,
        "bytes": total,
        "keywords": keywords,
        "review": review,
        "cursor": cursor,
        "status": ("partial" if docs or old or deferred else "failed")
        if review
        else ("success" if docs or cursor else "empty"),
        "error_code": review[-1]["error_code"] if review else None,
    }
