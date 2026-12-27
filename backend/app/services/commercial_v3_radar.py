"""Read only visible procurement revisions. Store decisions against exact, rechecked evidence."""

from collections import defaultdict
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, select

from app.models.collector_evidence_entities import CollectorSourceSpan as Span
from app.models.commercial_intelligence import (
    IntelligenceSignal as Signal,
)
from app.models.commercial_intelligence import (
    IntelligenceSignalRevision as Revision,
)
from app.models.commercial_intelligence import (
    SourceRegistration,
)
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import (
    commercial_intelligence as intel,
)
from app.services import (
    commercial_v3_radar_fields as facts,
)
from app.services import (
    commercial_work_record as records,
)
from app.services.commercial_identity import require_role
from app.services.commercial_r10_packages import key
from app.services.commercial_runtime import digest

PAGE = 6
BUDGET = 40
MAX_INDEX = 12000
KIND = "v3_procurement_review"


class Preparation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    registration_deadline: int = Field(ge=1, le=720)
    clarification_deadline: int = Field(ge=1, le=720)
    deadline: int = Field(ge=1, le=720)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal[
        "confirm",
        "reject",
        "unlink",
        "receipt",
        "remove",
        "prepare",
        "positive",
        "negative",
        "unknown",
    ]
    ref: str = Field(pattern=r"^[0-9a-f]{64}$")
    basis: str = Field(pattern=r"^[0-9a-f]{64}$")
    revision: int = Field(ge=0)
    lot: str = Field(default="", max_length=100)
    evidence: UUID | None = None
    preparation: Preparation | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    idempotency_key: str = Field(min_length=1, max_length=120)


def _utc(at):
    return intel._utc(at).astimezone(UTC)


def _revision_index(db, actor, sid, at=None):
    require_role(db, sid, actor)
    allowed = {
        s.id: s
        for s in db.scalars(
            select(SourceRegistration)
            .where(
                SourceRegistration.space_id == sid,
                SourceRegistration.access_revoked.is_(False),
            )
            .execution_options(populate_existing=True)
        )
        if s.config["audience"] == "space" or s.owner_id == actor.user_id
    }
    if not allowed:
        return {}
    p = Revision.payload
    stmt = (
        select(
            Signal.id,
            Signal.source_id,
            Signal.created_at.label("discovered"),
            Revision.revision_id,
            Revision.created_at.label("observed"),
            p["url"].as_string().label("url"),
            p["title"].as_string().label("title"),
            p["project_snapshot"]["number"].as_string().label("number"),
            p["entity_snapshot"]["identifier_value"].as_string().label("identifier"),
            p["entity_snapshot"]["name"].as_string().label("buyer"),
            p["notice_kind"].as_string().label("stage"),
        )
        .join(Revision, Revision.signal_id == Signal.id)
        .where(
            Signal.space_id == sid,
            Signal.kind == "procurement",
            Signal.source_id.in_(allowed),
        )
    )
    if at is not None:
        latest = (
            select(Revision.signal_id, func.max(Revision.version).label("version"))
            .join(Signal, Signal.id == Revision.signal_id)
            .where(
                Signal.space_id == sid,
                Signal.kind == "procurement",
                Revision.created_at <= at,
                Signal.created_at <= at,
            )
            .group_by(Revision.signal_id)
            .subquery()
        )
        stmt = stmt.join(
            latest,
            and_(latest.c.signal_id == Signal.id, latest.c.version == Revision.version),
        )
    else:
        stmt = stmt.where(Revision.revision_id == Signal.current_revision_id)
    grouped = defaultdict(list)
    for i, row in enumerate(
        db.execute(
            stmt.order_by(Revision.created_at.desc(), Signal.id).limit(MAX_INDEX + 1)
        )
    ):
        if i >= MAX_INDEX:
            raise HTTPException(409, "索引超出本次可安全核对范围，暂停生成排期")
        try:
            intel.require_revision_url(allowed[row.source_id], row.url)
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
            continue
        number, buyer = key(row.number), key(row.buyer)
        identity = (
            [number, buyer, key(row.identifier)] if number and buyer else [str(row.id)]
        )
        grouped[digest([str(sid), identity])].append(row)
    return grouped


