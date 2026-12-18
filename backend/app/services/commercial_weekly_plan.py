"""Versioned internal coordination. External commitments and opportunity dates never change here."""

from datetime import datetime, date, time
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.models.commercial_business import CommercialOpportunity
from app.models.commercial_identity import CommercialCredential
from app.models.commercial_playbook import (
    ActionAssignment as Task,
    AssignmentEvent as Event,
)
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_business as business, commercial_playbook as tasks
from app.services import commercial_work_record as records
from app.services.commercial_identity import Principal, require_role, utc
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

from app.services import commercial_weekly_agenda as meeting

ZONE = ZoneInfo("Asia/Shanghai")
EVENT = "weekly_plan"
HIDDEN = (403, 404, 409, 410, 422)


class Decision(StrictModel):
    action: Literal[
        "propose",
        "cancel",
        "accept",
        "return",
        "postpone",
        "abandon",
        "reopen",
        "depend",
        "unlink",
        "finish",
    ]
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")
    reason: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    assignee_id: UUID | None = None
    follow_up_on: date | None = None
    predecessor_id: UUID | None = None
    predecessor_revision: int | None = Field(default=None, ge=1)
    proof: str = Field(default="", max_length=400)
    review_id: UUID | None = None
    review_revision: int | None = Field(default=None, ge=1)


def require(check, message, code=409):
    if not check:
        raise HTTPException(code, message)


def context(db, oid):
    rows = {
        str(row.id): row
        for row in db.scalars(
            select(Task)
            .where(Task.opportunity_id == oid)
            .execution_options(populate_existing=True)
        )
    }
    plans = {}
    for ev in db.scalars(
        select(Event)
        .where(Event.opportunity_id == oid, Event.action == EVENT)
        .order_by(Event.revision)
    ):
        plans[str(ev.assignment_id)] = ev.snapshot["coordination"]
    return rows, plans


def ancestors(key, plans):
    parents = set()
    todo = list(plans.get(key, {}).get("parents", []))
    while todo:
        item = todo.pop()
        if item not in parents:
            parents.add(item)
            todo.extend(plans.get(item, {}).get("parents", []))
    return parents


def blocked(key, rows, plans):
    return {
        k
        for k in ancestors(key, plans)
        if k not in rows or rows[k].status != "completed"
    }


def prior_plan(db, aid):
    snap = db.scalar(
        select(Event.snapshot)
        .where(Event.assignment_id == aid, Event.action == EVENT)
        .order_by(Event.revision.desc())
        .limit(1)
    )
    return snap["coordination"] if snap else {}


def protect_legacy(db, row, action=None):
    plan = prior_plan(db, row.id)
    require(not plan.get("pending"), "周会改派尚待接收，不能直接覆盖")
    require(not plan.get("abandoned"), "已放弃的行动须先在周会重开")
    if action == "complete" and plan.get("parents"):
        rows, plans = context(db, row.opportunity_id)
        require(not blocked(str(row.id), rows, plans), "前置未完成，不可跳过核查")


def review(db, actor, opp):
    from app.api import commercial_advisory as advisory

    for record in records.documents(db, actor, opp.space_id, "decision_review", opp.id):
        try:
            advisory.readable(db, actor, opp, record)
        except HTTPException as exc:
            if exc.status_code in HIDDEN:
                continue
            raise
        return {"review_id": record["id"], "review_revision": record["revision"]}
    return {}


def visible_plan(db, actor, opp, plan):
    for key in plan.get("parents", []):
        upstream = db.get(Task, UUID(key))
        if not upstream or upstream.opportunity_id != opp.id:
            return False
        try:
            tasks.authorized(db, actor, upstream)
        except HTTPException as exc:
            if exc.status_code in HIDDEN:
                return False
            raise
    if plan.get("review_id"):
        from app.api import commercial_advisory as advisory

        try:
            pin = records.lookup(
                db,
                actor,
                opp.space_id,
                "decision_review",
                UUID(plan["review_id"]),
                opp.id,
                plan["review_revision"],
            )
            advisory.readable(db, actor, opp, records.output(*pin))
        except HTTPException as exc:
            if exc.status_code in HIDDEN:
                return False
            raise
    return True


def receiver(db, sid, row, uid, opp, plan):
    require(uid, "请选择拟接手人", 422)
    business._owner(db, None, sid, uid)
    credential = db.get(CommercialCredential, uid)
    candidate = Principal(uid, persona=credential.persona)
    try:
        tasks.authorized(db, candidate, row, "reviewer")
        require(visible_plan(db, candidate, opp, plan), "接收人无会审权限", 422)
    except HTTPException as exc:
        if exc.status_code in HIDDEN:
            raise HTTPException(422, "接收人缺少原件读取权限") from exc
        raise


def restricted(row):
    return row.origin_key.startswith(("claim-pair:", "policy-follow:"))


