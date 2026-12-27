"""Private radar views, source-bound package actions and independently reviewed project briefs."""

from uuid import UUID, uuid4, uuid5

from fastapi import HTTPException
from sqlalchemy import or_, select

from app.models.collector_evidence_entities import CollectorSourceSpan
from app.models.commercial_intelligence import (
    IntelligenceSignal,
    IntelligenceSignalRevision,
)
from app.services import (
    commercial_intelligence as intel,
    commercial_work_record as records,
)
from app.services.commercial_business import _opportunity
from app.services.commercial_notice_obligations import obligations
from app.services.commercial_r7_radar import bid_options, writable
from app.services.commercial_runtime import digest
from app.services.commercial_identity import require_role

VIEW = "r8_signal_view"
ACTION = "r8_impact_action"
BRIEF = "r8_project_brief"


def search(db, actor, sid, filters, offset, limit, *, group_duplicates=True):
    # Apply text predicates to the current revision before hydrating or grouping matches.
    # list_signals still enforces membership, per-source visibility and current URL scope.
    revision = IntelligenceSignalRevision
    matching = (
        select(IntelligenceSignal.id)
        .join(
            revision,
            (revision.signal_id == IntelligenceSignal.id)
            & (revision.revision_id == IntelligenceSignal.current_revision_id),
        )
        .where(IntelligenceSignal.space_id == sid)
    )
    if filters.buyer:
        matching = matching.where(
            revision.payload["entity_snapshot"]["name"]
            .as_string()
            .icontains(filters.buyer, autoescape=True)
        )
    for term in (filters.region, filters.industry):
        if term:
            body_match = (
                select(CollectorSourceSpan.id)
                .where(
                    CollectorSourceSpan.revision_id == revision.revision_id,
                    CollectorSourceSpan.text.icontains(term, autoescape=True),
                )
                .exists()
            )
            matching = matching.where(
                or_(
                    revision.payload["title"]
                    .as_string()
                    .icontains(term, autoescape=True),
                    body_match,
                )
            )
    items = []
    for row in intel.list_signals(
        db, actor, sid, filters.kind or None, limit=None, matching_ids=matching,
        group_duplicates=group_duplicates,
    ):
        buyer = (row.get("buyer") or {}).get("name") or ""
        items.append(
            dict(
                id=row["id"],
                title=row["title"],
                buyer=buyer,
                kind=row["kind"],
                package=(row.get("project") or {}).get("package_number"),
                version=row["version"],
            )
        )
    return {
        "items": items[offset : None if limit is None else offset + limit],
        "total": len(items),
    }


def views(db, actor, sid):
    return {
        "items": [
            rec
            for rec in records.documents(db, actor, sid, VIEW)
            if rec["data"]["user_id"] == str(actor.user_id)
        ]
    }


def save_view(db, actor, sid, cmd):
    require_role(db, sid, actor)
    writable(db, sid)
    name = cmd.name.strip()
    return records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=VIEW,
        role="viewer",
        object_key=digest([str(actor.user_id), name.casefold()]),
        expected=cmd.expected_revision,
        command=cmd,
        create_data=lambda *_: dict(
            name=name, filters=cmd.filters.model_dump(), user_id=str(actor.user_id)
        ),
    )


def project_signals(db, actor, opp):
    origin = intel.get_signal(db, actor, opp.signal_id)
    yield origin
    key = (origin.get("project") or {}).get("project_key")
    if not key:
        return
    query = (
        select(IntelligenceSignal.id)
        .where(
            IntelligenceSignal.space_id == opp.space_id,
            IntelligenceSignal.project_key == key,
            IntelligenceSignal.id != opp.signal_id,
        )
        .order_by(IntelligenceSignal.created_at.desc(), IntelligenceSignal.id)
    )
    for identifier in db.scalars(query):
        try:
            yield intel.get_signal(db, actor, identifier)
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 410):
                raise


