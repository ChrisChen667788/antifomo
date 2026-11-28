"""Project delivery variance, contract follow-up and attributed renewal outcomes."""

import math
from datetime import UTC, datetime, time, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_work_record import WorkRecordRevision
from app.services import commercial_business as biz
from app.services import commercial_delivery as delivery
from app.services import commercial_knowledge as knowledge
from app.services import commercial_pilot as pilot
from app.services import commercial_service_cases as cases
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest
from app.services.commercial_service_clocks import ZONE, clocks, minutes

METRIC = "r7_commitment_metric"
HIDDEN = (403, 404, 409, 410)


def writable(db, actor, oid):
    opp = biz._opportunity(db, actor, oid, "reviewer")
    pilot.lock_space(db, opp.space_id)
    if pilot.scheduling_stopped(db, opp.space_id):
        raise HTTPException(409, "Workspace is exiting")
    return opp


def scope_item(db, actor, opp, pin):
    frozen = delivery.frozen_for_opportunity(
        db, actor, opp, UUID(pin["delivery_id"]), pin["revision"], pin["purpose"]
    )
    item = next((v for v in frozen["items"] if v["id"] == pin["item_id"]), None)
    if not item:
        raise HTTPException(404, "Frozen item unavailable")
    return frozen, item


def readable_metric(db, actor, opp, row):
    data = row["data"]
    frozen, item = scope_item(db, actor, opp, data["scope"])
    if data["scope_digest"] != frozen["content_digest"]:
        raise HTTPException(409, "Frozen scope changed")
    sample_current = True
    if data.get("sample"):
        sample_current = knowledge.authorize_sources(
            db, actor, opp.space_id, [data["sample"]["evidence"]], allow_historical=True
        )
    return {
        **row,
        "sample_current": sample_current,
        "commitment": item["title"],
        "criteria": item["acceptance_criteria"],
        "owner_id": item["owner_id"],
    }


def metric_history(db, actor, oid, mid):
    opp = biz._opportunity(db, actor, oid)
    record, latest = records.lookup(db, actor, opp.space_id, METRIC, mid, oid)
    readable_metric(db, actor, opp, records.output(record, latest))
    items = []
    for version in db.scalars(
        select(WorkRecordRevision)
        .where(WorkRecordRevision.record_id == mid)
        .order_by(WorkRecordRevision.revision)
    ):
        try:
            items.append(readable_metric(db, actor, opp, records.output(record, version)))
        except HTTPException as exc:
            if exc.status_code not in HIDDEN:
                raise
    return {"items": items}


def metric_write(db, actor, oid, cmd, mid=None):
    from app.schemas.commercial_r7_service import Measurement, Metric

    opp = writable(db, actor, oid)
    sample_current = True
    if isinstance(cmd, Metric):
        key = digest([cmd.scope.model_dump(mode="json"), cmd.metric.strip().casefold()])
        pin = cmd.scope.model_dump(mode="json")
    else:
        record, version = records.lookup(db, actor, opp.space_id, METRIC, mid, oid)
        sample_current = readable_metric(db, actor, opp, records.output(record, version))["sample_current"]
        key, pin = record.object_key, version.data["scope"]
    frozen, item = scope_item(db, actor, opp, pin)
    if isinstance(cmd, (Metric, Measurement)) and item["owner_id"] != str(actor.user_id):
        require_role(db, opp.space_id, actor, "owner")

    def update(_id, old):
        if isinstance(cmd, Metric):
            if old:
                raise HTTPException(409, "This frozen metric already has a target")
            return {
                "scope": pin,
                "scope_digest": frozen["content_digest"],
                "metric": cmd.metric,
                "comparison": cmd.comparison,
                "unit": cmd.unit,
                "target": cmd.target,
                "state": "awaiting_sample",
                "sample": None,
                "review": None,
            }
        if isinstance(cmd, Measurement):
            if old["state"] not in ("awaiting_sample", "retest") and sample_current:
                raise HTTPException(409, "This metric is not awaiting a measurement")
            if cmd.measured_at > datetime.now(UTC):
                raise HTTPException(422, "Measurement time is in the future")
            biz.validate_ref(db, actor, opp.space_id, cmd.evidence)
            delta = cmd.observed - old["target"]
            meets = {"at_least": delta >= 0, "at_most": delta <= 0, "equal": delta == 0}[old["comparison"]]
            if not math.isfinite(delta):
                raise HTTPException(422, "Measurement difference exceeds numeric range")
            return {
                **old,
                "state": "awaiting_review" if meets else "retest",
                "sample": {
                    "observed": cmd.observed,
                    "delta": delta,
                    "meets": meets,
                    "environment": cmd.environment,
                    "at": cmd.measured_at.isoformat(),
                    "author": str(actor.user_id),
                    "evidence": cmd.evidence.model_dump(mode="json"),
                },
                "review": None,
            }
        if old["state"] != "awaiting_review":
            raise HTTPException(409, "A passing measurement must be awaiting review")
        if cmd.decision == "confirm" and not sample_current:
            raise HTTPException(409, "Measure against the latest evidence revision before confirming")
        if str(actor.user_id) == old["sample"]["author"]:
            raise HTTPException(403, "A second reviewer must verify the measurement")
        return {
            **old,
            "state": "confirmed" if cmd.decision == "confirm" else "retest",
            "review": {"actor": str(actor.user_id), "reason": cmd.reason, "at": cases.now()},
        }

    row = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=METRIC,
        object_key=key,
        command=cmd,
        expected=cmd.expected_revision,
        create_data=update,
    )
    return readable_metric(db, actor, opp, row)


