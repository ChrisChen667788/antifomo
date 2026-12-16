"""One lead per account and main signal, two independently receivable tasks per lot."""
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import or_, select

from app.models.commercial_identity import CommercialCredential
from app.models.commercial_playbook import ActionAssignment
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.models.entities import User
from app.schemas.commercial_business import OpportunityCreate
from app.services import commercial_business as business
from app.services import commercial_playbook as playbook
from app.services import commercial_work_record as records
from app.services import commercial_intelligence as intel
from app.services import commercial_r10_work as work
from app.services.commercial_claim_match import snapshot
from app.services.commercial_identity import Principal, require_role
from app.services.commercial_r7_radar import writable
from app.services.commercial_runtime import digest

KIND = "radar_claim_pair"


def require(condition, message, code=409):
    if not condition:
        raise HTTPException(code, message)


def summary(db, actor, sid, signal, comparison, triage):
    rows = []
    for scope in comparison["lots"]:
        key = digest([signal["id"], scope["lot_id"]])
        saved = records.documents(db, actor, sid, KIND, object_key=key)
        if not saved:
            continue
        row = saved[0]
        state = row["data"]
        try:
            opp = business._opportunity(db, actor, UUID(state["opportunity_id"]))
            if opp.space_id != sid:
                continue
            intel.get_evidence(db, actor, UUID(state["evidence_revision"]))
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        members = {
            task["assignee_id"] for task in state["tasks"].values()
        } | {state["owner_id"]}
        prior = db.scalars(select(WorkRecordRevision).where(
            WorkRecordRevision.record_id == UUID(row["id"])
        ).order_by(WorkRecordRevision.revision))
        events = [v.data["event"] for v in prior if v.data["evidence_revision"] == signal["revision_id"]]
        for event in events:
            members.update(v for k,v in event.items() if v and k in (
                "actor_id", "assignee_id", "supplement_id", "previous_assignee_id", "partner_id"
            ))
        names = {str(user.id): user.name for user in db.scalars(select(User).where(
            User.id.in_([UUID(key) for key in members])
        ))}
        events = [{
            **event, **{field + "_name": names.get(event.get(field + "_id"))
                         for field in ("actor", "assignee", "previous_assignee", "supplement", "partner")}
        } for event in events]
        rows.append({
            **state, "revision": row["revision"], "events": events,
            "owner_name": names.get(state["owner_id"]),
            "requires_review": state["basis"] != scope["basis"],
            "tasks": {k: {**v, "assignee_name": names.get(v["assignee_id"])} for k,v in state["tasks"].items()},
        })
    return {"items": rows, "owner_revision": triage.revision if triage else 0}


def notifications(db, actor, sid, signals):
    """Visible in-workspace receipts only. Recheck project and source on each read."""
    notices = []
    for row in records.documents(db, actor, sid, KIND):
        state = row["data"]
        signal = signals.get(state["signal_id"])
        if not signal or signal["revision_id"] != state["evidence_revision"]:
            continue
        relevant = []
        for role, task in state["tasks"].items():
            target = task.get("supplement_id") if task["status"] == "returned" else task["assignee_id"]
            if target == str(actor.user_id) and task["status"] != "accepted":
                relevant.append({"role": role, "status": task["status"], "due_at": task["due_at"]})
        if not relevant:
            continue
        try:
            opp = business._opportunity(db, actor, UUID(state["opportunity_id"]))
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        if opp.space_id == sid:
            for line in relevant:
                notices.append({**line, "lot_id": state["lot_id"], "title": signal["title"],
                                "signal_id": signal["id"]})
    return notices


def authorize_assignment(db, actor, opp, assignment):
    """The package signal can be more restricted than the main opportunity signal."""
    revision = WorkRecordRevision
    pin = db.scalar(select(revision).join(
        WorkRecord, (revision.record_id == WorkRecord.id) & (revision.revision == WorkRecord.revision)
    ).where(
        WorkRecord.space_id == opp.space_id, WorkRecord.kind == KIND,
        revision.data["opportunity_id"].as_string() == str(opp.id),
        or_(*(revision.data["tasks"][role]["assignment_id"].as_string() == str(assignment.id)
              for role in ("sales", "presales"))),
    ))
    require(pin, "查无派工授权依据", 404)
    intel.get_evidence(db, actor, UUID(pin.data["evidence_revision"]))
    return pin.data