def impact_rows(db, actor, opp, *, lots=None):
    if lots is None:
        lots = bid_options(db, actor, opp.id)["items"]
    actions = {
        r["data"]["impact_key"]: r
        for r in records.documents(db, actor, opp.space_id, ACTION, opp.id)
    }
    items = []
    for signal in project_signals(db, actor, opp):
        for row in obligations(signal):
            for lot in lots:
                package = row["package"]
                if row["scope"] != "全项目所有标包" and (
                    not package or package != lot["package_key"]
                ):
                    continue
                key = digest(
                    [
                        lot["bid_id"],
                        signal["id"],
                        signal["revision_id"],
                        row["span_id"],
                        row["kind"],
                    ]
                )
                saved = actions.get(key)
                items.append(
                    {
                        **row,
                        "impact_key": key,
                        "package": lot["package_key"],
                        "bid_revision": lot["bid_revision"],
                        "bid_id": lot["bid_id"],
                        "signal_id": signal["id"],
                        "revision_id": signal["revision_id"],
                        "title": signal["title"],
                        "version": signal["version"],
                        "action": saved,
                        "action_current": bool(
                            saved
                            and saved["data"]["bid_revision"] == lot["bid_revision"]
                        ),
                    }
                )
    return items


def save_impact(db, actor, oid, cmd):
    opp = _opportunity(db, actor, oid, "reviewer")
    if actor.persona not in ("sales", "sa"):
        raise HTTPException(403, "需由销售或售前经办")
    writable(db, opp.space_id)
    row = next(
        (r for r in impact_rows(db, actor, opp) if r["impact_key"] == cmd.impact_key),
        None,
    )
    if not row or row["bid_revision"] != cmd.bid_revision:
        raise HTTPException(409, "标包或来源已更新，请重新核对")
    data = cmd.model_dump(exclude={"expected_revision", "idempotency_key"}) | {
        "role": actor.persona
    }
    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=ACTION,
        object_key=cmd.impact_key,
        expected=cmd.expected_revision,
        command=cmd,
        create_data=lambda *_: data,
    )


def source_options(db, actor, opp):
    result = {}
    for row in project_signals(db, actor, opp):
        for index, span in enumerate(row["spans"], 1):
            result[(row["id"], row["revision_id"], span["id"])] = dict(
                signal_id=row["id"],
                revision_id=row["revision_id"],
                span_id=span["id"],
                title=row["title"],
                url=row["url"],
                published_at=row.get("published_at"),
                fetched_at=row.get("fetched_at"),
                version=row["version"],
                paragraph=index,
                quote=span["text"][:2000],
            )
    return result


def pick_source(claim, options):
    return options.get(
        tuple(claim.get(k) for k in ("signal_id", "revision_id", "span_id"))
    )


def claim_identity(oid, index, claim):
    # Old revisions tracked claims by position and text. Give those claims consistent
    # identities when they are opened and carried forward into newer revisions.
    return claim.get("claim_id") or str(uuid5(oid, f"{index}:{claim['statement']}"))


def brief_state(db, actor, opp):
    options = source_options(db, actor, opp)
    docs = records.documents(db, actor, opp.space_id, BRIEF, opp.id)
    record = docs[0] if docs else None
    changed = bool(
        record
        and any(
            c.get("signal_id") and not pick_source(c, options)
            for c in record["data"]["claims"]
        )
    )
    if record and not changed:
        claims = [
            {**claim, "claim_id": claim_identity(opp.id, i, claim)}
            for i, claim in enumerate(record["data"]["claims"])
        ]
        record = {**record, "data": {**record["data"], "claims": claims}}
    # The next writer must know the revision for optimistic replacement, even if content has been withdrawn.
    return {
        "sources": list(options.values()),
        "revision": record["revision"] if record else 0,
        "brief": None if changed else record,
        "sources_changed": changed,
    }


