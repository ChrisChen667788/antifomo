"""Connect a signed handoff, frozen service items and native cases.

Only service work is delegated to the native case engine. Maintenance records,
customer evidence references and renewal checks are internal project decisions.
"""

from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy import select

from app.models.commercial_work_record import WorkRecord
from app.schemas.commercial_service_cases import CaseEvent, CreateCase
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_delivery as delivery
from app.services import commercial_playbook as tasks
from app.services import commercial_promises as promises
from app.services import commercial_r7_sales as sales
from app.services import commercial_service_cases as cases
from app.services import commercial_service_queue as queue
from app.services import commercial_work_record as records
from app.services.commercial_list_scope import project_list
from app.services.commercial_runtime import digest

KIND = "r22_service"
Text = Annotated[str, Field(min_length=1, max_length=600)]
Short = Annotated[str, Field(min_length=1, max_length=120)]
Measure = Annotated[Decimal, Field(ge=0, max_digits=13, decimal_places=3, allow_inf_nan=False)]


class Command(StrictModel):
    expected_revision: int = Field(ge=0, strict=True)
    idempotency_key: Short
    basis: str = Field(pattern="^[a-f0-9]{64}$")
    note: Text


class Open(Command):
    action: Literal["open"]
    item_id: UUID
    title: Short


class Follow(Command):
    case_id: UUID
    case_revision: int = Field(ge=1, strict=True)


class Step(Follow):
    action: Literal[
        "respond",
        "wait",
        "resume",
        "resolve",
        "verify",
        "reopen",
        "escalate",
        "take",
        "approve",
        "reject",
        "apply",
        "pass",
        "fail",
        "rollback",
        "confirm_fix",
        "review",
        "receive",
        "link",
        "breach",
        "cancel",
    ]


class Plan(Follow):
    action: Literal["plan"]
    risk: Literal["low", "medium", "high"]
    rollback_plan: Text
    test: Text
    start: AwareDatetime
    end: AwareDatetime


class Receipt(Follow):
    action: Literal["receipt", "dispute"]
    reference: Short
    received_at: AwareDatetime


class Prevent(Follow):
    action: Literal["prevent"]
    countermeasure: Text
    due: AwareDatetime


class Value(Follow):
    action: Literal["value"]
    metric: Short
    unit: Short
    direction: Literal["higher", "lower"]
    before: Measure
    after: Measure
    start: AwareDatetime
    end: AwareDatetime


Input = Annotated[Open | Step | Plan | Receipt | Prevent | Value, Field(discriminator="action")]


class BridgedCase(CreateCase):
    # Only the server supplies these fields to the native creator.
    release_revision: int
    release_digest: str
    scope_digest: str


def clock():
    return datetime.now(UTC)


def ensure(condition, code, status=409):
    if not condition:
        raise HTTPException(status, {"code": "fulfilment_" + code})


def valid(grants, event):
    return bool(event and grants.valid(event, event["job"]))


def change_state(log, auth, now):
    plan = log.get("plan")
    if not plan:
        return "none"
    # Loss of the approver cannot hide a change that was already made.
    if log.get("rollback"):
        return "rolled_back"
    if log.get("apply"):
        if log.get("fail") or not all(valid(auth, log[k]) for k in ("plan", "approve", "apply")):
            return "rollback_due"
        if valid(auth, log.get("pass")):
            return "tested"
        return "testing"
    if log.get("cancel"):
        return "cancelled"
    if log.get("reject"):
        return "rejected"
    if not valid(auth, plan):
        return "invalid"
    if now >= datetime.fromisoformat(plan["end"]):
        return "expired"
    if not valid(auth, log.get("approve")):
        return "pending"
    return "ready" if now >= datetime.fromisoformat(plan["start"]) else "scheduled"


