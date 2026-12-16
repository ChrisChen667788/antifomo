"""Delivery acceptance lots inherit their frozen scope and linked service-case permissions."""

from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_identity import CommercialCredential
from app.models.commercial_work_record import WorkRecordRevision
from app.models.entities import User
from app.services import commercial_acceptance_runs as runs
from app.services import commercial_business as business
from app.services import commercial_r7_service as delivery
from app.services import commercial_r8_revenue as team
from app.services import commercial_service_queue as tickets
from app.services import commercial_signal_evidence as files
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest
from app.services.commercial_service_clocks import ZONE

KIND = "r11_acceptance_lot"
BUILDERS = ("sa", "delivery")
REVIEWERS = ("sa", "delivery", "service")
ROLES = {
    "dependency": BUILDERS,
    "reassign_dependency": BUILDERS,
    "verify_dependency": REVIEWERS,
    "protocol": BUILDERS,
    "sample": REVIEWERS,
    "correct": BUILDERS,
    "retest": REVIEWERS,
    "verify_sample": REVIEWERS,
    "assign_verifier": BUILDERS,
    "seal": BUILDERS,
    "withdraw": BUILDERS,
    "receipt": ("sales", "sa", "delivery"),
    "verify_receipt": REVIEWERS,
    "drill": ("delivery",),
    "takeover": ("service",),
    "watch": ("service",),
    "reply": ("service",),
    "outcome": REVIEWERS,
    "review_outcome": REVIEWERS,
    "lesson": REVIEWERS,
    "answer": ("sales", "sa", "delivery", "service"),
    "coach": REVIEWERS,
}
STATES = {
    "dependency": ("draft",),
    "reassign_dependency": ("draft",),
    "verify_dependency": ("draft",),
    "protocol": ("draft",),
    "sample": ("planned",),
    "correct": ("failed",),
    "retest": ("corrected",),
    "verify_sample": ("verification_pending",),
    "assign_verifier": ("verification_pending",),
    "seal": ("passed",),
    "withdraw": ("sealed", "receipt_pending"),
    "receipt": ("sealed",),
    "verify_receipt": ("receipt_pending",),
    "drill": ("receipt_checked", "launch_ready"),
    "takeover": ("launch_ready",),
    "watch": ("operating",),
    "reply": ("operating",),
    "outcome": ("operating",),
    "review_outcome": ("operating",),
    "lesson": ("operating",),
    "answer": ("operating",),
    "coach": ("operating",),
}


def demand(check, code, reason):
    if not check:
        raise HTTPException(code, reason)


def stamp():
    return datetime.now(UTC)


def payload(cmd):
    return cmd.model_dump(
        mode="json", exclude={"action", "expected_revision", "idempotency_key"}
    )


def pin_key(scope):
    return tuple(
        scope[key] for key in ("delivery_id", "revision", "purpose", "item_id")
    )


def permitted(db, actor, opp, data):
    frozen, item = delivery.scope_item(db, actor, opp, data["scope"])
    demand(frozen["content_digest"] == data["scope_digest"], 409, "冻结范围已变化")
    for packet in data["packets"]:
        if packet.get("contents", {}).get("protocol", {}).get("poc"):
            runs.poc_basis(db, actor, opp, packet["contents"]["protocol"])
        if packet.get("receipt", {}).get("attachment_id"):
            runs.check_receipt(db, actor, opp, packet, packet["receipt"], current=False)
    if data.get("protocol", {}).get("poc"):
        runs.poc_basis(db, actor, opp, data["protocol"])
    for watch in data["watches"]:
        pin = watch["ticket"]
        team.ticket_at(db, actor, opp, pin["id"], pin["revision"])
    return item


