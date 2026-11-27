"""Meeting agendas, delivery material manifests and renewal readiness linked to their project sources."""

from uuid import UUID

from fastapi import HTTPException

from app.models.commercial_identity import CommercialCredential
from app.models.commercial_playbook import PlaybookRevision
from app.services import commercial_business as business
from app.services import commercial_playbook as plans
from app.services import commercial_r7_service as fulfillment
from app.services import commercial_service_cases as cases
from app.services import commercial_work_record as records

KINDS = {
    "agenda": "r8_visit_agenda",
    "handoff": "r8_material_handoff",
    "renewal": "r8_renewal_readiness",
}


def persona(actor, *allowed):
    if actor.persona not in allowed:
        raise HTTPException(403, "This action belongs to another project role")


def plan_for(db, actor, opp, pid):
    plan = db.get(PlaybookRevision, UUID(str(pid)))
    if not plan or plan.opportunity_id != opp.id:
        raise HTTPException(404, "Project action cards unavailable")
    return plans.plan_out(db, actor, opp, plan)


def summarize_plan(plan):
    return {
        "id": plan["id"],
        "revision": plan["revision"],
        "source_id": plan["migration_item_id"],
        "cards": [
            {k: card[k] for k in ("action_type", "title", "evidence", "target_persona")}
            for card in plan["cards"]
        ],
    }


def ticket_at(db, actor, opp, cid, revision):
    current = cases.get(db, actor, opp.id, UUID(str(cid)))
    rec, version = records.lookup(
        db, actor, opp.space_id, cases.KIND, UUID(str(cid)), opp.id, revision
    )
    return current, cases.output(db, actor, opp, records.output(rec, version))


def checklist(case):
    data = case["data"]
    visit = data.get("r7_followup") or {}
    latest = (data.get("r7_replies") or [{}])[-1]
    agreement = data.get("contract") or {}
    return [
        {
            "item": "合同依据",
            "ready": bool(agreement),
            "basis": data.get("contract_ref") or "尚未关联已登记合同",
        },
        {
            "item": "回访安排",
            "ready": bool(visit.get("due_on")),
            "basis": visit.get("due_on") or "尚未安排回访",
        },
        {
            "item": "客户反馈",
            "ready": bool(latest.get("feedback")),
            "basis": latest.get("feedback") or "尚未登记客户反馈",
        },
    ]


def source_view(db, actor, opp, domain, data):
    if domain == "agenda":
        plan = summarize_plan(plan_for(db, actor, opp, data["plan_id"]))
        selected = {c["action_type"]: c for c in plan["cards"]}
        return {**plan, "cards": [selected[k] for k in data["cards"]]}
    if domain == "handoff":
        frozen, item = fulfillment.scope_item(db, actor, opp, data["scope"])
        return {
            "title": item["title"],
            "criteria": item["acceptance_criteria"],
            "digest": frozen["content_digest"],
        }
    current, pinned = ticket_at(db, actor, opp, data["case_id"], data["case_revision"])
    return {
        "title": pinned["data"]["title"],
        "checks": checklist(pinned),
        "current_revision": current["revision"],
    }


def options(db, actor, opp, domain):
    if domain == "agenda":
        return [summarize_plan(p) for p in plans.list_plans(db, actor, opp.id)["items"]]
    if domain == "handoff":
        return fulfillment.scope_choices(db, actor, opp)
    return [
        {
            "id": t["id"],
            "revision": t["revision"],
            "title": t["data"]["title"],
            "checks": checklist(t),
        }
        for t in cases.cases(db, actor, opp.space_id, opp.id)
    ]


def listing(db, actor, oid, domain, offset=0, limit=25, choice_offset=0):
    opp = business._opportunity(db, actor, oid)
    visible = []
    count = 0
    for row in records.documents(db, actor, opp.space_id, KINDS[domain], oid):
        try:
            source = source_view(db, actor, opp, domain, row["data"])
        except HTTPException as exc:
            if exc.status_code not in fulfillment.HIDDEN:
                raise
            continue
        if count >= offset:
            visible.append({**row, "basis": source})
        count += 1
        if len(visible) > limit:
            break
    choices = options(db, actor, opp, domain)
    return {
        "items": visible[:limit],
        "has_more": len(visible) > limit,
        "choices": choices[choice_offset : choice_offset + 25],
        "more_choices": len(choices) > choice_offset + 25,
    }


def archive_item(db, actor, space_id, row, item):
    opp = business._opportunity(db, actor, row.opportunity_id)
    if opp.space_id != space_id:
        raise HTTPException(403, "Project is outside the archive space")
    domain = next((key for key, kind in KINDS.items() if kind == row.kind), None)
    if not domain:
        return None
    source_view(db, actor, opp, domain, item["data"])
    return item


def event(actor, action, note):
    return {
        "at": cases.now(),
        "actor_id": str(actor.user_id),
        "action": action,
        "note": note,
    }