def targets(db, actor, opp, window):
    """Use the latest service freeze only. Never infer permission from a handoff title."""
    choices = []
    for record in records.documents(db, actor, opp.space_id, delivery.KIND, opp.id):
        window.watch(record["id"], record["revision"])
        if record["data"].get("freezes", {}).get("service", {}).get("revision") != record["revision"]:
            continue
        try:
            frozen = delivery.frozen_for_opportunity(
                db, actor, opp, UUID(record["id"]), record["revision"], "service"
            )
        except HTTPException as exc:
            if exc.status_code not in queue.HIDDEN:
                raise
            continue
        for item in frozen["items"]:
            if item["status"] in {"accepted", "signed"}:
                choices.append(
                    {
                        "delivery_id": record["id"],
                        "delivery_revision": record["revision"],
                        "scope_digest": frozen["content_digest"],
                        "item_id": item["id"],
                        "title": item["title"],
                        "criteria": item["acceptance_criteria"],
                    }
                )
    return choices


def basis_gate(summary, choices, contract, now, db, actor, opp):
    missing = []
    if summary["stage"] != "won":
        missing.append("won")
    if not summary["usable"]:
        missing.append("release")
    if (summary["handoff"] or {}).get("status") != "accepted":
        missing.append("handoff")
    if not summary["signed"]:
        missing.append("signature")
    if not contract:
        missing.append("contract")
    elif summary["usable"]:
        terms = cases.shifts.terms(db, actor, opp, contract, latest=True)
        if terms.get("effective_at") and datetime.fromisoformat(terms["effective_at"]) > now:
            missing.append("future")
    if not choices:
        missing.append("freeze")
    return missing


