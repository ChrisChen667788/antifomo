"""Bounded priority selection for the filtered opportunity roster.

The SQL ordering is a lower bound, not an authorisation or a business decision.
A row without a bid, deal, service or promise record cannot have a dynamic
critical alert. Rows with one of those records must be checked by the native
reader before even their alert codes become visible.
"""

from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy import and_, case, exists, or_, select

from app.models.commercial_business import CommercialAccount as Account
from app.models.commercial_business import CommercialOpportunity as Opportunity
from app.models.commercial_intelligence import IntelligenceSignal as Signal
from app.models.commercial_intelligence import SourceRegistration as Source
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_business as business
from app.services import commercial_people as people
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

PAGE_SIZE = 12
CHECK_BUDGET = 24
MAX_SELECTION = 768


class Checkpoint(StrictModel):
    reviewed: list[UUID] = Field(min_length=1, max_length=MAX_SELECTION - 1)
    issued_at: AwareDatetime
    stamp: str = Field(pattern=r"^[0-9a-f]{64}$")


class RankedSelection(StrictModel):
    candidates: list[UUID] = Field(min_length=1, max_length=MAX_SELECTION)
    order: Literal["priority", "deadline", "due"]
    mine: bool = Field(default=False, strict=True)
    checkpoint: Checkpoint | None = None


def _page_pins(db, actor, sid, ids):
    """Batch the permission dependencies, never a replacement for the native ACLs.

    Native readers check one project at a time. A source or grant for the
    first row can change while later rows are evaluated. Use scalar columns
    to bypass stale ORM instances and compare only returned rows. No source
    body, credential, appointment or CRM data enters the response.
    """
    if not ids:
        return {}
    links = db.execute(
        select(
            Opportunity.id,
            Opportunity.revision,
            Opportunity.account_id,
            Opportunity.signal_id,
            Account.revision,
            Account.signal_ids,
        )
        .join(
            Account, and_(Account.id == Opportunity.account_id, Account.space_id == sid)
        )
        .where(Opportunity.space_id == sid, Opportunity.id.in_(ids))
    ).all()
    if not links:
        return {}
    users = people.directory(db, actor, sid)
    org_revision, org = people.load(db, sid)
    projects = {
        oid: (revision, data)
        for oid, revision, data in db.execute(
            select(
                WorkRecord.opportunity_id, WorkRecord.revision, WorkRecordRevision.data
            )
            .join(
                WorkRecordRevision,
                and_(
                    WorkRecordRevision.record_id == WorkRecord.id,
                    WorkRecordRevision.revision == WorkRecord.revision,
                ),
            )
            .where(
                WorkRecord.space_id == sid,
                WorkRecord.kind == people.STAFF,
                WorkRecord.opportunity_id.in_(ids),
            )
        )
    }
    signals = {
        oid: {signal, *(UUID(str(x)) for x in account_signals)}
        for oid, _, _, signal, _, account_signals in links
    }
    sources = {}
    keys = list(set().union(*signals.values()))
    for start in range(0, len(keys), 200):
        query = (
            select(
                Signal.id,
                Signal.current_revision_id,
                Signal.source_id,
                Source.revision,
                Source.owner_id,
                Source.access_revoked,
                Source.status,
                Source.config,
            )
            .join(Source, and_(Source.id == Signal.source_id, Source.space_id == sid))
            .where(Signal.space_id == sid, Signal.id.in_(keys[start : start + 200]))
        )
        for key, edition, source, revision, owner, revoked, state, config in db.execute(
            query
        ):
            sources[key] = (
                edition,
                source,
                revision,
                owner,
                revoked,
                state,
                digest(config),
            )
    now = people.clock()
    result = {}
    for oid, revision, account, signal, version, _ in links:
        project_revision, project = projects.get(oid, (0, {}))
        # A temporary grant can expire without a database write.
        jobs = people.effective(users, org, project, now)
        result[oid] = (
            revision,
            account,
            signal,
            version,
            org_revision,
            project_revision,
            {key: sources.get(key) for key in signals[oid]},
            {
                uid: (users[uid]["pin"], users[uid]["persona"], roles)
                for uid, roles in jobs.items()
            },
        )
    return result


def verify_page(db, actor, sid, pins, rows):
    ids = {UUID(str(row["id"])) for row in rows}
    current = _page_pins(db, actor, sid, ids)
    if any(not pins.get(oid) or current.get(oid) != pins[oid] for oid in ids):
        raise HTTPException(409, {"code": "practice_refresh"})
    require_role(db, sid, actor, "reviewer")


