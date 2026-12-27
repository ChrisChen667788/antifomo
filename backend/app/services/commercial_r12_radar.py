"""Durable bounded radar cycles. A reservation and its actual runtime job share an immutable ordinal."""

import argparse
import json
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.models.collector_evidence_entities import CollectorSourceSpan
from app.models.commercial_intelligence import IntelligenceSignalRevision
from app.models.commercial_runtime import CommercialRun
from app.models.commercial_work_record import WorkRecordRevision
from app.services import commercial_track_subscriptions as tracks
from app.services import commercial_work_record as records
from app.services.commercial_identity import Principal, require_role, utc
from app.services.commercial_r7_radar import readable_revision, writable
from app.services.commercial_runtime import RuntimeFailure, digest

KIND = "r12_radar_cycle"
TERMINAL = {"succeeded", "failed", "cancelled", "reconcile_required", "timed_out"}


class AdvanceCommand(BaseModel):
    expected_revision: int
    idempotency_key: str


def now():
    return datetime.now(UTC)


def fail(reason):
    raise HTTPException(409, reason)


def _sources(db, actor, sid, state):
    sources = {}
    for identifier, revision in state["source_revisions"].items():
        try:
            source = tracks._source(db, actor, sid, identifier, active=False)
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
            return None
        if source.revision != revision or source.status != "active":
            return None
        sources[identifier] = source
    return sources


def _stop(db, actor, sid, state):
    if _sources(db, actor, sid, state) is None:
        return "source_changed"
    track, current = records.lookup(
        db, actor, sid, tracks.KIND, UUID(state["track_id"])
    )
    if track.revision != state["track_revision"] or not current.data["enabled"]:
        return "track_changed"
    if now() >= datetime.fromisoformat(state["expires_at"]):
        return "deadline"
    return None


def _due(sources):
    dates = [tracks._utc_timestamp(src.next_due_at) for src in sources.values()]
    return min(dates) if dates and all(dates) else None


def _write(db, actor, sid, key, cmd, expected, build, role="editor"):
    return records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=KIND,
        object_key=key,
        command=cmd,
        expected=expected,
        create_data=build,
        role=role,
    )


def start(db, actor, sid, cmd):
    require_role(db, sid, actor, "editor")
    writable(db, sid)

    def build(_id, _old):
        track, current = records.lookup(db, actor, sid, tracks.KIND, cmd.track_id)
        cfg = current.data
        if not cfg["enabled"] or not cfg["source_ids"]:
            fail("请选择包含启用采集来源的赛道订阅")
        sources = {
            i: tracks._source(db, actor, sid, i).revision for i in cfg["source_ids"]
        }
        started = now()
        return {
            "track_id": str(track.id),
            "track_revision": track.revision,
            "name": cfg["name"],
            "source_revisions": sources,
            "max_rounds": cmd.max_rounds,
            "sample_size": cmd.sample_size,
            "started_at": started.isoformat(),
            "expires_at": (started + timedelta(hours=cmd.duration_hours)).isoformat(),
            "status": "active",
            "reason": None,
            "pending": None,
            "rounds": [],
            "sample": None,
            "votes": {},
        }

    row = _write(
        db,
        actor,
        sid,
        records.new_object_key(None, actor, cmd.idempotency_key),
        cmd,
        0,
        build,
    )
    return detail(db, actor, sid, UUID(row["id"]))


def _scope_view(db, actor, sid, cid, revision, state):
    sources = _sources(db, actor, sid, state)
    if sources is None:
        return {
            "id": str(cid),
            "revision": revision,
            "status": "restricted",
            "reason": "source_changed",
        }
    return {
        k: state[k]
        for k in (
            "track_id",
            "track_revision",
            "name",
            "max_rounds",
            "started_at",
            "expires_at",
            "status",
            "reason",
            "pending",
        )
    } | {
        "id": str(cid),
        "revision": revision,
        "next_due_at": _due(sources),
        "completed_rounds": len(state["rounds"]),
    }


def index(db, actor, sid):
    rows = records.documents(db, actor, sid, KIND)
    items = [
        _scope_view(db, actor, sid, r["id"], r["revision"], r["data"]) for r in rows
    ]
    tracks_out = []
    for item in tracks.list_tracks(db, actor, sid):
        cfg = item["data"]
        if cfg["enabled"] and cfg["source_ids"]:
            try:
                for i in cfg["source_ids"]:
                    tracks._source(db, actor, sid, i)
            except HTTPException:
                continue
            tracks_out.append(
                {"id": item["id"], "name": cfg["name"], "revision": item["revision"]}
            )
    return {"items": items, "tracks": tracks_out}