def readable(db, actor, opp, row):
    item = permitted(db, actor, opp, row["data"])
    data = deepcopy(row["data"])
    if data.get("protocol") and not data["protocol"].get("basis_digest"):
        data["history_only"] = True
    lesson = data.get("lesson")
    if lesson and str(actor.user_id) != lesson["author"]:
        lesson.pop("rubric", None)
        lesson["answers"] = [
            a for a in lesson["answers"] if a["learner_id"] == str(actor.user_id)
        ]
    return {
        **row,
        "data": data,
        "criteria": item["acceptance_criteria"],
        "scope_title": item["title"],
    }


def archive_item(db, actor, sid, row, item):
    opp = business._opportunity(db, actor, row.opportunity_id)
    demand(opp.space_id == sid, 403, "空间不匹配")
    _, latest = records.lookup(db, actor, sid, KIND, row.id, opp.id)
    permitted(db, actor, opp, latest.data)
    return readable(db, actor, opp, item)


def board(db, actor, oid):
    opp = business._opportunity(db, actor, oid)
    scopes = delivery.scope_choices(db, actor, opp)
    rows = []
    for row in records.documents(db, actor, opp.space_id, KIND, oid):
        try:
            rows.append(readable(db, actor, opp, row))
        except HTTPException as exc:
            if exc.status_code not in delivery.HIDDEN:
                raise
    mapped = {pin_key(row["data"]["scope"]) for row in rows}
    options = []
    for _, ticket, *_ in tickets.visible(db, actor, opp.space_id, oid=oid):
        d = ticket["data"]
        options.append(
            {
                "id": ticket["id"],
                "revision": ticket["revision"],
                "title": d["title"],
                "scope": {
                    "delivery_id": d["delivery_id"],
                    "revision": d["delivery_revision"],
                    "purpose": d["purpose"],
                    "item_id": d["item_id"],
                },
            }
        )
    return {
        "items": rows,
        "choices": scopes,
        "unmapped": [s for s in scopes if pin_key(s) not in mapped],
        "tickets": options,
        "proposals": runs.options(db, actor, opp),
        "needs_proposal": bool(runs.candidates(db, actor, opp)),
        "receipt_files": [
            {k: attachment[k] for k in ("id", "version", "filename", "sha256")}
            for attachment in files.list_attachments(db, actor, opp.signal_id)["items"]
        ]
        if opp.signal_id
        else [],
    }


def history(db, actor, oid, rid):
    opp = business._opportunity(db, actor, oid)
    _, latest = records.lookup(db, actor, opp.space_id, KIND, rid, oid)
    permitted(db, actor, opp, latest.data)
    versions = db.scalars(
        select(WorkRecordRevision)
        .where(WorkRecordRevision.record_id == rid)
        .order_by(WorkRecordRevision.revision)
    )
    items = []
    for version in versions:
        permitted(db, actor, opp, version.data)
        items.append(
            {
                "revision": version.revision,
                "actor_id": str(version.actor_id),
                **version.data["event"],
            }
        )
    return {"items": items}


def create(db, actor, oid, cmd):
    opp = delivery.writable(db, actor, oid)
    team.persona(actor, *BUILDERS)
    demand(cmd.expected_revision == 0, 422, "新批次从第零版开始")
    pin = cmd.scope.model_dump(mode="json")
    frozen, _item = delivery.scope_item(db, actor, opp, pin)

    def build(_rid, _old):
        return {
            **payload(cmd),
            "scope_digest": frozen["content_digest"],
            "state": "draft",
            "dependencies": [],
            "samples": [],
            "corrections": [],
            "watches": [],
            "packets": [],
            "event": {
                "action": "create",
                "at": stamp().isoformat(),
                "note": cmd.boundary,
            },
        }

    row = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=digest([pin, cmd.title.casefold()]),
        command=cmd,
        expected=0,
        create_data=build,
    )
    return readable(db, actor, opp, row)


