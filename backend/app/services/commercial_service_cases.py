"""Service cases inherit a particular frozen delivery scope on every read and write."""

from datetime import UTC, datetime
from functools import partial
from itertools import chain
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import and_, select, update

from app.models.commercial_identity import CommercialCredential
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision as Revision
from app.services import commercial_knowledge as knowledge
from app.schemas.commercial_business import EvidenceRef, OpportunityCreate
from app.services import (
    commercial_business as business,
    commercial_work_record as records,
)
from app.services import commercial_coordination as coordination
from app.services import commercial_service_shift as shifts
from app.services import commercial_service_amendments as amendments
from app.services.commercial_delivery import frozen_delivery
from app.services.commercial_identity import require_role, utc
from app.services.commercial_runtime import digest
from app.services.commercial_service_clocks import ZONE, clocks

KIND = "service_case"
TRANSITIONS = {
    "wait": ({"open"}, "waiting"),
    "resume": ({"waiting"}, "open"),
    "resolve": ({"open", "waiting"}, "verifying"),
    "verify": ({"verifying"}, "closed"),
    "reopen": ({"closed", "verifying"}, "open"),
}


def now():
    return datetime.now(UTC).isoformat()


def baseline(db, actor, opp, data, read_scope=None):
    load = read_scope or partial(frozen_delivery, db, actor, opp.id)
    frozen = load(
        UUID(data["delivery_id"]),
        data["delivery_revision"],
        data["purpose"],
    )
    if frozen is None:
        raise HTTPException(403, "Frozen scope is unavailable")
    item = next((i for i in frozen["items"] if i["id"] == data["item_id"]), None)
    if not item:
        raise HTTPException(409, "Selected scope item is no longer readable")
    return {
        "title": frozen["title"],
        "item": item["title"],
        "acceptance": item["acceptance_criteria"],
        "revision": frozen["revision"],
        "digest": frozen["content_digest"],
        "open_issues": frozen["open_issues"],
    }


def item_for(items, key):
    item = next((i for i in items if i["id"] == str(key)), None)
    if not item:
        raise HTTPException(404, "Item unavailable")
    return item


def allowed_review(row, user):
    return row["author_id"] == user or (
        row["scope"] == "team"
        and (row["status"] == "approved" or (row["reviewer_id"] == user and row["status"] == "submitted"))
    )


def readable_ref(db, actor, sid, ref):
    if not ref:
        return True
    try:
        knowledge.authorize_sources(db, actor, sid, [ref], allow_historical=True)
        return True
    except HTTPException as exc:
        if exc.status_code not in (403, 404, 409, 410):
            raise
        return False


def output(db, actor, opp, record, read_scope=None, measures=None, *, at=None):
    measured_at = utc(at) if at is not None else datetime.now(UTC)
    # SQLite truncates created_at to seconds. Its own committed event can be a fraction later.
    if at is not None and record["data"]["events"]:
        measured_at = max(measured_at, datetime.fromisoformat(record["data"]["events"][-1]["at"]))
    data = dict(amendments.authorised(db, actor, opp, record["data"]))
    user = str(actor.user_id)
    scope = baseline(db, actor, opp, data, read_scope)
    data["reviews"] = [
        r
        for r in data["reviews"]
        if allowed_review(r, user) and readable_ref(db, actor, opp.space_id, r.get("evidence"))
    ]
    data["expansions"] = [
        candidate
        for candidate in data["expansions"]
        if readable_ref(db, actor, opp.space_id, candidate["evidence"])
    ]
    follow = data.get("r7_followup") or {}
    next_visit_status = follow.get("status")
    if next_visit_status == "pending" and follow["due_on"] < measured_at.astimezone(ZONE).date().isoformat():
        next_visit_status = "overdue"
    handover = shifts.status(db, actor, opp, data, measured_at)
    internal = coordination.summary(db, actor, opp, data, handover, max(measured_at, coordination.now()))
    data.pop("coordination", None)
    return {
        **record,
        **({"coordination": internal} if internal else {}),
        "next_visit_status": next_visit_status,
        "handover": handover,
        "data": data,
        "baseline": scope,
        "clocks": measures if measures is not None else clocks(data, measured_at),
        "opportunity_title": opp.title,
    }