def view_case(rec, scope, measures, log, grants, user, now, basis, missing, paid, members):
    case = rec["data"]
    status = change_state(log, grants, now)
    baseline = next(i for i in scope["items"] if i["id"] == case["item_id"])
    current = scope["current"] and baseline["status"] in {"accepted", "signed"}
    closed = case["state"] == "closed"
    owner = case["owner_id"]
    available = []
    roles = grants.roles
    is_service = "service" in roles
    in_charge = is_service and owner == user
    is_manager = "manager" in roles
    is_delivery = "delivery" in roles
    in_flight = status in ("testing", "rollback_due")
    linked = case.get("release_digest") == basis["release"] or (
        valid(grants, log.get("link")) and log["link"]["release"] == basis["release"]
    )
    if not linked and is_manager and current and not missing:
        available.append("link")
    blocked = missing or not current or not linked
    receipt = log.get("receipt")
    cycle = measures["reopen_count"]
    # A later native reopening or native re-verification supersedes customer evidence.
    accepted = bool(valid(grants, receipt) and closed and receipt["closure"] == measures["last_verified_at"])
    escalated = bool(log.get("escalate") and log["escalate"]["cycle"] == cycle)
    taken = escalated and valid(grants, log.get("take"))
    prevention = log.get("prevent")
    requires_fix = bool(
        cycle
        and not (
            valid(grants, prevention)
            and prevention["cycle"] == cycle
            and valid(grants, log.get("confirm_fix"))
        )
    )
    m = measures["remaining_minutes"]
    attention = (
        "closed"
        if closed
        else (
            "check"
            if measures["pending_review"] or m is None
            else "late"
            if measures["overdue"] or measures["response_status"] == "late"
            else "paused"
            if measures["paused"]
            else "due"
            if m <= 30
            else "working"
        )
    )
    unresolved_change = status not in {"none", "rejected", "rolled_back", "tested", "cancelled"}
    # Withdrawing an unexecuted plan remains safe when its window or authorisation expires.
    if unresolved_change and not in_flight and (is_delivery or is_manager):
        available.append("cancel")
    response = next(
        (
            entry["at"]
            for entry in case["events"]
            if entry["action"] in ("respond", "resolve")
            or entry["action"] == "wait"
            and entry.get("wait_target") != "internal"
        ),
        None,
    )
    late_response = bool(
        response
        and measures["response_due_at"]
        and datetime.fromisoformat(response) > datetime.fromisoformat(measures["response_due_at"])
    )
    breach = bool(late_response or measures["overdue"])
    unresolved_breach = breach and not (
        valid(grants, log.get("breach")) and log["breach"]["case_revision"] == rec["revision"]
    )
    if unresolved_breach and closed and is_manager and not blocked and owner != user:
        available.append("breach")
    if in_charge:
        if case["state"] == "open":
            if measures["first_response_minutes"] is None:
                available.append("respond")
            available.append("wait")
        if case["state"] == "waiting":
            available.append("resume")
        if case["state"] in ("open", "waiting") and not unresolved_change:
            available.append("resolve")
        if case["state"] == "verifying" and not unresolved_change:
            available.append("verify")
        if case["state"] in ("closed", "verifying"):
            available.append("reopen")
    if is_service and not closed and not escalated:
        available.append("escalate")
    if is_manager and escalated and not taken and log["escalate"]["actor"] != user:
        available.append("take")
    if in_flight and (is_delivery or is_service):
        available.append("rollback")
    if not blocked:
        if is_delivery and not closed and not in_flight:
            available.append("plan")
        if is_manager and not closed and status == "pending" and user != log["plan"]["actor"]:
            available.extend(["approve", "reject"])
        if is_delivery and not closed and status == "ready" and user != log["approve"]["actor"]:
            available.append("apply")
        if (
            is_service
            and status == "testing"
            and user not in {log["apply"]["actor"], log["approve"]["actor"]}
        ):
            available.extend(["pass", "fail"])
        if closed and is_delivery and not unresolved_change:
            available.extend(["receipt", "dispute"])
        if cycle and is_service:
            available.append("prevent")
        if (
            is_manager
            and valid(grants, prevention)
            and prevention["cycle"] == cycle
            and requires_fix
            and user != prevention["actor"]
            and closed
        ):
            available.append("confirm_fix")
        if closed and accepted and (is_delivery or is_service):
            available.append("value")
    value = log.get("value")
    risk = []
    if blocked:
        risk.append("basis")
    if unresolved_breach:
        risk.append("breach")
    if escalated and not taken:
        risk.append("escalation")
    if not closed:
        risk.append("open")
    if unresolved_change:
        risk.append("change")
    if not accepted:
        risk.append("receipt")
    if requires_fix:
        risk.append("recurrence")
    if not paid:
        risk.append("payment")
    if measures["pending_review"] or m is None:
        risk.append("clock")
    if not (accepted and valid(grants, value) and value["closure"] == measures["last_verified_at"]):
        risk.append("value")
    elif Decimal(value["improvement"]) <= 0:
        risk.append("flat")
    if not risk and is_manager and user not in {receipt["actor"], value["actor"]}:
        available.append("review")
    reviewed = (
        not risk and valid(grants, log.get("review")) and log["review"]["case_revision"] == rec["revision"]
    )
    if reviewed and "sales" in roles and log["review"]["actor"] != user:
        available.append("receive")
    received = reviewed and valid(grants, log.get("receive"))
    if received:
        available = [s for s in available if s not in ("review", "receive")]
    elif reviewed:
        available = [s for s in available if s != "review"]
    return {
        "id": rec["id"],
        "case_revision": rec["revision"],
        "revision": log.get("revision", 0),
        "title": case["title"],
        "owner": members.get(owner) if "service" in grants.jobs.get(owner, set()) else None,
        "state": case["state"],
        "linked": linked,
        "current": current,
        "breach": breach,
        "item": baseline["title"],
        "criteria": baseline["acceptance_criteria"],
        "attention": attention,
        "risk": risk,
        "actions": available,
        "clocks": {
            k: measures[k]
            for k in (
                "due_at",
                "response_due_at",
                "remaining_minutes",
                "first_response_minutes",
                "last_verified_at",
                "reopen_count",
                "overdue",
            )
        },
        "escalation": "taken" if taken else "pending" if escalated else "none",
        "prevention_late": bool(
            prevention
            and prevention["cycle"] == cycle
            and requires_fix
            and now > datetime.fromisoformat(prevention["due"])
        ),
        "change": status,
        "accepted": accepted,
        "reviewed": bool(reviewed),
        "received": bool(received),
        "history": [
            {k: v for k, v in e.items() if k not in ("actor", "authority")}
            | {"by": members.get(e["actor"]), "valid": valid(grants, e)}
            for e in log.get("history", [])[-24:][::-1]
        ],
        "events": [{k: e.get(k) for k in ("action", "at", "state")} for e in case["events"][-5:][::-1]],
    }