def scope_commands(db, actor, opp, data, cmd, who, at):
    if cmd.action == "dependency":
        business._owner(db, actor, opp.space_id, cmd.owner_id)
        owner = db.get(CommercialCredential, cmd.owner_id)
        demand(
            str(cmd.owner_id) != who and owner.persona in REVIEWERS,
            422,
            "请选择另一位售前、交付或服务成员核实",
        )
        demand(
            all(d["requirement"] != cmd.requirement for d in data["dependencies"]),
            409,
            "该前置条件已经登记",
        )
        data["dependencies"].append(
            {
                **payload(cmd),
                "id": str(uuid4()),
                "author": who,
                "owner_name": db.get(User, cmd.owner_id).name,
            }
        )
        return cmd.requirement
    if cmd.action in {"verify_dependency", "reassign_dependency"}:
        item = next(
            (d for d in data["dependencies"] if d["id"] == str(cmd.dependency_id)), None
        )
        demand(item is not None, 404, "前置条件不存在")
        demand("proof" not in item, 409, "该前置条件已经核实")
        if cmd.action == "reassign_dependency":
            business._owner(db, actor, opp.space_id, cmd.owner_id)
            replacement = db.get(CommercialCredential, cmd.owner_id)
            previous = item.setdefault("reassignments", [])
            excluded = {who, item["author"], item["owner_id"]}
            excluded.update(change["actor_id"] for change in previous)
            target = str(cmd.owner_id)
            demand(
                target not in excluded and replacement.persona in REVIEWERS,
                422,
                "请选择其他可办理的售前、交付或服务成员，提报人和改派人不能核实同一条件",
            )
            old_owner = db.get(User, UUID(item["owner_id"]))
            replacement_name = db.get(User, cmd.owner_id).name
            previous.append(
                {
                    "from_owner_id": item["owner_id"],
                    "from_owner_name": item.get("owner_name")
                    or (old_owner.name if old_owner else None),
                    "to_owner_id": target,
                    "to_owner_name": replacement_name,
                    "actor_id": who,
                    "reason": cmd.reason,
                    "at": at.isoformat(),
                }
            )
            item["owner_id"] = target
            item["owner_name"] = replacement_name
            return cmd.reason
        demand(
            item["author"] != who and item["owner_id"] == who,
            403,
            "由指定的另一位成员核实条件",
        )
        item.update(proof=cmd.proof, verifier=who, verified_at=at.isoformat())
        return cmd.proof
    demand(
        all(d.get("proof") for d in data["dependencies"]), 409, "请先核实全部前置条件"
    )
    data.update(protocol=runs.bind(db, actor, opp, data, payload(cmd)), state="planned")
    return cmd.population


def sample_commands(data, cmd, who, at):
    if cmd.action == "correct":
        data.update(
            correction={
                **payload(cmd),
                "author": who,
                "at": at.isoformat(),
                "run_id": data["samples"][-1]["run_id"],
            },
            state="corrected",
        )
        data["corrections"].append(data["correction"])
        return cmd.fix
    return runs.run(data, cmd, who, at)


def packet_commands(db, actor, opp, rid, data, cmd, who, at):
    if cmd.action == "seal":
        last = data["samples"][-1]
        demand(
            last.get("kind") == "verify_sample"
            and last["meets"]
            and last["basis_digest"] == data["protocol"]["basis_digest"],
            409,
            "请先独立复验同一基线",
        )
        contents = {
            k: deepcopy(data[k])
            for k in (
                "scope",
                "scope_digest",
                "title",
                "boundary",
                "dependencies",
                "protocol",
                "samples",
                "corrections",
            )
        }
        packet = {
            "digest": digest([str(rid), cmd.expected_revision + 1, contents]),
            "sealed_at": at.isoformat(),
            "author": who,
            "revision": cmd.expected_revision + 1,
            "contents": contents,
        }
        packet["customer_report"] = runs.report(packet)
        data["packets"].append(packet)
        data["state"] = "sealed"
        return packet["digest"]
    packet = data["packets"][-1]
    if cmd.action == "withdraw":
        packet["withdrawn"] = {"reason": cmd.reason, "at": at.isoformat(), "actor": who}
        data["state"] = "draft"
        data.pop("correction", None)
        data.pop("protocol", None)
        data["corrections"] = []
        data["samples"] = []
        return cmd.reason
    if cmd.action == "receipt":
        sealed_day = datetime.fromisoformat(packet["sealed_at"]).astimezone(ZONE).date()
        demand(
            sealed_day <= cmd.received_on <= at.astimezone(ZONE).date(),
            422,
            "反馈日期须在封卷日至今天之间",
        )
        runs.check_receipt(db, actor, opp, packet, payload(cmd), current=True)
        packet["receipt"] = {**payload(cmd), "author": who}
        data["state"] = "receipt_pending"
        return cmd.locator
    receipt = packet["receipt"]
    demand(receipt["author"] != who, 403, "请由另一位成员核对回执")
    demand(cmd.packet_digest == packet["digest"], 409, "请核对本版封卷摘要")
    runs.check_receipt(db, actor, opp, packet, receipt, current=True)
    demand(receipt["file_hash"] == cmd.file_hash, 422, "所选回执与登记文件指纹不符")
    receipt["checked"] = {"reviewer": who, "finding": cmd.finding, "at": at.isoformat()}
    data["state"] = "receipt_checked" if receipt["decision"] == "accepted" else "failed"
    return cmd.finding


