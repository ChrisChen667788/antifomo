"""Compare track terms on a fixed authorized set. Never launch a scan or assign a lead."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import select

from app.models.commercial_runtime import CommercialRun
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_track_reasons as reasons
from app.services import commercial_track_subscriptions as tracks
from app.services import commercial_v3_radar as radar
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

KIND = "v3_track_experiment"
Term = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class Trial(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["compare", "trial", "rollback"]
    track_id: UUID
    terms: list[Term] = Field(min_length=1, max_length=24)
    revision: int = Field(ge=1)
    basis: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    idempotency_key: str = Field(min_length=1, max_length=120)


def _event(db, sid, tid, version):
    return db.scalar(
        select(WorkRecordRevision)
        .join(WorkRecord, WorkRecord.id == WorkRecordRevision.record_id)
        .where(
            WorkRecord.space_id == sid,
            WorkRecord.kind == KIND,
            WorkRecord.object_key == f"{tid}:{version}",
        )
    )


def _previous_run(db, sid, tid, source_id):
    return db.scalar(
        select(CommercialRun)
        .where(
            CommercialRun.space_id == sid,
            CommercialRun.workflow_key == "intelligence.source",
            CommercialRun.input_payload["source_id"].as_string() == source_id,
            CommercialRun.input_payload["track_id"].as_string() == str(tid),
            CommercialRun.status == "succeeded",
        )
        .order_by(CommercialRun.created_at.desc(), CommercialRun.id.desc())
        .limit(1)
    )


def restore_boundary(db, sid, tid, source_id):
    """At rollback, ignore the trial's child runs until this source next succeeds."""
    try:
        track = UUID(str(tid))
    except ValueError:
        return None
    revision = db.scalar(
        select(WorkRecord.revision).where(
            WorkRecord.id == track,
            WorkRecord.kind == tracks.KIND,
            WorkRecord.space_id == sid,
        )
    )
    if not revision:
        return None
    row = _event(db, sid, tid, revision)
    if row and row.data["action"] == "rollback" and source_id in row.data["children"]:
        prior = row.data["children"][source_id]
        return (
            CommercialRun.created_at >= datetime.fromisoformat(row.data["at"])
            if not prior
            else (
                (CommercialRun.created_at >= datetime.fromisoformat(row.data["at"]))
                | (CommercialRun.id == UUID(prior))
            )
        )
    return None


def _score(rows, side):
    valid = [r for r in rows if r["label"] == "positive"]
    wrong = [r for r in rows if r["label"] == "negative"]
    correct = sum(1 for r in valid if r[side])
    return {
        "hits": sum(1 for r in rows if r[side]),
        "false_positive": sum(1 for r in wrong if r[side]),
        "missed": len(valid) - correct,
        "recall": correct / len(valid) if valid else None,
        "unlabelled": len(rows) - len(valid) - len(wrong),
    }