def read(db, actor, oid, *, for_write=False):
    with project_list(db, actor, oid) as window:
        opp = window.opp
        user = str(actor.user_id)
        grants = promises.Authority(db, actor, opp)
        roles = grants.roles
        promises.authorized(roles, "sales", "service", "delivery", "manager", "finance", "legal", "sa")
        summary = promises.read(db, actor, oid)
        prop = summary["proposal"] or {}
        contract = prop.get("contract")
        choices = targets(db, actor, opp, window)
        now = clock()
        missing = basis_gate(summary, choices, contract, now, db, actor, opp)
        members = {k: v["name"] for k, v in grants.users.items()}
        release = digest(
            [prop, (summary["handoff"] or {}).get("release_revision"), summary["receipts"].get("sign")]
        )
        basis = {
            "release": release,
            "source": summary["signal"]["revision_id"],
            "revision": summary["revision"],
            "choices": choices,
            "account": str(opp.account_id),
        }
        rows = []
        if contract and (summary["handoff"] or {}).get("status") == "accepted":
            logs = {r["data"]["case_id"]: r for r in records.documents(db, actor, opp.space_id, KIND, oid)}
            for _, rec, scope, measures, _ in queue.visible(db, actor, opp.space_id, oid=oid):
                data = rec["data"]
                if data.get("contract") != contract or data["purpose"] != "service":
                    continue
                window.watch(rec["id"], rec["revision"])
                log = {}
                if entry := logs.get(rec["id"]):
                    window.watch(entry["id"], entry["revision"])
                    log = {**entry["data"], "revision": entry["revision"]}
                rows.append(
                    view_case(
                        rec, scope, measures, log, grants, user, now, basis, missing, summary["paid"], members
                    )
                )
        rows.sort(
            key=lambda r: (
                r["state"] == "closed",
                r["clocks"]["remaining_minutes"] is None,
                r["clocks"]["remaining_minutes"] or 0,
                r["id"],
            )
        )
        latest = promises.Authority(db, actor, opp)
        ensure(
            roles == latest.roles
            and grants.jobs == latest.jobs
            and grants.org == latest.org
            and grants.project == latest.project,
            "role",
            403,
        )
        return {
            "basis": digest(basis),
            "observed_at": now.isoformat(),
            "missing": missing,
            "release_revision": (summary["handoff"] or {}).get("release_revision"),
            "reference": prop.get("quote_ref"),
            "criteria": prop.get("acceptance"),
            "contract": contract,
            "contract_ref": (
                cases.shifts.terms(db, actor, opp, contract, latest=False)["contract_ref"]
                if contract
                else None
            ),
            "internal_ticket": (summary["ticket"] or {}).get("state"),
            "may_open": not missing and "service" in roles,
            "choices": choices,
            "cases": rows,
            "external_action_authorized": False,
            **({"_release": release} if for_write else {}),
        }


NATIVE = {"respond", "wait", "resume", "resolve", "verify", "reopen"}
JOBS = {
    "service": (*NATIVE, "escalate", "pass", "fail", "prevent", "value", "rollback"),
    "manager": ("take", "approve", "reject", "confirm_fix", "review", "link", "breach", "cancel"),
    "delivery": ("plan", "apply", "receipt", "dispute", "value", "rollback", "cancel"),
    "sales": ("receive",),
}


