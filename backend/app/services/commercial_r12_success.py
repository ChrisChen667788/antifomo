"""Versioned customer success work on a permission-checked, frozen service case."""

from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException

from app.models.commercial_identity import CommercialCredential
from app.services import commercial_business as business
from app.services import commercial_r7_service as service
from app.services import commercial_impact as impact
from app.services import commercial_r8_revenue as team
from app.services import commercial_r11_delivery as acceptance
from app.services import commercial_service_queue as tickets
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest
from app.services.commercial_service_clocks import ZONE

KIND = "r12_success_plan"
SERVICE = ("service", "delivery")
TEAM = ("sales", "sa", "delivery", "service")
ROLES = {
    "check": SERVICE,
    "targets": SERVICE,
    "observe": SERVICE,
    "calendar": ("sales", "service"),
    "intervention": ("sa", *SERVICE),
    "complete": TEAM,
    "verify": TEAM,
    "notice": SERVICE,
    "acknowledge": ("sales",),
    "value": SERVICE,
    "review_value": ("sa", "sales"),
    "propose": ("sales",),
    "review_decision": ("sa", *SERVICE),
    "handoff": SERVICE,
    "receive": TEAM,
    "answer": TEAM,
    "coach": SERVICE,
    "delegate_coach": TEAM,
    "impact_submit": impact.AUTHOR,
    "impact_confirm": impact.REVIEW,
    "impact_return": impact.REVIEW,
    "impact_withdraw": impact.AUTHOR,
    "impact_improve": ("sa", *SERVICE),
    "reassign": ("sa", *SERVICE),
}


def need(condition, status, message):
    if not condition:
        raise HTTPException(status, message)


def business_date():
    return datetime.now(ZONE).date()


def fields(cmd):
    return cmd.model_dump(
        mode="json", exclude={"action", "expected_revision", "idempotency_key"}
    )


def lines(values):
    need(
        len({line.casefold() for line in values}) == len(values),
        422,
        "清单不能含重复项",
    )
    return [{"id": str(uuid4()), "title": line} for line in values]


def pick(rows, identifier):
    item = next((row for row in rows if row["id"] == str(identifier)), None)
    need(item, 404, "当前计划中没有这项记录")
    return item


def window(calendar, today):
    if not calendar:
        return None
    expires = date.fromisoformat(calendar["expires_on"])
    deadline = expires - timedelta(days=calendar["notice_days"])
    opens = deadline - timedelta(days=calendar["lead_days"])
    status = (
        "expired"
        if today > expires
        else "missed"
        if today > deadline
        else "open"
        if today >= opens
        else "upcoming"
    )
    return {
        "status": status,
        "opens_on": opens.isoformat(),
        "deadline": deadline.isoformat(),
        "days_left": (deadline - today).days,
    }


def gate(data):
    reasons = []
    if not all(c.get("finding") for c in data["commitments"]):
        reasons.append("有服务承诺尚未核对")
    if not data.get("notice", {}).get("acknowledged"):
        reasons.append("销售尚未确认当前合同通知安排")
    if data.get("value", {}).get("status") != "confirmed":
        reasons.append("缺少经独立复核的最近一期价值复盘")
    if any(i["status"] != "confirmed" for i in data["interventions"]):
        reasons.append("干预措施尚未全部验真")
    return reasons


def positive_renewal(data):
    return (
        all(c.get("finding") == "met" for c in data["commitments"])
        and bool(data["observations"])
        and data["observations"][-1]["health"] == "green"
    )