def compare(db, actor, sid, cmd, config):
    if not config["source_ids"]:
        raise HTTPException(422, "请选择含授权公告来源的赛道")
    for source_id in config["source_ids"]:
        tracks._source(db, actor, sid, source_id, active=False)
    try:
        candidate = tracks.Definition.model_validate(
            {**config, "terms": cmd.terms, "idempotency_key": cmd.idempotency_key}
        )
    except ValidationError:
        raise HTTPException(422, "候选规则不符合赛道限定") from None
    variant = {**config, "terms": candidate.terms}
    groups = radar._revision_index(db, actor, sid)
    pool = {
        ref: rows
        for ref, rows in groups.items()
        if all(str(r.source_id) in config["source_ids"] for r in rows)
    }
    selected = list(pool)[:60]
    state = radar._state(db, sid, selected)
    rows = []
    count = 0
    now = datetime.now(UTC)
    for ref in selected:
        members = pool[ref]
        if len(members) + count > 180 or len(members) > radar.BUDGET:
            continue
        count += len(members)
        view = radar._view(db, ref, groups, state.get(ref), now, "Asia/Shanghai")
        if view["blocked"]:
            continue
        hits = [
            reasons.signal_hit(tracks.intel.get_signal(db, actor, r.id))
            for r in members
        ]

        def match(policy, hits=hits):
            return any(
                not c.get("excluded") and c.get("matched_terms")
                for c in reasons.classify(hits, policy, cmd.revision, now.isoformat())
            )

        rows.append(
            {
                "ref": ref,
                "basis": view["basis"],
                "label": view["label"],
                "revision": view["revision"],
                "number": view["number"],
                "title": view["title"],
                "current": match(config),
                "candidate": match(variant),
            }
        )
    pin = digest(
        [
            str(actor.user_id),
            str(sid),
            str(cmd.track_id),
            cmd.revision,
            candidate.terms,
            rows,
            len(pool),
        ]
    )
    latest = _event(db, sid, cmd.track_id, cmd.revision)
    return {
        "items": rows,
        "basis": pin,
        "count": len(rows),
        "skipped": len(pool) - len(rows),
        "trial": bool(latest and latest.data["action"] == "trial"),
        "current": _score(rows, "current"),
        "candidate": _score(rows, "candidate"),
        "terms": candidate.terms,
    }


def experiment(db, actor, sid, cmd):
    require_role(db, sid, actor, "editor")
    track, state = records.lookup(db, actor, sid, tracks.KIND, cmd.track_id)
    if cmd.action == "compare":
        if cmd.revision != track.revision:
            raise HTTPException(409, "赛道已经修订，请刷新")
        return compare(db, actor, sid, cmd, state.data)

    def commit(_, old):
        active = db.scalar(
            tracks.run_query(sid, cmd.track_id)
            .where(
                CommercialRun.status.in_(("queued", "running", "reconcile_required"))
            )
            .limit(1)
        )
        if active:
            raise HTTPException(409, "请先等待本赛道正在运行的查询结束")
        for source_id in old["source_ids"]:
            tracks._source(db, actor, sid, source_id, active=old["enabled"])
        previous = _event(db, sid, cmd.track_id, cmd.revision)
        if cmd.action == "trial":
            report = compare(db, actor, sid, cmd, old)
            if (
                report["trial"]
                or not report["count"]
                or report["basis"] != cmd.basis
                or report["terms"] == old["terms"]
            ):
                raise HTTPException(409, "先重新对比当前赛道与不同的候选规则")
            children = {}
            for source in old["source_ids"]:
                run = _previous_run(db, sid, cmd.track_id, source)
                children[source] = str(run.id) if run else None
            sample = [
                {
                    k: r[k]
                    for k in (
                        "ref",
                        "basis",
                        "label",
                        "revision",
                        "current",
                        "candidate",
                    )
                }
                for r in report["items"]
            ]
            data = {**old, "terms": report["terms"]}
        else:
            if not previous or previous.data["action"] != "trial":
                raise HTTPException(409, "当前版本没有可撤销的试用")
            _, prior = records.lookup(
                db, actor, sid, tracks.KIND, cmd.track_id, version=cmd.revision - 1
            )
            data = prior.data
            children = previous.data["children"]
            sample = []
        event = WorkRecord(
            id=uuid4(),
            space_id=sid,
            opportunity_id=None,
            kind=KIND,
            object_key=f"{cmd.track_id}:{cmd.revision + 1}",
            revision=1,
        )
        db.add(event)
        db.flush()
        db.add(
            WorkRecordRevision(
                record_id=event.id,
                revision=1,
                actor_id=actor.user_id,
                request_key=cmd.idempotency_key,
                request_digest=digest(cmd.model_dump(mode="json")),
                data={
                    "action": cmd.action,
                    "children": children,
                    "sample": sample,
                    "at": datetime.now(UTC).isoformat(),
                },
            )
        )
        return data

    result = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=tracks.KIND,
        object_key=track.object_key,
        command=cmd,
        expected=cmd.revision,
        create_data=commit,
        role="editor",
    )
    return {"revision": result["revision"], "terms": result["data"]["terms"]}