def create(db, actor, oid, domain, cmd):
    opp = fulfillment.writable(db, actor, oid)
    values = cmd.model_dump(
        mode="json", exclude={"idempotency_key", "expected_revision"}
    )
    if cmd.expected_revision != 0:
        raise HTTPException(422, "New records start at revision zero")
    if domain == "agenda":
        persona(actor, cmd.role)
        plan = plan_for(db, actor, opp, cmd.plan_id)
        if len(set(cmd.cards)) != len(cmd.cards) or not set(cmd.cards) <= {
            c["action_type"] for c in plan["cards"]
        }:
            raise HTTPException(422, "Choose distinct cards from this plan")
        values.update(results={}, author=str(actor.user_id))
    elif domain == "handoff":
        persona(actor, "sa")
        source_view(db, actor, opp, domain, values)
        values.update(
            state="submitted",
            author=str(actor.user_id),
            history=[event(actor, "submitted", "")],
        )
    else:
        persona(actor, "service", "sales")
        for role in ("sales", "service"):
            uid = getattr(cmd, role + "_owner_id")
            business._owner(db, actor, opp.space_id, uid)
            if db.get(CommercialCredential, uid).persona != role:
                raise HTTPException(422, "Choose an active owner of the indicated role")
        current = cases.get(db, actor, oid, cmd.case_id)
        values.update(
            tasks={
                r: {"state": "open", "owner": values[r + "_owner_id"]}
                for r in ("sales", "service")
            },
            history=[],
        )

    def build(_rid, _old):
        if domain == "renewal" and current["revision"] != cmd.case_revision:
            raise HTTPException(409, "Service case changed. Reload the checklist")
        return values

    row = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KINDS[domain],
        object_key=records.new_object_key(oid, actor, cmd.idempotency_key),
        command=cmd,
        expected=0,
        create_data=build,
    )
    return {**row, "basis": source_view(db, actor, opp, domain, row["data"])}


def update(db, actor, oid, domain, rid, cmd):
    opp = fulfillment.writable(db, actor, oid)
    rec, ver = records.lookup(db, actor, opp.space_id, KINDS[domain], rid, oid)
    source_view(db, actor, opp, domain, ver.data)

    def apply(_rid, old):
        if domain == "agenda":
            persona(actor, old["role"])
            if old["author"] != str(actor.user_id):
                raise HTTPException(
                    403, "Only the agenda owner records meeting outcomes"
                )
            if cmd.topic not in old["cards"] or cmd.topic in old["results"]:
                raise HTTPException(409, "Topic is absent or already recorded")
            business._owner(db, actor, opp.space_id, cmd.owner_id)
            task = None
            if cmd.disposition == "investigate":
                task = plans.add_assignment(
                    db,
                    actor,
                    oid,
                    origin_key=f"agenda:{rid}:{cmd.topic}",
                    title=cmd.note,
                    owner_id=cmd.owner_id,
                    due_at=deadline(cmd.due_on),
                    playbook_id=UUID(old["plan_id"]),
                )
            result = cmd.model_dump(
                mode="json", exclude={"expected_revision", "idempotency_key", "topic"}
            )
            result.update(
                actor=str(actor.user_id), assignment_id=str(task.id) if task else None
            )
            return {**old, "results": {**old["results"], cmd.topic: result}}
        if len(old["history"]) >= 100:
            raise HTTPException(409, "Record history is full")
        if domain == "handoff":
            if cmd.decision == "resubmit":
                persona(actor, "sa")
                if old["author"] != str(actor.user_id):
                    raise HTTPException(
                        403, "Only the preparer may revise the manifest"
                    )
                if old["state"] != "returned":
                    raise HTTPException(
                        409, "Only a returned manifest can be resubmitted"
                    )
                old.update(
                    materials=cmd.materials,
                    conditions=cmd.conditions,
                    state="submitted",
                )
            else:
                persona(actor, "delivery")
                if old["state"] != "submitted":
                    raise HTTPException(409, "Manifest is not awaiting review")
                old["state"] = "accepted" if cmd.decision == "accept" else "returned"
            old["history"] = [
                *old["history"],
                {
                    **event(actor, cmd.decision, cmd.note),
                    "materials": old["materials"],
                    "conditions": old["conditions"],
                },
            ]
        else:
            persona(actor, cmd.role)
            task = old["tasks"][cmd.role]
            if task["owner"] != str(actor.user_id):
                raise HTTPException(403, "Only the assigned owner may record progress")
            if task["state"] == "done" or task["state"] == cmd.state:
                raise HTTPException(409, "Task already has this state or is complete")
            old["tasks"] = {
                **old["tasks"],
                cmd.role: {**task, "state": cmd.state, "result": cmd.result},
            }
            old["history"] = [
                *old["history"],
                {**event(actor, cmd.state, cmd.result), "role": cmd.role},
            ]
        return old

    row = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KINDS[domain],
        object_key=rec.object_key,
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )
    return {**row, "basis": source_view(db, actor, opp, domain, row["data"])}


def deadline(day):
    from datetime import UTC, datetime, time
    from app.services.commercial_service_clocks import ZONE

    return datetime.combine(day, time(23, 59), tzinfo=ZONE).astimezone(UTC)