def usable_actions(db, opp, data, actor):
    try:
        require_role(db, opp.space_id, actor, "reviewer")
    except HTTPException as exc:
        if exc.status_code == 403:
            return []
        raise
    who = str(actor.user_id)
    stage = data["stage"]
    if stage == "active":
        actions = ["check", "calendar", "intervention"]
        if not data.get("targets"):
            actions.append("targets")
        else:
            actions.append("observe")
        ints = data["interventions"]
        if any(
            i["owner_id"] == who and i["status"] in ("open", "returned") for i in ints
        ):
            actions.append("complete")
        if any(
            i["status"] == "submitted"
            and i["by"] != who
            and i["persona"] != actor.persona
            for i in ints
        ):
            actions.append("verify")
        if any(i["status"] in ("open", "returned") for i in ints):
            actions.append("reassign")
        if data.get("calendar") and not data.get("notice"):
            actions.append("notice")
        if (
            data.get("notice")
            and not data["notice"].get("acknowledged")
            and data["notice"]["by"] != who
        ):
            actions.append("acknowledge")
        value = data.get("value", {})
        if len(data["observations"]) >= 2 and value.get("status") not in (
            "pending",
            "confirmed",
        ):
            actions.append("value")
        if (
            value.get("status") == "pending"
            and value["by"] != who
            and value["persona"] != actor.persona
        ):
            actions.append("review_value")
        if not gate(data):
            actions.append("propose")
    elif stage == "decision_pending":
        actions = ["review_decision"] if data["decision"]["by"] != who else []
    elif stage == "decided":
        actions = ["handoff"]
    elif stage == "handover":
        h = data["handoff"]
        exercise_status = h.get("exercise", {}).get("status")
        actions = ["reassign"] if exercise_status in (None, "returned") else []
        coach = h.get("coach_id", h["by"])
        if who == h["by"]:
            actions.append("delegate_coach")
        else:
            try:
                require_role(db, opp.space_id, actor, "owner")
            except HTTPException as exc:
                if exc.status_code != 403:
                    raise
            else:
                actions.append("delegate_coach")
        if h["owner_id"] == who:
            if any(not item.get("evidence") for item in h["checklist"]):
                actions.append("receive")
            elif h.get("exercise", {}).get("status") not in ("pending", "confirmed"):
                actions.append("answer")
        if (
            h.get("exercise", {}).get("status") == "pending"
            and who == coach
            and who != h["owner_id"]
        ):
            actions.append("coach")
    else:
        actions = []
    return [action for action in actions if actor.persona in ROLES[action]]


def permitted(db, actor, opp, data):
    pin = data["ticket"]
    return team.ticket_at(db, actor, opp, pin["id"], pin["revision"])


def confirmed_outcomes(db, actor, opp):
    linked = {}
    for lot in records.documents(db, actor, opp.space_id, acceptance.KIND, opp.id):
        data = lot["data"]
        outcome = data.get("outcome", {})
        if outcome.get("decision") != "confirm":
            continue
        try:
            acceptance.permitted(db, actor, opp, data)
        except HTTPException as exc:
            if exc.status_code not in service.HIDDEN:
                raise
            continue
        linked.setdefault(acceptance.pin_key(data["scope"]), []).append(
            {
                "title": data["title"],
                "revision": lot["revision"],
                "metric": outcome["metric"],
                "before": outcome["before"],
                "after": outcome["after"],
                "unit": outcome["unit"],
            }
        )
    return linked


def may_review_sample(db, actor, opp):
    try:
        require_role(db, opp.space_id, actor, "reviewer")
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        return False
    return True


def view(db, actor, opp, row, linked=None):
    cur, source = permitted(db, actor, opp, row["data"])
    data = row["data"]
    today = business_date()
    ticket = source["data"]
    scope_key = (
        ticket["delivery_id"],
        ticket["delivery_revision"],
        ticket["purpose"],
        ticket["item_id"],
    )
    linked = confirmed_outcomes(db, actor, opp) if linked is None else linked
    detail = {}
    if data.get("impact_trials") and may_review_sample(db, actor, opp):
        detail["impact"] = impact.expose(data, cur)
    return {
        **row,
        "data": {k: v for k, v in data.items() if k != "impact_trials"},
        **detail,
        "source": {
            "title": source["data"]["title"],
            "current_revision": cur["revision"],
        },
        "delivery_outcomes": linked.get(scope_key, []),
        "renewal_checklist": team.checklist(source),
        "window": window(data.get("calendar"), today),
        "today": today.isoformat(),
        "blocking": gate(data) if data["stage"] == "active" else [],
        "can_renew": positive_renewal(data),
        "actions": usable_actions(db, opp, data, actor),
    }


def archive_item(db, actor, sid, row, item):
    opp = business._opportunity(db, actor, row.opportunity_id)
    need(opp.space_id == sid, 403, "商机不在当前空间")
    permitted(db, actor, opp, item["data"])
    if "impact_trials" in item["data"] and not may_review_sample(db, actor, opp):
        return {**item, "data": {k: v for k, v in item["data"].items() if k != "impact_trials"}}
    return item