def _shortlist(db, actor, sid, cmd, now):
    from app.services import commercial_bidroom as bids
    from app.services import commercial_dealroom as deals
    from app.services import commercial_fulfilment as service
    from app.services import commercial_practice as practice
    from app.services import commercial_promises as promises

    def has(*kinds, private=False):
        conditions = [
            WorkRecord.space_id == sid,
            WorkRecord.opportunity_id == Opportunity.id,
            WorkRecord.kind.in_(kinds),
        ]
        if private:
            # Other people's personal choices never influence this ordering.
            conditions.append(WorkRecord.object_key.endswith("/" + str(actor.user_id)))
        return exists().where(*conditions)

    active = Opportunity.stage != "lost"
    deadline = Opportunity.deadline
    due = and_(active, deadline <= now + timedelta(hours=24))
    lower_bound = case(
        (
            or_(
                and_(active, deadline <= now),
                has(bids.KIND, deals.KIND, service.KIND, promises.KIND),
            ),
            0,
        ),
        (has(practice.KIND), 1),
        (has(practice.FOCUS, private=True), 2),
        (due, 3),
        else_=4,
    )
    # Deadline order is independent of the live alert ranking.
    key = lower_bound if cmd.order == "priority" else case((active, 0), else_=1)
    q = select(
        Opportunity.id, key.label("bucket"), deadline, Opportunity.revision
    ).where(
        Opportunity.space_id == sid,
        Opportunity.id.in_(set(cmd.candidates)),
    )
    if cmd.mine:
        q = q.where(Opportunity.owner_id == actor.user_id)
    if cmd.order == "due":
        q = q.where(due)
    q = q.order_by("bucket", deadline.asc().nulls_last(), Opportunity.id)
    return db.execute(q.limit(CHECK_BUDGET + 1)).all()


def _key(row):
    return row["rank"], row["deadline"] or "z", row["id"]


