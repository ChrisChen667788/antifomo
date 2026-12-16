"""Coverage comparisons and explicitly sampled tuning trials for a team's own subscriptions."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from hmac import compare_digest
from math import ceil
from statistics import median
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_intelligence import IntelligenceSignal, SourceRegistration
from app.models.commercial_runtime import CommercialRun
from app.services import commercial_intelligence as intel
from app.services import commercial_track_subscriptions as tracks
from app.services import commercial_track_reasons as reasons
from app.services import commercial_work_record as records
from app.services.commercial_r7_radar import writable
from app.services.commercial_runtime import digest
from app.services.commercial_identity import require_role
from app.services.commercial_track_candidates import classify_candidates

WINDOW_CAP = 100
SAMPLE_CAP = 80


def configuration(db, actor, sid, tid):
    record, state = records.lookup(db, actor, sid, tracks.KIND, tid)
    sources = {}
    for source_id in state.data["source_ids"]:
        try:
            sources[source_id] = tracks._source(db, actor, sid, source_id, active=False)
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
    return record, state.data, sources


def list_tracks(db, actor, sid):
    return [
        {"id": item["id"], "name": item["data"]["name"], "revision": item["revision"]}
        for item in tracks.list_tracks(db, actor, sid)
    ]


def window(db, actor, sid, tid, start, end):
    jobs = db.scalars(
        tracks.run_query(sid, tid)
        .where(CommercialRun.created_at >= start, CommercialRun.created_at < end)
        .order_by(CommercialRun.created_at.desc(), CommercialRun.id.desc())
        .limit(WINDOW_CAP + 1)
    ).all()
    rows = [tracks.run_view(db, actor, job, live=False) for job in jobs[:WINDOW_CAP]]
    return (
        [r for r in rows if r["frozen_config_status"] == "available"],
        {
            "start": start,
            "end": end,
            "examined": len(rows),
            "truncated": len(jobs) > WINDOW_CAP,
            "restricted": sum(r["frozen_config_status"] != "available" for r in rows),
        },
    )


def backlog(receipt):
    pending = (receipt.get("cursor") or {}).get("pending", [])
    seen = set()
    counts = Counter()
    for url, kind in pending:
        if url not in seen:
            counts[kind] += 1
            seen.add(url)
    return {
        "details": counts["detail"],
        "lists": len(seen) - counts["detail"],
        "total": len(seen),
    }


def source_summary(runs, source_id):
    samples = [s for r in runs for s in r["sources"] if s.get("source_id") == source_id]
    observed = [s for s in samples if s["status"] in ("succeeded", "partial")]
    docs = sum(s.get("documents", 0) for s in observed)
    hits = {
        c["candidate_key"]
        for r in runs
        for c in r["candidates"]
        if c.get("source_id") == source_id
    }
    queue = backlog(observed[0]) if observed else None
    cleared = sum(s["status"] == "succeeded" and not s.get("cursor") for s in samples)
    failures = 0
    for sample in samples:
        if sample["status"] == "skipped":
            continue
        if sample["status"] != "failed":
            break
        failures += 1
    statuses = [s["status"] for s in samples if s["status"] != "skipped"]
    if failures:
        incident = "repeating" if failures > 1 else "failed"
    elif len(statuses) > 1 and statuses[:2] == ["succeeded", "failed"]:
        incident = "recovered"
    elif samples:
        incident = samples[0]["status"]
    else:
        incident = "unobserved"
    sizes = [s["documents"] for s in observed if s.get("documents", 0) > 0]
    pace = median(sizes) if sizes else None
    estimate = ceil(queue["details"] / pace) if queue and pace else None
    return {
        "attempts": len(samples),
        "documents": docs,
        "distinct_candidates": len(hits),
        "captured": sum(s.get("captured", 0) for s in observed),
        "successful_scans": cleared,
        "pending": queue,
        "queue_observed_at": observed[0].get("observed_at") if observed else None,
        "failure_streak": failures,
        "incident": incident,
        "last_error": samples[0].get("error_code") if samples else None,
        "median_documents": pace,
        "detail_cycles": estimate,
    }


def run_diagnosis(run):
    if run["status"] != "succeeded":
        return "unfinished"
    if run.get("coverage") != "covered":
        return "partial_with_matches" if run["candidates"] else "incomplete_zero"
    return "matches" if run["candidates"] else "observed_zero"


def index_summary(runs, domains):
    rows = []
    for domain in domains:
        eligible = [
            r for r in runs if domain in r["frozen_config"].get("index_domains", ())
        ]
        queries = [
            q for r in eligible for q in r["queries"] if q.get("domain") == domain
        ]
        rows.append(
            {
                "domain": domain,
                "eligible_runs": len(eligible),
                "queries": len(queries),
                "empty": sum(q.get("status") == "no_results" for q in queries),
                "failed": sum(
                    q.get("status") not in ("ok", "no_results") for q in queries
                ),
                "skipped_runs": sum(
                    domain in r.get("skipped_domains", []) for r in eligible
                ),
            }
        )
    return rows


def report(db, actor, sid, tid, days):
    from app.services.commercial_track_resume import preview

    record, cfg, sources = configuration(db, actor, sid, tid)
    now = datetime.now(UTC)
    boundary = now - timedelta(days=days)
    current, current_window = window(db, actor, sid, tid, boundary, now)
    previous, previous_window = window(
        db, actor, sid, tid, boundary - timedelta(days=days), boundary
    )
    rows = []
    for source_id, source in sources.items():
        cur, old = (source_summary(group, source_id) for group in (current, previous))
        new_queue, old_queue = cur["pending"], old["pending"]
        due = tracks._utc_timestamp(source.next_due_at)
        rows.append(
            {
                "id": source_id,
                "name": source.name,
                "current": cur,
                "previous": old,
                "backlog_delta": new_queue["total"] - old_queue["total"]
                if new_queue and old_queue
                else None,
                "next_allowed_at": due,
                "eligible": source.status == "active" and (due is None or due <= now),
                "source_active": source.status == "active",
            }
        )

    def order(row):
        work = (row["current"]["pending"] or {}).get("total", 0)
        # Backlogged, eligible origins come first. Future windows respect the registry cadence.
        bucket = (
            3
            if not row["source_active"]
            else 2
            if not work
            else 0
            if row["eligible"]
            else 1
        )
        return (
            bucket,
            now if row["eligible"] else row["next_allowed_at"] or now,
            -work,
            row["name"],
        )

    rows.sort(key=order)

    def summary(group, interval, key):
        return {
            **interval,
            "visible_runs": len(group),
            "diagnoses": dict(Counter(map(run_diagnosis, group))),
            "reached_sources": sum(r[key]["documents"] > 0 for r in rows),
            "configured_readable_sources": len(rows),
            "documents": sum(r[key]["documents"] for r in rows),
        }

    resumable = [
        r
        for r in rows
        if r["eligible"] and (r["current"]["pending"] or {}).get("total", 0)
    ]
    resume_key = None
    if (
        resumable
        and cfg["enabled"]
        and len(sources) == len(cfg["source_ids"])
        and all(r["source_active"] for r in rows)
        and not any(r["status"] in {"queued", "running"} for r in current)
    ):
        resume_key = digest(
            [
                str(tid),
                record.revision,
                current[0]["id"],
                [(r["id"], r["current"]["queue_observed_at"]) for r in resumable],
            ]
        )
    from app.services.commercial_rule_trial import manifests
    return {
        "manifests": manifests(db, actor, sid, sources),
        "name": cfg["name"],
        "revision": record.revision,
        "resume_key": resume_key,
        "resume": preview(db, actor, sid, tid, record, cfg, sources),
        "track_enabled": cfg["enabled"],
        "current": summary(current, current_window, "current"),
        "previous": summary(previous, previous_window, "previous"),
        "sources": rows,
        "domains": index_summary(current, cfg["index_domains"]),
        "rules": {f: cfg[f] for f in ("aliases", "exclude_terms", "regions", "title_exclusions", *reasons.RULE_FIELDS) if f in cfg},
        "terms": cfg["terms"],
        "can_trial": len(sources) == len(cfg["source_ids"]) and bool(sources),
        "revision_runs": [
            {
                "id": r["id"],
                "status": r["status"],
                "diagnosis": run_diagnosis(r),
                "candidates": len(r["candidates"]),
                "created_at": r["created_at"],
            }
            for r in current
            if r["track_revision"] == record.revision
        ],
    }


def decision(signal, cfg, at):
    if any(cfg.get(field) for field in reasons.RULE_FIELDS):
        results = reasons.classify([reasons.signal_hit(signal)], cfg, 0, at)
        keep = [row for row in results if not row.get("excluded")]
        if not keep:
            return {"reason": "excluded" if results else "no_terms", "accepted": False}
        hit = keep[0]
        return {"reason":"matched", "accepted":True, "terms":hit["matched_terms"], "stage":hit["stage"],
                "quote":hit["evidence"]["quote"], "lot":hit["package_id"], "deadline":hit["deadline"]}

    body = "\n".join(s["text"] for s in signal["spans"])
    title = signal["title"]
    hit = {
        "title": title,
        "source_title": title,
        "source_text": body,
        "url": signal["url"],
        "verified_detail": True,
    }
    blocked = tracks.scope_filter(hit, cfg)
    if blocked:
        return {**blocked, "accepted": False}
    candidates = classify_candidates(
        [hit], terms=cfg["terms"] + cfg["aliases"], as_of=at
    )
    if not candidates:
        return {"reason": "no_terms", "accepted": False}
    item = candidates[0]
    if cfg["stages"] and item["stage"] not in cfg["stages"]:
        return {"reason": "stage", "word": item["stage"], "accepted": False}
    return {
        "reason": "matched",
        "accepted": True,
        "terms": item["matched_terms"],
        "stage": item["stage"],
        "quote": item["evidence"]["quote"],
        "lot": item["package_id"],
        "deadline": item["deadline"],
    }


def validated_rules(cfg, rules):
    try:
        trial = tracks.Definition.model_validate(
            {**cfg, **rules.model_dump(), "idempotency_key": "preview"}
        )
    except ValueError as exc:
        raise HTTPException(
            422, "赛道主题与别名合计最多 24 项，且必须为普通检索词"
        ) from exc
    data = trial.model_dump(mode="json", exclude={"idempotency_key"})
    for field in reasons.RULE_FIELDS:
        if not data.get(field):
            data.pop(field, None)
    if not data.get("title_exclusions"):
        data.pop("title_exclusions", None)
    return data


def sample(db, actor, sid, sources, cfg, revised, at):
    query = (
        select(IntelligenceSignal.id)
        .where(
            IntelligenceSignal.space_id == sid,
            IntelligenceSignal.source_id.in_([s.id for s in sources.values()]),
        )
        .order_by(IntelligenceSignal.created_at.desc(), IntelligenceSignal.id)
    )
    cases = []
    for sig_id in db.scalars(query.execution_options(yield_per=64)):
        try:
            doc = intel.get_signal(db, actor, sig_id)
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
            continue
        if len(cases) == SAMPLE_CAP:
            return cases, True
        before, after = (decision(doc, c, at) for c in (cfg, revised))
        change = {
            (True, False): "lost",
            (False, True): "added",
            (True, True): "retained",
            (False, False): "outside",
        }
        cases.append(
            {
                "id": doc["id"],
                "revision_id": doc["revision_id"],
                "url": doc["url"],
                "title": doc["title"],
                "source": sources[doc["source_id"]].name,
                "change": change[(before["accepted"], after["accepted"])],
                "before": before,
                "after": after,
            }
        )
    return cases, False


def trial(db, actor, sid, tid, rules, at):
    record, cfg, sources = configuration(db, actor, sid, tid)
    if not sources or len(sources) != len(cfg["source_ids"]):
        raise HTTPException(409, "当前订阅缺少可完整复核的登记来源")
    return evaluate(db, actor, sid, tid, record.revision, cfg, sources, rules, at)


def evaluate(db, actor, sid, tid, revision, cfg, sources, rules, at):
    proposed = validated_rules(cfg, rules)
    cases, more = sample(db, actor, sid, sources, cfg, proposed, at)
    stamp = digest(
        [
            str(actor.user_id),
            str(sid),
            str(tid),
            revision,
            at,
            proposed,
            more,
            sorted((k, v.revision) for k, v in sources.items()),
            [(c["id"], c["revision_id"], c["before"], c["after"]) for c in cases],
        ]
    )
    return {
        "revision": revision,
        "as_of": at,
        "token": stamp,
        "sample_size": len(cases),
        "truncated": more,
        "changed_rules": cfg != proposed,
        "counts": dict(Counter(c["change"] for c in cases)),
        "cases": cases,
    }


def adopt(db, actor, sid, tid, cmd):
    require_role(db, sid, actor, "editor")
    writable(db, sid)
    record, state = records.lookup(db, actor, sid, tracks.KIND, tid)
    cfg = state.data
    # The space lock serializes ingestion, and source row locks prevent a simultaneous grant edit.
    db.scalars(
        select(SourceRegistration.id)
        .where(
            SourceRegistration.space_id == sid,
            SourceRegistration.id.in_(
                [UUID(source_id) for source_id in cfg["source_ids"]]
            ),
        )
        .order_by(SourceRegistration.id)
        .with_for_update()
    ).all()
    _, _, sources = configuration(db, actor, sid, tid)
    from app.services.commercial_rule_trial import manifests
    if manifests(db, actor, sid, sources):
        raise HTTPException(409, "本赛道已登记目录，请经双人复核发布")
    if len(sources) != len(cfg["source_ids"]):
        raise HTTPException(409, "订阅来源授权已变更")

    def build(_id, previous):
        now = datetime.now(UTC)
        if not cmd.as_of.tzinfo or not timedelta() <= now - cmd.as_of <= timedelta(
            minutes=30
        ):
            raise HTTPException(409, "试算结果过期，请重新试算")
        if previous["enabled"]:
            for source_id in sources:
                tracks._source(db, actor, sid, source_id)
        check = evaluate(
            db,
            actor,
            sid,
            tid,
            cmd.expected_revision,
            previous,
            sources,
            cmd.rules,
            cmd.as_of.isoformat(),
        )
        if not check["changed_rules"] or not check["sample_size"]:
            raise HTTPException(409, "请先在有原文样本的订阅中调整词表")
        if not compare_digest(check["token"], cmd.token):
            raise HTTPException(409, "原文、条件或授权已变化，请重新试算")
        return validated_rules(previous, cmd.rules)

    result = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=tracks.KIND,
        object_key=record.object_key,
        expected=cmd.expected_revision,
        command=cmd,
        role="editor",
        create_data=build,
    )
    return {
        "revision": result["revision"],
        "track_id": str(tid),
        "rules": {
            k: result["data"][k] for k in ("aliases", "exclude_terms", "regions", "title_exclusions") if k in result["data"]
        },
    }