def advance(start, remaining, data):
    """Consume remaining charged minutes from start under the pinned Shanghai calendar."""
    amount = timedelta(minutes=remaining)
    if data["calendar"] == "24x7":
        return start + amount
    cfg = data.get("contract_terms") or {}
    weekdays = set(cfg.get("weekdays", range(5)))
    holidays = set(cfg.get("holidays", []))
    makeup = set(cfg.get("work_dates", []))
    opens = time.fromisoformat(cfg.get("opens", "09:00"))
    closes = time.fromisoformat(cfg.get("closes", "18:00"))
    local = start.astimezone(ZONE)
    day = local.date()
    exceptions = sorted(datetime.fromisoformat(s).date() for s in holidays | makeup)
    if not weekdays:
        days = [d for d in exceptions if d >= day and d.isoformat() in makeup]
        if not days:
            return None
        day = days[0]
    week = (datetime.combine(day, closes) - datetime.combine(day, opens)) * len(weekdays)
    while True:
        midnight = datetime.combine(day, time.min, ZONE)
        if week and local <= midnight and amount > week:
            # Skip whole regular weeks, stopping before any holiday or make-up date.
            skip = (amount - timedelta(microseconds=1)) // week
            upcoming = next((date for date in exceptions if date >= day), None)
            if upcoming:
                skip = min(skip, (upcoming - day).days // 7)
            if skip:
                if skip > (datetime.max.date() - day).days // 7:
                    return None
                day += timedelta(weeks=skip)
                amount -= week * skip
        key = day.isoformat()
        if key in makeup or day.weekday() in weekdays and key not in holidays:
            opening = max(local, datetime.combine(day, opens, ZONE))
            available = max(timedelta(0), datetime.combine(day, closes, ZONE) - opening)
            if available > timedelta(0) and amount <= available:
                return opening + amount
            amount -= available
        if not weekdays:
            day = next((d for d in days if d > day), None)
            if day is None:
                return None
        elif day == datetime.max.date():
            return None
        else:
            day += timedelta(days=1)


def diagnosis(data, at=None):
    at = at or datetime.now(UTC)
    target = data.get("sla_minutes")
    measures = clocks(data, at)
    if target is None:
        return {"state": "no_terms", "due_at": None, **measures}
    remaining = target
    events = data["events"]
    deadline_anchor = None
    for index, event in enumerate(events):
        start = datetime.fromisoformat(event["at"])
        if event["state"] == "closed" or (event["state"] == "waiting" and data["pause_while_waiting"]):
            continue
        end = datetime.fromisoformat(events[index + 1]["at"]) if index + 1 < len(events) else at
        charged = minutes(start, end, data["calendar"], data.get("contract_terms"))
        deadline_anchor = (start, remaining)
        if charged >= remaining or index == len(events) - 1:
            break
        remaining -= charged
    due = advance(*deadline_anchor, data) if deadline_anchor is not None else None
    if measures["overdue"]:
        state = "closed_late" if data["state"] == "closed" else "overdue"
    elif data["state"] == "closed":
        state = "closed_on_time"
    elif data["state"] == "waiting" and data["pause_while_waiting"]:
        state, due = "paused", None
    else:
        state = "running" if due is not None else "no_future_window"
    return {"state": state, "due_at": due.isoformat() if due else None, **measures}


def case_action(db, actor, oid, cid, cmd):
    from app.schemas.commercial_r7_service import CustomerReply, Followup, VisitPlan

    writable(db, actor, oid)

    def update(db, actor, opp, cid, data, cmd):
        if isinstance(cmd, Followup):
            cases.owner_or_manager(db, actor, opp, data)
            if not isinstance(cmd, VisitPlan) and not data.get("contract"):
                raise HTTPException(
                    409, "A registered contract revision is required for a performance action"
                )
            previous = data.get("r7_followup")
            pending = previous and previous["status"] == "pending"
            rescheduling = isinstance(cmd, VisitPlan) and cmd.plan == "reschedule"
            if rescheduling and not pending:
                raise HTTPException(409, "Only a pending customer visit can be rescheduled")
            if pending and not rescheduling:
                raise HTTPException(409, "Complete or explicitly reschedule the pending follow-up first")
            if previous:
                archived = {**previous, "status": "rescheduled"} if rescheduling else previous
                data["r7_followup_history"] = [*data.get("r7_followup_history", []), archived]
            data["r7_followup"] = {
                "reason": cmd.reason,
                "action": cmd.action,
                "due_on": cmd.due_on.isoformat(),
                "status": "pending",
                "owner_id": data["owner_id"],
                "clock_at_open": diagnosis(data) if data.get("contract") else None,
                "actor_id": str(actor.user_id),
                "at": cases.now(),
            }
        elif isinstance(cmd, CustomerReply):
            cases.owner_or_manager(db, actor, opp, data)
            reply = {
                "id": str(uuid4()),
                "at": cases.now(),
                "actor_id": str(actor.user_id),
                "conversation": cmd.conversation,
                "feedback": cmd.feedback,
            }
            data["r7_replies"] = [*data.get("r7_replies", []), reply]
            if data.get("r7_followup", {}).get("status") == "pending":
                data["r7_followup"] = {**data["r7_followup"], "status": "completed", "reply_id": reply["id"]}
        else:
            data["expansions"] = [dict(entry) for entry in data["expansions"]]
            candidate = cases.item_for(data["expansions"], cmd.candidate_id)
            if not cases.readable_ref(db, actor, opp.space_id, candidate["evidence"]):
                raise HTTPException(403, "Candidate evidence unavailable")
            if candidate["owner_id"] != str(actor.user_id) or actor.persona != "sales":
                raise HTTPException(403, "Only the assigned salesperson can record the outcome")
            if candidate["status"] != "accepted" or candidate.get("r7_outcome"):
                raise HTTPException(409, "The candidate must be accepted and still open")
            reply = cases.item_for(data.get("r7_replies", []), cmd.reply_id)
            linked = biz._opportunity(db, actor, UUID(candidate["opportunity_id"]))
            if linked.stage != cmd.outcome:
                raise HTTPException(409, "Outcome must match the terminal stage of the linked opportunity")
            candidate["r7_outcome"] = {
                "outcome": cmd.outcome,
                "reason": cmd.reason,
                "at": cases.now(),
                "reply_id": reply["id"],
                "actor_id": str(actor.user_id),
                "opportunity_revision": linked.revision,
            }

    return cases.write(db, actor, oid, cid, cmd, update)


def scope_choices(db, actor, opp, *, additional_fields=()):
    scopes = []
    for project in delivery.projects(db, actor, opp.id)["items"]:
        for purpose, freeze in project["data"]["freezes"].items():
            if purpose not in ("service", "internal"):
                continue
            try:
                frozen = delivery.frozen_for_opportunity(
                    db, actor, opp, UUID(project["id"]), freeze["revision"], purpose
                )
            except HTTPException as exc:
                if exc.status_code not in HIDDEN:
                    raise
                continue
            for item in frozen["items"]:
                scopes.append(
                    {
                        "delivery_id": project["id"],
                        "revision": freeze["revision"],
                        "purpose": purpose,
                        "item_id": item["id"],
                        "title": item["title"],
                        "criteria": item["acceptance_criteria"],
                        "owner_id": item["owner_id"],
                        **{key: item[key] for key in additional_fields},
                    }
                )
    return scopes


def dashboard(db, actor, oid):
    opp = biz._opportunity(db, actor, oid)
    items = []
    scopes = scope_choices(db, actor, opp)
    for row in records.documents(db, actor, opp.space_id, METRIC, oid):
        try:
            items.append(readable_metric(db, actor, opp, row))
        except HTTPException as exc:
            if exc.status_code not in HIDDEN:
                raise
    tickets = cases.cases(db, actor, opp.space_id, oid)
    counts = {"proposed": 0, "accepted": 0, "returned": 0, "won": 0, "lost": 0}
    for ticket in tickets:
        data = ticket["data"]
        ticket["diagnosis"] = diagnosis(data)
        ticket["diagnosis"]["followup_status"] = ticket["next_visit_status"]
        for candidate in data["expansions"]:
            counts[candidate["status"]] += 1
            outcome = candidate.get("r7_outcome")
            if outcome:
                counts[outcome["outcome"]] += 1
    counts["won_per_accepted"] = counts["won"] / counts["accepted"] if counts["accepted"] else None
    return {"scopes": scopes, "metrics": items, "cases": tickets, "funnel": counts}
