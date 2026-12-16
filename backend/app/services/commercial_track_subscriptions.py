"""Tenant-scoped track definitions, immutable run contracts and leased radar work."""

from __future__ import annotations

import argparse
import json
import time
from contextvars import Context
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import and_, or_, select

from app.models.entities import User
from app.models.commercial_intelligence import IntelligenceSignal
from app.models.commercial_runtime import CommercialRun, CommercialStageCheckpoint
from app.schemas.commercial_intelligence import FetchRequest
from app.schemas.commercial_runtime import CommercialRunCreate
from app.services import commercial_intelligence as intel
from app.services import commercial_runtime as runtime
from app.services import commercial_track_attachments as attachments
from app.services import commercial_track_discovery as discovery
from app.services import commercial_work_record as records
from app.services.commercial_identity import Principal, require_role
from app.services import commercial_track_reasons as reasons
from app.services.commercial_track_status import reconcile

KIND = "track_subscription"
FLOW = "radar.track"
STAGE = "track_search"


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    idempotency_key: str = Field(min_length=1, max_length=120)


class Resume(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_ids: list[UUID] = Field(min_length=1, max_length=6)


class Launch(Command):
    resume: Resume | None = None


class Definition(Command):
    name: str = Field(min_length=1, max_length=120)
    terms: list[str] = Field(min_length=1, max_length=24)
    aliases: list[str] = Field(default_factory=list, max_length=24)
    synonym_groups: list[str] | None = Field(default=None, max_length=12, exclude_if=lambda v: v is None)
    buyer_exclusions: list[str] | None = Field(default=None, max_length=24, exclude_if=lambda v: v is None)
    subject_exclusions: list[str] | None = Field(default=None, max_length=24, exclude_if=lambda v: v is None)
    implementation_exclusions: list[str] | None = Field(default=None, max_length=24, exclude_if=lambda v: v is None)
    regions: list[str] = Field(default_factory=list, max_length=16)
    title_exclusions: list[str] | None = Field(default=None, max_length=24, exclude_if=lambda v: v is None)
    exclude_terms: list[str] = Field(default_factory=list, max_length=24)
    stages: list[str] = Field(default_factory=list, max_length=12)
    source_ids: list[UUID] = Field(default_factory=list, max_length=6)
    index_domains: list[str] = Field(default_factory=list, max_length=32)
    max_queries: int = Field(4, ge=1, le=12)
    interval_minutes: int = Field(1440, ge=5, le=10080)
    timezone: str = Field("Asia/Shanghai", max_length=80)
    enabled: bool = True
    schedule_enabled: bool = False

    @model_validator(mode="after")
    def validate_contract(self):
        if not self.source_ids and not self.index_domains:
            raise ValueError("Select a registered source or a public search domain")
        try:
            ZoneInfo(self.timezone)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("Unknown team timezone") from exc
        try:
            _, hosts = discovery._inputs(reasons.terms(self.model_dump()), self.index_domains or ["example.org"])
        except (UnicodeError, HTTPException) as exc:
            raise ValueError("Invalid public search domain") from exc
        if self.index_domains:
            self.index_domains = hosts
        for field in ("terms", "aliases", "regions", "exclude_terms", "title_exclusions", "stages", *reasons.RULE_FIELDS):
            values = getattr(self, field)
            if values is None:
                continue
            if any(not value.strip() or len(value) > 100 for value in values):
                raise ValueError("Empty or oversized filter")
            setattr(self, field, list(dict.fromkeys(v.strip() for v in values)))
        self.source_ids = list(dict.fromkeys(self.source_ids))
        return self


class Update(Definition):
    expected_revision: int = Field(ge=1)


def _source(db, actor, sid, source_id, *, active=True):
    src = intel.source_for(db, actor, UUID(str(source_id)))
    if src.space_id != sid or src.config["audience"] != "space":
        intel.fail("track_source_unavailable", 404)
    if active and (src.status != "active" or src.config.get("collection_method") == "authorized_import"):
        intel.fail("track_source_inactive_or_import_only", 422)
    return src


def _utc_timestamp(value):
    """SQLite returns naive UTC, while other drivers can return a session-specific offset."""
    return intel._utc(value).astimezone(UTC) if value is not None else None


def list_tracks(db, actor, sid):
    return [
        dict(item, created_at=_utc_timestamp(item["created_at"]))
        for item in records.documents(db, actor, sid, KIND)
    ]


def save(db, actor, sid, payload, tid=None):
    def build(_id, _old):
        if payload.enabled:
            for source_id in payload.source_ids:
                _source(db, actor, sid, source_id)
        data = payload.model_dump(mode="json", exclude={"idempotency_key", "expected_revision"})
        for field in reasons.RULE_FIELDS:
            if getattr(payload, field) is None and _old.get(field):
                data[field] = _old[field]
        if payload.title_exclusions is None and _old.get("title_exclusions"):
            data["title_exclusions"] = _old["title_exclusions"]
        if not data.get("title_exclusions"):
            data.pop("title_exclusions", None)
        return data

    key = (
        records.lookup(db, actor, sid, KIND, tid)[0].object_key
        if tid
        else records.new_object_key(None, actor, payload.idempotency_key)
    )
    item = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=KIND,
        object_key=key,
        command=payload,
        expected=getattr(payload, "expected_revision", 0),
        role="editor",
        create_data=build,
    )
    return dict(item, created_at=_utc_timestamp(item["created_at"]))


