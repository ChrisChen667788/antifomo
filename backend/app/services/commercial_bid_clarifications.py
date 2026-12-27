"""Scoped summaries and exact-revision previews for the response-book picker."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import aliased

from app.models.collector_evidence_entities import CollectorSourceSpan as Span
from app.models.commercial_intelligence import (
    IntelligenceSignal as Signal,
    IntelligenceSignalRevision as Edition,
    SourceRegistration as Source,
)
from app.services import (
    commercial_bid as bids,
    commercial_intelligence as intel,
)
from app.services.commercial_r7_radar import bid_scope
from app.services.commercial_r12_bid import REPLY, source_sentences
from app.services.commercial_runtime import digest
from app.services.commercial_list_scope import project_list


def lookup(db, actor, oid, bid_id, *, query="", after=None, limit=20, edition_id=None, summary=False):
    with project_list(db, actor, oid) as window:
        return _lookup(window, bid_id, query, after, limit, edition_id, summary)


def _lookup(window, bid_id, query, after, limit, edition_id, summary):
    db, actor, opp = window.db, window.actor, window.opp
    _, version = bids.record(db, actor, opp, bid_id)
    window.watch(bid_id, version.revision)
    window.package(version.data)
    bid_scope(db, actor, opp, version.data)
    original = window.payload(opp.signal_id) if opp.signal_id in window.loaded else None
    if not original:
        raise HTTPException(404, "原标包依据不存在")
    facts = original["facts"]
    lot = version.data["package_key"].strip().lower()
    match = {
        "buyer": (facts.get("buyer") or {}).get("value"),
        "project_number": (facts.get("project_number") or {}).get("value"),
        "buyer_identifier": (facts.get("buyer_identifier") or {}).get("value"),
        "package_number": lot,
    }
    fields = {key: Edition.payload["facts"][key]["value"].as_string() for key in match}
    fields["package_number"] = func.lower(func.trim(fields["package_number"]))
    # Unconfirmed candidates still need a shared buyer or project number. A package letter alone is not an identity.
    anchor = [fields[key] == match[key] for key in ("buyer", "project_number") if match[key]]
    if not anchor and edition_id is None:
        return {"items": [], "next_cursor": None, "identity_incomplete": True}
    title = Edition.payload["title"].as_string()

    def text_matches(expr):
        return select(Span.id).where(Span.revision_id == Edition.revision_id, expr).exists()

    terms = ("答疑", "答复", "回复", "回应", "澄清", "答：", "答:")
    qualifies = or_(
        *(title.contains(word) for word in terms),
        text_matches(or_(*(Span.text.contains(word) for word in terms))),
    )
    stmt = (
        select(
            Edition.id,
            Edition.revision_id,
            Edition.version,
            Edition.payload,
            Edition.created_at,
            Signal.id.label("signal_id"),
            Signal.current_revision_id,
            Source,
        )
        .join(Signal, Signal.id == Edition.signal_id)
        .join(Source, Signal.source_id == Source.id)
        .where(
            Signal.space_id == opp.space_id,
            Source.space_id == opp.space_id,
            Signal.kind == "procurement",
            Source.access_revoked.is_(False),
            or_(
                Source.config["audience"].as_string() != "owner",
                Source.owner_id == actor.user_id,
            ),
            qualifies,
        )
    )
    if not anchor:
        raise HTTPException(404, "答疑修订不可用")
    stmt = stmt.where(or_(*anchor))
    for key, value in match.items():
        if value:
            stmt = stmt.where(or_(fields[key].is_(None), fields[key] == "", fields[key] == value))
    if edition_id:
        stmt = stmt.where(Edition.id == edition_id)
    if query:
        stmt = stmt.where(
            or_(
                title.icontains(query, autoescape=True),
                text_matches(Span.text.icontains(query, autoescape=True)),
            )
        )
    scope = digest([window.scope, str(bid_id), version.revision, match, query, summary])[:32]
    if after:
        try:
            signature, key = after.split("|")
            if signature != digest([scope, key])[:32]:
                raise ValueError
            cursor = UUID(key)
        except ValueError:
            raise HTTPException(422, "分页条件已改变，请重新查找") from None
        prior = aliased(Edition)
        timestamp = select(prior.created_at).where(prior.id == cursor).scalar_subquery()
        stmt = stmt.where(
            or_(
                Edition.created_at < timestamp,
                and_(Edition.created_at == timestamp, Edition.id < cursor),
            )
        )
    stmt = stmt.order_by(Edition.created_at.desc(), Edition.id.desc())
    items, last_cursor = [], None
    for row in db.execute(stmt.execution_options(yield_per=32, populate_existing=True)):
        payload = row.payload
        try:
            intel.require_revision_url(row.SourceRegistration, payload.get("url"))
        except HTTPException as e:
            if e.status_code in (403, 404):
                continue
            raise
        if len(items) == limit:
            return {
                "items": items,
                "next_cursor": last_cursor,
                "identity_incomplete": not all((match["buyer"], match["project_number"])),
            }
        values = {key: (payload["facts"].get(key) or {}).get("value") for key in match}
        complete = all(match[k] and values[k] for k in ("buyer", "project_number", "package_number"))
        status = (
            "historical"
            if row.revision_id != row.current_revision_id
            else "matched"
            if complete
            else "manual_review"
        )
        item = {
            "id": str(row.id),
            "signal_id": str(row.signal_id),
            "revision_id": str(row.revision_id),
            "version": row.version,
            "title": payload["title"],
            "source": row.SourceRegistration.name,
            "identity": values,
            "status": status,
        }
        window.remember(row.SourceRegistration)
        pin = (row.SourceRegistration.id, row.current_revision_id)
        if window.revisions.setdefault(row.signal_id, pin) != pin:
            raise HTTPException(409, "读取期间答疑修订已变化，请刷新")
        if summary:
            item["title"] = item["title"][:160]
            item["source"] = item["source"][:80]
        if edition_id:
            spans = db.scalars(
                select(Span).where(Span.revision_id == row.revision_id).order_by(Span.char_start)
            )
            item["spans"] = [
                {"id": str(span.id), "text": line}
                for span in spans
                for line in source_sentences(span.text)
                if REPLY.search(line)
            ]
            return item
        items.append(item)
        last_cursor = f"{digest([scope, str(row.id)])[:32]}|{row.id}"
    if edition_id:
        raise HTTPException(404, "答疑修订不可用")
    return {
        "items": items,
        "next_cursor": None,
        "identity_incomplete": not all((match["buyer"], match["project_number"])),
    }