def save_brief(db, actor, oid, cmd):
    opp = _opportunity(db, actor, oid, "reviewer")
    writable(db, opp.space_id)
    options = source_options(db, actor, opp)
    claims = [c.model_dump(mode="json", exclude_none=True) for c in cmd.claims]
    if any(c.get("signal_id") and not pick_source(c, options) for c in claims):
        raise HTTPException(409, "引用已更正或不可读，请重新选段")
    data = dict(
        title=cmd.title,
        claims=claims,
        author_id=str(actor.user_id),
        status="draft",
        review=None,
    )

    def identified(_id, old):
        previous = {
            claim_identity(oid, i, claim): claim
            for i, claim in enumerate(old.get("claims", []))
        }
        used = set()
        for claim in claims:
            identifier = claim.get("claim_id")
            if identifier and (identifier not in previous or identifier in used):
                raise HTTPException(409, "简报判断标识已失效或重复")
            if not identifier:
                # Clients predating stable identifiers can still resubmit unchanged statements.
                matches = [
                    key
                    for key, prior in previous.items()
                    if key not in used and prior["statement"] == claim["statement"]
                ]
                identifier = matches[0] if len(matches) == 1 else str(uuid4())
            used.add(identifier)
            claim["claim_id"] = identifier
        return data

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=BRIEF,
        object_key=str(oid),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=identified,
    )
    return brief_state(db, actor, opp)


def review_brief(db, actor, oid, cmd):
    opp = _opportunity(db, actor, oid, "editor")
    writable(db, opp.space_id)
    current = brief_state(db, actor, opp)
    brief = current["brief"]
    if not brief:
        raise HTTPException(409, "请先补齐当前可读的简报")

    def reviewed(_id, data):
        if data.get("status") != "draft":
            raise HTTPException(409, "请先提交新草稿")
        if data["author_id"] == str(actor.user_id):
            raise HTTPException(403, "请由另一位成员复核")
        if cmd.decision == "approved" and not any(
            c.get("span_id") for c in data["claims"]
        ):
            raise HTTPException(409, "至少一项判断需要有可核对的出处")
        return {
            **data,
            "status": cmd.decision,
            "review": {"by": str(actor.user_id), "reason": cmd.reason},
        }

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=BRIEF,
        object_key=str(oid),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=reviewed,
        role="editor",
    )
    return brief_state(db, actor, opp)


def export_brief(db, actor, oid):
    opp = _opportunity(db, actor, oid)
    state = brief_state(db, actor, opp)
    doc = state["brief"]
    if not doc or doc["data"]["status"] != "approved":
        raise HTTPException(409, "需要已复核且依据仍有效的简报")
    by_span = {s["span_id"]: s for s in state["sources"]}
    lines = [
        doc["data"]["title"],
        f"商机：{opp.title} · 简报修订 {doc['revision']}",
        "",
    ]
    for i, claim in enumerate(doc["data"]["claims"], 1):
        source = by_span.get(claim.get("span_id"))
        lines.append(f"{i}. {'有引用' if source else '待核实'}　{claim['statement']}")
        if source:
            lines.extend(
                [
                    f"   {source['title']} · 第 {source['version']} 版第 {source['paragraph']} 段",
                    f"   {source['quote']}",
                    f"   {source['url']}",
                ]
            )
    lines.extend(["", "复核意见：" + doc["data"]["review"]["reason"]])
    return "\n".join(lines) + "\n"


def archive_item(db, actor, space_id, row, item):
    """Do not let a historical export restore quotations or notes no longer readable."""
    require_role(db, space_id, actor)
    if row.kind == VIEW:
        return item if item["data"]["user_id"] == str(actor.user_id) else None
    if not row.opportunity_id or row.kind not in (ACTION, BRIEF):
        return None
    opp = _opportunity(db, actor, row.opportunity_id)
    if row.kind == ACTION:
        key = item["data"]["impact_key"]
        return (
            item
            if any(
                current["impact_key"] == key
                and current["bid_revision"] == item["data"]["bid_revision"]
                for current in impact_rows(db, actor, opp)
            )
            else None
        )
    state = brief_state(db, actor, opp)
    if state["sources_changed"]:
        return None
    options = {
        (s["signal_id"], s["revision_id"], s["span_id"]): s for s in state["sources"]
    }
    if any(
        c.get("signal_id") and not pick_source(c, options)
        for c in item["data"]["claims"]
    ):
        return None
    return item