def _member(db, actor, sid, uid, role, signal, oid):
    require(uid, "需选择该岗位经办人", 422)
    business._owner(db, actor, sid, uid)
    credential = db.get(CommercialCredential, uid)
    require(work.PERSONAS.get(credential.persona) == role, "接单人与岗位不一致", 422)
    target = Principal(uid, persona=credential.persona)
    intel.signal_for(db, target, UUID(signal["id"]))
    business._opportunity(db, target, oid)


def _visit(db, actor, sid, oid, mid, tasks, cmd):
    # A planned joint visit is not evidence of a conversation or customer acceptance.
    row = WorkRecord(id=mid, space_id=sid, opportunity_id=oid, kind="meeting",
                     object_key="claim-pair:" + str(mid), revision=1)
    db.add(row)
    db.flush()
    db.add(WorkRecordRevision(
        record_id=mid, revision=1, actor_id=actor.user_id, request_key=cmd.idempotency_key,
        request_digest=digest(cmd.model_dump(mode="json")), data={
            "status": "planned", "role": "sales", "customer_facts": "",
            "unconfirmed": "联访计划，尚未获得客户确认", "comments": [],
            "next_action": cmd.purpose, "next_contact": cmd.next_contact, "owner_id": str(actor.user_id),
            "due_at": cmd.due_at.isoformat(), "assignment_id": tasks["sales"]["assignment_id"],
            "partner_assignment_id": tasks["presales"]["assignment_id"],
        },
    ))


def _new(db, actor, sid, signal, scope, cmd):
    link = scope["selection"]
    require(link and link["action"] in {"link", "reuse"} and scope["revision"] == cmd.match_revision,
            "需先完成当前版主体和标包比对")
    require(actor.persona == "sales", "仅销售可认领并分派", 403)
    require(cmd.purpose and cmd.customer_todo and cmd.next_contact and cmd.hypothesis and cmd.deliverable,
            "请分别填写销售下一步及售前验证交付物", 422)
    require(cmd.due_at and cmd.due_at > datetime.now(UTC), "请填写未来回复期限", 422)
    if link.get("opportunity_id"):
        oid = UUID(link["opportunity_id"])
        business._opportunity(db, actor, oid)
    else:
        row = business.create_opportunity(db, actor, OpportunityCreate(
            space_id=sid, account_id=link["account_id"], signal_id=link["main_signal_id"],
            title=signal["title"][:240], owner_id=actor.user_id, next_action=cmd.purpose,
            deadline=cmd.due_at, reason="按已核实客户及标包认领",
            idempotency_key="claim:" + digest([str(actor.user_id), cmd.idempotency_key]),
        ), commit=False)
        oid = UUID(row["id"])
    _member(db, actor, sid, cmd.assignee_id, "presales", signal, oid)
    mid = uuid4()
    tasks = {}
    for role, assignee, title in (
        ("sales", actor.user_id, cmd.purpose), ("presales", cmd.assignee_id, cmd.deliverable)
    ):
        origin = "claim-pair:" + digest([str(oid), scope["lot_id"], role])
        existing = db.scalar(select(ActionAssignment.id).where(
            ActionAssignment.opportunity_id == oid, ActionAssignment.origin_key == origin
        ))
        require(not existing, "此商机标包已派工，请打开原单")
        task = playbook.add_assignment(db, actor, oid, origin_key=origin,
                                       title=title, owner_id=assignee, due_at=cmd.due_at)
        tasks[role] = {
            "assignment_id": str(task.id), "assignee_id": str(assignee), "accepted_at": None,
            "due_at": cmd.due_at.isoformat(), "status": "pending",
        }
    _visit(db, actor, sid, oid, mid, tasks, cmd)
    return {
        "opportunity_id": str(oid), "account_id": link["account_id"], "meeting_id": str(mid),
        "signal_id": signal["id"], "evidence_revision": signal["revision_id"],
        "lot_id": scope["lot_id"], "basis": scope["basis"], "tasks": tasks,
        "owner_id": str(actor.user_id), "customer_confirmation": "unknown",
        "purpose": cmd.purpose, "customer_todo": cmd.customer_todo, "next_contact": cmd.next_contact,
        "hypothesis": cmd.hypothesis, "deliverable": cmd.deliverable,
    }