def _events(db, rows):
    if len(rows) > BUDGET:
        return None
    ids = [r.revision_id for r in rows]
    size = db.execute(
        select(func.count(), func.sum(func.length(Span.text))).where(
            Span.revision_id.in_(ids)
        )
    ).one()
    if size[0] > 1800 or (size[1] or 0) > 160000:
        return None
    spans = defaultdict(list)
    for span in db.scalars(
        select(Span)
        .where(Span.revision_id.in_(ids))
        .order_by(Span.revision_id, Span.char_start, Span.id)
    ):
        spans[span.revision_id].append({"id": str(span.id), "text": span.text})
    revisions = {
        (r.signal_id, r.revision_id): r.payload
        for r in db.scalars(
            select(Revision).where(
                Revision.revision_id.in_(ids),
                Revision.signal_id.in_([r.id for r in rows]),
            )
        )
    }
    result = []
    for r in rows:
        p = revisions[(r.id, r.revision_id)]
        if not spans[r.revision_id]:
            return None
        result.append(
            facts.event(
                dict(
                    **p,
                    kind="procurement",
                    id=str(r.id),
                    revision_id=str(r.revision_id),
                    project=p.get("project_snapshot"),
                    discovered=_utc(r.discovered).isoformat(),
                    observed=_utc(r.observed).isoformat(),
                    spans=spans[r.revision_id],
                )
            )
        )
    return sorted(
        result,
        key=lambda x: (
            x["at"] or datetime.max.replace(tzinfo=UTC),
            x["observed"],
            x["signal_id"],
        ),
    )


def _state(db, sid, refs, at=None):
    revisions = WorkRecordRevision
    stmt = (
        select(WorkRecord.object_key, revisions)
        .join(revisions, revisions.record_id == WorkRecord.id)
        .where(
            WorkRecord.space_id == sid,
            WorkRecord.kind == KIND,
            WorkRecord.opportunity_id.is_(None),
            WorkRecord.object_key.in_(refs),
        )
    )
    stmt = (
        stmt.where(revisions.created_at <= at)
        if at
        else stmt.where(WorkRecord.revision == revisions.revision)
    )
    return {ref: r for ref, r in db.execute(stmt.order_by(revisions.revision))}


def _basis(rows):
    return digest(sorted((str(r.id), str(r.revision_id)) for r in rows))


def _link(rows, events, groups):
    anchor = rows[0]
    if not anchor.number or not anchor.buyer:
        return None
    original = [
        item
        for e in events
        if e["stage"] == "invitation"
        for scoped in e["zones"].values()
        for item in scoped
        if item["name"] in {"原项目编号", "原采购编号", "原公告的采购项目编号"}
    ]
    if len({key(i["value"]) for i in original}) != 1 or key(
        original[0]["value"]
    ) == key(anchor.number):
        return None
    for ref, group in groups.items():
        row = group[0]
        if (
            key(row.buyer) == key(anchor.buyer)
            and key(row.number) == key(original[0]["value"])
            and key(row.identifier) == key(anchor.identifier)
            and len(group) <= BUDGET
        ):
            terminal = [r for r in group if r.stage == "termination"]
            if terminal:
                return {
                    "ref": ref,
                    "number": row.number,
                    "signal_id": str(terminal[0].id),
                    "revision_id": str(terminal[0].revision_id),
                    "evidence": original[0],
                    "basis": _basis(group),
                }
    return None


def _view(db, ref, groups, saved, now, team):
    rows = groups[ref]
    anchor = rows[0]
    events = _events(db, rows)
    base = {
        "ref": ref,
        "number": anchor.number,
        "buyer": anchor.buyer,
        "title": anchor.title,
        "count": len(rows),
        "revision": saved.revision if saved else 0,
        "checked": _utc(saved.created_at).isoformat() if saved else None,
    }
    lots = sorted({lot for e in events or [] for lot in e["zones"] if lot}) or [""]
    if not events or len(lots) > 30:
        return dict(
            **base,
            blocked="单个过程超过核读预算或缺少原文，仅此过程暂停排期",
            lots=[],
            events=[],
        )
    link = _link(rows, events, groups)
    basis = digest([_basis(rows), link and link["basis"]])
    stale = bool(saved and saved.data["basis"] != basis)
    previous = saved.data if saved else {}
    data = previous if not stale else {}
    if link:
        link["decision"] = data.get("edge", "pending")
    views = []
    for lot in lots:
        # Do not let an unrelated, explicitly scoped amendment orphan other
        # lots' receipts. Unknown scopes and rebid changes affect every lot.
        lot_basis = digest(
            [
                link and link["basis"],
                sorted(
                    (e["signal_id"], e["revision_id"])
                    for e in facts.applicable(events, lot)
                ),
            ]
        )
        lot_stale = stale and previous.get("lot_bases", {}).get(lot) != lot_basis
        retained = {} if lot_stale else previous
        proofs = facts.current_proofs(events, lot)
        receipt = next(
            (
                p
                for p in proofs
                if p["span_id"] == retained.get("receipts", {}).get(lot)
            ),
            None,
        )
        preparation = retained.get("preparation", {}).get(lot)
        view = facts.adjudicate(events, lot, now, receipt, team, preparation)
        if view["reasons"]:
            proofs, receipt = [], None
        views.append(
            dict(
                **view,
                proofs=proofs,
                receipt=receipt,
                basis=lot_basis,
                stale=lot_stale,
                preparation=preparation,
            )
        )
    return dict(
        **base,
        basis=basis,
        stale=stale,
        link=link,
        label=data.get("label", "unknown"),
        lots=views,
        blocked=None,
        events=[
            {k: v for k, v in e.items() if k not in {"at", "zones", "global_scope"}}
            for e in events
        ],
    )