def _stable(value):
    if isinstance(value, dict):
        return {str(k): _stable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_stable(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(map(str, value))
    return str(value) if isinstance(value, UUID) else value


def _versions(db, actor, sid, ids, now):
    """Capture only shared ranking inputs and this user's personal focus."""
    from app.services import commercial_bidroom as bids
    from app.services import commercial_dealroom as deals
    from app.services import commercial_fulfilment as service
    from app.services import commercial_practice as practice
    from app.services import commercial_promises as promises

    if not ids:
        return {}
    result = {}
    for key, deadline in db.execute(
        select(Opportunity.id, Opportunity.deadline).where(
            Opportunity.space_id == sid, Opportunity.id.in_(ids)
        )
    ):
        due = business._utc(deadline) if deadline else None
        result[key] = {
            "due": due.isoformat() if due else None,
            "today": bool(due and due <= now + timedelta(hours=24)),
            "overdue": bool(due and due <= now),
            "records": {},
        }
    for key, record, version in db.execute(
        select(WorkRecord.opportunity_id, WorkRecord.id, WorkRecord.revision).where(
            WorkRecord.space_id == sid,
            WorkRecord.opportunity_id.in_(ids),
            or_(
                WorkRecord.kind.in_(
                    [practice.KIND, bids.KIND, deals.KIND, service.KIND, promises.KIND]
                ),
                and_(
                    WorkRecord.kind == practice.FOCUS,
                    WorkRecord.object_key.endswith("/" + str(actor.user_id)),
                ),
            ),
        )
    ):
        if key in result:
            result[key]["records"][str(record)] = version
    # "Later" resumes on the clock without changing the focus row's revision.
    # Fetch only the current actor's small focus documents.
    focus = (
        select(WorkRecord.opportunity_id, WorkRecordRevision.data)
        .join(
            WorkRecordRevision,
            and_(
                WorkRecordRevision.record_id == WorkRecord.id,
                WorkRecordRevision.revision == WorkRecord.revision,
            ),
        )
        .where(
            WorkRecord.space_id == sid,
            WorkRecord.opportunity_id.in_(ids),
            WorkRecord.kind == practice.FOCUS,
            WorkRecord.object_key.endswith("/" + str(actor.user_id)),
        )
    )
    for key, choice in db.execute(focus):
        if key in result and choice.get("action") == "later":
            result[key]["resumed"] = now >= datetime.fromisoformat(choice["until"])
    return result


def _receipt(actor, sid, cmd, reviewed, pins, versions, issued):
    # Consistency hint only. No grant or cached result is accepted from a client.
    return {
        "issued_at": issued.isoformat(),
        "stamp": digest(
            _stable(
                [
                    actor.user_id,
                    sid,
                    cmd.order,
                    cmd.mine,
                    issued.isoformat(),
                    reviewed,
                    set(cmd.candidates).union(reviewed),
                    # Keep a full 768-project walk within the shared JSON
                    # encoder limit, even with large repeated directories.
                    [digest(_stable([pins[key], versions[key]])) for key in reviewed],
                ]
            )
        ),
    }


def _prior(db, actor, sid, cmd, now):
    mark = cmd.checkpoint
    if not mark:
        return [], {}, {}
    reviewed = mark.reviewed
    stale = HTTPException(409, {"code": "practice_refresh"})
    if (
        len(set(reviewed)) != len(reviewed)
        or set(reviewed).intersection(cmd.candidates)
        or len(reviewed) + len(cmd.candidates) > MAX_SELECTION
        or not timedelta() <= now - mark.issued_at < timedelta(minutes=5)
    ):
        raise stale
    pins = _page_pins(db, actor, sid, set(reviewed))
    states = _versions(db, actor, sid, reviewed, now)
    if (
        len(pins) != len(reviewed)
        or _receipt(actor, sid, cmd, reviewed, pins, states, mark.issued_at)["stamp"]
        != mark.stamp
    ):
        raise stale
    return reviewed, pins, states


def ranked(db, actor, sid, cmd):
    from app.services import commercial_practice as practice

    require_role(db, sid, actor, "reviewer")
    now = practice.clock()
    reviewed, old_pins, old_versions = _prior(db, actor, sid, cmd, now)
    candidates = _shortlist(db, actor, sid, cmd, now)
    pins = _page_pins(db, actor, sid, {r[0] for r in candidates[:CHECK_BUDGET]})
    versions = _versions(db, actor, sid, list(pins), now)
    evaluated = []
    best = []
    more = False
    partial = False
    for index, (oid, bucket, deadline, _) in enumerate(candidates):
        candidate_time = business._utc(deadline).isoformat() if deadline else None
        if len(best) == PAGE_SIZE and (
            cmd.order != "priority"
            or (bucket, candidate_time or "z", str(oid)) >= _key(best[-1])
        ):
            more = True
            break
        if index == CHECK_BUDGET:
            # We cannot certify that a later dynamic alert will not outrank this
            # page. Do not silently turn the partial evidence into a global claim.
            partial = more = True
            break
        try:
            row = practice.priority(db, actor, oid, sid, as_of=now)
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409, 410, 422):
                raise
            if exc.status_code in (409, 422):
                partial = True
            continue
        if row["deadline"] != candidate_time or (cmd.mine and not row["owner"]):
            raise HTTPException(409, {"code": "practice_refresh"})
        evaluated.append(oid)
        best.append(row)
        if cmd.order == "priority":
            best.sort(key=_key)
        if len(best) > PAGE_SIZE:
            best.pop()
            more = True
    # A change to deadlines, ownership, record presence or access during review
    # must not silently move the boundary of this page.
    if candidates != _shortlist(db, actor, sid, cmd, now):
        raise HTTPException(409, {"code": "practice_refresh"})
    keys = [UUID(str(row["id"])) for row in best]
    seen = reviewed + keys
    # A project displaced to 13th place can gain an urgent alert while the
    # remaining candidates are being read. Verify all evaluated ranks.
    checked = reviewed + evaluated
    expected = {**old_versions, **{key: versions.get(key) for key in evaluated}}
    if expected != _versions(db, actor, sid, checked, practice.clock()):
        raise HTTPException(409, {"code": "practice_refresh"})
    verify_page(db, actor, sid, {**old_pins, **pins}, [{"id": i} for i in checked])
    result = {
        "rows": best,
        "server_time": now.isoformat(),
        "more": more and bool(best),
        "partial": partial,
    }
    if best and more and len(seen) < MAX_SELECTION:
        issued = cmd.checkpoint.issued_at if cmd.checkpoint else now
        result["checkpoint"] = _receipt(
            actor,
            sid,
            cmd,
            seen,
            {**old_pins, **{key: pins[key] for key in keys}},
            expected,
            issued,
        )
    return result
