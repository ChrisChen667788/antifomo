"""Internal second reads. They never count as a customer reply, transfer or SLA pause."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException

from app.services import commercial_business as business
from app.services import commercial_service_shift as shifts
from app.services.commercial_runtime import digest


def now():
    return datetime.now(UTC)


def basis(data, handover):
    # Ignore unrelated drafts, review approvals and CRM receipts.
    return digest(
        [
            len(data["events"]),
            [i for i, event in enumerate(data["events"]) if event.get("approval_invalid")],
            data["owner_id"],
            data["state"],
            data.get("contract"),
            data["delivery_revision"],
            handover,
        ]
    )


def summary(db, actor, opp, data, handover, at):
    history = data.get("coordination") or []
    if not history:
        return None
    last = history[-1]
    state = last["action"]
    if state in {"request", "confirm"}:
        if data["state"] == "closed" or last["basis"] != basis(data, handover):
            state = "stale"
        else:
            try:
                business._owner(db, actor, opp.space_id, UUID(last["receiver_id"]))
            except HTTPException as exc:
                if exc.status_code != 422:
                    raise
                state = "stale"
    due = datetime.fromisoformat(last["due_at"])
    return {
        "state": state,
        "assigned_to_me": str(actor.user_id) == last["receiver_id"],
        "overdue": state == "request" and at >= due,
        "as_of": at.isoformat(),
        "history": [{k: v for k, v in event.items() if k != "basis"} for event in history],
    }


def in_view(db, actor, opp, data, view, at):
    history = data.get("coordination")
    if not history:
        return False
    last = history[-1]
    who = str(actor.user_id)
    if view == "redo" and data["owner_id"] != who:
        return False
    if view in {"coordination", "escalate"} and last["action"] != "request":
        return False
    if view == "coordination" and last["receiver_id"] != who:
        return False
    if view == "escalate" and datetime.fromisoformat(last["due_at"]) > at:
        return False
    handover = shifts.status(db, actor, opp, data, at)
    status = summary(db, actor, opp, data, handover, at)
    if view == "coordination":
        return status["assigned_to_me"] and status["state"] == "request"
    if view == "escalate":
        return status["overdue"]
    return status["state"] in {"return", "stale"} and data["owner_id"] == str(actor.user_id)


def apply(db, actor, opp, cid, data, cmd):
    from app.services.commercial_service_cases import owner_or_manager
    from app.services.commercial_service_amendments import authorised

    if data["state"] == "closed":
        raise HTTPException(409, "已关单，不能办理协办")
    at = now()
    who = str(actor.user_id)
    handover = shifts.status(db, actor, opp, data, at)
    current = authorised(db, actor, opp, data)
    previous = summary(db, actor, opp, current, handover, at)
    pending = previous and previous["state"] == "request"
    history = data.get("coordination") or []
    if cmd.action == "request":
        owner_or_manager(db, actor, opp, data)
        if pending:
            raise HTTPException(409, "待回复中，请先撤回原请求")
        if str(cmd.receiver_id) in {who, data["owner_id"]}:
            raise HTTPException(422, "请选择负责人和发起人之外的协办人")
        business._owner(db, actor, opp.space_id, cmd.receiver_id)
        if cmd.due_at <= at:
            raise HTTPException(422, "请设置未来的回复期限")
        context = {
            "request_revision": cmd.expected_revision + 1,
            "receiver_id": str(cmd.receiver_id),
            "due_at": cmd.due_at.astimezone(UTC).isoformat(),
            "focus": cmd.focus,
            "basis": basis(current, handover),
        }
    else:
        if not pending or cmd.request_revision != history[-1]["request_revision"]:
            raise HTTPException(409, "协办依据已变化或请求已结束，请重新核对")
        if cmd.action == "withdraw":
            owner_or_manager(db, actor, opp, data)
        elif not previous["assigned_to_me"]:
            raise HTTPException(403, "请由协办人本人答复")
        context = {
            k: history[-1][k] for k in ("request_revision", "receiver_id", "due_at", "focus", "basis")
        }
    data["coordination"] = [
        *history,
        {
            **context,
            "at": at.isoformat(),
            "actor_id": who,
            "action": cmd.action,
            "note": cmd.note.strip(),
            "revision": cmd.expected_revision + 1,
        },
    ]