def _job_id(db, sid, cid, ordinal):
    return db.scalar(
        select(CommercialRun.id).where(
            CommercialRun.space_id == sid,
            CommercialRun.workflow_key == tracks.FLOW,
            CommercialRun.idempotency_key
            == "cycle:" + digest({"id": str(cid), "round": ordinal}),
        )
    )


def guard_round(db, actor, sid, req):
    campaign = req["campaign"]
    _, current = records.lookup(db, actor, sid, KIND, UUID(campaign["id"]))
    s = current.data
    if (
        s["pending"] != campaign["round"]
        or s["status"] not in ("active", "paused")
        or s["track_id"] != req["track_id"]
        or s["track_revision"] != req["track_revision"]
        or s["source_revisions"] != req["source_revisions"]
        or _stop(db, actor, sid, s)
    ):
        raise RuntimeFailure("cycle_scope_changed")


def advance(db, actor, sid, cid, cmd):
    require_role(db, sid, actor, "editor")
    writable(db, sid)
    rec, version = records.lookup(db, actor, sid, KIND, cid)
    state = version.data
    if state["pending"] is not None:
        # R10's general worker can finish this job independently. Reconcile the
        # actual terminal receipt even across a deadline or authorization change.
        if cmd.expected_revision != rec.revision:
            replay = db.scalar(
                select(WorkRecordRevision).where(
                    WorkRecordRevision.record_id == cid,
                    WorkRecordRevision.actor_id == actor.user_id,
                    WorkRecordRevision.request_key == cmd.idempotency_key,
                )
            )
            if not replay or replay.request_digest != digest(
                cmd.model_dump(mode="json")
            ):
                fail("采集进度已改变，请刷新")
            if replay.data["pending"] != state["pending"]:
                db.rollback()
                return None
        job_id = _job_id(db, sid, cid, state["pending"])
        if job_id:
            job = db.get(CommercialRun, job_id)
            lease_end = tracks._utc_timestamp(job.lease_expires_at)
            busy = (
                job.status == "running" and lease_end is not None and lease_end > now()
            )
            db.rollback()
            return None if busy else job_id
        if not _stop(db, actor, sid, state):
            return tracks.enqueue(
                db,
                actor,
                sid,
                UUID(state["track_id"]),
                cmd.idempotency_key,
                campaign={"id": str(cid), "round": state["pending"]},
            ).id
    if (
        state["pending"] is None
        and state["status"] == "active"
        and not _stop(db, actor, sid, state)
    ):
        due = _due(_sources(db, actor, sid, state))
        if due and due > now() and cmd.expected_revision == rec.revision:
            db.rollback()
            return None

    def reserve(_id, old):
        if old["status"] not in ("active", "paused") or (
            old["status"] == "paused" and not old["pending"]
        ):
            fail("当前采集状态不能推进")
        reason = _stop(db, actor, sid, old)
        if reason:
            return {**old, "status": "stopped", "pending": None, "reason": reason}
        return {**old, "pending": old["pending"] or len(old["rounds"]) + 1}

    saved = _write(db, actor, sid, rec.object_key, cmd, cmd.expected_revision, reserve)
    ordinal = saved["data"]["pending"]
    if not ordinal:
        return None
    # A replay may refer to an already settled ordinal. Never allocate a new round for it.
    writable(db, sid)
    _, current = records.lookup(db, actor, sid, KIND, cid)
    if current.data["pending"] != ordinal or _stop(db, actor, sid, current.data):
        db.rollback()
        return None
    job_id = _job_id(db, sid, cid, ordinal)
    if job_id:
        db.rollback()
        return job_id
    job = tracks.enqueue(
        db,
        actor,
        sid,
        UUID(current.data["track_id"]),
        cmd.idempotency_key,
        campaign={"id": str(cid), "round": ordinal},
    )
    return job.id