def _transition(db, actor, sid, signal, state, cmd, now):
    oid = UUID(state["opportunity_id"])
    playbook.locked_opp(db, actor, oid)
    who, role = str(actor.user_id), cmd.role
    job = state["tasks"][role]
    task = db.get(ActionAssignment, UUID(job["assignment_id"]), populate_existing=True)
    require(task and task.opportunity_id == oid, "原派工已不可读")
    status = job["status"]
    user = job["assignee_id"] == who
    if cmd.action == "confirm_customer":
        require(who == state["owner_id"] and role == "sales" and status == "accepted", "应由已接收的销售跟进人登记", 403)
        require(cmd.note, "须登记客户明确回复的依据", 422)
        require(state["customer_confirmation"] != "confirmed", "已登记客户回复")
        state.update(customer_confirmation="confirmed", customer_evidence=cmd.note)
        return
    if cmd.action == "reclaim":
        require(status in ("abandoned", "withdrawn"), "只可重新认领已放弃或撤回的行动")
        require(cmd.note and cmd.due_at and cmd.due_at > datetime.now(UTC), "再次认领需要说明及新期限", 422)
        _member(db, actor, sid, actor.user_id, role, signal, oid)
        task.owner_id, task.due_at = actor.user_id, cmd.due_at
        job.update(status="accepted", accepted_at=now, assignee_id=who, due_at=cmd.due_at.isoformat(),
                   missing=None, supplement_id=None)
        if role == "sales":
            state["owner_id"] = who
    elif cmd.action == "accept":
        require(user and status in ("pending", "deferred"), "需要由当前待接收人提交")
        job.update(status="accepted", accepted_at=now)
        if role == "sales":
            state["owner_id"] = who
    elif cmd.action == "return":
        require(user and status in ("pending", "accepted", "deferred"), "该任务无法退回")
        require(cmd.note and cmd.assignee_id, "退回须说明缺件及补件人", 422)
        business._owner(db, actor, sid, cmd.assignee_id)
        business._opportunity(db, Principal(cmd.assignee_id), oid)
        intel.signal_for(db, Principal(cmd.assignee_id), UUID(signal["id"]))
        job.update(status="returned", missing=cmd.note, supplement_id=str(cmd.assignee_id), accepted_at=None)
        task.owner_id = cmd.assignee_id
    elif cmd.action == "defer":
        require(user and status in ("pending", "accepted"), "只能延期本人正在办理的行动")
        require(cmd.note and cmd.due_at and cmd.due_at > max(datetime.now(UTC), datetime.fromisoformat(job["due_at"])),
                "延期需填写原因及晚于原期限的新日期", 422)
        job.update(status="deferred", due_at=cmd.due_at.isoformat(), accepted_at=None)
        task.due_at = cmd.due_at
    else:
        if who != state["owner_id"]:
            require_role(db, sid, actor, "owner")
        require(cmd.note, "请记录撤回、改派或放弃的原因", 422)
        if cmd.action == "reassign":
            require(cmd.due_at and cmd.due_at > datetime.now(UTC), "改派需填写回复期限", 422)
            _member(db, actor, sid, cmd.assignee_id, role, signal, oid)
            task.owner_id, task.due_at = cmd.assignee_id, cmd.due_at
            job.update(assignee_id=str(cmd.assignee_id), status="pending", due_at=cmd.due_at.isoformat(),
                       accepted_at=None, missing=None, supplement_id=None)
        elif cmd.action in ("withdraw", "abandon"):
            require(status not in ("withdrawn", "abandoned"), "该行动已关闭")
            job.update(status="withdrawn" if cmd.action=="withdraw" else "abandoned", accepted_at=None)
        else:
            raise HTTPException(409, "未知操作")
    task.status = "returned" if job["status"] in {"withdrawn", "abandoned"} else "open"
    task.revision += 1
    playbook.add_event(db, actor, task, cmd.action, cmd.note or "",
                       "claim:" + digest([str(task.id), cmd.idempotency_key]), digest(cmd.model_dump(mode="json")))