def operations(db, actor, opp, data, cmd, who, at):
    if cmd.action == "drill":
        data["drill"] = {**payload(cmd), "actor": who, "at": at.isoformat()}
        data["state"] = "launch_ready" if cmd.result == "ready" else "receipt_checked"
        return cmd.proof
    if cmd.action == "takeover":
        data.update(
            takeover={"runbook": cmd.runbook, "actor": who, "at": at.isoformat()},
            state="operating",
        )
        return cmd.runbook
    if cmd.action == "watch":
        pin = cmd.ticket.model_dump(mode="json")
        current, ticket = team.ticket_at(db, actor, opp, pin["id"], pin["revision"])
        t = ticket["data"]
        demand(current["revision"] == pin["revision"], 409, "请刷新工单版本")
        demand(
            (t["delivery_id"], t["delivery_revision"], t["purpose"], t["item_id"])
            == pin_key(data["scope"]),
            422,
            "请选择绑定此冻结条目的工单",
        )
        demand(
            not any(w["ticket"]["id"] == pin["id"] for w in data["watches"]),
            409,
            "此工单已纳入跟踪",
        )
        data["watches"].append(
            {
                **payload(cmd),
                "opened_at": t["events"][0]["at"],
                "title": t["title"],
                "case_first_response_minutes": ticket["clocks"][
                    "first_response_minutes"
                ],
            }
        )
        return t["title"]
    watch = next(
        (w for w in data["watches"] if w["ticket"]["id"] == str(cmd.ticket_id)), None
    )
    demand(
        watch is not None and "response" not in watch, 409, "工单未跟踪或已经登记首响"
    )
    opened = datetime.fromisoformat(watch["opened_at"])
    demand(opened <= cmd.responded_at <= at, 422, "首响时间须在工单开启与当前时刻之间")
    minutes = (cmd.responded_at - opened).total_seconds() / 60
    watch["response"] = {
        "at": cmd.responded_at.isoformat(),
        "author": who,
        "proof": cmd.proof,
        "elapsed_minutes": round(minutes, 2),
        "within_target": minutes <= watch["target_minutes"],
    }
    return cmd.proof


def outcome_commands(data, cmd, who, at):
    if cmd.action == "outcome":
        demand(
            not data.get("outcome") or data["outcome"].get("decision") == "return",
            409,
            "已有待核或确认的对照",
        )
        demand(
            cmd.baseline_on < cmd.observed_on <= at.astimezone(ZONE).date()
            and cmd.baseline_on
            <= datetime.fromisoformat(data["takeover"]["at"]).astimezone(ZONE).date()
            <= cmd.observed_on,
            422,
            "两期日期须跨越本批服务接管日，观察日期不得晚于今天",
        )
        change = cmd.after - cmd.before
        improved = change if cmd.direction == "higher" else -change
        data["outcome"] = {
            **payload(cmd),
            "author": who,
            "delta": change,
            "improvement": improved,
            "relative_percent": round(100 * (improved / cmd.before), 2)
            if cmd.before
            else None,
        }
        return cmd.metric
    outcome = data.get("outcome")
    demand(outcome and "decision" not in outcome, 409, "没有待核的对照")
    demand(outcome["author"] != who, 403, "由另一位成员复核指标")
    outcome.update(**payload(cmd), reviewer=who)
    return cmd.finding


