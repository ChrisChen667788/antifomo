"""Frozen-scope amendments, risk verification and cross-case problem reviews."""

from datetime import date, datetime
from itertools import islice
from uuid import UUID

from fastapi import HTTPException

from app.models.commercial_identity import CommercialCredential
from app.services import commercial_business as business
from app.services import commercial_r7_service as delivery
from app.services import commercial_r8_revenue as team
from app.services import commercial_service_cases as cases
from app.services import commercial_service_queue as queue
from app.services import commercial_work_record as records
from app.services.commercial_service_clocks import ZONE

KINDS = {
    "scope-change": "r9_scope_change",
    "risk": "r9_delivery_risk",
    "recurrence": "r9_service_recurrence",
}
OPERATORS = ("sa", "delivery", "service")
FIELDS = ("deliverable", "prerequisites", "exclusions", "acceptance_criteria")


def payload(cmd):
    return cmd.model_dump(mode="json", exclude={"expected_revision", "idempotency_key"})


def demand(check, status, message):
    if not check:
        raise HTTPException(status, message)


def actor_event(actor, action, **fields):
    return {
        "action": action,
        "actor_id": str(actor.user_id),
        "at": cases.now(),
        **fields,
    }


def scope_basis(db, actor, opp, pin):
    frozen, item = delivery.scope_item(db, actor, opp, pin)
    return {
        **pin,
        "title": item["title"],
        "digest": frozen["content_digest"],
        **{field: item[field] for field in FIELDS},
    }


def source_cases(db, actor, opp, pins, require_current=False):
    selected = []
    seen = set()
    for pin in pins:
        key = pin["id"], pin["revision"]
        if key in seen:
            continue
        seen.add(key)
        current, pinned = team.ticket_at(db, actor, opp, *key)
        demand(
            not require_current or current["revision"] == pin["revision"],
            409,
            "Reload the changed service case",
        )
        selected.append(
            {
                **pin,
                "title": pinned["data"]["title"],
                "current_revision": current["revision"],
            }
        )
    return selected


def basis(db, actor, opp, kind, data):
    if kind == "scope-change":
        return scope_basis(db, actor, opp, data["scope"])
    if kind == "risk":
        evidence = [event for event in data["history"] if event["action"] == "submit"]
        sources = []
        cache = {}
        for event in evidence:
            pin = event["scope"]
            key = tuple(sorted(pin.items()))
            if key not in cache:
                cache[key] = scope_basis(db, actor, opp, pin)
            sources.append({**cache[key], "result": event["result"], "at": event["at"]})
        return {"evidence": sources}
    pins = data["cases"] + [e["case"] for e in data["history"] if e.get("case")]
    return {"cases": source_cases(db, actor, opp, pins)}


def choices(db, actor, opp, kind, offset):
    if kind == "recurrence":
        stream = (
            {
                "id": row["id"],
                "revision": row["revision"],
                "title": row["data"]["title"],
            }
            for _, row, *_ in queue.visible(db, actor, opp.space_id, oid=opp.id)
        )
    else:
        stream = iter(delivery.scope_choices(db, actor, opp, additional_fields=FIELDS))
    page = list(islice(stream, offset, offset + 26))
    return page[:25], len(page) > 25


def listing(db, actor, oid, kind, offset=0, limit=25, choice_offset=0):
    opp = business._opportunity(db, actor, oid)

    def visible():
        for row in records.documents(db, actor, opp.space_id, KINDS[kind], oid):
            try:
                yield {**row, "basis": basis(db, actor, opp, kind, row["data"])}
            except HTTPException as exc:
                if exc.status_code not in delivery.HIDDEN:
                    raise

    rows = list(islice(visible(), offset, offset + limit + 1))
    options, more = choices(db, actor, opp, kind, choice_offset)
    return {
        "items": rows[:limit],
        "has_more": len(rows) > limit,
        "choices": options,
        "more_choices": more,
    }


def archive_item(db, actor, space_id, row, item):
    kind = next((key for key, value in KINDS.items() if value == row.kind), None)
    if not kind:
        return None
    opp = business._opportunity(db, actor, row.opportunity_id)
    demand(opp.space_id == space_id, 403, "Project outside archive space")
    basis(db, actor, opp, kind, item["data"])
    return item


def create(db, actor, oid, kind, cmd):
    opp = delivery.writable(db, actor, oid)
    demand(cmd.expected_revision == 0, 422, "New records start at revision zero")
    data = payload(cmd)
    if kind == "scope-change":
        team.persona(actor, "sa", "delivery")
    elif kind == "risk":
        team.persona(actor, *OPERATORS)
    else:
        team.persona(actor, "service")

    def build(_rid, _old):
        if kind == "scope-change":
            frozen = scope_basis(db, actor, opp, data["scope"])
            before = frozen[cmd.field]
            demand(
                before.strip() != cmd.proposed,
                422,
                "Proposed value equals the frozen value",
            )
            data.update(before=before, scope_digest=frozen["digest"], state="pending")
        elif kind == "risk":
            business._owner(db, actor, opp.space_id, cmd.owner_id)
            owner = db.get(CommercialCredential, cmd.owner_id)
            demand(
                owner.persona in OPERATORS,
                422,
                "Choose a delivery, service or presales owner",
            )
            score = cmd.probability * cmd.impact
            data.update(
                score=score,
                priority="high" if score >= 15 else "medium" if score >= 6 else "low",
                owner_role=owner.persona,
                state="open",
            )
        else:
            source_cases(db, actor, opp, data["cases"], True)
            data.update(state="open")
        return {
            **data,
            "author": str(actor.user_id),
            "history": [actor_event(actor, "register")],
        }

    row = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KINDS[kind],
        object_key=records.new_object_key(oid, actor, cmd.idempotency_key),
        command=cmd,
        expected=0,
        create_data=build,
    )
    return {**row, "basis": basis(db, actor, opp, kind, row["data"])}


