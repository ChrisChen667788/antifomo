"""Human decision records and project-specific practice, using immutable work revisions."""

from typing import Annotated, Literal
from uuid import UUID, uuid4
import re
import unicodedata

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, Field, model_serializer, model_validator
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models.commercial_playbook import ActionAssignment, PlaybookRevision
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.schemas.commercial_business import EvidenceRef
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_clause_coaching as clause_coaching
from app.services import commercial_intelligence as intelligence
from app.services import commercial_knowledge as knowledge
from app.services import commercial_signal_evidence as evidence
from app.services.commercial_meeting_guide import authorize_package_pin, meeting_guide
from app.services import commercial_playbook as plans
from app.services import commercial_work_record as records
from app.services.commercial_business import _opportunity, _owner, validate_ref
from app.services.commercial_identity import Principal, current_principal, require_role
from app.services.commercial_runtime import digest
from app.services.commercial_r7_sales import require_open_space

router = APIRouter(prefix="/api/commercial/opportunities/{oid}", tags=["commercial-decision-reviews"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Text = Annotated[str, Field(min_length=1, max_length=2500, pattern=r"\S")]
ReviewRole = Literal["sales", "sa", "product", "manager", "delivery", "service"]
PracticeRole = Literal["sales", "sa"]
Scenario = Literal["first_meeting", "objection"]


class Command(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120)


from app.services import commercial_poc_start as starting


class NewReview(Command):
    basis: starting.Basis | None = None
    question: Text
    requested_roles: list[ReviewRole] = Field(min_length=1, max_length=6)
    independent_round: bool = False
    decision_owner_id: UUID | None = None
    base_playbook_id: UUID | None = None

    @model_serializer(mode="wrap")
    def keep_legacy_request_shape(self, handler):
        data = handler(self)
        if self.basis is None:
            data.pop("basis", None)
        if not self.independent_round:
            data.pop("independent_round", None)
        return data


class Amendment(Command):
    expected_revision: int = Field(ge=1)


class KnowledgeRef(StrictModel):
    entry_id: UUID
    entry_revision: int = Field(ge=1)


class MeetingRef(StrictModel):
    meeting_id: UUID
    meeting_revision: int = Field(ge=1)


class Opinion(Amendment):
    role: ReviewRole
    position: Literal["support", "oppose", "defer"]
    reason: Text
    counter_evidence: str = Field(default="", max_length=2000)
    gap: str = Field(default="", max_length=2000)
    next_action: str = Field(default="", max_length=2000)
    references: list[EvidenceRef | KnowledgeRef | MeetingRef] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def traceable(self):
        if not self.references and not self.gap.strip():
            raise ValueError("Cite evidence or identify a concrete evidence gap")
        return self


class Decision(Amendment):
    action_owner_id: UUID | None = None
    due_at: AwareDatetime | None = None
    dissent_resolution: str = Field(default="", max_length=2000)
    choice: Literal["adopt", "defer", "decline"]
    reason: Text
    next_action: Text

    @model_serializer(mode="wrap")
    def keep_legacy_request_shape(self, handler):
        data = handler(self)
        for key in ("action_owner_id", "due_at", "dissent_resolution"):
            if not data.get(key):
                data.pop(key, None)
        return data


class Practice(Command):
    role: PracticeRole
    scenario: Scenario
    meeting_id: UUID | None = None
    answers: dict[str, str] = Field(max_length=10)
    bid_id: UUID | None = None
    row_id: UUID | None = None
    bid_revision: int | None = Field(default=None, gt=0)

    @model_serializer(mode="wrap")
    def preserve_existing_receipts(self, handler):
        data = handler(self)
        for key in ("bid_id", "row_id", "bid_revision"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


class FirstVisit(Command):
    role: PracticeRole
    bid_id: UUID
    row_id: UUID
    bid_revision: int = Field(ge=1)
    working_note: str = Field(default="", max_length=2500)
    question: Text
    next_action: str = Field(min_length=1, max_length=400, pattern=r"\S")
    owner_id: UUID
    due_at: AwareDatetime


class Feedback(Amendment):
    field: str = Field(min_length=1, max_length=120)
    comment: Text


def references(db, actor, opp, refs, *, for_use=False):
    excerpts = []
    for ref in refs:
        if "signal_id" in ref:
            current = knowledge.authorize_sources(
                db, actor, opp.space_id, [ref], allow_historical=not for_use
            )
            excerpts.append({"label": "公告原文" if current else "更正前的公告原文", "quote": ref["quote"]})
        elif "entry_id" in ref:
            entry = knowledge.pinned(
                db,
                actor,
                opp.space_id,
                UUID(ref["entry_id"]),
                ref["entry_revision"],
                opportunity_id=opp.id,
                for_use=for_use,
            )
            excerpts.append(
                {
                    "label": f"{entry['data']['title']} · 第 {entry['revision']} 版",
                    "quote": entry["data"]["body"][:500],
                    "usable": entry["usable"],
                }
            )
        else:
            _, meeting = records.lookup(
                db,
                actor,
                opp.space_id,
                "meeting",
                UUID(ref["meeting_id"]),
                opp.id,
                version=ref["meeting_revision"],
            )
            excerpts.append(
                {
                    "label": f"拜访记录 · 第 {meeting.revision} 版",
                    "quote": meeting.data.get("customer_facts", "")[:500],
                }
            )
    return excerpts


def check_base(db, actor, opp, plan_id):
    if plan_id:
        plan = db.get(PlaybookRevision, UUID(str(plan_id)))
        if not plan or plan.opportunity_id != opp.id:
            raise HTTPException(404, "Base plan outside current project")
        plans.plan_out(db, actor, opp, plan)


def readable(db, actor, opp, item):
    data = item["data"]
    starting.live(db, actor, opp, data)
    check_base(db, actor, opp, data.get("base_playbook_id"))
    received = data.get("opinions", [])
    waiting = bool(
        data.get("independent_round") and set(data["requested_roles"]) - {v["role"] for v in received}
    )
    if waiting:
        received = [opinion for opinion in received if opinion["actor_id"] == str(actor.user_id)]
    opinions = []
    for opinion in received:
        try:
            excerpts = references(db, actor, opp, opinion["references"])
        except HTTPException as exc:
            if (
                not data.get("independent_round")
                or data.get("decision")
                or exc.status_code not in (403, 404, 409)
            ):
                raise
            # One inaccessible contribution must not prevent a colleague's independent submission.
            continue
        opinions.append({**opinion, "evidence_excerpts": excerpts})
    view = {**data, "opinions": opinions}
    if data.get("independent_round"):
        view.update(
            waiting_for_opinions=waiting,
            opinion_count=len(data.get("opinions", [])),
            withheld_opinions=len(received) - len(opinions),
            show_discussion=False if waiting else data["show_discussion"],
        )
    decision = data.get("decision") or {}
    if decision.get("assignment_id"):
        task = db.get(ActionAssignment, UUID(decision["assignment_id"]), populate_existing=True)
        if task and task.opportunity_id == opp.id:
            view["decision"] = {
                **decision,
                "current_owner_id": str(task.owner_id) if task.owner_id else None,
                "assignment_status": task.status,
                "current_due_at": plans.utc(task.due_at).isoformat() if task.due_at else None,
                "current_acknowledged": bool(
                    task.owner_id and decision.get("acknowledged_by") == str(task.owner_id)
                ),
            }
    if data.get("comparison_plan"):
        view["council"] = starting.council.project(view)
    return {**item, "data": view}


@router.get("/decision-reviews")
def review_list(oid: UUID, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    result = []
    for item in records.documents(db, actor, opp.space_id, "decision_review", oid):
        try:
            result.append(readable(db, actor, opp, item))
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409):
                raise
    return {"items": result}


@router.post("/decision-reviews")
def open_review(oid: UUID, payload: NewReview, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    require_open_space(db, opp.space_id)
    if payload.independent_round:
        if len(set(payload.requested_roles)) < 2:
            raise HTTPException(422, "Invite at least two different roles for independent opinions")
    decision_owner = payload.decision_owner_id or actor.user_id
    _owner(db, actor, opp.space_id, decision_owner)
    check_base(db, actor, opp, payload.base_playbook_id)
    question = re.sub(r"[\s？?。]+", "", unicodedata.normalize("NFKC", payload.question).casefold())
    if not question:
        raise HTTPException(422, "Enter a decision question")
    data = {
        "question": payload.question,
        "requested_roles": list(dict.fromkeys(payload.requested_roles)),
        "independent_round": payload.independent_round,
        "decision_owner_id": str(decision_owner),
        "base_playbook_id": str(payload.base_playbook_id) if payload.base_playbook_id else None,
        "status": "open",
        "opinions": [],
        "decision": None,
        "show_discussion": False,
    }
    if payload.basis:
        if not payload.independent_round or set(payload.requested_roles) != starting.reviewers(payload.basis.model_dump()):
            raise HTTPException(422, "比较方案需销售、售前、产品、交付分别审阅，普通验证保留原四岗")
        bound = starting.bind(db, actor, opp, payload.basis)
        if payload.question != bound["question"]:
            raise HTTPException(409, "问题已变化，请重新核实")
        data.update(**bound, basis_digest=digest(bound))
        question = data["basis_digest"]
    item = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind="decision_review",
        object_key=digest([str(oid), question]),
        command=payload,
        expected=0,
        create_data=lambda *_: data,
    )
    return readable(db, actor, opp, item)


def review_for(db, actor, opp, rid, *, writing=False):
    record, rev = records.lookup(db, actor, opp.space_id, "decision_review", rid, opp.id)
    if writing:
        require_open_space(db, opp.space_id)
    readable(db, actor, opp, records.output(record, rev))
    return record


def valid_role(db, actor, opp, role):
    if role == "manager":
        require_role(db, opp.space_id, actor, "owner")
    elif actor.persona != role:
        raise HTTPException(403, "Submit under your own workspace persona")


@router.post("/decision-reviews/{rid}/opinions")
def opinion(oid: UUID, rid: UUID, payload: Opinion, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    record = review_for(db, actor, opp, rid, writing=True)
    valid_role(db, actor, opp, payload.role)
    refs = [r.model_dump(mode="json") for r in payload.references]
    references(db, actor, opp, refs, for_use=True)

    def add(_id, old):
        if old["status"] != "open" or payload.role not in old["requested_roles"]:
            raise HTTPException(409, "Review closed or role was not requested")
        opinions = old["opinions"]
        if old.get("independent_round"):
            if any(v["role"] == payload.role for v in opinions):
                raise HTTPException(409, "This role has already submitted its independent opinion")
        if any(v["actor_id"] == str(actor.user_id) and v["role"] != payload.role for v in opinions):
            raise HTTPException(409, "Use a separate participant for each requested role")
        trace = {
            "actor_id": str(actor.user_id),
            **payload.model_dump(mode="json", exclude={"idempotency_key", "expected_revision"}),
        }
        remaining = [v for v in opinions if (v["role"], v["actor_id"]) != (payload.role, str(actor.user_id))]
        remaining.append(trace)
        expand = len({v["position"] for v in remaining}) > 1 or any(
            v["gap"] or v["counter_evidence"] for v in remaining
        )
        return {**old, "opinions": remaining, "show_discussion": expand}

    result = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=record.kind,
        object_key=record.object_key,
        command=payload,
        expected=payload.expected_revision,
        create_data=add,
    )
    return readable(db, actor, opp, result)


@router.post("/decision-reviews/{rid}/decision")
def decide(oid: UUID, rid: UUID, payload: Decision, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    record = review_for(db, actor, opp, rid, writing=True)
    plans.locked_opp(db, actor, oid)

    def finish(_id, old):
        starting.live(db, actor, opp, old)
        if old["decision_owner_id"] != str(actor.user_id):
            raise HTTPException(403, "Only the designated decision owner can record the decision")
        if old["status"] != "open":
            raise HTTPException(409, "Decision already recorded")
        if not old["opinions"]:
            raise HTTPException(409, "Collect the requested evidence and opinions first")
        decision = {
            "choice": payload.choice,
            "reason": payload.reason,
            "next_action": payload.next_action,
            "actor_id": str(actor.user_id),
            "draft_id": None,
        }
        if old.get("independent_round"):
            if set(old["requested_roles"]) - {v["role"] for v in old["opinions"]}:
                raise HTTPException(409, "Collect each invited role's independent opinion before deciding")
            if len({v["position"] for v in old["opinions"]}) > 1 and not payload.dissent_resolution.strip():
                raise HTTPException(422, "Record how the differing positions affected the decision")
            if payload.choice != "adopt":
                for opinion in old["opinions"]:
                    references(db, actor, opp, opinion["references"])
            if not payload.action_owner_id or not payload.due_at:
                raise HTTPException(422, "Assign the follow-up action and its due time")
            assignment = plans.add_assignment(
                db,
                actor,
                oid,
                origin_key=f"strategy-review:{rid}",
                title=payload.next_action,
                owner_id=payload.action_owner_id,
                due_at=payload.due_at,
            )
            decision.update(
                action_owner_id=str(payload.action_owner_id),
                assignment_id=str(assignment.id),
                due_at=payload.due_at.isoformat(),
                dissent_resolution=payload.dissent_resolution.strip(),
            )
        if payload.choice == "adopt":
            missing = set(old["requested_roles"]) - {v["role"] for v in old["opinions"]}
            if missing:
                raise HTTPException(
                    409, "An invited role has not contributed; defer or collect the missing opinion"
                )
            for v in old["opinions"]:
                references(db, actor, opp, v["references"], for_use=True)
            draft = WorkRecord(
                id=uuid4(),
                space_id=opp.space_id,
                opportunity_id=oid,
                kind="decision_plan_draft",
                object_key=str(rid),
                revision=1,
            )
            db.add(draft)
            db.flush()
            draft_data = {
                "review_id": str(rid),
                "decision_revision": payload.expected_revision + 1,
                "status": "draft",
                "base_playbook_id": old.get("base_playbook_id"),
                "question": old["question"],
                "reason": payload.reason,
                "next_action": payload.next_action,
            }
            db.add(
                WorkRecordRevision(
                    record_id=draft.id,
                    revision=1,
                    actor_id=actor.user_id,
                    request_key=payload.idempotency_key,
                    request_digest=digest(draft_data),
                    data=draft_data,
                )
            )
            decision["draft_id"] = str(draft.id)
        return {**old, "status": "decided", "decision": decision}

    result = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=record.kind,
        object_key=record.object_key,
        command=payload,
        expected=payload.expected_revision,
        create_data=finish,
    )
    return readable(db, actor, opp, result)


@router.get("/decision-drafts")
def drafts(oid: UUID, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    result = []
    for item in records.documents(db, actor, opp.space_id, "decision_plan_draft", oid):
        try:
            review_for(db, actor, opp, UUID(item["data"]["review_id"]))
        except HTTPException as exc:
            if exc.status_code in (403, 404, 409):
                continue
            raise
        result.append(item)
    return {"items": result}


OBJECTIONS = {
    "sales": [
        "客户顾虑是投入、预算还是采购时间？",
        "谁需要看到哪些证据才能继续？",
        "双方接下来核对哪一项，谁负责？",
    ],
    "sa": [
        "质疑对应哪种数据、接口或部署前提？",
        "现有测试覆盖了哪些环境，有何反例？",
        "用哪些指标验证，失败后如何处理？",
    ],
}
KEYS = {"sales": ["need", "stakeholders", "follow_up"], "sa": ["data", "interface", "acceptance"]}


def clause_practice(db, actor, oid, role, scenario, bid_id, row_id):
    from app.services.commercial_r7_radar import bid_options

    if not bid_id or not row_id:
        raise HTTPException(422, "Select both the package and its requirement")
    opp = _opportunity(db, actor, oid)
    package = next((b for b in bid_options(db, actor, oid)["items"] if b["bid_id"] == str(bid_id)), None)
    row = next((r for r in package["rows"] if r["id"] == str(row_id)), None) if package else None
    if not row:
        raise HTTPException(404, "Package requirement unavailable")
    subject = f"{package['package_key']} · {row['label']}"
    description = f"{row['label']} {row['quote']}"
    kind = clause_coaching.document_kind(description) or clause_coaching.document_kind(
        (row.get("requirement_ref") or {}).get("quote", "")
    )
    questions, materials, follow_up = clause_coaching.interview(kind, role, objection=scenario == "objection")
    if package["terminated"]:
        questions = ["哪份公告确认本包已终止，终止范围是否涉及其他包？",
                     "先前准备的哪些材料仍可获准留存，哪些停止使用？",
                     "由谁通知相关经办人并登记终止依据？"]
        follow_up = "本包已终止，请核实终止范围并记录影响。"
        materials = ["本包终止公告和待归档的办理记录"]
    return {
        "opportunity_title": opp.title, "questions": questions, "current_next_action": follow_up,
        "source_refs": [ref for ref in (row.get("requirement_ref"), row.get("proof_ref")) if ref],
        "source_revision_id": None, "source_signal_id": None,
        "bid_context_ref": {"id": package["bid_id"], "revision": package["bid_revision"], "row_id": row["id"]},
        "guide_mode": "source_linked", "objection_context": subject,
        "clause": {"package": package["package_key"], "label": row["label"], "quote": row["quote"],
                   "requirement_ref": row.get("requirement_ref"), "attachment_id": row.get("attachment_id"),
                   "attachment_signal_id": row.get("attachment_signal_id"), "ended": package["terminated"],
                   "gap": row.get("gap"), "state": row["state"]},
        "materials": materials,
        "completion": ["记录原文、证据缺口和下一位经办人"], "people": ["采购经办人", "本条复核人"],
    }


@router.get("/coaching")
def guide(
    oid: UUID, role: PracticeRole, scenario: Scenario, db: DB, actor: Actor,
    meeting_id: UUID | None = None, bid_id: UUID | None = None, row_id: UUID | None = None
):
    focused = bool(bid_id or row_id)
    prep = clause_practice(db, actor, oid, role, scenario, bid_id, row_id) if focused else meeting_guide(db, actor, oid, role)
    context = {}
    if meeting_id and prep["guide_mode"] == "source_linked":
        opp = _opportunity(db, actor, oid)
        _, meeting = records.lookup(db, actor, opp.space_id, "meeting", meeting_id, oid)
        context = {
            k: meeting.data.get(k)
            for k in ("customer_facts", "unconfirmed", "next_contact", "next_action", "comments")
        }
    questions = list(prep["questions"] if focused or scenario == "first_meeting" else OBJECTIONS[role])
    if scenario == "objection" and not focused:
        topic = ((context.get("unconfirmed") or "").strip() or prep["objection_context"])[:100]
        if topic:
            questions[0] = (
                f"针对“{topic}”，客户担心投入时点、预算还是采购条件？"
                if role == "sales"
                else f"针对“{topic}”，质疑的是哪项数据、接口前提或验证结果？"
            )
    return {
        "role": role,
        "scenario": scenario,
        "opportunity_title": prep["opportunity_title"],
        "next_action": prep["current_next_action"],
        "source_refs": prep["source_refs"],
        "bid_context_ref": prep.get("bid_context_ref"),
        "source_revision_id": prep["source_revision_id"],
        "source_signal_id": prep["source_signal_id"],
        "guide_mode": prep["guide_mode"],
        "meeting_id": str(meeting_id) if context else None,
        "targets": [{"key": k, "question": q} for k, q in zip(KEYS[role], questions)],
        "materials": prep["materials"],
        "completion": prep["completion"],
        "people": prep["people"],
        "meeting_context": context,
        "manager_comments": context.get("comments") or [],
    }


def readable_practice(db, actor, opp, item):
    data = item["data"]
    if data.get("source_signal_id"):
        if data["source_signal_id"] != str(opp.signal_id):
            raise HTTPException(403, "This practice was prepared for a different project source")
        evidence = intelligence.get_evidence(db, actor, UUID(data["source_revision_id"]))
        if evidence["space_id"] != str(opp.space_id):
            raise HTTPException(403, "Practice source outside this space")
        knowledge.authorize_sources(db, actor, opp.space_id, data["source_refs"], allow_historical=True)
    if data.get("bid_context_ref"):
        authorize_package_pin(db, actor, opp, data["bid_context_ref"])
    if data.get("meeting_id"):
        records.lookup(db, actor, opp.space_id, "meeting", UUID(data["meeting_id"]), opp.id)
    return item


@router.get("/coaching/first-visits")
def first_visits(oid: UUID, bid_id: UUID, row_id: UUID, db: DB, actor: Actor, role: PracticeRole = "sales"):
    opp = _opportunity(db, actor, oid)
    items = []
    for item in records.documents(db, actor, opp.space_id, "first_visit", oid):
        pin = item["data"]["bid_context_ref"]
        if (pin["id"], pin["row_id"]) != (str(bid_id), str(row_id)):
            continue
        try:
            items.append(readable_practice(db, actor, opp, item))
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
    prep = clause_practice(db, actor, oid, role, "first_meeting", bid_id, row_id)
    return {"items": items, "clause": prep["clause"], "revision": prep["bid_context_ref"]["revision"],
            "questions": prep["questions"], "follow_up": prep["current_next_action"]}


@router.post("/coaching/first-visits")
def register_first_visit(oid: UUID, cmd: FirstVisit, db: DB, actor: Actor):
    opp = plans.locked_opp(db, actor, oid)
    require_open_space(db, opp.space_id)
    valid_role(db, actor, opp, cmd.role)

    def create(record_id, _old):
        prep = clause_practice(db, actor, oid, cmd.role, "first_meeting", cmd.bid_id, cmd.row_id)
        pin = prep["bid_context_ref"]
        if pin["revision"] != cmd.bid_revision:
            raise HTTPException(409, "The package changed. Reopen the source before registering a visit.")
        if prep["clause"]["ended"]:
            raise HTTPException(409, "This package has been terminated")
        reference = prep["clause"].get("requirement_ref")
        if reference:
            validate_ref(db, actor, opp.space_id, EvidenceRef.model_validate(reference))
        attachment_id = prep["clause"].get("attachment_id")
        if attachment_id:
            pinned = evidence.attachment(db, actor, UUID(attachment_id), with_content=False)
            signal_id = UUID(pinned["signal_id"])
            current = intelligence.get_signal(db, actor, signal_id)
            versions = evidence.list_attachments(db, actor, signal_id)["items"]
            if current["revision_id"] != pinned["revision_id"] or any(
                other["url"] == pinned["url"] and other["version"] > pinned["version"] for other in versions
            ):
                raise HTTPException(409, "The referenced attachment has changed")
        if cmd.owner_id != actor.user_id:
            # Check the recipient's read access only; never perform a write on their behalf.
            recipient = Principal(cmd.owner_id)
            try:
                _opportunity(db, recipient, oid)
                authorize_package_pin(db, recipient, opp, pin)
            except HTTPException as exc:
                if exc.status_code not in (401, 403, 404):
                    raise
                raise HTTPException(422, "The assignee cannot read this requirement") from None
        task = plans.add_assignment(db, actor, oid, origin_key=f"first-visit:{record_id}",
                                    title=cmd.next_action, owner_id=cmd.owner_id, due_at=cmd.due_at)
        return {
            **cmd.model_dump(mode="json", exclude={"idempotency_key", "bid_revision", "bid_id", "row_id"}),
            "bid_context_ref": pin,
            "assignment_id": str(task.id),
        }

    item = records.write(db, actor, space_id=opp.space_id, opportunity_id=oid, kind="first_visit",
                         object_key=records.new_object_key(oid, actor, cmd.idempotency_key),
                         command=cmd, expected=0, create_data=create)
    return readable_practice(db, actor, opp, item)


@router.post("/coaching")
def practice(oid: UUID, payload: Practice, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    require_open_space(db, opp.space_id)
    valid_role(db, actor, opp, payload.role)
    if set(payload.answers) - set(KEYS[payload.role]) or any(len(v) > 2500 for v in payload.answers.values()):
        raise HTTPException(422, "Only expected practice fields may be submitted")

    def create_session(_record_id, _previous):
        info = guide(oid, payload.role, payload.scenario, db, actor, payload.meeting_id, payload.bid_id, payload.row_id)
        if payload.bid_id or payload.row_id or payload.bid_revision is not None:
            pin = info.get("bid_context_ref")
            if not payload.bid_id or not payload.row_id or not pin or payload.bid_revision != pin["revision"]:
                raise HTTPException(409, "The package revision changed; reopen the requirement before saving")
        return {
            **info,
            "answers": payload.answers,
            "gaps": [q for q in info["targets"] if not payload.answers.get(q["key"], "").strip()],
            "trainee_id": str(actor.user_id),
        }

    saved = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind="role_practice",
        object_key=records.new_object_key(oid, actor, payload.idempotency_key),
        command=payload,
        expected=0,
        create_data=create_session,
    )
    return readable_practice(db, actor, opp, saved)


@router.get("/coaching/sessions")
def practices(oid: UUID, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    items = []
    for item in records.documents(db, actor, opp.space_id, "role_practice", oid):
        try:
            items.append(readable_practice(db, actor, opp, item))
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
    return {"items": items}


@router.post("/coaching/{sid}/comments")
def annotate(oid: UUID, sid: UUID, payload: Feedback, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "editor")
    require_open_space(db, opp.space_id)
    record, version = records.lookup(db, actor, opp.space_id, "role_practice", sid, oid)
    readable_practice(db, actor, opp, records.output(record, version))

    def comment(_id, old):
        if payload.field not in {q["key"] for q in old["targets"]}:
            raise HTTPException(422, "Select one of the session's concrete questions")
        return {
            **old,
            "manager_comments": [
                *old["manager_comments"],
                {"actor_id": str(actor.user_id), "field": payload.field, "comment": payload.comment},
            ],
        }

    saved = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=record.kind,
        object_key=record.object_key,
        command=payload,
        expected=payload.expected_revision,
        create_data=comment,
        role="editor",
    )
    return readable_practice(db, actor, opp, saved)