def run_query(sid, tid):
    return select(CommercialRun).where(
        CommercialRun.space_id == sid,
        CommercialRun.workflow_key == FLOW,
        CommercialRun.input_payload["track_id"].as_string() == str(tid),
    )


def _source_receipt(receipt):
    # Older SQLite snapshots serialized cached_at without its UTC designator.
    stamp = receipt.get("cached_at")
    if stamp:
        return {**receipt, "cached_at": _utc_timestamp(datetime.fromisoformat(stamp)).isoformat()}
    return receipt


def _frozen_conditions(db, actor, job):
    req = job.input_payload
    config = req.get("frozen_config")
    revision = req.get("track_revision")
    if config is None and isinstance(revision, int) and revision > 0:
        # Early runs retained an immutable revision pointer without an inline copy.
        try:
            _, original = records.lookup(db, actor, job.space_id, KIND, UUID(req["track_id"]), version=revision)
            config = original.data
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
    if not isinstance(config, dict):
        return None
    fields = (
        "name",
        *reasons.RULE_FIELDS,
        "terms",
        "aliases",
        "regions",
        "exclude_terms",
        "title_exclusions",
        "stages",
        "max_queries",
        "index_domains",
        "source_ids",
        "interval_minutes",
        "timezone",
        "enabled",
        "schedule_enabled",
    )
    return {field: deepcopy(config[field]) for field in fields if field in config}


def run_view(db, actor, job, *, live=True):
    req = job.input_payload
    data = (job.output_payload or {}).get(STAGE, {})
    config = _frozen_conditions(db, actor, job)
    source_revisions = req.get("source_revisions")
    restricted = not isinstance(source_revisions, dict) or (
        config is not None and set(config.get("source_ids", [])) != set(source_revisions)
    )
    operators = {}
    if not restricted:
        for source_id, revision in source_revisions.items():
            try:
                src = _source(db, actor, job.space_id, source_id, active=False)
                operators[source_id] = UUID(str(src.config.get("operator_id") or src.owner_id))
                if src.revision != revision:
                    restricted = True
                    break
            except HTTPException:
                restricted = True
                break
    if restricted:
        config = None
        data = {"coverage": "restricted", "errors": ["source_scope_changed"]}
    data = {
        **data,
        "candidates": deepcopy(data.get("candidates", [])),
        "sources": [_source_receipt(source) for source in data.get("sources", [])],
    }
    if operators and data["candidates"]:
        names = dict(db.execute(select(User.id, User.name).where(User.id.in_(set(operators.values())))).all())
        for item in data["candidates"]:
            key = operators.get(item.get("source_id"))
            if key:
                item["source_operator"] = names.get(key) or "待指定"
    if live:
        reconcile(db, actor, job.space_id, data["candidates"])
    return {
        "id": str(job.id),
        "track_id": req["track_id"],
        "track_revision": req.get("track_revision"),
        "frozen_config": config,
        "frozen_config_status": "restricted"
        if restricted
        else ("available" if config is not None else "unavailable"),
        "created_at": _utc_timestamp(job.created_at),
        "updated_at": _utc_timestamp(job.updated_at),
        "status": job.status,
        "error_code": job.error_code,
        "queries": [],
        "candidates": [],
        "sources": [],
        "errors": [],
        **data,
    }