def health_rows(state, origins, hits, job, real=(), query_complete=False, at=None):
    """A completed zero-result observation must be provable for this source and round."""
    last = utc(job.updated_at).isoformat() if getattr(job, "updated_at", None) else None
    lease = getattr(job, "lease_expires_at", None)
    expired = bool(lease and utc(lease) <= (at or now()) and job.status not in TERMINAL)
    visited = {r["source_id"] for r in real}
    rows = []
    for sid in state["source_revisions"]:
        entry = origins.get(sid, {})
        waiting = entry.get("list", 0) + entry.get("detail", 0)
        if expired:
            status = "stalled"
        elif entry.get("failures", 0) >= 2:
            status = "source_failure"
        elif waiting:
            status = "backlog"
        elif job.status not in TERMINAL:
            status = "running"
        elif entry.get("clear") and sid in visited and query_complete and job.status == "succeeded":
            status = "matched" if any(x["source_id"] == sid for x in hits) else "no_match"
        else:
            status = "incomplete"
        rows.append(
            {
                "source_id": sid,
                "run_id": str(job.id),
                "state": status,
                "heartbeat_at": last if job.status not in TERMINAL else entry.get("heartbeat_at"),
                "last_progress_at": entry.get("last_progress_at"),
                "last_success_at": entry.get("last_success_at"),
                "oldest_pending_at": entry.get("oldest_pending_at"),
                "pending": waiting,
                "responsible": "operator"
                if status in ("stalled", "source_failure", "incomplete")
                else "sales"
                if status in ("matched", "no_match")
                else "collector",
            }
        )
    return rows


def _run_summary(state, job):
    out = (job.output_payload or {}).get(tracks.STAGE, {})
    pool = out.get("review_pool", [])
    captured_refs = {(ref["source_id"], ref["signal_id"], ref["revision_id"]) for ref in pool}
    previous_keys = {hit["key"] for r in state["rounds"] for hit in r["hits"]}
    hits = {}
    for item in out.get("candidates", []):
        identity = (
            item.get("source_id"),
            item.get("signal_id"),
            item.get("revision_id"),
        )
        if identity not in captured_refs:
            # Do not credit a cached sibling batch as a fresh observation.
            continue
        package = item.get("package_id")
        key = digest([item["signal_id"], package])
        hits[key] = {k: item[k] for k in ("source_id", "signal_id", "revision_id")} | {
            "key": key,
            "package_id": package,
            "repeated": key in previous_keys,
        }
    new = sum(not hit["repeated"] for hit in hits.values())
    hits = list(hits.values())
    previous = state["rounds"][-1] if state["rounds"] else {}
    # Keep pending ages by hash only, never persist URLs to diagnostics.
    latest = {k: dict(v) for k, v in previous.get("origins", {}).items()}
    at = utc(getattr(job, "updated_at", None) or now()).isoformat()
    real = []
    for receipt in out.get("sources", []):
        if receipt["status"] not in ("succeeded", "partial", "failed"):
            continue
        if receipt.get("coverage_reason") == "source_throttled":
            continue
        real.append(receipt)
        if receipt["status"] in ("succeeded", "partial"):
            pending = {tuple(p) for p in (receipt.get("cursor") or {}).get("pending", [])}
            prior = latest.get(receipt["source_id"], {})
            waiting = {digest(list(p)): prior.get("waiting", {}).get(digest(list(p)), at) for p in pending}
            fingerprint = digest(sorted(pending)) if pending else None
            progress = (
                at if (not pending or prior.get("cursor") != fingerprint) else prior.get("last_progress_at")
            )
            latest[receipt["source_id"]] = {
                "failures": 0,
                "waiting": waiting,
                "oldest_pending_at": min(waiting.values(), default=None),
                "heartbeat_at": at,
                "last_progress_at": progress,
                "last_success_at": at if receipt["status"] == "succeeded" else prior.get("last_success_at"),
                "list": sum(kind != "detail" for _, kind in pending),
                "detail": sum(kind == "detail" for _, kind in pending),
                "cursor": digest(sorted(pending)) if pending else None,
                "clear": receipt["status"] == "succeeded" and not receipt.get("cursor"),
            }
        else:
            prior = latest.get(receipt["source_id"], {})
            latest[receipt["source_id"]] = {
                "list": 0,
                "detail": 0,
                "cursor": None,
                **prior,
                "heartbeat_at": at,
                "clear": False,
                "failures": prior.get("failures", 0) + 1,
            }
    pending_list = sum(v["list"] for v in latest.values())
    pending_detail = sum(v["detail"] for v in latest.values())
    failed = job.status != "succeeded" or any(r["status"] == "failed" for r in real)
    failure_streak = (
        previous.get("failure_streak", 0) + 1
        if failed
        else (0 if real else previous.get("failure_streak", 0))
    )
    previous_origins = previous.get("origins", {})
    fresh = {r["source_id"] for r in real if r["status"] in ("succeeded", "partial")}
    stalled = (
        bool(fresh)
        and not new
        and all(
            latest[i]["cursor"] and latest[i]["cursor"] == previous_origins.get(i, {}).get("cursor")
            for i in fresh
        )
    )
    prior_refs = {(v["signal_id"], v["revision_id"]) for r in state["rounds"] for v in r["pool"]}
    newly_seen = any((v["signal_id"], v["revision_id"]) not in prior_refs for v in pool)
    stalls = (
        previous.get("stalls", 0) + 1
        if stalled and not newly_seen
        else (0 if fresh else previous.get("stalls", 0))
    )
    clear = (
        bool(real)
        and all(i in latest and latest[i]["clear"] for i in state["source_revisions"])
        and not out.get("skipped_domains")
        and all(q.get("status") in ("ok", "no_results") for q in out.get("queries", []))
        and not failed
    )
    return {
        "ordinal": state["pending"],
        "job_id": str(job.id),
        "status": job.status,
        "hits": hits,
        "pool": pool,
        "pending_list": pending_list,
        "pending_detail": pending_detail,
        "known_sources": sum(
            bool(row.get("last_progress_at") or "failures" not in row) for row in latest.values()
        ),
        "source_count": len(state["source_revisions"]),
        "origins": latest,
        "health": health_rows(
            state,
            latest,
            hits,
            job,
            real,
            not out.get("skipped_domains")
            and all(q.get("status") in ("ok", "no_results") for q in out.get("queries", [])),
        ),
        "new_count": new,
        "repeat_count": len(hits) - new,
        "failure_streak": failure_streak,
        "stalls": stalls,
        "clear": clear,
    }