def board(db, actor, oid):
    opp = business._opportunity(db, actor, oid)
    items = []
    linked = confirmed_outcomes(db, actor, opp)
    for row in records.documents(db, actor, opp.space_id, KIND, oid):
        try:
            items.append(view(db, actor, opp, row, linked))
        except HTTPException as exc:
            if exc.status_code not in service.HIDDEN:
                raise
    choices = [
        {"id": t["id"], "revision": t["revision"], "title": t["data"]["title"]}
        for _, t, *_ in tickets.visible(db, actor, opp.space_id, oid=oid)
    ]
    return {"items": items, "choices": choices}


def create(db, actor, oid, cmd):
    opp = service.writable(db, actor, oid)
    team.persona(actor, *SERVICE)
    need(cmd.expected_revision == 0, 422, "新计划的起始修订为零")
    pin = cmd.ticket.model_dump(mode="json")
    permitted(db, actor, opp, {"ticket": pin})

    def build(_rid, _old):
        current, _source = permitted(db, actor, opp, {"ticket": pin})
        need(
            current["revision"] == pin["revision"],
            409,
            "来源工单已更新，请刷新后建计划",
        )
        return {
            "ticket": pin,
            "title": cmd.title,
            "stage": "active",
            "commitments": lines(cmd.commitments),
            "observations": [],
            "interventions": [],
            "history": [
                {
                    "action": "create",
                    "revision": 1,
                    "by": str(actor.user_id),
                    "at": datetime.now(UTC).isoformat(),
                    "note": cmd.title,
                }
            ],
        }

    row = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=digest([pin["id"], cmd.title.casefold()]),
        command=cmd,
        expected=0,
        create_data=build,
    )
    return view(db, actor, opp, row)


def facts(data, cmd, who, today):
    if cmd.action == "check":
        item = pick(data["commitments"], cmd.item)
        item.update(finding=cmd.finding, evidence=cmd.evidence, by=who, checked_on=today.isoformat())
        return item["title"] + " · " + cmd.evidence
    if cmd.action == "targets":
        data["targets"] = fields(cmd)
        return f"采用率 {cmd.adoption}% · 成功率 {cmd.reliability}%"
    if cmd.action == "observe":
        points = data["observations"]
        need(
            cmd.observed_on <= today
            and (not points or points[-1]["observed_on"] < cmd.observed_on.isoformat()),
            422,
            "观察日须晚于上次记录且不晚于今天",
        )
        thresholds = data["targets"]
        deficits = [
            thresholds["adoption"] * cmd.eligible - 100 * cmd.active,
            thresholds["reliability"] * cmd.requests - 100 * cmd.successful,
        ]
        health = (
            "red"
            if deficits[0] > 10 * cmd.eligible or deficits[1] > 10 * cmd.requests
            else "amber"
            if max(deficits) > 0
            else "green"
        )
        points.append(
            {
                **fields(cmd),
                "adoption": round(100 * cmd.active / cmd.eligible, 2),
                "reliability": round(100 * cmd.successful / cmd.requests, 2),
                "health": health,
                "by": who,
            }
        )
        if data.get("value"):
            data["value"]["status"] = "superseded"
        return cmd.evidence
    if cmd.action == "calendar":
        need(
            cmd.expires_on.toordinal() > cmd.notice_days + cmd.lead_days,
            422,
            "通知窗口超出可表示日期",
        )
        need(fields(cmd) != data.get("calendar"), 409, "合同条款未变化")
        data["calendar"] = fields(cmd)
        data.pop("notice", None)
        return cmd.reference
    if cmd.action == "notice":
        data["notice"] = {
            "by": who,
            "evidence": cmd.evidence,
            "calendar": dict(data["calendar"]),
            "on": today.isoformat(),
        }
    else:
        data["notice"]["acknowledged"] = {
            "by": who,
            "evidence": cmd.evidence,
            "on": today.isoformat(),
        }
    return cmd.evidence