def lesson_commands(data, cmd, who, at):
    if cmd.action == "lesson":
        demand(
            data.get("outcome", {}).get("decision") == "confirm",
            409,
            "请先复核指标对照",
        )
        demand(not data.get("lesson"), 409, "此批次已生成训练案例")
        data["lesson"] = {
            **payload(cmd),
            "author": who,
            "answers": [],
            "packet_digest": data["packets"][-1]["digest"],
            "metric": data["outcome"]["metric"],
        }
        return cmd.question
    if data.get("protocol") and not data["protocol"].get("basis_digest"):
        data["history_only"] = True
    lesson = data.get("lesson")
    demand(lesson, 409, "尚无案例")
    if cmd.action == "answer":
        demand(lesson["author"] != who, 403, "出题人不能作答自己的案例")
        prev = next(
            (a for a in reversed(lesson["answers"]) if a["learner_id"] == who), None
        )
        demand(prev is None or prev.get("decision") == "retry", 409, "已提交作答")
        lesson["answers"].append(
            {"learner_id": who, "answer": cmd.answer, "submitted_at": at.isoformat()}
        )
        return "已提交项目复述"
    demand(lesson["author"] == who, 403, "由出题导师核对复述")
    response = next(
        (
            a
            for a in reversed(lesson["answers"])
            if a["learner_id"] == str(cmd.learner_id) and "decision" not in a
        ),
        None,
    )
    demand(response, 409, "未找到待反馈的复述")
    response.update(
        decision=cmd.decision, feedback=cmd.feedback, reviewed_at=at.isoformat()
    )
    return "已记录导师反馈"


def update(db, actor, oid, rid, cmd):
    opp = delivery.writable(db, actor, oid)
    if cmd.action == "reassign_dependency" and actor.persona not in BUILDERS:
        require_role(db, opp.space_id, actor, "owner")
    else:
        team.persona(actor, *ROLES[cmd.action])
    record, current = records.lookup(db, actor, opp.space_id, KIND, rid, oid)
    permitted(db, actor, opp, current.data)
    who = str(actor.user_id)

    def build(_rid, old):
        data = deepcopy(old)
        at = stamp()
        demand(data["state"] in STATES[cmd.action], 409, "当前批次阶段不支持此操作")
        if cmd.action != "withdraw":
            runs.live(db, actor, opp, data)
        if cmd.action in (
            "dependency",
            "reassign_dependency",
            "verify_dependency",
            "protocol",
        ):
            note = scope_commands(db, actor, opp, data, cmd, who, at)
        elif cmd.action == "assign_verifier":
            note = runs.assign(db, actor, opp, data, cmd, who, at)
        elif cmd.action in ("sample", "correct", "retest", "verify_sample"):
            note = sample_commands(data, cmd, who, at)
        elif cmd.action in ("seal", "withdraw", "receipt", "verify_receipt"):
            note = packet_commands(db, actor, opp, rid, data, cmd, who, at)
        elif cmd.action in ("drill", "takeover", "watch", "reply"):
            note = operations(db, actor, opp, data, cmd, who, at)
        elif cmd.action in ("outcome", "review_outcome"):
            note = outcome_commands(data, cmd, who, at)
        else:
            note = lesson_commands(data, cmd, who, at)
        data["event"] = {"action": cmd.action, "note": note, "at": at.isoformat()}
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
    return readable(db, actor, opp, row)