def execute_round(factory, actor, sid, cid, job_id):
    with factory() as db:
        job = db.get(CommercialRun, job_id)
        if (
            not job
            or job.space_id != sid
            or job.workflow_key != tracks.FLOW
            or job.input_payload.get("campaign", {}).get("id") != str(cid)
        ):
            return
        terminal = job.status in TERMINAL
    if not terminal:
        tracks.execute(factory, job_id)
    with factory() as db:
        require_role(db, sid, actor, "editor")
        writable(db, sid)
        rec, ver = records.lookup(db, actor, sid, KIND, cid)
        job = db.get(CommercialRun, job_id)
        if not job or job.status not in TERMINAL or job.space_id != sid:
            return
        state = ver.data
        if job.input_payload.get("campaign") != {
            "id": str(cid),
            "round": state["pending"],
        }:
            return
        reason = _stop(db, actor, sid, state)
        summary = _run_summary(state, job)
        if reason is None:
            if job.status == "reconcile_required":
                reason = "reconcile_required"
            elif summary["failure_streak"] >= 2:
                reason = "failures"
            elif summary["stalls"] >= 2:
                reason = "stalled"
            elif summary["clear"]:
                reason = "drained"
            elif len(state["rounds"]) + 1 >= state["max_rounds"]:
                reason = "round_limit"
        status = (
            ("completed" if reason in {"drained", "round_limit"} else "stopped")
            if reason
            else state["status"]
        )
        cmd = AdvanceCommand(
            expected_revision=rec.revision, idempotency_key="finish:" + str(job_id)
        )
        _write(
            db,
            actor,
            sid,
            rec.object_key,
            cmd,
            rec.revision,
            lambda _id, old: {
                **old,
                "rounds": [*old["rounds"], summary],
                "pending": None,
                "status": status,
                "reason": reason,
            },
        )
        return True


def _item_key(ref):
    return digest([ref["signal_id"], ref["revision_id"]])


