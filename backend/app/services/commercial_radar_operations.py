"""Commercial radar projections. Every request starts with current reader and source scope."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
import re
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, func, select

from app.models.commercial_business import CommercialOpportunity
from app.models.commercial_intelligence import (
    IntelligenceSignal,
    IntelligenceSignalRevision,
    SourceConfigRevision,
    SourceFetchAttempt,
    SourceImportReceipt,
    SourceRegistration,
)
from app.models.collector_evidence_entities import CollectorDocumentRevision
from app.models.commercial_runtime import CommercialRun, CommercialStageCheckpoint
from app.models.entities import User
from app.services import commercial_bid as bids, commercial_business as business
from app.services import (
    commercial_intelligence as intel,
    commercial_signal_evidence as evidence,
)
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_notice_fields import notice_deadlines
from app.services.commercial_notice_obligations import obligations
from app.services.commercial_runtime import digest

KIND = "radar_personal_interest"
DIMENSIONS = ("industries", "regions", "capabilities")


def published_instant(value):
    if not value:
        return None
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        match = re.fullmatch(
            r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日\s*(\d{1,2}):([0-5]\d)\s*[（(]北京时间[）)]",
            value,
        )
        if not match:
            return None
        try:
            instant = datetime(
                *map(int, match.groups()), tzinfo=timezone(timedelta(hours=8))
            )
        except ValueError:
            return None
    return instant if instant.tzinfo is not None else None


def publication_lag(db, sid):
    """Use the interval recorded at acquisition, excluding manual imports and dates with unknown time zones."""
    version, doc = IntelligenceSignalRevision, CollectorDocumentRevision
    intervals = dict(
        db.execute(
            select(
                SourceConfigRevision.revision,
                SourceConfigRevision.config["interval_minutes"].as_integer(),
            ).where(SourceConfigRevision.source_id == sid)
        ).all()
    )
    rows = db.execute(
        select(
            version.payload["published_at"].as_string(),
            version.payload["facts"]["published_date"]["value"].as_string(),
            version.payload["fetched_at"].as_string(),
            doc.diagnostics_payload["source_config_revision"].as_integer(),
        )
        .join(IntelligenceSignal, IntelligenceSignal.id == version.signal_id)
        .join(doc, doc.id == version.revision_id)
        .where(
            IntelligenceSignal.source_id == sid,
            doc.diagnostics_payload["capture_method"].as_string() == "http",
        )
    )
    late = unknown = 0
    lags = []
    for published, text_date, captured, rev in rows:
        try:
            start, end = published_instant(published) or published_instant(
                text_date
            ), published_instant(captured)
            if start is None or end is None or end < start or not intervals.get(rev):
                raise ValueError()
        except (AttributeError, TypeError, ValueError):
            unknown += 1
            continue
        lag = (end - start).total_seconds()
        lags.append(lag)
        late += int(lag > intervals[rev] * 60)
    return {
        "late_documents": late,
        "measured_publications": len(lags),
        "unknown_publication_lag": unknown,
        "median_publication_lag_seconds": median(lags) if lags else None,
    }


def metrics(db, source):
    sid = UUID(source["id"])
    observed = duplicate = unknown = success = failed = pending = empty = 0
    durations = []
    latest = None
    cp = CommercialStageCheckpoint
    count = cp.output_payload["document_count"].as_integer()
    rows = db.execute(
        select(SourceFetchAttempt, CommercialRun, count, cp.completed_at)
        .join(CommercialRun, CommercialRun.id == SourceFetchAttempt.run_id)
        .outerjoin(
            cp,
            and_(cp.run_id == CommercialRun.id, cp.stage_key == "intelligence_record"),
        )
        .where(SourceFetchAttempt.source_id == sid)
    )
    for attempt, run, documents, finished in rows:
        status = attempt.status
        if status in {"queued", "running"} and run.status not in {
            "failed",
            "cancelled",
            "reconcile_required",
        }:
            pending += 1
            continue
        succeeded = status in {"success", "empty"}
        success += int(succeeded)
        empty += int(status == "empty")
        failed += int(not succeeded)
        completed = intel._utc(finished or run.updated_at)
        durations.append(
            max(0, (completed - intel._utc(run.created_at)).total_seconds())
        )
        if not succeeded:
            continue
        latest = max(latest, completed) if latest else completed
        if documents is None:
            # Older runs retained the fetch checkpoint, not the numeric record-stage denominator.
            doc_count = func.json_array_length(cp.output_payload["documents"])
            documents = db.scalar(
                select(doc_count).where(
                    cp.run_id == run.id,
                    cp.stage_key == "intelligence_fetch",
                    cp.status == "completed",
                )
            )
        if documents is None or documents < attempt.captured:
            unknown += 1
        else:
            observed += documents
            duplicate += documents - attempt.captured
    receipt = SourceImportReceipt
    manual = db.scalar(
        select(func.count()).select_from(receipt).where(receipt.source_id == sid)
    )
    manual_distinct = db.scalar(
        select(func.count(func.distinct(receipt.revision_id))).where(
            receipt.source_id == sid
        )
    )
    return {
        **publication_lag(db, sid),
        "runs": success + failed + pending,
        "finished": success + failed,
        "success": success,
        "empty": empty,
        "failed": failed,
        "pending": pending,
        "last_http_success": latest,
        "latency_n": len(durations),
        "median_queue_to_finish_seconds": median(durations) if durations else None,
        "documents": observed,
        "duplicates": duplicate,
        "unknown_document_runs": unknown,
        "manual_requests": manual,
        "manual_repeated_revisions": manual - manual_distinct,
    }


def lot_change_index(db, actor, sid, project_key=None):
    """One metadata query per work queue; inaccessible siblings never contribute content or identifiers to outputs."""
    signal, revision, source = (
        IntelligenceSignal,
        IntelligenceSignalRevision,
        SourceRegistration,
    )
    package = revision.payload["project_snapshot"]["package_key"].as_string()
    kind = revision.payload["notice_kind"].as_string()
    query = (
        select(
            signal.id,
            package,
            source.access_revoked,
            source.config["audience"].as_string(),
            source.owner_id,
        )
        .join(revision, revision.revision_id == signal.current_revision_id)
        .join(source, source.id == signal.source_id)
        .where(
            signal.space_id == sid,
            signal.kind == "procurement",
            signal.project_key.is_not(None),
            package.is_not(None),
            kind.in_(("correction", "termination", "result")),
        )
    )
    if project_key:
        query = query.where(signal.project_key == project_key)
    indexed = defaultdict(list)
    for signal_id, package_key, revoked, audience, owner_id in db.execute(query):
        indexed[package_key].append(
            (
                signal_id,
                not revoked and (audience == "space" or owner_id == actor.user_id),
            )
        )
    return indexed


def latest_clock(candidates):
    ordered = [d for d, _ in candidates if d]
    latest = max(ordered) if ordered else None
    winners = [clock for date, clock in candidates if date is None or date == latest]
    instants = {clock["at"] for clock in winners}
    return winners[0] if len(instants) == 1 and None not in instants else None


def lot_updates(db, actor, sid, original, cache=None):
    """Return authoritative visible sibling changes. An unorderable contradictory value remains unknown."""
    project = original.get("project") or {}
    key = project.get("package_key")
    empty = {
        "terminal": False,
        "restricted": False,
        "clocks": {},
        "conflicts": set(),
        "revision_ids": [],
        "qualification_revisions": [],
        "sources": [],
    }
    if not key or not project.get("project_key"):
        return empty
    if cache is None:
        index = lot_change_index(db, actor, sid, project["project_key"])
    else:
        if "index" not in cache:
            cache["index"] = lot_change_index(db, actor, sid)
        index = cache["index"]
    by_clock = defaultdict(list)
    for signal_id, readable in index.get(key, []):
        if str(signal_id) == original["id"]:
            continue
        if not readable:
            empty["restricted"] = True
            continue
        try:
            if cache is None:
                signal = intel.get_signal(db, actor, signal_id)
            else:
                if signal_id not in cache:
                    cache[signal_id] = intel.get_signal(db, actor, signal_id)
                signal = cache[signal_id]
        except HTTPException as exc:
            if exc.status_code not in {403, 404}:
                raise
            empty["restricted"] = True
            continue
        if (signal.get("project") or {}).get("package_key") != key:
            continue
        empty["revision_ids"].append(signal["revision_id"])
        empty["sources"].append(
            {k: signal[k] for k in ("revision_id", "title", "url", "notice_kind")}
            | {"signal_id": signal["id"]}
        )
        if signal["notice_kind"] in {"termination", "result"}:
            empty["terminal"] = True
        requirement = signal["facts"]["eligibility"]
        if signal["notice_kind"] == "correction" and requirement["status"] in {
            "supported",
            "conflict",
        }:
            empty["qualification_revisions"].append(signal["revision_id"])
        date = published_instant(signal.get("published_at")) or published_instant(
            signal["facts"]["published_date"]["value"]
        )
        for kind, clock in notice_deadlines(signal).items():
            by_clock[kind].append(
                (
                    date,
                    {
                        **clock,
                        "signal_id": signal["id"],
                        "revision_id": signal["revision_id"],
                    },
                )
            )
        for kind, field in (
            ("submission", "deadline"),
            ("question", "clarification_deadline"),
        ):
            if signal["facts"][field]["status"] == "conflict":
                by_clock[kind].append((date, {"at": None}))
    if empty["restricted"]:
        return empty
    for kind, candidates in by_clock.items():
        if clock := latest_clock(candidates):
            empty["clocks"][kind] = clock
        else:
            empty["conflicts"].add(kind)
    return empty


def event_view(signal, files):
    project = signal["project"] or {}
    deadlines = notice_deadlines(signal)
    attachment_refs = [
        dict(
            id=f["id"],
            version=f["version"],
            filename=f.get("filename"),
            url=f.get("url"),
            sha256=f["sha256"],
            changed_fields=f.get("changed_fields", []),
            page_no=f.get("page_no"),
            fields=f.get("parsed_fields") or {},
        )
        for f in files["items"]
        if f["revision_id"] == signal["revision_id"]
    ]
    listed = (
        [v.get("url") for v in signal.get("attachments", []) if v.get("url")]
        if files["attachments_authorized"]
        else []
    )
    evidence_missing = [
        url for url in listed if not any(a["url"] == url for a in attachment_refs)
    ]
    fact = signal.get("facts", {}).get("eligibility") or {}
    return {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "version": signal["version"],
        "title": signal["title"],
        "url": signal["url"],
        "kind": signal["notice_kind"],
        "source_id": signal["source_id"],
        "source_kind": signal["kind"],
        "changed_fields": signal["changed_fields"],
        "project_number": project.get("number"),
        "package_number": project.get("package_number"),
        "package_key": project.get("package_key"),
        "published_at": signal["published_at"]
        or (
            stamp.isoformat()
            if (
                stamp := published_instant(
                    (signal["facts"].get("published_date") or {}).get("value")
                )
            )
            else None
        ),
        "fetched_at": signal["fetched_at"],
        "deadlines": deadlines,
        "obligations": obligations(signal),
        "attachment_files": attachment_refs,
        "attachments_authorized": files["attachments_authorized"],
        "missing_attachments": evidence_missing,
        "eligibility": fact.get("value") if fact.get("status") == "supported" else None,
        "eligibility_spans": fact.get("span_ids", []),
        "content_sha256": signal["content_sha256"],
    }


def event_time(event):
    def stamp(value):
        return intel._utc(datetime.fromisoformat(value.replace("Z", "+00:00")))

    return (
        stamp(event.get("published_at") or event["fetched_at"]),
        stamp(event["fetched_at"]),
        event["revision_id"],
    )


def corpus(db, actor, sid, allowed):
    """Include all versions, without treating a title, weak buyer name or package number alone as identity."""
    groups = defaultdict(list)
    signals = {}
    if not allowed:
        return groups, signals
    rows = db.execute(
        select(IntelligenceSignal, IntelligenceSignalRevision)
        .join(
            IntelligenceSignalRevision,
            IntelligenceSignalRevision.signal_id == IntelligenceSignal.id,
        )
        .where(
            IntelligenceSignal.space_id == sid,
            IntelligenceSignal.source_id.in_([UUID(s) for s in allowed]),
            IntelligenceSignal.kind.in_(("procurement", "policy")),
        )
        .order_by(IntelligenceSignal.id, IntelligenceSignalRevision.version)
    )
    files_by_signal = {}
    for row, revision in rows:
        if row.id not in files_by_signal:
            files_by_signal[row.id] = evidence.list_attachments(db, actor, row.id)
        signal = intel._signal_out(db, row, revision)
        event = event_view(signal, files_by_signal[row.id])
        event["is_current"] = row.current_revision_id == revision.revision_id
        groups[event["package_key"] or "notice:" + signal["id"]].append(event)
        signals[event["revision_id"]] = signal
    current = {}
    first_seen = {}
    for signal in signals.values():
        current[signal["id"]] = signal
        first_seen.setdefault(signal["id"], signal["fetched_at"])
    chronological = sorted(
        current.values(), key=lambda s: (first_seen[s["id"]], s["id"])
    )
    for primary in evidence.group_signals(db, sid, chronological):
        for signal_id in [primary["id"], *primary["duplicate_signal_ids"]]:
            current[signal_id]["delivery_family"] = primary["id"]
    change_index = (
        lot_change_index(db, actor, sid)
        if any(not k.startswith("notice:") for k in groups)
        else {}
    )
    for key, events in groups.items():
        events.sort(key=event_time)
        if any(not readable for _, readable in change_index.get(key, ())):
            for event in events:
                event["current_lot_requires_review"] = True
    return groups, signals


def project_impacts(db, actor, sid, groups):
    by_signal = {
        event["signal_id"]: key
        for key, events in groups.items()
        for event in events
        if event["is_current"]
    }
    changes = {
        key: events
        for key, events in groups.items()
        if any(
            e["kind"] in {"termination", "correction"}
            or e["version"] > 1
            or any(f["version"] > 1 for f in e["attachment_files"])
            for e in events
        )
    }
    result = []
    for opp in db.scalars(
        select(CommercialOpportunity).where(CommercialOpportunity.space_id == sid)
    ):
        key = by_signal.get(str(opp.signal_id))
        if key not in changes:
            continue
        try:
            business._opportunity(db, actor, opp.id)
        except HTTPException as exc:
            if exc.status_code in {403, 404}:
                continue
            raise
        events = [e for e in changes[key] if e["is_current"]]
        pkg = events[-1]["package_number"]
        recipients = {str(opp.owner_id)}
        for bid in bids.list_bids(db, actor, opp.id)["items"]:
            if not pkg or bid["data"]["package_key"].casefold() != pkg.casefold():
                continue
            for row in bid["data"]["rows"]:
                recipients.update(
                    str(row[k]) for k in ("owner_id", "reviewer_id") if row.get(k)
                )
        if str(actor.user_id) in recipients:
            result.append(
                {
                    "opportunity_id": str(opp.id),
                    "title": opp.title,
                    "group": key,
                    "latest_revision_id": events[-1]["revision_id"],
                    "recipient": str(actor.user_id),
                }
            )
    return result


def excerpt_match(terms, spans, *, qualification=False):
    for term in terms:
        for span in spans:
            if qualification and re.search(
                r"(?:无需|不要求|免于|不得要求|取消|不再要求|不具备|排除).{0,24}"
                + re.escape(term),
                span["text"],
                re.IGNORECASE,
            ):
                continue
            if term.casefold() in span["text"].casefold():
                return {
                    "term": term,
                    "quote": span["text"],
                    "span_id": span["id"],
                    "revision_id": span["revision_id"],
                }
    return None


def evaluate(data, groups, signals):
    matches = {}
    for group, all_events in groups.items():
        current_events = [e for e in all_events if e["is_current"]]
        events = [e for e in current_events if e["source_id"] in data["source_ids"]]
        if not events:
            continue
        # Only currently effective acquisition events provide targeting text. The latest accessible
        # correction can reside in another authorised column; it still constrains a subscribed lot.
        candidates = sorted(events, key=event_time, reverse=True)
        item = next(
            (
                e
                for e in candidates
                if e["kind"] in {"invitation", "intention", "unknown"}
            ),
            candidates[0],
        )
        spans = signals[item["revision_id"]]["spans"]
        reasons = {
            key: excerpt_match(data[key], spans) for key in DIMENSIONS if data[key]
        }
        if any(hit is None for hit in reasons.values()):
            continue
        latest = current_events[-1]
        last_requirement = next(
            (e for e in reversed(current_events) if e["eligibility"]), None
        )
        needs = []
        if data["qualifications"] and not last_requirement:
            needs.append("qualification_clause_missing")
        q_hits = []
        if data["qualifications"] and last_requirement:
            source = signals[last_requirement["revision_id"]]
            clauses = [
                s
                for s in source["spans"]
                if s["id"] in last_requirement["eligibility_spans"]
            ]
            for term in data["qualifications"]:
                hit = excerpt_match([term], clauses, qualification=True)
                if hit:
                    q_hits.append(hit)
                else:
                    needs.append("qualification_unconfirmed:" + term)
        if last_requirement:
            needs.append(
                "bidder_qualification_proof_required"
                if item["source_kind"] == "procurement"
                else "applicant_qualification_proof_required"
            )
        if any(
            e["missing_attachments"]
            or (
                not e["attachment_files"]
                and any("附件" in s["text"] for s in signals[e["revision_id"]]["spans"])
            )
            for e in current_events
        ):
            needs.append("attachment_evidence_missing")
        cutoff = next(
            (
                e["deadlines"]["submission"]
                for e in reversed(current_events)
                if "submission" in e["deadlines"]
            ),
            None,
        )
        corrected = [
            (published_instant(e["published_at"]), e["deadlines"]["submission"])
            for e in current_events
            if e["kind"] == "correction" and "submission" in e["deadlines"]
        ]
        if corrected:
            cutoff = latest_clock(corrected)
        if any(e.get("current_lot_requires_review") for e in current_events):
            cutoff = None
            q_hits = []
            needs.append("current_lot_requires_review")
        stopped = any(e["kind"] == "termination" for e in current_events)
        awarded = any(e["kind"] == "result" for e in current_events)
        for field, reason in (
            ("deadline", "attachment_deadline_needs_review"),
            ("eligibility", "attachment_qualification_needs_review"),
        ):
            # A later notice explicitly restating the field supersedes earlier attachment versions.
            for event in reversed(current_events):
                active_files = {}
                for file in sorted(
                    event["attachment_files"], key=lambda f: f["version"]
                ):
                    active_files[file["url"]] = file
                relevant = [
                    f for f in active_files.values() if field in f["changed_fields"]
                ]
                original = (
                    event["eligibility"]
                    if field == "eligibility"
                    else (event["deadlines"].get("submission") or {}).get("raw_text")
                )
                if relevant:
                    if any(
                        not original or f["fields"].get(field) != original
                        for f in relevant
                    ):
                        needs.append(reason)
                        if field == "deadline":
                            cutoff = None
                        else:
                            q_hits = []
                    break
                if original:
                    break
        if (not cutoff or not cutoff["at"]) and item["source_kind"] == "procurement":
            needs.append("submission_deadline_unknown")
        state = (
            "withdrawn"
            if stopped
            else (
                "awarded"
                if awarded
                else (
                    "expired"
                    if cutoff and cutoff["at"] and cutoff["at"] <= intel.now()
                    else "needs_evidence" if needs else "matched"
                )
            )
        )
        # A distinct revision or verified file correction prompts a new station-internal receipt.
        # Identical bodies with an identical strong lot/date/status suppress duplicate delivery.
        family = (
            group
            if item["package_key"]
            else signals[item["revision_id"]].get("delivery_family", item["signal_id"])
        )
        identity = digest(
            [
                family,
                sorted(
                    {
                        (
                            e["kind"],
                            e["content_sha256"],
                            tuple(sorted(f["sha256"] for f in e["attachment_files"])),
                        )
                        for e in current_events
                    }
                ),
                state,
                sorted(needs),
            ]
        )
        if identity in matches:
            matches[identity]["suppressed_copies"] += 1
            continue
        matches[identity] = {
            "suppressed_copies": len(current_events)
            - len({(e["kind"], e["content_sha256"]) for e in current_events}),
            "group": group,
            "delivery_key": identity,
            "title": item["title"],
            "state": state,
            "signal_id": item["signal_id"],
            "revision_id": latest["revision_id"],
            "url": latest["url"],
            "reasons": reasons,
            "qualifications": q_hits,
            "gaps": needs,
            "submission": cutoff,
        }
    return list(matches.values())


def visible_sources(db, actor, sid):
    rows = intel.list_sources(db, actor, sid, limit=None)
    return {s["id"]: s for s in rows}


def own(db, actor, sid, record_id):
    row, version = records.lookup(db, actor, sid, KIND, record_id)
    if version.data["owner_id"] != str(actor.user_id):
        intel.fail("interest_not_found", 404)
    return row, version


def public_subscription(record, allowed, groups, signals):
    data = record["data"]
    selectable = [s for s in data["source_ids"] if s in allowed]
    matches = evaluate(data, groups, signals) if data["enabled"] else []
    log = data.get("last_refresh") or {}
    # Only currently visible matches can appear in a historical receipt after source revocation.
    seen = set(data.get("seen", []))
    return {
        "id": record["id"],
        "revision": record["revision"],
        "name": data["name"],
        **{k: data[k] for k in (*DIMENSIONS, "qualifications", "enabled")},
        "source_ids": selectable,
        "unavailable_source_count": len(data["source_ids"]) - len(selectable),
        "matches": [{**m, "delivered": m["delivery_key"] in seen} for m in matches],
        "last_refresh": log,
    }


def dashboard(db, actor, sid):
    allowed = visible_sources(db, actor, sid)
    groups, signals = corpus(db, actor, sid, allowed)
    sources = []
    for source in allowed.values():
        uid = source["config"].get("operator_id") or source["owner_id"]
        user = db.get(User, UUID(uid))
        sources.append(
            {
                "id": source["id"],
                "name": source["name"],
                "operator_name": user.name if user else None,
                "column_name": source["config"].get("column_name"),
                "metrics": metrics(db, source),
            }
        )
    subscriptions = [
        public_subscription(row, allowed, groups, signals)
        for row in records.documents(db, actor, sid, KIND)
        if row["data"]["owner_id"] == str(actor.user_id)
    ]
    return {
        "sources": sources,
        "groups": [{"key": k, "events": v} for k, v in sorted(groups.items())],
        "my_updates": project_impacts(db, actor, sid, groups),
        "subscriptions": subscriptions,
    }


def set_interest(db, actor, sid, payload, record_id=None):
    require_role(db, sid, actor)
    prior = own(db, actor, sid, record_id)[0] if record_id else None
    allowed = visible_sources(db, actor, sid)
    if not set(map(str, payload.source_ids)) <= set(allowed):
        intel.fail("source_access_denied", 403)
    key = (
        prior.object_key
        if prior
        else records.new_object_key(sid, actor, payload.idempotency_key)
    )
    new = payload.model_dump(
        mode="json", exclude={"expected_revision", "idempotency_key"}
    )
    row = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=KIND,
        object_key=key,
        command=payload,
        expected=getattr(payload, "expected_revision", 0),
        role="viewer",
        create_data=lambda _, old: {**old, **new, "owner_id": str(actor.user_id)},
    )
    return {"id": row["id"], "revision": row["revision"]}


def refresh(db, actor, sid, record_id, payload):
    row, state = own(db, actor, sid, record_id)
    if not state.data["enabled"]:
        intel.fail("interest_paused")

    def update(_, old):
        allowed = visible_sources(db, actor, sid)
        groups, signals = corpus(db, actor, sid, allowed)
        matches = evaluate(old, groups, signals)
        seen = set(old.get("seen", []))
        keys = {m["delivery_key"] for m in matches}
        return {
            **old,
            "seen": sorted(seen | keys),
            "last_refresh": {
                "at": intel.now().isoformat(),
                "suppressed_copies": sum(m["suppressed_copies"] for m in matches),
                "matches": len(matches),
                "new": len(keys - seen),
                "repeated": len(keys & seen),
                "needs_evidence": sum(bool(m["gaps"]) for m in matches),
            },
        }

    saved = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=KIND,
        object_key=row.object_key,
        command=payload,
        expected=payload.expected_revision,
        role="viewer",
        create_data=update,
    )
    return {
        "id": saved["id"],
        "revision": saved["revision"],
        **saved["data"]["last_refresh"],
    }