def work(db, actor, opp, data, cmd):
    who = str(actor.user_id)
    if cmd.action == "intervention":
        eligible_owner(db, actor, opp, cmd.owner_id)
        data["interventions"].append(
            {
                **fields(cmd),
                "id": str(uuid4()),
                "status": "open",
                "attempts": [],
                "changes": [],
            }
        )
        return cmd.issue
    if cmd.action == "reassign" and data["stage"] == "handover":
        item = data["handoff"]
        need(str(cmd.item) == item["id"], 404, "未找到该交接")
        need(
            not item.get("exercise") or item["exercise"]["status"] == "returned",
            409,
            "请先完成已提交的练习评阅",
        )
        need(
            str(cmd.owner_id) not in {item["by"], item.get("coach_id")},
            422,
            "交接人和评阅人不能代接",
        )
    else:
        item = pick(data["interventions"], cmd.item)
    if cmd.action == "reassign":
        if data["stage"] == "active":
            need(
                item["status"] in ("open", "returned"),
                409,
                "已提交或核实的措施不能改派",
            )
        eligible_owner(db, actor, opp, cmd.owner_id)
        need(str(cmd.owner_id) != item["owner_id"], 422, "接替人须有变化")
        item.setdefault("changes", []).append(
            {
                "from": item["owner_id"],
                "to": str(cmd.owner_id),
                "by": who,
                "reason": cmd.reason,
            }
        )
        item["owner_id"] = str(cmd.owner_id)
        if data["stage"] == "handover":
            for part in item["checklist"]:
                part.pop("evidence", None)
                part.pop("receiver", None)
        return cmd.reason
    if cmd.action == "complete":
        need(item["owner_id"] == who, 403, "仅指定执行人可登记结果")
        need(item["status"] in ("open", "returned"), 409, "当前措施不能登记结果")
        item.update(status="submitted", by=who, persona=actor.persona)
        item["attempts"].append(
            {"result": cmd.result, "evidence": cmd.evidence, "by": who}
        )
        return cmd.result
    need(item["status"] == "submitted", 409, "干预尚未提交验真")
    need(
        item["by"] != who and item["persona"] != actor.persona,
        403,
        "须由其他岗位的成员验真",
    )
    item["attempts"][-1]["review"] = {
        "verdict": cmd.verdict,
        "reason": cmd.reason,
        "by": who,
    }
    item["status"] = "confirmed" if cmd.verdict == "confirm" else "returned"
    return cmd.reason


def decision(data, cmd, actor):
    who = str(actor.user_id)
    if cmd.action == "value":
        first, last = data["observations"][0], data["observations"][-1]
        data["value"] = {
            "from": first["observed_on"],
            "to": last["observed_on"],
            "adoption_change": round(
                100
                * (
                    last["active"] / last["eligible"]
                    - first["active"] / first["eligible"]
                ),
                2,
            ),
            "reliability_change": round(
                100
                * (
                    last["successful"] / last["requests"]
                    - first["successful"] / first["requests"]
                ),
                2,
            ),
            "conclusion": cmd.conclusion,
            "by": who,
            "persona": actor.persona,
            "status": "pending",
        }
        return cmd.conclusion
    if cmd.action == "review_value":
        data["value"].update(
            status="confirmed" if cmd.verdict == "confirm" else "returned",
            reviewer=who,
            review=cmd.reason,
        )
        return cmd.reason
    if cmd.action == "propose":
        need(
            cmd.choice != "renew" or positive_renewal(data),
            409,
            "原条件续约须满足全部承诺及最近健康阈值；仍有缺口可提交调整或退出",
        )
        data["decision"] = {**fields(cmd), "by": who}
        data["stage"] = "decision_pending"
        return cmd.reason
    data["decision"].update(verdict=cmd.verdict, reviewer=who, review=cmd.reason)
    data["stage"] = "decided" if cmd.verdict == "confirm" else "active"
    return cmd.reason


def eligible_owner(db, actor, opp, uid):
    business._owner(db, actor, opp.space_id, uid)
    need(
        db.get(CommercialCredential, uid).persona in TEAM,
        422,
        "请选择可办理的销售、售前、交付或服务成员",
    )