def history(db, actor, sid, tid, limit=25):
    records.lookup(db, actor, sid, KIND, tid)
    jobs = db.scalars(
        run_query(sid, tid).order_by(CommercialRun.created_at.desc(), CommercialRun.id).limit(limit)
    )
    items = [run_view(db, actor, job, live=False) for job in jobs]
    reconcile(db, actor, sid, [item for row in items for item in row["candidates"]])
    return {"items": items}


def health(db, actor, sid, tid):
    _, state = records.lookup(db, actor, sid, KIND, tid)
    cfg = state.data
    recent = history(db, actor, sid, tid, 100)["items"]
    latest = recent[0] if recent else None
    sources, alerts, delayed = [], [], []
    matched_signals = set()
    now = datetime.now(UTC)
    for source_id in cfg["source_ids"]:
        try:
            src = _source(db, actor, sid, source_id, active=False)
        except HTTPException:
            sources.append({"source_id": source_id, "status": "unavailable"})
            continue
        sources.append(
            {
                "source_id": source_id,
                "name": src.name,
                "last_success_at": _utc_timestamp(src.last_success_at),
                "error_code": src.error_code,
                "next_due_at": _utc_timestamp(src.next_due_at),
                "status": src.last_status,
            }
        )
    success = next(
        (
            r
            for r in recent
            if r["status"] == "succeeded"
            and r.get("coverage") != "restricted"
            and (
                any(q["status"] in ("ok", "no_results") for q in r["queries"])
                or any(s["status"] == "succeeded" for s in r["sources"])
            )
        ),
        None,
    )
    last_success = intel._utc(success["updated_at"]) if success else None
    seen = set()
    for run in recent:
        for item in run["candidates"]:
            sig = item.get("signal_id")
            key = (sig, item.get("revision_id"))
            if not sig or key in seen:
                continue
            seen.add(key)
            matched_signals.add(sig)
            if item.get("published_at") and item.get("first_seen_at"):
                # Date-only publications support calendar day lag, not inferred minute precision.
                zone = ZoneInfo(cfg["timezone"])
                try:
                    publication = datetime.fromisoformat(item["published_at"])
                    if publication.tzinfo:
                        publication = publication.astimezone(zone)
                    days = (
                        datetime.fromisoformat(item["first_seen_at"]).astimezone(zone).date()
                        - publication.date()
                    ).days
                    if days >= 1:
                        delayed.append(
                            {
                                "signal_id": sig,
                                "days": days,
                                "published_at": item["published_at"],
                                "first_seen_at": item["first_seen_at"],
                            }
                        )
                except ValueError:
                    pass
    if matched_signals:
        from app.services.commercial_r10_work import BoardData

        board = BoardData(db, actor, sid)
        for signal in board.signals.values():
            row = board.row(signal)
            for change in board.pending_changes(row):
                # The run identifies the subscription's projects. Only today's authorized
                # work queue can identify the due revision, owner, package stage and title.
                if row["signal_id"] not in matched_signals and change["signal_id"] not in matched_signals:
                    continue
                if change["stage"] not in ("correction", "termination", "mixed"):
                    continue
                alerts.append(
                    {
                        "signal_id": change["signal_id"],
                        "revision_id": change["evidence_id"],
                        "title": change["title"],
                        "stage": change["stage"],
                        "owner_id": row["owner_id"],
                        "claimed_signal_id": row["signal_id"],
                    }
                )
    return {
        "timezone": cfg["timezone"],
        "interval_minutes": cfg["interval_minutes"],
        "schedule_enabled": cfg["schedule_enabled"] and cfg["enabled"],
        "last_success_at": last_success,
        "outage_minutes": int((now - last_success).total_seconds() // 60) if last_success else None,
        "latest_run_at": latest["created_at"] if latest else None,
        "failure_count": sum(
            r["status"] in ("failed", "reconcile_required") or bool(r["errors"]) for r in recent
        ),
        "skipped_domains": latest.get("skipped_domains", []) if latest else [],
        "sources": sources,
        "alerts": alerts,
        "cross_day_discoveries": delayed,
        "window_runs": len(recent),
        "missed_windows": [
            {"from": older["created_at"], "to": newer["created_at"]}
            for newer, older in pairwise(recent)
            if intel._utc(newer["created_at"]) - intel._utc(older["created_at"])
            > timedelta(minutes=cfg["interval_minutes"] * 2)
        ],
    }


def enqueue(db, actor, sid, tid, key, *, slot=None, campaign=None, resume=None):
    require_role(db, sid, actor, "editor")
    track, state = records.lookup(db, actor, sid, KIND, tid)
    key = "track:" + runtime.digest([str(tid), slot if slot is not None else str(actor.user_id), key])
    if campaign:
        key = "cycle:" + runtime.digest(campaign)
    if resume:
        key = "resume:" + runtime.digest([key, resume.model_dump(mode="json")])
    old = db.scalar(run_query(sid, tid).where(CommercialRun.idempotency_key == key))
    if old:
        return old
    if not state.data["enabled"] or (slot is not None and not state.data["schedule_enabled"]):
        intel.fail("track_paused")
    cursor_hashes = {}
    cfg = state.data
    if resume:
        from app.services.commercial_track_resume import confirm
        cursor_hashes = confirm(db, actor, sid, tid, resume)
        cfg = {**cfg, "source_ids": list(cursor_hashes), "index_domains": []}
    revisions = {i: _source(db, actor, sid, i).revision for i in cfg["source_ids"]}
    req = CommercialRunCreate(
        space_id=sid,
        workflow_key=FLOW,
        stages=[{"key": STAGE, "version": "1"}],
        input_payload={
            "track_id": str(tid),
            "track_revision": track.revision,
            "source_revisions": revisions,
            "frozen_config": cfg,
            **({"resume_cursors": cursor_hashes} if resume else {}),
            "capture_linked_files": True,
            "scheduled_slot": slot,
            **({"campaign": campaign} if campaign else {}),
        },
        idempotency_key=key,
        max_runtime_seconds=3600,
        max_tool_calls=1 + len(revisions),
    )
    return runtime.create_run(db, principal=actor, request=req)


def _guard(ctx):
    with ctx.factory() as db:
        run = runtime._lock_lease(db, ctx.lease)
        req = run.input_payload
        actor, sid, tid = Principal(run.actor_id), run.space_id, UUID(req["track_id"])
        _, state = records.lookup(db, actor, sid, KIND, tid, version=req["track_revision"])
        _, current = records.lookup(db, actor, sid, KIND, tid)
        if not current.data["enabled"] or (
            req["scheduled_slot"] is not None and not current.data["schedule_enabled"]
        ):
            raise runtime.RuntimeFailure("track_paused")
        # Source grants always come from the live registry. Do not execute removed sources.
        if not set(req["source_revisions"]).issubset(current.data["source_ids"]):
            raise runtime.RuntimeFailure("track_sources_changed")
        if req.get("campaign"):
            from app.services.commercial_r12_radar import guard_round

            guard_round(db, actor, sid, req)
        if req.get("resume_cursors"):
            return actor, sid, req["frozen_config"]
        return actor, sid, state.data


def _source_hits(factory, actor, sid, source_id, ids, documents):
    hits, refs = [], {}
    with factory() as db:
        by_url = {doc["url"]: doc for doc in documents}
        for signal_id in ids:
            signal = intel.get_signal(db, actor, UUID(signal_id))
            if signal["space_id"] != str(sid) or signal["source_id"] != source_id:
                continue
            doc = by_url.get(signal["url"])
            if not doc or doc["title"] != signal["title"] or intel.sha(doc["body"]) != signal["content_sha256"]:
                continue
            hits.append(
                {
                    "title": signal["title"],
                    "source_title": signal["title"],
                    "url": signal["url"],
                    "source_text": doc["body"],
                    "source_spans": signal["spans"],
                    "revision_id": signal["revision_id"],
                    "source_kind": signal["kind"],
                    "verified_purchaser": (signal["facts"].get("buyer") or {}).get("value"),
                    "verified_detail": True,
                }
            )
            row = db.get(IntelligenceSignal, UUID(signal_id))
            refs[signal["url"]] = {
                "signal_id": signal_id,
                "revision_id": signal["revision_id"],
                "first_seen_at": _utc_timestamp(row.created_at).isoformat(),
                "source_id": source_id,
            }
    return hits, refs


def _scan_source(ctx, req, actor, sid, source_id):
    started = time.monotonic()
    receipt = {"source_id": source_id, "status": "failed", "captured": 0, "cursor": None}
    hits, refs = [], {}
    child_id = None
    try:
        _guard(ctx)
        with ctx.factory() as db:
            src = _source(db, actor, sid, source_id)
            if src.revision != req["source_revisions"][source_id]:
                intel.fail("source_configuration_changed")
            receipt.update(name=src.name, entry_url=src.config["entry_url"], parser=src.config["parser_key"])
            child = intel.queue_fetch(
                db,
                actor,
                src.id,
                FetchRequest(idempotency_key="track:" + str(ctx.lease.run_id)),
                track_id=req["track_id"],
                expected_cursor=(req.get("resume_cursors") or {}).get(source_id),
            )
            child_id = UUID(child["id"])
            receipt["child_run_id"] = str(child_id)
        with ctx.factory() as db:
            job = db.get(CommercialRun, child_id)
            status, result = job.status, job.output_payload
        if status != "succeeded":
            # The child owns a separate persisted graph and checkpoint thread.
            def read(url, cfg, remaining):
                ctx.check_active()
                _guard(ctx)
                return intel.http_read(url, {**cfg, "_track_body_budget": True}, remaining)

            result = Context().run(
                intel.execute_source_run, ctx.factory, run_id=child_id, worker_id="track-source", transport=read
            )
        batch = result["intelligence_record"]
        hits, refs = _source_hits(
            ctx.factory, actor, sid, source_id, batch["signal_ids"], result["intelligence_fetch"]["documents"]
        )
        meta = result["intelligence_fetch"]
        receipt.update(
            status="partial" if meta.get("review") else "succeeded",
            error_code=meta.get("error_code"),
            captured=batch["captured"],
            documents=batch["document_count"],
            cursor=meta.get("cursor"),
            review=meta.get("review", []),
            bytes=meta["bytes"],
            observed_at=datetime.now(UTC).isoformat(),
        )
        if req.get("capture_linked_files"):
            attachments.collect(
                ctx,
                actor,
                source_id,
                req["source_revisions"][source_id],
                refs,
                receipt,
                started,
                guard=lambda: _guard(ctx),
            )
    except (runtime.LeaseLost, runtime.ToolOutcomeUnknown):
        raise
    except (HTTPException, runtime.RuntimeFailure) as exc:
        code = (
            exc.code
            if isinstance(exc, runtime.RuntimeFailure)
            else (
                exc.detail.get("code", "source_unavailable")
                if isinstance(exc.detail, dict)
                else "source_unavailable"
            )
        )
        if child_id is not None:
            with ctx.factory() as db:
                checkpoint = db.scalar(
                    select(CommercialStageCheckpoint).where(
                        CommercialStageCheckpoint.run_id == child_id,
                        CommercialStageCheckpoint.stage_key == "intelligence_fetch",
                    )
                )
                if checkpoint and checkpoint.output_payload:
                    receipt["review"] = checkpoint.output_payload.get("review", [])
        if code in ("source_busy", "source_rate_limited"):
            # Sibling subscriptions may share a source cadence. Evaluate its most recent batch
            # with this subscription's own filters without issuing a duplicate HTTP request.
            with ctx.factory() as db:
                src = _source(db, actor, sid, source_id)
                cached = db.scalar(
                    select(CommercialRun)
                    .where(
                        CommercialRun.space_id == sid,
                        CommercialRun.workflow_key == "intelligence.source",
                        CommercialRun.status == "succeeded",
                        CommercialRun.input_payload["source_id"].as_string() == source_id,
                        CommercialRun.input_payload["source_revision"].as_integer() == src.revision,
                        CommercialRun.created_at
                        >= datetime.now(UTC) - timedelta(minutes=src.config["interval_minutes"]),
                    )
                    .order_by(CommercialRun.created_at.desc())
                    .limit(1)
                )
                if cached:
                    result = cached.output_payload
                    captured = result.get("intelligence_record", {}).get("signal_ids", [])
                    documents = result.get("intelligence_fetch", {}).get("documents", [])
                    hits, refs = _source_hits(ctx.factory, actor, sid, source_id, captured, documents)
                    receipt.update(
                        cached_run_id=str(cached.id),
                        cached_at=_utc_timestamp(cached.updated_at).isoformat(),
                        cached_documents=len(hits),
                    )
        receipt.update(
            status="skipped" if code in ("source_busy", "source_rate_limited") else "failed", error_code=code
        )
    code = receipt.get("error_code") or ""
    if "budget" in code or (receipt.get("cursor") and not code):
        receipt["coverage_reason"] = "budget_window"
    elif code == "attachment_needs_evidence":
        receipt["coverage_reason"] = "attachment_review"
    elif code in ("source_busy", "source_rate_limited"):
        receipt["coverage_reason"] = "source_throttled"
    elif code:
        receipt["coverage_reason"] = "source_failure"
    else:
        receipt["coverage_reason"] = "examined"
    receipt["elapsed_ms"] = round((time.monotonic() - started) * 1000)
    return receipt, hits, refs


def scope_filter(hit, config):
    """Return the first scope decision used by both actual scans and stored-notice trials."""
    text = " ".join(str(hit.get(k, "")) for k in ("title", "source_text", "snippet")).casefold()
    excluded = next((w for w in config["exclude_terms"] if w.casefold() in text), None)
    if excluded:
        return {"reason": "excluded", "word": excluded}
    title = str(hit.get("source_title") or hit.get("title") or "").casefold()
    excluded_title = next((w for w in config.get("title_exclusions", []) if w.casefold() in title), None)
    if excluded_title:
        return {"reason": "excluded_title", "word": excluded_title}
    if config["regions"] and not any(region.casefold() in text for region in config["regions"]):
        return {"reason": "region"}
    return None


def _search(ctx, stage_input):
    req = stage_input["request"]
    actor, sid, config = _guard(ctx)
    terms = reasons.terms(config)
    hits, refs, receipts = [], {}, []
    review_pool = []
    for source_id in req["source_revisions"]:
        receipt, originals, ids = _scan_source(ctx, req, actor, sid, source_id)
        receipts.append(receipt)
        hits.extend(originals)
        refs.update(ids)
        if req.get("campaign") and receipt.get("status") in ("succeeded", "partial"):
            review_pool.extend(
                {"signal_id": ref["signal_id"], "revision_id": ref["revision_id"], "source_id": source_id}
                for ref in ids.values()
            )
    index = {"hits": [], "queries": [], "skipped_domains": []}
    if config["index_domains"]:
        _guard(ctx)
        index = ctx.call_tool(
            "track.public.index",
            idempotency_key="index",
            input_payload={
                "terms": terms,
                "domains": config["index_domains"],
                "max_queries": config["max_queries"],
            },
            call=lambda: discovery.discover(
                terms=terms, domains=config["index_domains"], max_queries=config["max_queries"]
            ),
        )
        hits.extend(index["hits"])
    now = datetime.now(UTC)
    candidates = reasons.classify(hits, config, req["track_revision"], now.isoformat())
    for item in candidates:
        item.update(refs.get(item["url"], {"signal_id": None, "revision_id": None, "source_id": None}))
    with ctx.factory() as db:
        reconcile(db, actor, sid, candidates)
    for item in candidates:
        item["run_disposition"] = item["disposition"]
        # Store the historical verdict. Related revision IDs are resolved anew under live source grants.
        item.pop("related_changes", None)
    if config.get("stages"):
        candidates = [item for item in candidates if item["stage"] in config["stages"]]
    # A negative decision is only known for a persisted, verified revision actually
    # evaluated by this subscription. Never infer it from an empty candidate list.
    matched = {c["revision_id"] for c in candidates if c.get("revision_id") and not c.get("excluded")}
    for receipt in receipts:
        receipt["examined"] = {
            r["revision_id"]: "matched" if r["revision_id"] in matched else "unmatched"
            for r in refs.values() if r["source_id"] == receipt["source_id"]
        }
    skipped = index.get("skipped_domains") or [
        d for d in config["index_domains"] if d not in {q["domain"] for q in index["queries"]}
    ]
    errors = [r.get("error_code") for r in receipts if r["status"] != "succeeded"]
    errors += [q["status"] for q in index["queries"] if q["status"] not in ("ok", "no_results")]
    _guard(ctx)
    return {
        "queries": index["queries"],
        "candidates": candidates,
        "sources": receipts,
        "errors": errors,
        "skipped_domains": skipped,
        "coverage_counts": {
            "budget_skipped_domains": len(skipped),
            "budget_limited_sources": sum(r["coverage_reason"] == "budget_window" for r in receipts),
            "attachment_review_sources": sum(r["coverage_reason"] == "attachment_review" for r in receipts),
            "throttled_sources": sum(r["coverage_reason"] == "source_throttled" for r in receipts),
            "failed_sources": sum(r["coverage_reason"] == "source_failure" for r in receipts),
            "failed_queries": sum(q["status"] not in ("ok", "no_results") for q in index["queries"]),
            "empty_queries": sum(q["status"] == "no_results" for q in index["queries"]),
        },
        "coverage": "partial" if skipped or errors or any(r.get("cursor") for r in receipts) else "covered",
        **({"review_pool": review_pool} if req.get("campaign") else {}),
        "completed_at": now.isoformat(),
    }


def execute(factory, run_id):
    try:
        runtime.execute_run(
            factory,
            run_id=run_id,
            worker_id="track-search",
            lease_seconds=180,
            registry={STAGE: runtime.StageDefinition("1", _search)},
        )
    except runtime.RuntimeFailure:
        # The runtime persists the failure code; other claimants may already be running.
        pass


def tick(factory, actor, sid, *, enqueue_due=True, clock=None):
    clock = clock or datetime.now(UTC)
    skipped = []
    with factory() as db:
        require_role(db, sid, actor, "editor")
        for item in records.documents(db, actor, sid, KIND) if enqueue_due else []:
            config = item["data"]
            if not config["enabled"] or not config["schedule_enabled"]:
                continue
            local = clock.astimezone(ZoneInfo(config["timezone"]))
            # Bucket relative to local midnight on the Unix epoch, including multi-day cadences.
            minutes = (
                (local.date().toordinal() - datetime(1970, 1, 1).date().toordinal()) * 1440
                + local.hour * 60
                + local.minute
            )
            slot = f"{config['timezone']}:{minutes // config['interval_minutes']}"
            try:
                enqueue(db, actor, sid, UUID(item["id"]), f"scheduled:{item['revision']}:{slot}", slot=slot)
            except (HTTPException, runtime.RuntimeFailure):
                db.rollback()
                skipped.append(item["id"])
        jobs = db.scalars(
            select(CommercialRun.id)
            .where(
                CommercialRun.space_id == sid,
                CommercialRun.workflow_key == FLOW,
                or_(
                    CommercialRun.status == "queued",
                    and_(CommercialRun.status == "running", CommercialRun.lease_expires_at <= clock),
                ),
            )
            .order_by(CommercialRun.created_at)
            .limit(100)
        ).all()
    for job in jobs:
        execute(factory, job)
    return {"processed": [str(job) for job in jobs], "skipped_tracks": skipped}


def main():
    parser = argparse.ArgumentParser(
        description="Run or drain a team radar worker using a managed editor account"
    )
    parser.add_argument("--space-id", type=UUID, required=True)
    parser.add_argument("--actor-id", type=UUID, required=True)
    parser.add_argument("--drain", action="store_true")
    cadence = parser.add_mutually_exclusive_group()
    cadence.add_argument("--once", action="store_true", help="Queue due subscriptions and drain once (default)")
    cadence.add_argument(
        "--interval", type=int, default=0, help="Poll every N seconds (minimum 30); 0 runs once"
    )
    args = parser.parse_args()
    if args.interval and args.interval < 30:
        parser.error("--interval must be zero or at least 30")
    from app.db.session import SessionLocal

    while True:
        print(
            json.dumps(tick(SessionLocal, Principal(args.actor_id), args.space_id, enqueue_due=not args.drain)),
            flush=True,
        )
        if not args.interval:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