def cases(db, actor, space_id, oid=None):
    from app.services.commercial_service_queue import page

    return page(db, actor, space_id, oid=oid)["items"]


def archive_item(db, actor, sid, record, item):
    if record.kind not in {"service_contract", "service_candidate_duplicate"}:
        return None
    opp = business._opportunity(db, actor, record.opportunity_id)
    if opp.space_id != sid:
        raise HTTPException(403, "Project unavailable")
    if record.kind == "service_candidate_duplicate":
        entry = item["data"]
        get(db, actor, opp.id, UUID(entry["case_id"]))
        if not readable_ref(db, actor, sid, entry["evidence"]):
            raise HTTPException(403, "Evidence unavailable")
    return item


def contracts(db, actor, oid):
    opp = business._opportunity(db, actor, oid)
    return records.documents(db, actor, opp.space_id, "service_contract", oid)


def save_contract(db, actor, oid, cmd):
    opp = business._opportunity(db, actor, oid, "editor")
    key = digest([str(oid), cmd.contract_ref.strip().casefold()])
    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind="service_contract",
        object_key=key,
        command=cmd,
        expected=cmd.expected_revision,
        role="editor",
        create_data=lambda *_: {
            **cmd.model_dump(mode="json", exclude={"expected_revision", "idempotency_key"}),
            "account_id": str(opp.account_id),
            "opportunity_id": str(opp.id),
        },
    )


def create(db, actor, oid, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    data = cmd.model_dump(mode="json", exclude={"idempotency_key"})
    data.update(account_id=str(opp.account_id), temporary_owner_id=str(cmd.owner_id),
                contract_origin="manual" if cmd.contract_ref else "absent")
    if cmd.contract:
        terms = shifts.terms(db, actor, opp, data["contract"], latest=False)
        if cmd.sla_minutes is not None or cmd.contract_ref:
            raise HTTPException(422, "Choose either the registered contract or manually entered terms")
        data.update(
            contract_terms=terms, contract_origin="registered",
            **{k: terms[k] for k in ("contract_ref", "sla_minutes", "calendar", "pause_while_waiting")},
        )
    baseline(db, actor, opp, data)
    business._owner(db, actor, opp.space_id, cmd.owner_id)
    data.update(
        state="open",
        reviews=[],
        expansions=[],
        crm={},
        events=[
            {
                "action": "open",
                "state": "open",
                "actor_id": str(actor.user_id),
                "note": cmd.impact,
                "owner_id": str(cmd.owner_id),
                "at": now(),
            }
        ],
    )
    rec = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=records.new_object_key(oid, actor, cmd.idempotency_key),
        command=cmd,
        expected=0,
        create_data=lambda _id, _old: data,
    )
    return output(db, actor, opp, rec, at=rec["created_at"])


def get(db, actor, oid, cid):
    opp = business._opportunity(db, actor, oid)
    rec, ver = records.lookup(db, actor, opp.space_id, KIND, cid, oid)
    return output(db, actor, opp, records.output(rec, ver))


def event_result(db, actor, oid, cid, request_id):
    """A read-only, actor-local receipt. Do not return event text or allow replay here."""
    opp = business._opportunity(db, actor, oid, "reviewer")
    _, current = records.lookup(db, actor, opp.space_id, KIND, cid, oid)
    baseline(db, actor, opp, current.data)
    event = db.scalar(select(Revision).where(
        Revision.record_id == cid, Revision.actor_id == actor.user_id, Revision.request_key == str(request_id),
    ))
    if not event:
        return {"status": "not_submitted"}
    if event.revision < 2:
        return {"status": "unknown"}
    _, previous = records.lookup(db, actor, opp.space_id, KIND, cid, oid, event.revision - 1)
    events = event.data["events"]
    if len(events) != len(previous.data["events"]) + 1 or events[-1]["actor_id"] != str(actor.user_id):
        return {"status": "unknown"}
    return {"status": "committed", "revision": event.revision}


def write(db, actor, oid, cid, cmd, apply):
    opp = business._opportunity(db, actor, oid, "reviewer")
    rec, ver = records.lookup(db, actor, opp.space_id, KIND, cid, oid)
    baseline(db, actor, opp, ver.data)

    def update(_id, data):
        apply(db, actor, opp, cid, data, cmd)
        return data

    result = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=rec.object_key,
        command=cmd,
        expected=cmd.expected_revision,
        create_data=update,
    )
    # Return clocks as of the committed revision on both the first write and a later retry.
    return output(db, actor, opp, result, at=result["created_at"])


