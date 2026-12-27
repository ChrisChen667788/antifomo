"""Policy qualification handoff. All evidence and assignment mutations share the decision transaction."""

from copy import deepcopy
from datetime import date, datetime, time
from decimal import Decimal
import re
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_playbook import ActionAssignment
from app.schemas.commercial_business import EvidenceRef
from app.services import commercial_business as business
from app.services import commercial_playbook as tasks
from app.services import commercial_policy_checks as checks
from app.services.commercial_runtime import digest

AMOUNTS = {
    "support": "支持|补贴|扶持|补助",
    "intent": "意向|预算",
    "budget": "预算已批|预算批复|批准预算",
    "forecast": "预计收入|预估收入",
    "won": "合同金额|成交金额",
}
REFUSAL = re.compile("未批|未获批|未获批准|尚未批准|未通过|否决|撤销|不予|取消")
CLOSED = {"completed", "abandoned"}


def exact(signal, ref):
    span = next((s for s in signal["spans"] if s["id"] == str(ref.span_id)), None)
    if not span or ref.quote != span["text"]:
        raise HTTPException(422, "请引用完整原段，不能截去限定条件")


def evidence(db, actor, opp, option, ref):
    signal = business.validate_ref(db, actor, opp.space_id, ref)
    exact(signal, ref)
    if signal["kind"] not in ("company", "procurement") or {
        name.strip() for span in signal["spans"] for name in checks.NAME.findall(span["text"])
    } != {option["subject"]}:
        raise HTTPException(422, "回访原件未唯一指向当前主体")
    return signal


def intent(db, actor, opp, option, ref):
    from app.services.commercial_intent_links import snapshot

    signal = evidence(db, actor, opp, option, ref)
    if signal.get("notice_kind") != "intention":
        raise HTTPException(422, "请引用采购意向原文")
    item = next(
        (
            x
            for x in snapshot(db, actor, opp.space_id)["items"]
            if x["tracked"]
            and x["intent"]["signal_id"] == str(ref.signal_id)
            and x["intent"]["revision_id"] == str(ref.revision_id)
            and x["intent"]["buyer"] == option["subject"]
        ),
        None,
    )
    if not item:
        raise HTTPException(409, "采购意向已修订或未跟踪，请核实最新原件")
    if any(link["decision"] == "confirm" and link["terminated"] for link in item["links"]):
        raise HTTPException(409, "关联公告已终止，请停止推进并复核")
    return {
        "buyer": item["intent"]["buyer"],
        "project_number": item["intent"]["project_number"],
        "ref": ref.model_dump(mode="json"),
        "chain_revision": item["revision"],
    }


def pins(ticket):
    if ticket.get("intent"):
        yield ticket["intent"]["ref"]
    for record in ticket.get("events", []):
        for k in ("reply", "budget_counter"):
            if record.get(k):
                yield record[k]
        for amount in record["amounts"]:
            yield amount["source"]


def readable(db, actor, opp, ticket):
    """Never include a withdrawn sales quotation in a decision, archive or inbox."""
    checked = {}
    for ref in pins(ticket):
        sid = ref["signal_id"]
        if sid not in checked:
            checked[sid] = business._signal(db, actor, UUID(sid), opp.space_id)
        signal = checked[sid]
        if signal["revision_id"] != ref["revision_id"]:
            raise HTTPException(409, "回访资料已更新，需重核")
        exact(signal, EvidenceRef.model_validate(ref))


def amount_value(db, actor, opp, option, ticket, item):
    ref = item.source
    if item.kind == "support":
        if str(ref.signal_id) != option["signal_id"] or str(ref.revision_id) != option["revision_id"]:
            raise HTTPException(422, "支持额只认本次政策原文")
        exact(business.validate_ref(db, actor, opp.space_id, ref), ref)
    else:
        signal = evidence(db, actor, opp, option, ref)
        if item.kind == "intent":
            current = ticket.get("intent")
            if not current or str(ref.revision_id) != current["ref"]["revision_id"]:
                raise HTTPException(422, "意向金额必须来自当前跟踪的采购意向")
        elif signal.get("notice_kind") == "intention":
            raise HTTPException(422, "采购意向不能替代预算批复、预计收入或合同")
        elif item.kind == "won" and (
            signal["kind"] != "company"
            or "合同" not in ref.quote
            or not re.search("已签署|双方签章|正式签订", ref.quote)
            or re.search("未签|待签|草案|草稿|意向|预计|尚未|未正式|拟签|未生效", ref.quote)
        ):
            raise HTTPException(422, "成交额需要已签合同原件")
    amounts = re.findall(r"(?<![\d.,，-])(\d+(?:\.\d{1,2})?)\s*(万元|元)", ref.quote)
    if (
        len(amounts) != 1
        or not re.search(AMOUNTS[item.kind], ref.quote)
        or REFUSAL.search(ref.quote)
        or Decimal(amounts[0][0]) * (10000 if amounts[0][1] == "万元" else 1) != item.value
    ):
        raise HTTPException(422, "金额、口径与原句不一致，请改用有明确金额的原段")
    return {**item.model_dump(mode="json"), "source_revision": str(ref.revision_id)}