def _draw(state, cid):
    pool = {_item_key(ref): ref for row in state["rounds"] for ref in row["pool"]}
    if not pool:
        fail("当前没有可抽查的采集原文")
    matched = {_item_key(hit) for row in state["rounds"] for hit in row["hits"]}
    groups = {
        bucket: sorted(
            (k for k in pool if (k in matched) == bucket),
            key=lambda k: digest([str(cid), k]),
        )
        for bucket in (True, False)
    }
    limit = state["sample_size"]
    chosen = []
    for i in range(limit):
        for bucket in (True, False):
            if len(chosen) < limit and i < len(groups[bucket]):
                key = groups[bucket][i]
                chosen.append({**pool[key], "key": key, "matched": bucket})
    chosen.sort(key=lambda ref: digest([ref["key"], str(cid)]))
    return {
        "drawn_at": now().isoformat(),
        "through_round": len(state["rounds"]),
        "eligible": len(pool),
        "items": chosen,
    }


def _evidence(db, actor, sid, ref):
    url = readable_revision(db, actor, sid, ref["signal_id"], ref["revision_id"])
    payload = db.scalar(
        select(IntelligenceSignalRevision.payload).where(
            IntelligenceSignalRevision.signal_id == UUID(ref["signal_id"]),
            IntelligenceSignalRevision.revision_id == UUID(ref["revision_id"]),
        )
    )
    return {
        "title": payload["title"],
        "url": url,
        "signal_id": ref["signal_id"],
        "revision_id": ref["revision_id"],
    }


def _quality(db, actor, sid, state):
    sample = state["sample"]
    if sample is None:
        return None, None
    counts = Counter()
    items = []
    for ref in sample["items"]:
        evidence = _evidence(db, actor, sid, ref)
        # The pinned revision and URL were authorized above. Only load the first
        # few normalized spans needed by a reviewer, never the full raw asset.
        spans = db.scalars(
            select(CollectorSourceSpan.text)
            .where(CollectorSourceSpan.revision_id == UUID(ref["revision_id"]))
            .order_by(CollectorSourceSpan.char_start)
            .limit(12)
        )
        evidence["excerpt"] = " ".join(spans)[:700]
        votes = state["votes"].get(ref["key"], {})
        mine = votes.get(str(actor.user_id))
        decisions = set(votes.values())
        if len(votes) < 2:
            status = "open"
        elif "uncertain" in decisions:
            status = "uncertain"
        elif len(decisions) > 1:
            status = "disagreement"
        else:
            status = next(iter(decisions))
        counts[status] += 1
        reviewed = len(votes) == 2
        if status in {"relevant", "irrelevant"}:
            bucket = "matched" if ref["matched"] else "outside"
            counts[bucket] += 1
            counts[bucket + "_relevant"] += status == "relevant"
        items.append(
            {
                **evidence,
                "key": ref["key"],
                "status": status,
                "mine": mine,
                "ballots": len(votes),
                **({"matched": ref["matched"]} if reviewed else {}),
            }
        )

    def rate(bucket):
        n, d = counts[bucket + "_relevant"], counts[bucket]
        return {"numerator": n, "denominator": d, "ratio": n / d if d else None}

    quality = {
        "open": counts["open"],
        "disagreement": counts["disagreement"],
        "uncertain": counts["uncertain"],
        "precision": rate("matched"),
        "missed_relevant": rate("outside"),
    }
    return {
        "items": items,
        "drawn_at": sample["drawn_at"],
        "through_round": sample["through_round"],
        "eligible": sample["eligible"],
    }, quality


def detail(db, actor, sid, cid):
    record, ver = records.lookup(db, actor, sid, KIND, cid)
    state = ver.data
    view = _scope_view(db, actor, sid, cid, record.revision, state)
    if view["status"] == "restricted":
        return {**view, "rounds": [], "sample": None, "quality": None}

    def round_view(r):
        return {
            k: r[k]
            for k in (
                "ordinal",
                "job_id",
                "status",
                "new_count",
                "repeat_count",
                "pending_list",
                "pending_detail",
                "known_sources",
                "source_count",
                "failure_streak",
                "stalls",
            )
        } | {
            "hits": [
                _evidence(db, actor, sid, hit)
                | {"package_id": hit.get("package_id"), "repeated": hit.get("repeated")}
                for hit in r["hits"]
            ]
        }

    health = state["rounds"][-1].get("health",[]) if state["rounds"] else []
    if state.get("pending"):
        identifier=_job_id(db,sid,cid,state["pending"])
        pending=db.get(CommercialRun,identifier,populate_existing=True) if identifier else None
        origins=state["rounds"][-1]["origins"] if state["rounds"] else {}
        health=health_rows(state,origins,[],pending) if pending else []
    source_rows=_sources(db,actor,sid,state)
    if source_rows is None:
        return {"id":str(cid),"status":"restricted","reason":"source_changed","rounds":[],"sample":None,"quality":None}
    health=[{**row,"source_name":source_rows[row["source_id"]].name}
        for row in health if row["source_id"] in source_rows]
    sample, quality = _quality(db, actor, sid, state)
    _, frozen = records.lookup(
        db,
        actor,
        sid,
        tracks.KIND,
        UUID(state["track_id"]),
        version=state["track_revision"],
    )
    scope = {
        key: frozen.data.get(key, [])
        for key in (
            "terms",
            "aliases",
            "regions",
            "stages",
            "exclude_terms",
            "title_exclusions",
        )
    }
    return {
        **view,
        "scope": scope,
        "rounds": [round_view(r) for r in state["rounds"]],
        "health":health,
        "sample": sample,
        "quality": quality,
    }