def owner_or_manager(db, actor, opp, data):
    if str(actor.user_id) != data["owner_id"]:
        require_role(db, opp.space_id, actor, "owner")


def event(db, actor, opp, cid, data, cmd):
    owner_or_manager(db, actor, opp, data)
    previous = data["owner_id"]
    if cmd.action == "respond" and any(
        e["action"] in ("respond", "resolve") or (e["action"] == "wait" and e.get("wait_target") != "internal")
        for e in data["events"]
    ):
        raise HTTPException(422 if cmd.skill_ref else 409, "本单已有首响，请改为回访记录")
    at = datetime.fromisoformat(now())
    event_extra = {}
    if cmd.action == "link_contract" and data.get("contract"):
        raise HTTPException(409, "已有合同请按补充条款重算")
    if cmd.action == "clock_warning":
        result = clocks(amendments.authorised(db, actor, opp, data), at)
        amendments.warn(data, result, cid, actor, cmd, at)
        return
    if cmd.action == "amend_terms":
        amendments.addendum(db, actor, opp, cid, data, cmd, at)
    if cmd.action == "approve_pause":
        event_extra["pause_window"] = amendments.approve(
            db, actor, opp, data, cmd.pause_window.model_dump(mode="json"), at)
    if cmd.action == "wait":
        event_extra["wait_target"] = cmd.wait_target or "customer"
    if cmd.action in ("accept_shift", "return_shift", "link_contract"):
        shifts.apply(db, actor, opp, data, cmd)
    elif cmd.action == "assign":
        if data["state"] == "closed":
            raise HTTPException(409, "Reopen the case before assigning")
        business._owner(db, actor, opp.space_id, cmd.owner_id)
        if previous == str(cmd.owner_id):
            raise HTTPException(409, "请指定另一位接班人")
        if data.get("shift", {}).get("received"):
            data["temporary_owner_id"] = previous
        data.setdefault("temporary_owner_id", previous)
        data.pop("shift", None)
        data["owner_id"] = str(cmd.owner_id)
    elif cmd.action in TRANSITIONS:
        old, target = TRANSITIONS[cmd.action]
        if data["state"] not in old:
            raise HTTPException(409, "Transition unavailable for this state")
        data["state"] = target
    elif cmd.action == "respond" and data["state"] == "closed":
        raise HTTPException(409, "Closed case")
    data["events"] = [
        *data["events"],
        {
            "at": at.isoformat(),
            **event_extra,
            "state": data["state"],
            "action": cmd.action,
            "actor_id": str(actor.user_id),
            "note": cmd.note,
            "owner_id": data["owner_id"],
            **({"previous_owner_id": previous} if cmd.action == "assign" else {}),
            **({"received": data["shift"]["received"],"read_revision": cmd.expected_revision}
               if cmd.action == "accept_shift" else {}),
            **({"proof_owner_id": str(cmd.proof_owner_id)} if cmd.proof_owner_id else {}),
        },
    ]