def respond(db, actor, sid, aid, cmd):
    response = cmd.action in {"accept", "return"}
    require_role(db, sid, actor, "reviewer" if response else "owner")
    require_open_space(db, sid)
    row = db.scalar(
        select(Task)
        .join(CommercialOpportunity)
        .where(Task.id == aid, CommercialOpportunity.space_id == sid)
    )
    require(row, "当前空间无此行动", 404)
    opp = tasks.locked_opp(db, actor, row.opportunity_id)
    rows, plans = context(db, opp.id)
    key = str(aid)
    row = rows[key]
    tasks.authorized(db, actor, row, "reviewer")
    plan = dict(plans.get(key, {}))
    require(visible_plan(db, actor, opp, plan), "请先核实会审依据", 403)
    fingerprint = digest([EVENT, key, cmd.model_dump(mode="json")])
    old = db.scalar(
        select(Event).where(
            Event.opportunity_id == opp.id,
            Event.actor_id == actor.user_id,
            Event.request_key == cmd.idempotency_key,
        )
    )
    if old:
        require(old.request_digest == fingerprint, "请求号已用于另一笔协调")
        require(
            visible_plan(db, actor, opp, old.snapshot["coordination"]),
            "会审依据失效",
            403,
        )
        return old.snapshot
    require(row.revision == cmd.expected_revision, "行动有更新，请重读")
    require(not restricted(row), "专属行动请到原派工单办理")
    pending = plan.get("pending")
    require(
        (response or cmd.action == "cancel") == bool(pending),
        "此行动待接收或已办结，请重读",
    )
    require(row.status != "completed", "已完成行动不可再协调")
    require(bool(plan.get("abandoned")) == (cmd.action == "reopen"), "请核对放弃状态")
    current_review = review(db, actor, opp)
    if response:
        require(pending["assignee_id"] == str(actor.user_id), "须由拟接收人办理", 403)
        receiver(db, sid, row, actor.user_id, opp, plan)
        prior = {k: plan[k] for k in ("review_id", "review_revision") if k in plan}
        require(current_review == prior, "请重读最新会审")
    else:
        require(
            (str(cmd.review_id) if cmd.review_id else None)
            == current_review.get("review_id")
            and cmd.review_revision == current_review.get("review_revision"),
            "会审修订已更新",
        )
        plan.update(current_review)
    before = tasks.assignment_out(row)
    plan.setdefault("initial", before)
    plan.update(
        previous=before,
        action=cmd.action,
        reason=cmd.reason,
        actor_id=str(actor.user_id),
        proof=cmd.proof,
        at=datetime.now(ZONE).isoformat(),
    )
    if cmd.action in ("propose", "postpone"):
        require(
            cmd.follow_up_on and cmd.follow_up_on >= datetime.now(ZONE).date(),
            "需要未来跟进日",
            422,
        )
        deadline = utc(datetime.combine(cmd.follow_up_on, time(18), ZONE))
        if cmd.action == "propose":
            receiver(db, sid, row, cmd.assignee_id, opp, plan)
            require(row.owner_id != cmd.assignee_id, "拟接收人已经负责该行动", 422)
            plan["pending"] = {
                "assignee_id": str(cmd.assignee_id),
                "due_at": deadline.isoformat(),
                "original_owner_id": before["owner_id"],
                "original_due_at": before["due_at"],
                "manager_id": str(actor.user_id),
                "reason": cmd.reason,
            }
            if not row.owner_id:
                row.owner_id = actor.user_id
        else:
            require(
                not row.due_at or deadline > utc(row.due_at),
                "延期必须晚于当前期限",
                422,
            )
            row.due_at = deadline
            plan["notification"] = digest([key, cmd.idempotency_key])
    elif response or cmd.action == "cancel":
        plan["last_transfer"] = {**pending, "outcome": cmd.action}
        del plan["pending"]
        if cmd.action == "accept":
            row.owner_id = actor.user_id
            row.due_at = datetime.fromisoformat(pending["due_at"])
            row.status = "open"
    elif cmd.action in {"depend", "unlink"}:
        parent = str(cmd.predecessor_id)
        require(parent in rows and parent != key, "只能选择本商机另一行动作为前置", 422)
        tasks.authorized(db, actor, rows[parent])
        require(cmd.predecessor_revision == rows[parent].revision, "前置已更新")
        parents = set(plan.get("parents", []))
        if cmd.action == "depend":
            require(key not in ancestors(parent, plans), "行动依赖不能成环")
            require(parent not in parents, "此前置已登记")
            parents.add(parent)
        else:
            require(parent in parents, "没有这条依赖")
            parents.remove(parent)
        plan["parents"] = sorted(parents)
    elif cmd.action == "finish":
        require(cmd.proof, "请登记实际产物依据", 422)
        require(not blocked(key, rows, plans), "请先解决未完成前置")
        row.status = "completed"
    else:
        plan["abandoned"] = cmd.action == "abandon"
        row.status = "returned" if plan["abandoned"] else "open"
    row.revision += 1
    row.in_focus = row.status != "completed" and not plan.get("abandoned")
    result = {**tasks.assignment_out(row), "coordination": plan}
    db.add(
        Event(
            assignment_id=row.id,
            opportunity_id=opp.id,
            actor_id=actor.user_id,
            revision=row.revision,
            action=EVENT,
            reason=cmd.reason,
            request_key=cmd.idempotency_key,
            request_digest=fingerprint,
            snapshot=result,
        )
    )
    business._commit(db)
    return result