def evolve(log, cmd, grants, user, row, now, release):
    action = cmd.action
    job = next(k for k, values in JOBS.items() if action in values and k in grants.roles)
    fields = cmd.model_dump(mode="json", exclude={"case_id", "expected_revision", "basis", "idempotency_key"})
    event = {
        **fields,
        "actor": user,
        "at": now.isoformat(),
        "job": job,
        "authority": grants.pin(user, job),
        "cycle": row["clocks"]["reopen_count"],
    }
    if action == "link":
        event["release"] = release
    if isinstance(cmd, Plan):
        ensure(cmd.start < cmd.end and now < cmd.end, "window", 422)
        for key in ("approve", "reject", "apply", "pass", "fail", "rollback", "cancel"):
            log.pop(key, None)
    if isinstance(cmd, Receipt):
        closure = row["clocks"]["last_verified_at"]
        ensure(closure and datetime.fromisoformat(closure) <= cmd.received_at <= now, "date", 422)
        event["closure"] = closure
        log.pop("value", None)
        log.pop("receipt", None)
    if isinstance(cmd, Prevent):
        ensure(cmd.due > now, "date", 422)
        log.pop("confirm_fix", None)
    if isinstance(cmd, Value):
        ensure(cmd.start < cmd.end <= now, "date", 422)
        event["closure"] = row["clocks"]["last_verified_at"]
        ensure(cmd.end >= datetime.fromisoformat(event["closure"]), "date", 422)
        delta = (cmd.after - cmd.before) * (1 if cmd.direction == "higher" else -1)
        event["improvement"] = str(delta)
        event["improvement_pct"] = str(round(100 * delta / cmd.before, 2)) if cmd.before else None
    if action == "escalate":
        log.pop("take", None)
    if action != "receive":
        log.pop("review", None)
        log.pop("receive", None)
    log[action] = event
    log["history"] = (log.get("history", []) + [event])[-24:]
    log["case_id"] = row["id"]
    return log


def write(db, actor, oid, cmd):
    opp = tasks.locked_opp(db, actor, oid)
    sales.require_open_space(db, opp.space_id)
    user = str(actor.user_id)
    # Serialize native service events, changes of scope and contractual revisions with this decision.
    db.execute(
        select(WorkRecord.id)
        .where(
            WorkRecord.opportunity_id == oid,
            WorkRecord.kind.in_((cases.KIND, delivery.KIND, "service_contract", promises.KIND)),
        )
        .order_by(WorkRecord.id)
        .with_for_update()
    ).all()
    view = read(db, actor, oid, for_write=True)
    ensure(cmd.basis == view["basis"], "basis")
    if isinstance(cmd, Open):
        grants = promises.Authority(db, actor, opp)
        ensure("service" in grants.roles, "role", 403)
        ensure(view["may_open"] and not cmd.expected_revision, "gate")
        choice = next((c for c in view["choices"] if c["item_id"] == str(cmd.item_id)), None)
        ensure(choice, "item")
        # Create the real native case. No second SLA clock or copied ticket.
        case = cases.create(
            db,
            actor,
            oid,
            BridgedCase(
                title=cmd.title,
                impact=cmd.note,
                contract=view["contract"],
                owner_id=actor.user_id,
                purpose="service",
                release_revision=view["release_revision"],
                release_digest=view["_release"],
                idempotency_key=cmd.idempotency_key,
                **{k: choice[k] for k in ("delivery_id", "delivery_revision", "item_id", "scope_digest")},
            ),
        )
        selected = case["id"]
    else:
        selected = str(cmd.case_id)
        row = next((r for r in view["cases"] if r["id"] == selected), None)
        ensure(row, "case", 404)
        grants = promises.Authority(db, actor, opp)
        ensure(any(k in grants.roles and cmd.action in actions for k, actions in JOBS.items()), "role", 403)
        if cmd.action in NATIVE:

            def apply(db, actor, opp, cid, data, action):
                ensure(row["revision"] == cmd.expected_revision, "revision")
                ensure(action.action in row["actions"], "transition")
                cases.event(db, actor, opp, cid, data, action)

            event = CaseEvent(
                action=cmd.action,
                note=cmd.note,
                expected_revision=cmd.case_revision,
                idempotency_key=cmd.idempotency_key,
                wait_target="internal" if cmd.action == "wait" else None,
            )
            cases.write(db, actor, oid, cmd.case_id, event, apply)
        else:

            def apply_record(_id, old):
                ensure(row["case_revision"] == cmd.case_revision, "case_revision")
                ensure(cmd.action in row["actions"], "transition")
                now = clock()
                if cmd.action == "apply":
                    ensure(change_state(old, grants, now) == "ready", "window")
                return evolve(deepcopy(old), cmd, grants, user, row, now, view["_release"])

            records.write(
                db,
                actor,
                space_id=opp.space_id,
                opportunity_id=oid,
                kind=KIND,
                object_key=selected,
                command=cmd,
                expected=cmd.expected_revision,
                create_data=apply_record,
            )
    return {**read(db, actor, oid), "selected": selected}