def review(db, actor, opp, cid, data, cmd):
    user = str(actor.user_id)
    items = [dict(r) for r in data["reviews"]]
    row = item_for(items, cmd.review_id) if cmd.review_id else None
    if row and not allowed_review(row, user):
        raise HTTPException(404, "Review unavailable")
    if cmd.action in ("draft", "submit"):
        if row:
            if row["author_id"] != user or row["status"] not in ("draft", "returned"):
                raise HTTPException(409, "Only the author can revise their draft")
            if row["scope"] == "private" and cmd.scope == "team":
                raise HTTPException(409, "Create a separate review using team-authorized material")
        else:
            row = {"id": str(uuid4()), "author_id": user}
            items.append(row)
        if cmd.evidence:
            business.validate_ref(db, actor, opp.space_id, cmd.evidence)
            row["evidence"] = cmd.evidence.model_dump(mode="json")
        elif row.get("evidence") and not readable_ref(db, actor, opp.space_id, row["evidence"]):
            raise HTTPException(403, "Review evidence no longer available")
        if cmd.reviewer_id:
            business._owner(db, actor, opp.space_id, cmd.reviewer_id)
            if str(cmd.reviewer_id) == user:
                raise HTTPException(422, "Review requires a second person")
        if cmd.action == "submit" and data["state"] != "closed":
            raise HTTPException(409, "Verify a resolution before proposing reusable experience")
        row.update(
            cmd.model_dump(
                mode="json",
                include={
                    "cause",
                    "measure",
                    "verification",
                    "remaining",
                    "conditions",
                    "reviewer_id",
                    "scope",
                },
            )
        )
        row.update(status="submitted" if cmd.action == "submit" else "draft", updated_at=now())
        if cmd.action == "submit":
            row["submitted_verification"] = next(
                e["at"] for e in reversed(data["events"]) if e["action"] == "verify"
            )
    else:
        if (
            not row
            or row["status"] != "submitted"
            or row["reviewer_id"] != user
            or row["author_id"] == user
        ):
            raise HTTPException(403, "Only the assigned independent reviewer may decide")
        if cmd.action == "approve":
            if row.get("evidence"):
                business.validate_ref(db, actor, opp.space_id, EvidenceRef.model_validate(row["evidence"]))
            last_verified = next(
                (e["at"] for e in reversed(data["events"]) if e["action"] == "verify"),
                None,
            )
            if data["state"] != "closed" or row.get("submitted_verification") != last_verified:
                raise HTTPException(
                    409,
                    "The case changed. Return the review for verification against the latest closure.",
                )
        row.update(
            status="approved" if cmd.action == "approve" else "returned",
            decision=cmd.reason,
            updated_at=now(),
        )
    data["reviews"] = items


class DuplicateCandidate(Exception):
    def __init__(self, ref):
        self.ref = ref