def assignment_receipt(db, actor, opp, plan):
    if not plan or not visible_plan(db, actor, opp, plan):
        return {}
    pending = plan.get("pending")
    return {
        "weekly_receipt": {
            "pending": pending,
            "abandoned": bool(plan.get("abandoned")),
            "reason": plan["reason"],
            "can_respond": bool(
                pending and pending["assignee_id"] == str(actor.user_id)
            ),
        }
    }


def board(db, actor, sid, day, offset, limit, include_all, blocker, focus: meeting.Focus = 'all', *, summary=False):
    visible, notices, report, agenda_rows = [], set(), [], []
    totals = {"pending": 0, "accepted": 0, "returned": 0, "abandoned": 0, "blocked": 0}
    for opp in db.scalars(
        select(CommercialOpportunity).where(CommercialOpportunity.space_id == sid)
    ):
        try:
            business._opportunity(db, actor, opp.id)
        except HTTPException as exc:
            if exc.status_code in HIDDEN:
                continue
            raise
        rows, plans = context(db, opp.id)
        readable, pair_receipts = {}, {}
        for key, row in rows.items():
            try:
                tasks.authorized(db, actor, row)
                if row.origin_key.startswith("claim-pair:"):
                    from app.services.commercial_claim_pair import authorize_assignment

                    pair = authorize_assignment(db, actor, opp, row)
                    job = next(
                        j for j in pair["tasks"].values() if j["assignment_id"] == key
                    )
                    pair_receipts[key] = {
                        k: job[k]
                        for k in ("status", "due_at", "assignee_id", "accepted_at")
                    }
            except HTTPException as exc:
                if exc.status_code in HIDDEN:
                    continue
                raise
            if visible_plan(db, actor, opp, plans.get(key, {})):
                readable[key] = row
        if not readable:
            continue
        latest = {} if summary else review(db, actor, opp)
        choices = [
            {"id": k, "title": r.title, "revision": r.revision}
            for k, r in readable.items()
        ]
        stalled = {k: blocked(k, rows, plans) for k in readable}
        free = {
            k
            for k, r in readable.items()
            if not stalled[k]
            and r.status == "open"
            and not plans.get(k, {}).get("pending")
        }
        for key, row in readable.items():
            plan = plans.get(key, {})
            issue = blocker(row, day)
            pair_receipt = pair_receipts.get(key)
            if pair_receipt and pair_receipt["status"] in (
                "pending",
                "returned",
                "abandoned",
            ):
                issue = pair_receipt["status"]
            elif plan.get("pending"):
                issue = "pending"
            elif plan.get("abandoned"):
                issue = "abandoned"
            elif stalled[key] and row.status != "completed":
                issue = "blocked"
            elif plan.get("action") == "return" and row.status != "completed":
                issue = "returned"
            if issue in totals:
                totals[issue] += 1
            if (pair_receipt and pair_receipt["status"] == "accepted") or (
                plan.get("last_transfer", {}).get("outcome") == "accept"
                and not plan.get("pending")
            ):
                totals["accepted"] += 1
            if n := plan.get("notification"):
                notices.add(n)
            report.append(
                {
                    "id": key,
                    "revision": row.revision,
                    "issue": issue,
                    "last_transfer": plan.get("last_transfer", {}).get("outcome"),
                    "action": plan.get("action"),
                }
            )
            flags = meeting.classify(row, issue, day)
            included = bool(include_all or issue)
            agenda_rows.append(dict(included=included, id=key, stage=opp.stage, revision=row.revision, issue=issue,
                                    flags=flags, owner=str(row.owner_id), due=str(row.due_at)))
            if (not included if focus == "all" else focus not in flags):
                continue
            if summary:
                continue
            visible.append(
                {
                    **tasks.assignment_out(row),
                    "flags": flags,
                    "project": opp.title,
                    "stage": opp.stage,
                    "blocker": issue,
                    "decision": plan.get("reason"),
                    "latest_review": latest,
                    "coordination": {k: v for k, v in plan.items() if k != "parents"},
                    "parents": [k for k in plan.get("parents", []) if k in readable],
                    "blocked_by": [
                        readable[k].title for k in sorted(stalled[key]) if k in readable
                    ],
                    "_context": (key, readable, free, plans, choices),
                    "restricted": restricted(row),
                    "package_receipt": pair_receipt,
                }
            )
    visible.sort(
        key=lambda r: (
            not bool(r["blocker"]),
            r["stage"],
            r["due_at"] or "9999",
            r["id"],
        )
    )
    page = visible[offset : offset + limit]
    for item in page:
        key, readable, free, plans, choices = item.pop("_context")
        upstream = ancestors(key, plans)
        item["parallel"] = [readable[k].title for k in sorted(free - {key}) if k not in upstream]
        item["choices"] = [v for v in choices if v["id"] != key]
    return {
        "items": page,
        "day": day,
        "total": len(visible),
        "totals": totals,
        "notifications": len(notices),
        "register": report,
        "agenda": meeting.agenda(agenda_rows, day, focus),
        "agenda_rows": agenda_rows,
    }