def transition(db, actor, opp, data, cmd):
    who = str(actor.user_id)
    if cmd.action == "handoff":
        eligible_owner(db, actor, opp, cmd.owner_id)
        need(str(cmd.owner_id) != who, 422, "请选择其他成员接收")
        data["handoff"] = {
            "id": str(uuid4()),
            "owner_id": str(cmd.owner_id),
            "by": who,
            "checklist": lines(cmd.checklist),
            "coach_id": who,
            "coach_changes": [],
            "scenario": cmd.scenario,
            "changes": [],
            "attempts": [],
        }
        data["stage"] = "handover"
        return cmd.scenario
    handoff = data["handoff"]
    if cmd.action == "delegate_coach":
        eligible_owner(db, actor, opp, cmd.owner_id)
        former = handoff.get("coach_id", handoff["by"])
        target = str(cmd.owner_id)
        need(
            target not in {former, who, handoff["owner_id"]}
            and db.get(CommercialCredential, cmd.owner_id).persona in SERVICE,
            422,
            "请选择另一位可办理的服务或交付成员，接班人不能评阅",
        )
        handoff.setdefault("coach_changes", []).append(
            {
                "from": former,
                "to": target,
                "by": who,
                "reason": cmd.reason,
                "revision": cmd.expected_revision + 1,
            }
        )
        handoff["coach_id"] = target
        return cmd.reason
    if cmd.action == "receive":
        item = pick(handoff["checklist"], cmd.item)
        need(not item.get("evidence"), 409, "该项已经接收")
        item.update(evidence=cmd.evidence, receiver=who)
        return item["title"] + " · " + cmd.evidence
    if cmd.action == "answer":
        handoff["exercise"] = {"response": cmd.response, "by": who, "status": "pending"}
        handoff["attempts"].append(handoff["exercise"])
        return cmd.response
    review = {
        "verdict": cmd.verdict,
        "reason": cmd.reason,
        "reviewer": who,
        "status": "confirmed" if cmd.verdict == "confirm" else "returned",
    }
    handoff["exercise"].update(review)
    handoff["attempts"][-1].update(review)
    if cmd.verdict == "confirm":
        data["stage"] = "completed"
    return cmd.reason


def update(db, actor, oid, rid, cmd):
    opp = service.writable(db, actor, oid)
    team.persona(actor, *ROLES[cmd.action])
    record, latest = records.lookup(db, actor, opp.space_id, KIND, rid, oid)
    permitted(db, actor, opp, latest.data)

    def build(_rid, old):
        data = deepcopy(old)
        if cmd.action == "coach" and data.get("handoff"):
            h = data["handoff"]
            need(
                str(actor.user_id) == h.get("coach_id", h["by"]),
                403,
                "仅原交接人或经授权改派的导师可评阅",
            )
        if (
            cmd.action == "delegate_coach"
            and data.get("handoff")
            and str(actor.user_id) != data["handoff"]["by"]
        ):
            require_role(db, opp.space_id, actor, "owner")
        need(
            cmd.action.startswith("impact_") or cmd.action in usable_actions(db, opp, data, actor),
            409,
            "请检查当前阶段、经办人及尚未通过的办理条件",
        )
        who = str(actor.user_id)
        if cmd.action.startswith("impact_"):
            note = impact.apply(db, actor, opp, data, cmd)
        elif cmd.action in (
            "check",
            "targets",
            "observe",
            "calendar",
            "notice",
            "acknowledge",
        ):
            note = facts(data, cmd, who, business_date())
        elif cmd.action in ("intervention", "complete", "verify", "reassign"):
            note = work(db, actor, opp, data, cmd)
        elif cmd.action in ("value", "review_value", "propose", "review_decision"):
            note = decision(data, cmd, actor)
        else:
            note = transition(db, actor, opp, data, cmd)
        data["history"].append(
            {
                "action": cmd.action,
                "by": who,
                "at": datetime.now(UTC).isoformat(),
                "revision": cmd.expected_revision + 1,
                "note": note,
            }
        )
        return data

    row = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=record.object_key,
        expected=cmd.expected_revision,
        command=cmd,
        create_data=build,
    )
    if cmd.action.startswith("impact_") or row["data"].get("impact_trials"):
        # A retried write must not return an older, already superseded decision.
        latest_record, fresh = records.lookup(db, actor, opp.space_id, KIND, rid, oid)
        row = records.output(latest_record, fresh)
    return view(db, actor, opp, row)