def submit_candidate(db, actor, oid, cid, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    key = digest([str(actor.user_id), str(cid), cmd.idempotency_key])
    if cmd.action == "suggest":
        prior = db.execute(
            select(WorkRecord, Revision)
            .join(
                Revision,
                and_(Revision.record_id == WorkRecord.id, Revision.revision == WorkRecord.revision),
            )
            .where(
                WorkRecord.kind == "service_candidate_duplicate",
                WorkRecord.space_id == opp.space_id,
                WorkRecord.opportunity_id == oid,
                WorkRecord.object_key == key,
            )
        ).first()
        if prior:
            record, version = prior
            archive_item(db, actor, opp.space_id, record, records.output(record, version))
            if version.request_digest != digest(cmd.model_dump(mode="json")):
                raise HTTPException(409, "This key was used with different input")
            raise HTTPException(409, {"code": "duplicate_service_candidate"})
    try:
        return write(db, actor, oid, cid, cmd, expansion)
    except DuplicateCandidate as duplicate:
        ref = duplicate.ref
        business.validate_ref(db, actor, opp.space_id, ref)
        records.write(
            db,
            actor,
            space_id=opp.space_id,
            opportunity_id=oid,
            kind="service_candidate_duplicate",
            object_key=key,
            command=cmd,
            expected=0,
            create_data=lambda *_: {
                "case_id": str(cid),
                "evidence": ref.model_dump(mode="json"),
                "at": now(),
            },
        )
        raise HTTPException(409, {"code": "duplicate_service_candidate"}) from None


def expansion(db, actor, opp, cid, data, cmd):
    items = [dict(i) for i in data["expansions"]]
    if cmd.action == "suggest":
        ref = cmd.evidence
        if cmd.review_id:
            row = item_for(data["reviews"], cmd.review_id)
            if (
                row["status"] != "approved"
                or row["scope"] != "team"
                or not row.get("evidence")
                or not allowed_review(row, str(actor.user_id))
            ):
                raise HTTPException(
                    409, "Choose an independently reviewed follow-up with authorized evidence"
                )
            ref = EvidenceRef.model_validate(row["evidence"])
            if cmd.evidence and cmd.evidence != ref:
                raise HTTPException(422, "Use the evidence authorized for this follow-up")
        signal = business.validate_ref(db, actor, opp.space_id, ref)
        if signal["id"] == str(opp.signal_id):
            raise HTTPException(
                422,
                "Use evidence of the new need, separate from the initial opportunity",
            )
        business._owner(db, actor, opp.space_id, cmd.owner_id)
        credential = db.scalar(
            select(CommercialCredential).where(CommercialCredential.user_id == cmd.owner_id)
        )
        if not credential or credential.persona != "sales":
            raise HTTPException(422, "Assign an active sales colleague")
        key = digest([cmd.kind, cmd.department.strip().casefold(), signal["id"]])
        # Serialize this business identity across cases and service revisions of the same customer.
        db.execute(
            update(business.Account)
            .where(business.Account.id == opp.account_id)
            .values(revision=business.Account.revision)
        )
        histories = db.scalars(
            select(Revision.data)
            .join(
                WorkRecord,
                and_(Revision.record_id == WorkRecord.id, Revision.revision == WorkRecord.revision),
            )
            .join(business.Opportunity, business.Opportunity.id == WorkRecord.opportunity_id)
            .where(
                WorkRecord.space_id == opp.space_id,
                WorkRecord.kind == KIND,
                WorkRecord.id != cid,
                business.Opportunity.account_id == opp.account_id,
            )
        )
        if any(
            r["key"] == key and r["status"] != "returned"
            for group in chain([items], (h["expansions"] for h in histories))
            for r in group
        ):
            raise DuplicateCandidate(ref)
        items.append(
            {
                **cmd.model_dump(
                    mode="json",
                    exclude={
                        "action",
                        "candidate_id",
                        "decision_reason",
                        "expected_revision",
                        "idempotency_key",
                    },
                ),
                "id": str(uuid4()),
                "evidence": ref.model_dump(mode="json"),
                "key": key,
                "proposed_by": str(actor.user_id),
                "status": "proposed",
                "created_at": now(),
            }
        )
    else:
        cand = item_for(items, cmd.candidate_id)
        if cand["owner_id"] != str(actor.user_id) or actor.persona != "sales":
            raise HTTPException(403, "Only the assigned salesperson can accept or return this candidate")
        if cand["status"] != "proposed":
            raise HTTPException(409, "Candidate already decided")
        ref = EvidenceRef.model_validate(cand["evidence"])
        if cmd.action == "accept":
            signal = business.validate_ref(db, actor, opp.space_id, ref)
            # The new opportunity can be read independently of service material.
            # Its public-facing fields therefore use only the chosen signal.
            new = business.create_opportunity(
                db,
                actor,
                OpportunityCreate(
                    space_id=opp.space_id,
                    account_id=opp.account_id,
                    signal_id=ref.signal_id,
                    title=signal["title"][:240],
                    owner_id=actor.user_id,
                    next_action="与客户核实新增需求及适用范围",
                    reason="销售已接收服务跟进线索",
                    idempotency_key="service-candidate-" + cand["id"],
                ),
                commit=False,
            )
            cand["opportunity_id"] = new["id"]
        else:
            business._signal(db, actor, ref.signal_id, opp.space_id)
        cand.update(
            status="accepted" if cmd.action == "accept" else "returned",
            decision_reason=cmd.decision_reason,
            decided_at=now(),
        )
    data["expansions"] = items


def crm_import(db, actor, opp, cid, data, cmd):
    owner_or_manager(db, actor, opp, data)
    previous = data["crm"]
    imported = cmd.model_dump(
        mode="json",
        include={"external_id", "external_revision", "remote_status", "remote_impact"},
    )
    if previous.get("intent", {}).get("status") in ("proposed", "approved", "unknown"):
        raise HTTPException(409, "Complete or reconcile the open writeback intent before reimporting")
    if previous and previous["external_id"] != cmd.external_id:
        raise HTTPException(409, "Resolve the external record identity before remapping")
    if previous and previous["external_revision"] == cmd.external_revision:
        if any(previous[k] != v for k, v in imported.items()):
            raise HTTPException(409, "External revision content differs")
    prior_local = previous.get("local_status")
    prior_remote = previous.get("remote_status")
    conflict = bool(previous.get("conflict")) or bool(
        previous
        and prior_local != data["state"]
        and prior_remote != cmd.remote_status
        and cmd.remote_status != data["state"]
    )
    if cmd.remote_status == data["state"]:
        conflict = False
    data["crm"] = {
        **previous,
        **imported,
        "local_status": data["state"],
        "conflict": conflict,
        "status_diff": cmd.remote_status != data["state"],
        "impact_diff": cmd.remote_impact != data["impact"],
        "external_write_enabled": False,
        "synced": False,
        "at": now(),
    }