def read(db, actor, sid, cursor=None, at=None, q="", team="Asia/Shanghai"):
    now = datetime.now(UTC)
    if at is not None:
        if not at.tzinfo or at > now:
            raise HTTPException(422, "回看时点必须包含时区且不得晚于现在")
        at = at.astimezone(UTC)
    groups = _revision_index(db, actor, sid, at)
    refs = [
        ref
        for ref, rows in groups.items()
        if not key(q)
        or any(
            key(q) in key(" ".join((r.number or "", r.buyer or "", r.title)))
            for r in rows
        )
    ]
    pin = digest(
        [
            str(actor.user_id),
            str(sid),
            at.isoformat() if at else None,
            q,
            team,
            [(ref, _basis(groups[ref])) for ref in refs],
        ]
    )

    def token(i):
        return f"{i}." + digest([pin, i])

    offset = 0
    if cursor:
        offset = int(cursor.split(".")[0])
        if offset >= len(refs) or offset % PAGE or cursor != token(offset):
            raise HTTPException(409, "可见采购过程已变化，请从首屏重新核对")
    selected = refs[offset : offset + PAGE]
    state = _state(db, sid, selected, at)
    return {
        "total": len(refs),
        "offset": offset,
        "at": (at or now).isoformat(),
        "historical": at is not None,
        "previous": token(offset - PAGE) if offset else None,
        "next": token(offset + PAGE) if offset + PAGE < len(refs) else None,
        "items": [
            _view(db, ref, groups, state.get(ref), at or now, team) for ref in selected
        ],
    }


def save(db, actor, sid, cmd):
    require_role(db, sid, actor, "reviewer")
    groups = _revision_index(db, actor, sid)
    if cmd.ref not in groups:
        raise HTTPException(404, "关联过程不可见")
    state = _state(db, sid, [cmd.ref]).get(cmd.ref)
    view = _view(db, cmd.ref, groups, state, datetime.now(UTC), "Asia/Shanghai")
    if view["blocked"] or view["basis"] != cmd.basis:
        raise HTTPException(409, "公告或关联依据已变，请重核")

    def commit(_id, old):
        if old.get("basis") != cmd.basis:
            old = {
                "basis": cmd.basis,
                "receipts": {
                    v["lot"]: v["receipt"]["span_id"]
                    for v in view["lots"]
                    if v["receipt"]
                },
                "preparation": {
                    v["lot"]: v["preparation"] for v in view["lots"] if v["preparation"]
                },
                "revisions": [str(r.revision_id) for r in groups[cmd.ref]],
            }
        old["lot_bases"] = {v["lot"]: v["basis"] for v in view["lots"]}
        if (cmd.action == "prepare") != (cmd.preparation is not None):
            raise HTTPException(422, "仅设置准备工时时填写完整的三项时长")
        if cmd.action in {"confirm", "reject", "unlink"}:
            link = view["link"]
            if (
                not link
                or str(cmd.evidence) != link["evidence"]["span_id"]
                or (cmd.action == "unlink" and old.get("edge") != "confirm")
            ):
                raise HTTPException(409, "缺少同买方、原编号或终止依据")
            old.update(
                edge=cmd.action,
                target=link["ref"],
                source_span=str(cmd.evidence),
                target_basis=link["basis"],
            )
        elif cmd.action == "prepare":
            target = next(
                (v for v in view["lots"] if cmd.lot and v["lot"] == cmd.lot), None
            )
            if not target or target["reasons"]:
                raise HTTPException(409, "标包暂停核查，不能设置准备工时")
            old.setdefault("preparation", {})[cmd.lot] = cmd.preparation.model_dump()
        elif cmd.action in {"receipt", "remove"}:
            lot = next(
                (r for r in view["lots"] if r["lot"] == cmd.lot and cmd.lot), None
            )
            if not lot or not any(
                p["span_id"] == str(cmd.evidence) for p in lot["proofs"]
            ):
                raise HTTPException(409, "缺少当前标包的报名凭据")
            if cmd.action == "remove":
                if old["receipts"].get(cmd.lot) != str(cmd.evidence):
                    raise HTTPException(409, "凭据状态已改变")
                old["receipts"].pop(cmd.lot)
            else:
                old["receipts"][cmd.lot] = str(cmd.evidence)
        else:
            old["label"] = cmd.action
        return old

    record = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=KIND,
        object_key=cmd.ref,
        command=cmd,
        expected=cmd.revision,
        create_data=commit,
    )
    return {"revision": record["revision"]}