def action(db, actor, sid, cid, cmd):
    role = "reviewer" if cmd.action == "vote" else "editor"
    require_role(db, sid, actor, role)
    writable(db, sid)
    rec, ver = records.lookup(db, actor, sid, KIND, cid)
    if _sources(db, actor, sid, ver.data) is None:
        fail("来源范围已变更")
    if cmd.action != "vote" and (cmd.sample_key or cmd.verdict):
        fail("表决参数仅用于独立复核")

    def build(_, old):
        if cmd.action == "pause" and old["status"] == "active":
            return {**old, "status": "paused"}
        if cmd.action == "resume" and old["status"] == "paused":
            stop = _stop(db, actor, sid, old)
            pending = old["pending"]
            if stop and pending and not _job_id(db, sid, cid, pending):
                pending = None
            return {
                **old,
                "status": "stopped" if stop else "active",
                "reason": stop,
                "pending": pending,
            }
        if (
            cmd.action == "sample"
            and old["sample"] is None
            and old["status"] != "active"
            and not old["pending"]
        ):
            return {**old, "sample": _draw(old, cid)}
        if cmd.action == "vote" and old["sample"] and cmd.sample_key and cmd.verdict:
            ref = next(
                (r for r in old["sample"]["items"] if r["key"] == cmd.sample_key), None
            )
            if ref is None:
                raise HTTPException(404, "该样本不属于此轮抽查")
            _evidence(db, actor, sid, ref)
            ballots = old["votes"].get(ref["key"], {})
            identity = str(actor.user_id)
            if identity in ballots or len(ballots) >= 2:
                fail("该原文已完成本人或双人复核")
            return {
                **old,
                "votes": {
                    **old["votes"],
                    ref["key"]: {**ballots, identity: cmd.verdict},
                },
            }
        fail("当前采集状态不能执行此操作")

    _write(db, actor, sid, rec.object_key, cmd, cmd.expected_revision, build, role)
    return detail(db, actor, sid, cid)


def tick(factory, actor, sid):
    with factory() as db:
        require_role(db, sid, actor, "editor")
        cycles = [
            (UUID(r["id"]), r["revision"])
            for r in records.documents(db, actor, sid, KIND)
            if r["data"]["status"] == "active" or r["data"]["pending"]
        ]
    processed, skipped = [], []
    for cid, rev in cycles:
        try:
            with factory() as db:
                job = advance(
                    db,
                    actor,
                    sid,
                    cid,
                    AdvanceCommand(
                        expected_revision=rev, idempotency_key=f"worker:{rev}"
                    ),
                )
            if job and execute_round(factory, actor, sid, cid, job):
                processed.append(str(job))
        except (HTTPException, RuntimeFailure):
            skipped.append(str(cid))
    return {"processed": processed, "skipped": skipped}


def main():
    parser = argparse.ArgumentParser(
        description="推进有界连续采集；每次轮询每个计划最多一轮"
    )
    parser.add_argument("--space-id", type=UUID, required=True)
    parser.add_argument("--actor-id", type=UUID, required=True)
    cadence = parser.add_mutually_exclusive_group()
    cadence.add_argument("--once", action="store_true")
    cadence.add_argument("--interval", type=int, default=0)
    args = parser.parse_args()
    if args.interval and args.interval < 30:
        parser.error("间隔至少为 30 秒")
    from app.db.session import SessionLocal

    while True:
        print(
            json.dumps(tick(SessionLocal, Principal(args.actor_id), args.space_id)),
            flush=True,
        )
        if not args.interval:
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
