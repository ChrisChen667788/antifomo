"""Request-scoped queue and metrics with bulk-loaded, currently authorized frozen delivery revisions."""

from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import datetime
from functools import cache
from itertools import islice
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import String, and_, cast, or_, select, tuple_
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision as Revision
from app.services import commercial_business as business, commercial_delivery as delivery
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_service_clocks import ZONE, clocks

HIDDEN = (403, 404, 409, 410)


def encode_cursor(when, key):
    raw = json.dumps([when, key]).encode()
    return urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(value):
    try:
        when, key = json.loads(urlsafe_b64decode(value + "=" * (-len(value) % 4)))
        datetime.fromisoformat(when)
        return when, UUID(key)
    except (TypeError, ValueError, UnicodeError) as exc:
        raise HTTPException(422, "Invalid service queue cursor") from exc


def visit_due(data, measures):
    """Include today's visits and backlog, even on technically closed cases."""
    follow = data.get("r7_followup") or {}
    if follow.get("status") != "pending" or not follow.get("due_on"):
        return False
    today = datetime.fromisoformat(measures["as_of"]).astimezone(ZONE).date()
    return follow["due_on"] <= today.isoformat()


def visible(
    db, actor, sid, *, oid=None, cursor=None, filter_by="all", since=None, selected=None, batch_size=64
):
    from app.services import commercial_service_cases as cases

    require_role(db, sid, actor)
    if oid is not None:
        business._opportunity(db, actor, oid)

    @cache
    def opportunity(key):
        try:
            opp = business._opportunity(db, actor, key)
            return (opp, delivery.frozen_basis_reader(db, actor, opp)) if opp.space_id == sid else None
        except HTTPException as exc:
            if exc.status_code not in HIDDEN:
                raise
            return None

    # SQLite server timestamps may omit fractional seconds. Keep the literal sort key
    # so equal-second rows use the ID tie break in exactly the same storage format.
    literal_time = cast(Revision.created_at, String).label("queue_timestamp")
    base = (
        select(WorkRecord, Revision, literal_time)
        .join(Revision, and_(Revision.record_id == WorkRecord.id, Revision.revision == WorkRecord.revision))
        .where(WorkRecord.space_id == sid, WorkRecord.kind == cases.KIND)
    )
    if oid is not None:
        base = base.where(WorkRecord.opportunity_id == oid)
    if selected is not None:
        base = base.where(WorkRecord.opportunity_id.in_([UUID(str(v)) for v in selected]))
    if since is not None:
        base = base.where(Revision.created_at >= since)
    if filter_by not in ("all", "sales", "visit_due"):
        state = Revision.data["state"].as_string()
        base = base.where(state == "closed" if filter_by == "closed" else state != "closed")
        if filter_by == "mine":
            base = base.where(Revision.data["owner_id"].as_string() == str(actor.user_id))
    boundary = decode_cursor(cursor) if cursor else None
    scopes = {}
    while True:
        query = base
        if boundary:
            when, key = boundary
            sort_time = Revision.created_at
            if db.get_bind().dialect.name == "sqlite":
                sort_time = literal_time
            else:
                when = datetime.fromisoformat(when)
            query = query.where(or_(sort_time < when, and_(sort_time == when, WorkRecord.id < key)))
        batch = db.execute(
            query.order_by(Revision.created_at.desc(), WorkRecord.id.desc()).limit(batch_size)
        ).all()
        if not batch:
            return
        requests = {
            (
                rec.opportunity_id,
                UUID(ver.data["delivery_id"]),
                ver.data["delivery_revision"],
                ver.data["purpose"],
            )
            for rec, ver, _ in batch
            if opportunity(rec.opportunity_id)
        }
        missing = requests - scopes.keys()
        if missing:
            pairs = {(did, rev) for _, did, rev, _ in missing}
            snapshots = {
                (row.opportunity_id, row.id, state.revision): (row.revision, state.data)
                for row, state in db.execute(
                    select(WorkRecord, Revision)
                    .join(Revision, Revision.record_id == WorkRecord.id)
                    .where(
                        WorkRecord.space_id == sid,
                        WorkRecord.kind == delivery.KIND,
                        tuple_(WorkRecord.id, Revision.revision).in_(pairs),
                    )
                )
            }
            for group in missing:
                deal, did, rev, purpose = group
                current = snapshots.get((deal, did, rev))
                scopes[group] = None
                if current is None:
                    continue
                opp, read_basis = opportunity(deal)
                try:
                    scopes[group] = delivery.checked_snapshot(
                        db, actor, opp, did, rev, purpose, current[1], current[0], read_basis
                    )
                except HTTPException as exc:
                    if exc.status_code not in HIDDEN:
                        raise
        for rec, ver, timestamp in batch:
            data = ver.data
            key = (
                rec.opportunity_id,
                UUID(data["delivery_id"]),
                data["delivery_revision"],
                data["purpose"],
            )
            scope = scopes.get(key)
            if scope is None or not any(item["id"] == data["item_id"] for item in scope["items"]):
                continue
            if filter_by == "sales" and not any(
                row["status"] == "proposed"
                and row["owner_id"] == str(actor.user_id)
                and cases.readable_ref(db, actor, sid, row["evidence"])
                for row in data["expansions"]
            ):
                continue
            if any(event.get("pause_window") for event in data["events"]):
                data = cases.amendments.authorised(db, actor, opportunity(rec.opportunity_id)[0], data)
            measures = clocks(data)
            if filter_by in ("coordination", "escalate", "redo") and not cases.coordination.in_view(
                db, actor, opportunity(rec.opportunity_id)[0], data, filter_by, datetime.fromisoformat(measures["as_of"])
            ):
                continue
            if filter_by == "response_due" and measures["first_response_minutes"] is not None:
                continue
            if filter_by == "first_hour" and measures["response_status"] not in ("due", "late"):
                continue
            if filter_by == "visit_due" and not visit_due(data, measures):
                continue
            if filter_by == "contract_overdue" and not data.get("contract"):
                continue
            if filter_by in ("overdue", "contract_overdue") and not measures["overdue"]:
                continue
            yield opportunity(rec.opportunity_id)[0], records.output(rec, ver), scope, measures, timestamp
        if len(batch) < batch_size:
            return
        boundary = (batch[-1][2], batch[-1][0].id)


def page(db, actor, sid, *, oid=None, limit=None, cursor=None, filter_by="all"):
    from app.services import commercial_service_cases as cases

    if cursor and limit is None:
        raise HTTPException(422, "A page size is required with a cursor")
    rows = visible(
        db,
        actor,
        sid,
        oid=oid,
        cursor=cursor,
        filter_by=filter_by,
        batch_size=min(256, max(32, limit + 1)) if limit else 160,
    )
    selected = list(islice(rows, limit + 1)) if limit else list(rows)
    more = limit is not None and len(selected) > limit
    items = [
        cases.output(db, actor, opp, rec, lambda *_: scope, measures)
        for opp, rec, scope, measures, timestamp in selected[:limit]
    ]
    return {
        "items": items,
        "next_cursor": encode_cursor(selected[limit - 1][4], items[-1]["id"]) if more else None,
    }