def handoff(db, actor, opp, cmd, option, old):
    if not option.get("applicant_id") or option["check_revision"] != cmd.check_revision:
        raise HTTPException(409, "请刷新并核对申报主体与最新核对版")
    if option["status"] in ("closed", "recheck", "ineligible") and cmd.step != "abandon":
        raise HTTPException(409, "当前状态只能停止跟进或重新核对")
    if cmd.step == "assign" and cmd.action_kind == "procurement" and not cmd.intent_ref:
        raise HTTPException(422, "采购回访需要已跟踪的采购意向")
    if cmd.step == "assign" and cmd.action_kind == "qualification" and cmd.intent_ref:
        raise HTTPException(422, "请将采购回访与资格核实分别处理")
    tz = checks.timetable(option)
    now = checks.now().astimezone(tz)
    ticket = deepcopy(old.get("followup"))
    if ticket and old.get("check_revision") != cmd.check_revision:
        if ticket["status"] not in CLOSED:
            previous = db.get(ActionAssignment, UUID(ticket["assignment_id"]), populate_existing=True)
            if previous and previous.status == "open":
                raise HTTPException(409, "先关闭旧核对版的销售行动")
        ticket = None
    if cmd.step == "assign":
        if ticket or not cmd.due_on or not cmd.action_kind or cmd.due_on < now.date():
            raise HTTPException(409, "本次核对已派发或缺少有效回访日")
        origin = (
            "policy-follow:"
            + str(cmd.check_id)
            + ":"
            + digest([str(opp.id), option["applicant_id"], cmd.check_revision, cmd.action_kind])
        )
        name = "资格补件核实" if cmd.action_kind == "qualification" else "采购意向回访"
        task = tasks.add_assignment(
            db,
            actor,
            opp.id,
            origin_key=origin,
            title=name,
            owner_id=cmd.owner_id,
            due_at=datetime.combine(cmd.due_on, time(23, 59, 59), tz),
            in_focus=True,
        )
        ticket = {
            "assignment_id": str(task.id),
            "action_kind": cmd.action_kind,
            "owner_id": str(cmd.owner_id),
            "due_on": cmd.due_on.isoformat(),
            "question": cmd.next_step,
            "status": "pending",
            "amounts": dict.fromkeys(AMOUNTS),
            "budget_state": "unknown",
            "events": [],
        }
    else:
        if not ticket or ticket["status"] in CLOSED:
            raise HTTPException(409, "当前没有可处理的回访")
        if ticket["owner_id"] != str(actor.user_id) or cmd.owner_id != actor.user_id:
            raise HTTPException(403, "只有指定接收人可以签收和回访")
        task = db.scalar(
            select(ActionAssignment)
            .where(
                ActionAssignment.id == UUID(ticket["assignment_id"]),
                ActionAssignment.opportunity_id == opp.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if not task or task.owner_id != actor.user_id or task.status != "open":
            raise HTTPException(409, "行动已变更，需重新核对")
        if cmd.step == "accept":
            if ticket["status"] != "pending":
                raise HTTPException(409, "回访已签收")
            ticket.update(status="active", accepted_at=now.isoformat(), accepted_by=str(actor.user_id))
        elif ticket["status"] == "pending" and cmd.step != "abandon":
            raise HTTPException(409, "请先签收这项回访")
        elif cmd.step == "abandon":
            ticket["status"] = "abandoned"
        elif cmd.step == "complete":
            if not cmd.reply or cmd.budget_counter:
                raise HTTPException(422, "完成回访需客户反馈原段，存在预算反证请转补证")
            ticket.update(status="completed", on_time=now.date() <= date.fromisoformat(ticket["due_on"]))
        else:
            ticket["status"] = "supplement"
        task.revision += 1
        if ticket["status"] in CLOSED:
            task.status = "completed" if cmd.step == "complete" else "returned"
            task.in_focus = False
        tasks.add_event(
            db,
            actor,
            task,
            cmd.step,
            "政策回访状态更新",
            "follow:" + digest([str(task.id), cmd.idempotency_key]),
            digest(cmd.model_dump(mode="json")),
        )
    if cmd.intent_ref:
        current = intent(db, actor, opp, option, cmd.intent_ref)
        if ticket.get("intent") and ticket["intent"] != current:
            raise HTTPException(409, "请保留上次核实的采购意向")
        ticket["intent"] = current
    elif ticket.get("intent") and cmd.step != "abandon":
        saved = ticket["intent"]
        if intent(db, actor, opp, option, EvidenceRef.model_validate(saved["ref"])) != saved:
            raise HTTPException(409, "跟踪回执已变更")
    if cmd.reply:
        evidence(db, actor, opp, option, cmd.reply)
    for amount in cmd.amounts:
        receipt = amount_value(db, actor, opp, option, ticket, amount)
        ticket["amounts"][amount.kind] = receipt
        if amount.kind == "budget":
            ticket["budget_state"] = "verified"
    if cmd.budget_counter:
        evidence(db, actor, opp, option, cmd.budget_counter)
        if (
            cmd.step != "supplement"
            or not REFUSAL.search(cmd.budget_counter.quote)
            or "预算" not in cmd.budget_counter.quote
        ):
            raise HTTPException(422, "预算反证须附上明确的否定原段并转待补证")
        ticket.update(budget_state="needs_verification")
        ticket["amounts"]["budget"] = None
    ticket["events"].append(
        {
            "step": cmd.step,
            "at": now.isoformat(),
            "actor_id": str(actor.user_id),
            "reason": cmd.next_step,
            **cmd.model_dump(mode="json", include={"reply", "budget_counter", "amounts"}),
        }
    )
    readable(db, actor, opp, ticket)
    return ticket


def due_summary(items, actor):
    counts = dict(due=0, on_time=0, late=0, abandoned=0, supplement=0, pending=0)
    for option in items:
        ticket = ((option.get("decision") or {}).get("data") or {}).get("followup")
        if not ticket or ticket["owner_id"] != str(actor.user_id):
            continue
        if date.fromisoformat(ticket["due_on"]) > checks.now().astimezone(checks.timetable(option)).date():
            continue
        counts["due"] += 1
        state = ticket["status"]
        if state == "completed":
            state = "on_time" if ticket["on_time"] else "late"
        if state == "active":
            state = "pending"
        counts[state] += 1
    return counts


def authorize_task(db, actor, opp, row):
    from app.services import commercial_work_record as records

    check_id = row.origin_key.split(":")[1]
    _, check = records.lookup(db, actor, opp.space_id, "policy_check", UUID(check_id), opp.id)
    business._signal(db, actor, UUID(check.data["signal_id"]), opp.space_id)
    try:
        checks.validate_evidence(db, actor, opp, check.data)
        current = records.documents(
            db, actor, opp.space_id, "r7_policy_opportunity", opp.id, object_key=check_id
        )
        ticket = current[0]["data"].get("followup") if current else None
        if not ticket or ticket["assignment_id"] != str(row.id):
            raise HTTPException(404, "回访单已更新")
        readable(db, actor, opp, ticket)
    except HTTPException as exc:
        if exc.status_code in (409, 422):
            raise HTTPException(404, "回访单依据已变更") from None
        raise


def retire_prior_task(db, actor, opp, check_id, revision):
    """A new check must not leave a payable or actionable task on its old edition."""
    from app.services import commercial_work_record as records

    decisions = records.documents(
        db, actor, opp.space_id, "r7_policy_opportunity", opp.id, object_key=str(check_id)
    )
    if not decisions:
        return
    previous = decisions[0]["data"]
    ticket = previous.get("followup")
    if not ticket or ticket["status"] in CLOSED or previous.get("check_revision") != revision:
        return
    task = db.scalar(
        select(ActionAssignment)
        .where(
            ActionAssignment.id == UUID(ticket["assignment_id"]), ActionAssignment.opportunity_id == opp.id
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if task and task.status == "open":
        task.revision += 1
        task.in_focus = False
        task.status = "returned"
        marker = digest([str(check_id), revision, "superseded"])
        tasks.add_event(
            db, actor, task, "return", "政策核对已更新，请按新版重新派发", "supersede:" + marker, marker
        )