def change_decision(db, actor, opp, rid, data, cmd):
    if cmd.action == "resubmit":
        demand(data["author"] == str(actor.user_id), 403, "Only the author can amend")
        demand(data["state"] == "returned", 409, "Return the request before amending")
        demand(
            cmd.proposed != data["before"].strip(),
            422,
            "Proposed value equals the frozen value",
        )
        return {"state": "pending", "proposed": cmd.proposed, "impact": cmd.impact}
    demand(
        data["author"] != str(actor.user_id),
        403,
        "A second project reviewer is required",
    )
    demand(data["state"] == "pending", 409, "This scope request is not pending")
    if cmd.action == "approve":
        for other in records.documents(
            db, actor, opp.space_id, KINDS["scope-change"], opp.id
        ):
            old = other["data"]
            if (
                other["id"] != str(rid)
                and old["state"] == "approved"
                and old["field"] == data["field"]
                and old["scope"] == data["scope"]
            ):
                raise HTTPException(
                    409, "This frozen field already has an approved amendment"
                )
    return {
        "state": "approved" if cmd.action == "approve" else "returned",
        "internal_decision": True,
        "boundary": cmd.boundary,
    }


def risk_decision(db, actor, opp, data, cmd):
    user = str(actor.user_id)
    if cmd.action == "submit":
        demand(
            data["owner_id"] == user,
            403,
            "Only the assigned risk owner can submit evidence",
        )
        demand(
            data["state"] in ("open", "returned"), 409, "Risk is not awaiting evidence"
        )
        scope_basis(db, actor, opp, cmd.scope.model_dump(mode="json"))
        return {"state": "review"}
    team.persona(actor, *OPERATORS)
    demand(
        data["owner_id"] != user,
        403,
        "A second project reviewer must verify the evidence",
    )
    demand(data["state"] == "review", 409, "Submit risk evidence before verification")
    return {"state": "closed" if cmd.action == "close" else "returned"}


def observe(db, actor, opp, data, cmd):
    if cmd.action == "observe":
        demand(
            data["state"] in ("open", "recurred"),
            409,
            "This problem already has an observation window",
        )
        if data["state"] == "recurred":
            last_event = data["history"][-1]["observed_on"]
            demand(
                cmd.start_on >= date.fromisoformat(last_event),
                422,
                "Start the new window after the last recurrence",
            )
        return {
            "state": "observing",
            "window": {k: v for k, v in payload(cmd).items() if k != "action"},
        }
    demand(data["state"] == "observing", 409, "Register the observation period first")
    start = date.fromisoformat(data["window"]["start_on"])
    end = date.fromisoformat(data["window"]["end_on"])
    demand(
        start <= cmd.observed_on <= datetime.now(ZONE).date(),
        422,
        "Observation is outside the elapsed period",
    )
    if cmd.action == "verified":
        demand(
            cmd.observed_on >= end,
            422,
            "The observation period must finish before verification",
        )
    else:
        pin = cmd.case.model_dump(mode="json")
        source_cases(db, actor, opp, [pin], True)
        used = data["cases"] + [e["case"] for e in data["history"] if e.get("case")]
        demand(
            all(p["id"] != pin["id"] for p in used),
            422,
            "Link a new incident as evidence of recurrence",
        )
    return {"state": cmd.action}


def update(db, actor, oid, kind, rid, cmd):
    opp = delivery.writable(db, actor, oid)
    row, latest = records.lookup(db, actor, opp.space_id, KINDS[kind], rid, oid)
    basis(db, actor, opp, kind, latest.data)
    allowed = {
        "recurrence": ("service",),
        "scope-change": ("delivery", "sa"),
        "risk": OPERATORS,
    }
    team.persona(actor, *allowed[kind])

    def apply(_rid, data):
        if kind == "scope-change":
            changes = change_decision(db, actor, opp, rid, data, cmd)
        elif kind == "risk":
            changes = risk_decision(db, actor, opp, data, cmd)
        else:
            changes = observe(db, actor, opp, data, cmd)
        event = actor_event(actor, **payload(cmd))
        if kind == "scope-change":
            event.update(
                proposed=changes.get("proposed", data["proposed"]),
                impact=changes.get("impact", data["impact"]),
            )
        return {**data, **changes, "history": [*data["history"], event]}

    result = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KINDS[kind],
        object_key=row.object_key,
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )
    return {**result, "basis": basis(db, actor, opp, kind, result["data"])}
