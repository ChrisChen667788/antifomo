"""An evidence-led sales/SA working session. The project is the only access boundary."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, case, or_, select

from app.models.commercial_business import CommercialAccount, CommercialOpportunity
from app.models.commercial_intelligence import IntelligenceSignal, SourceRegistration
from app.models.commercial_playbook import ActionAssignment
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_business as business
from app.services import commercial_intelligence as intel
from app.services import commercial_people as people
from app.services import commercial_people_schedule as schedule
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
    return {
        "meeting_id": ref["id"],
        "revision": ref["revision"],
        "quote": cmd.quote,
        "by": user,
    }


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
        {
            "id": i,
            "title": lookup[i].title,
            "status": lookup[i].status,
            "owner_id": str(lookup[i].owner_id) if lookup[i].owner_id else None,
            "due_at": utc(lookup[i].due_at) if lookup[i].due_at else None,
        }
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


def roster(db, actor, opp):
    return people.assigned(
        people.scoped_personnel(db, actor, opp.space_id, opp.id), opp.id
    )


def shared_sources(db, opp, *, lock=False):
    """A joint visit needs two distinct readers. Owner-only sources cannot qualify.

    The actor already passed the project, account and URL guards. With today's
    space/owner audience model, all other active members need every source to
    be shared. Never mint a session for the prospective assignee.
    """
    account = select(CommercialAccount.signal_ids).where(
        CommercialAccount.id == opp.account_id,
        CommercialAccount.space_id == opp.space_id,
    )
    if lock:
        account = account.with_for_update(read=True)
    linked = db.scalar(account)
    if linked is None:
        return False
    required = {opp.signal_id, *(UUID(s) for s in linked)}
    shared = (
        select(IntelligenceSignal.id)
        .join(SourceRegistration, SourceRegistration.id == IntelligenceSignal.source_id)
        .where(
            IntelligenceSignal.id.in_(required),
            IntelligenceSignal.space_id == opp.space_id,
            SourceRegistration.space_id == opp.space_id,
            SourceRegistration.access_revoked.is_(False),
            SourceRegistration.config["audience"].as_string() == "space",
        )
    )
    if lock:
        shared = shared.with_for_update(read=True)
    return set(db.scalars(shared)) == required


def _inbox_basis(db, actor, window):
    # project_list verified every current URL and remembers the source policies.
    # Its exit guard will re-read the project, source grants and revision pins.
    key = window.opp.signal_id
    if window.signals <= window.revisions.keys():
        return str(window.revisions[key][1]), all(
            window.grants[window.revisions[sid][0]].get("audience") == "space"
            for sid in window.signals
        )
    # Old adapters without a complete edition join require the original checks.
    return intel.get_signal(db, actor, key)["revision_id"], shared_sources(
        db, window.opp
    )


def inbox(db, actor, sid, page=1):
    """Show only unhandled work. Verify the opportunity, account and sources before projection."""
    who = str(actor.user_id)
    snapshot = people.scoped_personnel(db, actor, sid)
    qualified = who in people.assigned(snapshot, None) or any(
        who in layer.get("roles", {}) for layer in snapshot[2].values()
    )
    coordinator = snapshot[1].get("escalation", {}).get("user_id") == who
    visible_projects = set()
    now = datetime.now(UTC)
    data = WorkRecordRevision.data
    slot = data["slot"]
    eligible = [slot["requester"].as_string() == who]
    if coordinator:
        eligible.append(slot["state"].as_string() == "request")
    if qualified:
        eligible.extend(
            [
                slot["assignee"].as_string() == who,
                slot["assignee"].as_string().is_(None),
            ]
        )
    query = (
        select(
            WorkRecord.id,
            WorkRecord.revision,
            WorkRecord.opportunity_id,
            slot,
            data["facts"],
        )
        .join(
            WorkRecordRevision,
            and_(
                WorkRecord.id == WorkRecordRevision.record_id,
                WorkRecord.revision == WorkRecordRevision.revision,
            ),
        )
        .join(
            CommercialOpportunity, CommercialOpportunity.id == WorkRecord.opportunity_id
        )
        .where(
            WorkRecord.space_id == sid,
            WorkRecord.kind == KIND,
            CommercialOpportunity.space_id == sid,
            CommercialOpportunity.stage.notin_(("won", "lost")),
            slot["state"].as_string() == "request",
            or_(*eligible),
        )
        .order_by(
            case((slot["start"].as_string() <= now.isoformat(), 1), else_=0),
            slot["start"].as_string(),
            WorkRecord.id,
        )
    )
    rows, deferred = [], []
    requesters = set()
    reserved = None
    stop = page * 20
    for record, revision, oid, current, facts in db.execute(query):
        mine = current["requester"] == who
        expired = datetime.fromisoformat(current["start"]) <= now
        if expired and len(rows) + len(deferred) > stop:
            break
        escalated = (
            schedule.escalation(snapshot, oid, current, now)
            if coordinator or mine
            else None
        )
        assigned = bool(
            escalated and escalated["active"] and escalated["coordinator"] == who
        )
        if (
            not mine
            and not assigned
            and (
                expired
                or current.get("assignee") not in (None, who)
                or who not in people.assigned(snapshot, oid, at=now)
            )
        ):
            continue
        try:
            with project_list(db, actor, oid) as window:
                window.watch(record, revision)
                if window.opp.space_id != sid or window.opp.stage in ("won", "lost"):
                    continue
                pin, shared = _inbox_basis(db, actor, window)
                stale = (
                    current["signal_revision"] != pin
                    or current["basis"] != facts
                    or not shared
                )
                if stale and not mine:
                    continue
                if not mine and not assigned and not current.get("assignee"):
                    # Pending requests do not reserve capacity. Reuse the same
                    # accepted-slot snapshot across this page of pooled work.
                    if reserved is None:
                        reserved = schedule.occupied(db, window.opp, now)
                    matches = schedule.rank(
                        db, window.opp, snapshot, current, now, reserved=reserved
                    )
                    if not any(
                        r["user_id"] == who and not r["reasons"] for r in matches
                    ):
                        continue
                if not mine and current["requester"] not in requesters:
                    business._owner(db, actor, sid, UUID(current["requester"]))
                    requesters.add(current["requester"])
                row = {
                    "opportunity_id": str(oid),
                    "revision": revision,
                    "title": window.opp.title,
                    "kind": "escalated"
                    if assigned and not stale
                    else "mine"
                    if mine
                    else "named"
                    if current["assignee"]
                    else "pool",
                    "start": current["start"],
                    "end": current["end"],
                    "requester": current["requester"],
                    "expired": expired,
                    "stale": stale,
                }
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409, 410, 422):
                raise
            continue
        if not mine:
            visible_projects.add((oid, assigned))
        if expired or stale:
            if len(deferred) <= stop:
                deferred.append(row)
        else:
            rows.append(row)
            if len(rows) > stop:
                break
    # Only the workspace membership check is shared between items. Recheck
    # each positive result before returning anything, including the more flag.
    for requester in requesters:
        try:
            business._owner(db, actor, sid, UUID(requester))
        except HTTPException as exc:
            if exc.status_code != 422:
                raise
            raise HTTPException(409, "申请人权限已变化，请刷新值班列表。") from exc
    require_role(db, sid, actor, "reviewer")
    if visible_projects:
        current = people.scoped_personnel(db, actor, sid)
        guard(
            all(
                (
                    who in people.assigned(current, oid)
                    if not escalation
                    else who
                    in (
                        people.assigned(current, oid)
                        | people.assigned(current, oid, "manager")
                    )
                    and current[1].get("escalation") == snapshot[1].get("escalation")
                    and people.pin_ok(current[0], who, current[1].get("escalation", {}))
                )
                for oid, escalation in visible_projects
            ),
            "售前授权已变化，请刷新值班列表。",
        )
    visible = rows + deferred
    return {"items": visible[stop - 20 : stop], "more": len(visible) > stop}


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
        shared = shared_sources(db, opp)
        eligible = roster(db, actor, opp) if shared else set()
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
                or slot["basis"] != facts
                or not shared,
            }
        prior = [
            {"role": r["data"]["role"], "alias": r["data"]["name"]}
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
            "duty": {
                "eligible": str(actor.user_id) in eligible,
                "assignee_ids": sorted(eligible),
                "assigned_unavailable": bool(
                    slot and slot["assignee"] and slot["assignee"] not in eligible
                ),
                "can_release": bool(
                    slot
                    and slot["assignee"]
                    and datetime.fromisoformat(slot["start"]) > clock
                    and eligible - {slot["requester"], slot["assignee"]}
                ),
                "available": bool(eligible - {str(actor.user_id)}),
                "recent": d.get("slot_events", []),
            },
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
    if cmd.action in ("request", "pool", "offer", "accept", "release", "dispatch"):
        guard(
            shared_sources(db, opp, lock=True),
            "联访双方需要共同查看商机和客户来源，请先核实共享权限。",
        )
    eligible = roster(db, actor, opp)
    if cmd.action in ("request", "pool", "offer"):
        facts = d.get("facts", {})
        guard(
            "pain" in facts and ({"metric", "constraint"} & facts.keys()),
            "先核实业务影响和一项验证条件。",
        )
        if slot and slot["state"] in ("request", "accept"):
            until = slot["start"] if slot["state"] == "request" else slot["end"]
            guard(datetime.fromisoformat(until) <= now, "已有安排，请先撤回。")
        assignee = str(cmd.assignee) if getattr(cmd, "assignee", None) else None
        guard(cmd.start > now, "请选择未来的时段。", 422)
        if assignee:
            guard(
                assignee != who and assignee in eligible,
                "请选择另一位在岗且可接单的售前。",
                422,
            )
            business._owner(db, actor, opp.space_id, cmd.assignee)
        else:
            guard(eligible - {who}, "空间内没有其他可接单的售前，请先核对成员权限。")
        guard(cmd.start.year <= 9997, "请选择可用的预约日期。", 422)
        start = cmd.start.astimezone(UTC)
        d["slot"] = {
            "state": "request",
            "requested_at": now.isoformat(),
            "returns": slot.get("returns", 0)
            if slot and slot["state"] == "return" and slot["requester"] == who
            else 0,
            "skill": getattr(cmd, "skill", ""),
            "language": getattr(cmd, "language", ""),
            "requester": who,
            "assignee": assignee,
            "pooled": not assignee,
            "start": start.isoformat(),
            "end": (start + timedelta(minutes=cmd.minutes)).isoformat(),
            "deliverable": cmd.deliverable,
            "signal_revision": str(cmd.signal_revision),
            "basis": facts.copy(),
        }
        schedule.require_slot(
            db, actor, opp, d["slot"], now, strict=cmd.action == "offer"
        )
        return
    guard(slot and slot["state"] in ("request", "accept"), "没有待处理的售前申请。")
    if cmd.action == "dispatch":
        notice = schedule.escalation(
            people.scoped_personnel(db, actor, opp.space_id, opp.id), opp.id, slot, now
        )
        guard(notice and notice["active"], "escalation_not_due")
        guard(notice["coordinator"] == who, "coordinator_required", 403)
        guard(
            slot["signal_revision"] == str(cmd.signal_revision)
            and slot["basis"] == d["facts"],
            "stale_basis",
        )
        guard(str(cmd.assignee) != slot["assignee"], "choose_another_specialist", 422)
        business._owner(db, actor, opp.space_id, UUID(slot["requester"]))
        proposed = {
            **slot,
            "assignee": str(cmd.assignee),
            "reason": cmd.reason,
            "by": who,
            "dispatched": True,
        }
        schedule.require_slot(db, actor, opp, proposed, now)
        d["slot"] = proposed
        return
    if cmd.action in ("withdraw", "release"):
        if who not in (slot["requester"], slot["assignee"]):
            require_role(db, opp.space_id, actor, "owner")
        if cmd.action == "release":
            guard(
                slot["assignee"]
                and (slot["state"] == "request" or who == slot["assignee"]),
                "已接单的安排须由接单人转出，申请人可撤回后另约。",
            )
            guard(
                datetime.fromisoformat(slot["start"]) > now
                and slot["signal_revision"] == str(cmd.signal_revision)
                and slot["basis"] == d["facts"],
                "时间或申请依据已变，请撤回后重新约定。",
            )
            guard(
                eligible - {slot["requester"], slot["assignee"]},
                "当前没有其他在岗售前，可撤回后另约。",
            )
            business._owner(db, actor, opp.space_id, UUID(slot["requester"]))
            d["slot"] = {
                **slot,
                "state": "request",
                "assignee": None,
                "pooled": True,
                "dispatched": False,
                "requested_at": now.isoformat(),
                "reason": cmd.reason,
                "by": who,
            }
            return
    else:
        guard(
            who in eligible and who != slot["requester"],
            "只有当前在岗且未发起此次申请的售前可以答复。",
            403,
        )
        if not slot["assignee"]:
            guard(
                cmd.action == "accept",
                "值班池的申请只能由本人接单，不能代全组退回。",
                403,
            )
            slot = {**slot, "assignee": who}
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
            schedule.require_slot(db, actor, opp, slot, now)
        elif cmd.action == "return":
            slot = {**slot, "returns": slot.get("returns", 0) + 1}
    d["slot"] = {**slot, "state": cmd.action, "reason": cmd.reason, "by": who}
    if (
        cmd.action == "return"
        and slot["returns"] >= 2
        and not slot.get("dispatched")
        and "requested_at" in slot
    ):
        d["slot"].update(state="request", assignee=None, pooled=True)


def launch(db, actor, opp, d, cmd, now, meetings):
    slot = d.get("slot", {})
    guard(slot.get("state") == "accept", "先由售前本人确认接单。")
    guard(datetime.fromisoformat(slot["end"]) > now, "售前时段已结束，请重新约定。")
    guard(slot["requester"] == str(actor.user_id), "由申请人确认联合行动。", 403)
    guard(
        shared_sources(db, opp, lock=True)
        and slot["assignee"] in roster(db, actor, opp),
        "售前岗位或商机、客户来源权限已变化，请撤回后重新约定。",
    )
    schedule.require_slot(db, actor, opp, slot, now)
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
    d["plan"] = {
        "ids": ids,
        "prior": list(meetings),
        "facts": d["facts"],
        "signal_revision": str(cmd.signal_revision),
        "route": route,
        "use_feedback": cmd.use_feedback,
        "ref": d["feedback"]["id"] if cmd.use_feedback else None,
    }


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
            d["last_removal"] = {
                "link_id": cmd.link_id,
                "reason": cmd.reason,
                "by": who,
            }
        elif act == "route":
            basis = d.get("facts", {}).get(cmd.topic)
            guard(
                basis and norm(cmd.hypothesis) != norm(cmd.counterexample),
                "请选择已核事实，写出与假设不同的推翻条件。",
                422,
            )
            d["route"] = {
                "option": cmd.option,
                "topic": cmd.topic,
                "basis": basis,
                "hypothesis": cmd.hypothesis,
                "counterexample": cmd.counterexample,
                "signal_revision": str(cmd.signal_revision),
                "by": who,
            }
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
        elif act in {
            "request",
            "pool",
            "accept",
            "return",
            "withdraw",
            "release",
            "offer",
            "dispatch",
        }:
            guard(not active or act == "withdraw", "当前共同行动待复盘。")
            previous = d.get("slot", {}).get("assignee")
            assignment(db, actor, opp, d, cmd, now)
            event = {
                "action": act,
                "by": who,
                "at": now.isoformat(),
                "assignee": d["slot"]["assignee"],
                "previous": previous,
                "reason": getattr(cmd, "reason", None),
                "revision": cmd.expected_revision + 1,
            }
            d["slot_events"] = (d.get("slot_events", []) + [event])[-8:]
        elif act == "feedback":
            info = {
                "objection_id": str(cmd.objection_id),
                "objection_revision": cmd.objection_revision,
            }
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
