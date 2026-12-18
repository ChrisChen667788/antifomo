"""An evidence-led sales/SA working session. The project is the only access boundary."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, select

from app.models.commercial_business import CommercialOpportunity
from app.models.commercial_playbook import ActionAssignment
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_business as business
from app.services import commercial_intelligence as intel
from app.services import commercial_playbook as tasks
from app.services import commercial_r7_sales as sales
from app.services import commercial_r9_deal as deal
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role, utc
from app.services.commercial_list_scope import project_list
from app.services.commercial_pursuit_logic import (
    OPTIONS,
    coverage,
    norm,
    overlaps,
    questions,
)

KIND = "r19_discovery"


def guard(condition, message, status=409):
    if not condition:
        raise HTTPException(status, message)


def board(db, actor, opp):
    rows = records.documents(
        db, actor, opp.space_id, KIND, opp.id, object_key=str(opp.id)
    )
    return rows[0] if rows else {"revision": 0, "data": {}}


def inputs(db, actor, opp):
    meetings = records.documents(db, actor, opp.space_id, "meeting", opp.id)
    return {
        m["id"]: {
            "id": m["id"],
            "facts": m["data"]["customer_facts"],
            "at": utc(m["created_at"]),
            "revision": m["revision"],
        }
        for m in meetings
    }


def objections(db, actor, opp):
    result = {}
    for row in records.documents(db, actor, opp.space_id, sales.OBJECTION, opp.id):
        try:
            data = sales.objection_view(db, actor, opp, row)["data"]
        except HTTPException as exc:
            if exc.status_code != 410:
                raise
            continue
        if data["state"] != "supported":
            continue
        basis = data["basis"]
        quotes = [s["quote"] for s in basis["sources"] if s.get("quote")]
        if quotes:
            result[row["id"]] = {
                "id": row["id"],
                "revision": row["revision"],
                "question": data["objection"],
                "open": data["unresolved"],
                "subject": basis["subject"],
                "source": quotes[0],
                "version": basis["product_version"],
                "scope": basis["scope"],
                "expires": basis["expires_at"],
                "limitations": basis["limitations"],
            }
    return result


def feedback_valid(entry, options):
    if not entry:
        return False
    current = options.get(entry["objection_id"])
    return bool(current and current["revision"] == entry["objection_revision"])


def cited(cmd, meetings, user):
    ref = meetings.get(str(cmd.meeting_id))
    guard(
        ref and cmd.quote in ref["facts"],
        "请逐字引用本项目会后记录的客户事实，不能引用待核问题。",
        422,
    )
    return dict(
        meeting_id=ref["id"], revision=ref["revision"], quote=cmd.quote, by=user
    )


def progress(db, opp, plan):
    if not plan:
        return []
    keys = [UUID(i) for i in plan["ids"]]
    rows = db.scalars(
        select(ActionAssignment).where(
            ActionAssignment.opportunity_id == opp.id, ActionAssignment.id.in_(keys)
        )
    )
    lookup = {str(t.id): t for t in rows}
    guard(len(lookup) == 2, "下一步行动记录不全，请核实。")
    return [
        dict(
            id=i,
            title=lookup[i].title,
            status=lookup[i].status,
            owner_id=str(lookup[i].owner_id) if lookup[i].owner_id else None,
            due_at=utc(lookup[i].due_at) if lookup[i].due_at else None,
        )
        for i in plan["ids"]
    ]


def changed(d, signal_revision):
    plan = d["plan"]
    return (
        plan["signal_revision"] != signal_revision
        or plan["route"] != d.get("route")
        or plan["facts"] != d.get("facts")
        or (not plan.get("revisit") and d["slot"]["state"] != "accept")
    )


def read(db, actor, oid):
    with project_list(db, actor, oid) as window:
        opp = window.opp
        require_role(db, opp.space_id, actor, "reviewer")
        signal = intel.get_signal(db, actor, opp.signal_id)
        item = board(db, actor, opp)
        if item["revision"]:
            window.watch(item["id"], item["revision"])
        d = item["data"]
        facts, links = d.get("facts", {}), d.get("links", [])
        meetings = inputs(db, actor, opp)
        candidates = objections(db, actor, opp)
        history = d.get("feedback")
        valid = feedback_valid(history, candidates)
        slot, route, plan = d.get("slot"), d.get("route"), d.get("plan")
        old_ids = (plan or {}).get("prior", [])
        active = plan and not plan.get("revisit")
        latest = progress(db, opp, plan)
        clock = datetime.now(UTC)
        action = (
            "先核实业务影响"
            if "pain" not in facts
            else (
                "补齐成功指标或实施边界"
                if not ({"metric", "constraint"} & facts.keys())
                else "可申请售前协同"
            )
        )
        if slot and slot["state"] in ("request", "accept"):
            until = slot["start"] if slot["state"] == "request" else slot["end"]
            slot = {
                **slot,
                "expired": datetime.fromisoformat(until) <= clock,
                "stale": slot["signal_revision"] != signal["revision_id"]
                or slot["basis"] != facts,
            }
        prior = [
            dict(role=r["data"]["role"], alias=r["data"]["name"])
            for r in deal.visible(db, actor, opp, deal.STAKE)
            if r["fresh"]
        ]
        return {
            "opportunity_id": str(oid),
            "revision": item["revision"],
            "signal_revision": signal["revision_id"],
            "signal_title": signal["title"],
            "closed": opp.stage in ("won", "lost"),
            "questions": questions(signal, facts),
            "discovery": action,
            "prior": prior,
            "meetings": [
                {**m, "later": mid not in old_ids} for mid, m in meetings.items()
            ],
            "chain": coverage(links, deal.ROLES),
            "links": links,
            "options": OPTIONS,
            "route": {
                **route,
                "stale": facts.get(route["topic"]) != route["basis"]
                or route["signal_revision"] != signal["revision_id"],
            }
            if route
            else None,
            "slot": slot,
            "objections": list(candidates.values()),
            "feedback": history if valid else None,
            "feedback_stale": bool(history and not valid),
            "plan": None
            if not plan
            else {
                "active": bool(active),
                "actions": latest,
                "revisit": plan.get("revisit"),
                "linked": plan.get("use_feedback"),
                "feedback_stale": bool(
                    plan.get("use_feedback")
                    and (not valid or plan.get("ref") != history["id"])
                ),
                "changed": changed(d, signal["revision_id"]),
                "complete": all(x["status"] == "completed" for x in latest),
            },
        }


def reserve(db, opp, slot):
    # The caller holds the workspace write lock. No names or details of other projects leave the query.
    data = WorkRecordRevision.data
    query = (
        select(data["slot"])
        .join(
            WorkRecord,
            and_(
                WorkRecord.id == WorkRecordRevision.record_id,
                WorkRecord.revision == WorkRecordRevision.revision,
            ),
        )
        .join(
            CommercialOpportunity, CommercialOpportunity.id == WorkRecord.opportunity_id
        )
        .where(
            CommercialOpportunity.stage.notin_(("won", "lost")),
            WorkRecord.space_id == opp.space_id,
            WorkRecord.kind == KIND,
            WorkRecord.opportunity_id != opp.id,
            data["slot"]["state"].as_string() == "accept",
            data["slot"]["assignee"].as_string() == slot["assignee"],
        )
    )
    guard(
        not any(overlaps(row, slot) for row in db.scalars(query)),
        "这位同事已有重叠的售前安排，请另约时间。",
    )


def assignment(db, actor, opp, d, cmd, now):
    who = str(actor.user_id)
    slot = d.get("slot")
    if cmd.action == "request":
        facts = d.get("facts", {})
        guard(
            "pain" in facts and ({"metric", "constraint"} & facts.keys()),
            "先核实业务影响和一项验证条件。",
        )
        if slot and slot["state"] in ("request", "accept"):
            until = slot["start"] if slot["state"] == "request" else slot["end"]
            guard(datetime.fromisoformat(until) <= now, "已有安排，请先撤回。")
        business._owner(db, actor, opp.space_id, cmd.assignee)
        guard(
            str(cmd.assignee) != who and cmd.start > now,
            "请选另一位成员及未来的时段。",
            422,
        )
        start = cmd.start.astimezone(UTC)
        d["slot"] = dict(
            state="request",
            requester=who,
            assignee=str(cmd.assignee),
            start=start.isoformat(),
            end=(start + timedelta(minutes=cmd.minutes)).isoformat(),
            deliverable=cmd.deliverable,
            signal_revision=str(cmd.signal_revision),
            basis=facts.copy(),
        )
        return
    guard(slot and slot["state"] in ("request", "accept"), "没有待处理的售前申请。")
    if cmd.action == "withdraw":
        if who not in (slot["requester"], slot["assignee"]):
            require_role(db, opp.space_id, actor, "owner")
    else:
        guard(who == slot["assignee"], "只有指定的售前同事可以答复。", 403)
        guard(slot["state"] == "request", "已处理本次申请。")
        if cmd.action == "accept":
            guard(
                slot["signal_revision"] == str(cmd.signal_revision)
                and slot["basis"] == d["facts"],
                "申请依据已更新，请退回重提。",
            )
            guard(datetime.fromisoformat(slot["start"]) > now, "时段已过，请重新约定。")
            business._owner(db, actor, opp.space_id, UUID(slot["requester"]))
            reserve(db, opp, slot)
    d["slot"] = {**slot, "state": cmd.action, "reason": cmd.reason, "by": who}


def launch(db, actor, opp, d, cmd, now, meetings):
    slot = d.get("slot", {})
    guard(slot.get("state") == "accept", "先由售前本人确认接单。")
    guard(datetime.fromisoformat(slot["end"]) > now, "售前时段已结束，请重新约定。")
    guard(slot["requester"] == str(actor.user_id), "由申请人确认联合行动。", 403)
    guard(
        cmd.due_at > now and cmd.due_at >= datetime.fromisoformat(slot["end"]),
        "行动期限需覆盖约定时段，且晚于当前时间。",
        422,
    )
    guard(
        norm(cmd.sales_action) != norm(cmd.sa_action), "请区分销售与售前的工作。", 422
    )
    guard(
        slot["signal_revision"] == str(cmd.signal_revision)
        and slot["basis"] == d["facts"],
        "售前申请依据已变化，请重新约定。",
    )
    route = d.get("route")
    if route:
        guard(
            route["basis"] == d["facts"][route["topic"]]
            and route["signal_revision"] == str(cmd.signal_revision),
            "竞争路线需要重新核对。",
        )
        guard(
            route.get("finding", {}).get("outcome") != "rejects",
            "原假设被推翻，请先改选路线。",
        )
    if cmd.use_feedback:
        guard(
            feedback_valid(d.get("feedback"), objections(db, actor, opp)),
            "异议依据已变化，请先复核。",
        )
    ids = []
    for role, title, person in (
        ("sales", cmd.sales_action, slot["requester"]),
        ("sa", cmd.sa_action, slot["assignee"]),
    ):
        task = tasks.add_assignment(
            db,
            actor,
            opp.id,
            origin_key=f"discovery:{opp.id}:{cmd.expected_revision}:{role}",
            title=title,
            owner_id=UUID(person),
            due_at=cmd.due_at,
        )
        ids.append(str(task.id))
    d["plan"] = dict(
        ids=ids,
        prior=list(meetings),
        facts=d["facts"],
        signal_revision=str(cmd.signal_revision),
        route=route,
        use_feedback=cmd.use_feedback,
        ref=d["feedback"]["id"] if cmd.use_feedback else None,
    )


def save(db, actor, oid, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    sales.require_open_space(db, opp.space_id)
    opp = tasks.locked_opp(db, actor, oid)

    def apply(_id, d):
        d = deepcopy(d)
        who = str(actor.user_id)
        now = datetime.now(UTC)
        guard(opp.stage not in ("won", "lost"), "商机已关闭。")
        signal = intel.get_signal(db, actor, opp.signal_id)
        guard(
            str(cmd.signal_revision) == signal["revision_id"], "情报已经更新，请刷新。"
        )
        meetings = inputs(db, actor, opp)
        act = cmd.action
        cite = cited(cmd, meetings, who) if hasattr(cmd, "meeting_id") else None
        plan = d.get("plan")
        active = plan and not plan.get("revisit")
        if act == "fact":
            facts = d.setdefault("facts", {})
            guard(facts.get(cmd.topic) != cite, "这条客户事实已登记。")
            facts[cmd.topic] = cite
        elif act == "link":
            via = cmd.via
            rows = d.setdefault("links", [])
            if via:
                guard(
                    any(norm(r["alias"]) == norm(via) for r in rows),
                    "请先核实引荐人。",
                    422,
                )
                guard(norm(via) != norm(cmd.alias), "不能自己引荐自己。", 422)
            guard(
                cmd.alias in cmd.quote and (not via or via in cmd.quote),
                "引用应包含岗位代称和引荐人。",
                422,
            )

            def match(r):
                return norm(r["alias"]), r["role"], norm(r["via"] or "")

            row = dict(
                **cite,
                alias=cmd.alias,
                role=cmd.role,
                via=via,
                link_id=cmd.expected_revision + 1,
            )
            guard(not any(match(r) == match(row) for r in rows), "该路径已存在。")
            guard(len(rows) < 80, "请先整理已有路径。", 422)
            rows.append(row)
        elif act == "unlink":
            items = d.get("links", [])
            link = next((r for r in items if r["link_id"] == cmd.link_id), None)
            guard(link, "该路径已撤回。")
            if who not in (link["by"], str(opp.owner_id)):
                require_role(db, opp.space_id, actor, "owner")
            items.remove(link)
            d["last_removal"] = dict(link_id=cmd.link_id, reason=cmd.reason, by=who)
        elif act == "route":
            basis = d.get("facts", {}).get(cmd.topic)
            guard(
                basis and norm(cmd.hypothesis) != norm(cmd.counterexample),
                "请选择已核事实，写出与假设不同的推翻条件。",
                422,
            )
            d["route"] = dict(
                option=cmd.option,
                topic=cmd.topic,
                basis=basis,
                hypothesis=cmd.hypothesis,
                counterexample=cmd.counterexample,
                signal_revision=str(cmd.signal_revision),
                by=who,
            )
        elif act == "finding":
            route = d.get("route")
            guard(
                route
                and route["basis"] == d["facts"][route["topic"]]
                and route["signal_revision"] == str(cmd.signal_revision),
                "请先核实当前竞争路线。",
            )
            guard(
                cite["meeting_id"] != route["basis"]["meeting_id"],
                "用另一场会谈检验假设。",
                422,
            )
            route["finding"] = dict(
                **cite, outcome=cmd.outcome, interpretation=cmd.interpretation
            )
        elif act in {"request", "accept", "return", "withdraw"}:
            guard(not active or act == "withdraw", "当前共同行动待复盘。")
            assignment(db, actor, opp, d, cmd, now)
        elif act == "feedback":
            info = dict(
                objection_id=str(cmd.objection_id),
                objection_revision=cmd.objection_revision,
            )
            guard(
                feedback_valid(info, objections(db, actor, opp)),
                "请核实异议、引用权限与版本。",
            )
            d["feedback"] = dict(
                **cite,
                **info,
                id=cmd.expected_revision + 1,
                reaction=cmd.reaction,
                next_check=cmd.next_check,
            )
        elif act == "launch":
            guard(not active, "本轮已创建行动，请先复盘。")
            launch(db, actor, opp, d, cmd, now, meetings)
        elif act == "revisit":
            guard(
                active and cite["meeting_id"] not in plan["prior"],
                "请引用建单后的新会谈。",
            )
            actions = progress(db, opp, plan)
            guard(
                who in [a["owner_id"] for a in actions] or str(opp.owner_id) == who,
                "须由商机负责人或行动经办人复盘。",
                403,
            )
            if cmd.result == "advance":
                guard(
                    all(a["status"] == "completed" for a in actions),
                    "两项行动尚未全部完成。",
                )
                guard(
                    not changed(d, str(cmd.signal_revision)),
                    "情报或竞争依据已更新，请先记录调整。",
                )
                if plan["use_feedback"]:
                    guard(
                        feedback_valid(d.get("feedback"), objections(db, actor, opp))
                        and plan["ref"] == d["feedback"]["id"],
                        "异议反馈依据已变化。",
                    )
            plan["revisit"] = dict(**cite, result=cmd.result, rationale=cmd.rationale)
            if d["slot"]["state"] == "accept":
                d["slot"] = {**d["slot"], "state": "finished"}
        return d

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=str(oid),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )
    return read(db, actor, oid)