def dispatch(db, actor, sid, signal_id, cmd):
    require_role(db, sid, actor, "reviewer")
    writable(db, sid)
    board = work.BoardData(db, actor, sid, signal_id)
    signal = board.signals[str(signal_id)]
    triage = board.triage.get(signal["id"])
    data = snapshot(db, actor, sid, signal, board.packages.related(signal))
    scope = next((row for row in data["lots"] if row["lot_id"] == cmd.lot_id), None)
    require(scope, "标包范围已变更")

    def change(_id, state):
        stamp = datetime.now(UTC).isoformat()
        issue = cmd.action == "dispatch"
        require(cmd.owner_revision == (triage.revision if triage else 0), "收件箱负责人已经变更")
        previous = None
        if state:
            business._opportunity(db, actor, UUID(state["opportunity_id"]))
            intel.get_evidence(db, actor, UUID(state["evidence_revision"]))
            previous = state["tasks"][cmd.role]["assignee_id"]
        if issue:
            require(cmd.role == "sales", "首次派工须由销售发起", 422)
            require(not state, "本包已有派工，请读取最新负责人")
            require(not triage or triage.owner_id in {None, actor.user_id}, "原收件箱已有其他负责人")
            state = _new(db, actor, sid, signal, scope, cmd)
            require(not triage or not triage.opportunity_id or str(triage.opportunity_id) == state["opportunity_id"],
                    "原收件箱已关联其他项目")
        elif cmd.action == "realign":
            match = scope["selection"]
            require(state and state["owner_id"] == str(actor.user_id) and match and
                    match["action"] in ("reuse", "link") and match["account_id"] == state["account_id"]
                    and match.get("opportunity_id") in (None, state["opportunity_id"])
                    and cmd.match_revision == scope["revision"], "请由主责人重新确认比对结果")
            require(cmd.note, "请记录复核后的安排", 422)
            state.update(basis=scope["basis"], evidence_revision=signal["revision_id"],
                         customer_confirmation="unknown")
            state.pop("customer_evidence", None)
        else:
            require(state and state["basis"] == scope["basis"], "原件或变更依据已更新，请重新核查")
            _transition(db, actor, sid, signal, state, cmd, stamp)
        if issue or (cmd.role == "sales" and cmd.action in ("accept", "reclaim")):
            require(not triage or not triage.opportunity_id or str(triage.opportunity_id) == state["opportunity_id"],
                    "当前收件箱关联的项目已经变更")
            work.sync_inbox(db, actor, sid, signal, triage, state["owner_id"], "claimed", cmd,
                            linked_id=UUID(state["opportunity_id"]))
        job = state["tasks"][cmd.role]
        state["event"] = {
            "actor_id": str(actor.user_id), "action": cmd.action, "at": stamp, "note": cmd.note,
            "role": cmd.role, "assignee_id": job["assignee_id"], "due_at": job["due_at"],
            "previous_assignee_id": previous,
            "partner_id": state["tasks"]["presales"]["assignee_id"] if issue else None,
            "supplement_id": job.get("supplement_id"), "notify_id": job["assignee_id"],
        }
        return state
    result = records.write(db, actor, space_id=sid, opportunity_id=None, kind=KIND,
                           object_key=digest([str(signal_id), cmd.lot_id]), command=cmd,
                           expected=cmd.expected_revision, create_data=change)
    business._opportunity(db, actor, UUID(result["data"]["opportunity_id"]))
    intel.get_evidence(db, actor, UUID(result["data"]["evidence_revision"]))
    return result
