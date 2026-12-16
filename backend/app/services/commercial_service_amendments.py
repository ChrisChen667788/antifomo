"""Pin case-specific addenda, authorised service holds and internal reminders."""

from datetime import datetime
from uuid import UUID

from fastapi import HTTPException

from app.services import commercial_service_shift as handover
from app.services import commercial_signal_evidence as files
from app.services.commercial_runtime import digest
from app.services.commercial_service_clocks import ZONE, clocks, sequence


def proof(db, actor, opp, data, window):
    from app.services.commercial_r12_bid import latest_attachment

    aid = window["approval_id"]
    src = files.attachment(db, actor, UUID(aid), with_content=False)
    if (
        src["signal_id"] != str(opp.signal_id)
        or latest_attachment(db, actor, aid)["id"] != aid
    ):
        raise HTTPException(409, "请核对当前项目最新的暂停申请")

    def minute(k):
        return (
            datetime.fromisoformat(window[k])
            .astimezone(ZONE)
            .strftime("%Y-%m-%d %H:%M")
        )

    q = f"合同 {data['contract_ref']} 同意暂停 {minute('approved_at')} 至 {minute('until')}"
    if q not in src["text"].splitlines() or any(
        v in src["text"] for v in ("撤销", "不同意暂停", "暂缓", "作废")
    ):
        raise HTTPException(422, "请核对批准原文与完整暂停区间")
    return src["sha256"]


def authorised(db, actor, opp, data):
    """Invalid or inaccessible evidence cannot suspend the service clock."""
    if not any(e.get("pause_window") for e in data["events"]):
        return data
    events = []
    for e in data["events"]:
        if w := e.get("pause_window"):
            try:
                proof(db, actor, opp, data, w)
            except HTTPException as err:
                if err.status_code not in (403, 404, 409, 410, 422):
                    raise
                e = {k: v for k, v in e.items() if k != "pause_window"}
                e["approval_invalid"] = True
        events.append(e)
    return {**data, "events": events}


def addendum(db, actor, opp, cid, data, cmd, at):
    pin = cmd.contract_pin.model_dump(mode="json")
    active = data.get("contract")
    if (
        not active
        or pin["id"] != active["id"]
        or pin["revision"] != active["revision"] + 1
    ):
        raise HTTPException(409, "请逐版核对同一登记合同的补充条款")
    terms = handover.terms(db, actor, opp, pin, latest=False)
    start = terms.get("effective_at")
    versions = sequence(data)
    if (
        not start
        or not datetime.fromisoformat(versions[-1]["effective_at"])
        < datetime.fromisoformat(start)
        <= at
    ):
        raise HTTPException(409, "补充条款未生效或生效时间有冲突")
    original = clocks(authorised(db, actor, opp, data), at)
    data.update(
        contract=pin,
        contract_terms=terms,
        term_sequence=[
            *versions,
            {"revision": pin["revision"], "terms": terms, "effective_at": start},
        ],
        **{
            k: terms[k]
            for k in ("contract_ref", "sla_minutes", "calendar", "pause_while_waiting")
        },
    )
    updated = clocks(authorised(db, actor, opp, data), at)
    data["clock_revisions"] = [
        *data.get("clock_revisions", []),
        {
            "case_id": str(cid),
            "case_revision": cmd.expected_revision,
            "actor_id": str(actor.user_id),
            "effective_at": start,
            "original": original,
            "updated": updated,
            "delta_minutes": round(
                updated["charged_minutes"] - original["charged_minutes"], 2
            ),
        },
    ]


def approve(db, actor, opp, data, window, at):
    previous = next(
        (e for e in reversed(data["events"]) if e["action"] == "wait"), None
    )
    if (
        not data.get("contract")
        or data["state"] != "waiting"
        or not previous
        or previous.get("wait_target") != "customer"
        or not data["pause_while_waiting"]
        or data["contract_terms"].get("pause_rule") != "approval"
    ):
        raise HTTPException(409, "仅适用于约定凭批复暂停的客户等待")
    since = datetime.fromisoformat(window["approved_at"])
    end = datetime.fromisoformat(window["until"])
    if not datetime.fromisoformat(previous["at"]) <= since <= at:
        raise HTTPException(409, "请核对本轮等待与实际批准时间")
    for e in reversed(data["events"]):
        if e["action"] == "wait":
            break
        if (old := e.get("pause_window")) and since < datetime.fromisoformat(
            old["until"]
        ) and end > datetime.fromisoformat(old["approved_at"]):
            raise HTTPException(409, "暂停区间与已核对的批复冲突")
    return {**window, "sha256": proof(db, actor, opp, data, window)}


def warn(data, result, cid, actor, cmd, at):
    kind = cmd.warning.clock_kind
    threshold = cmd.warning.threshold_minutes
    response = kind == "response"
    deadline = result["response_due_at" if response else "due_at"]
    if (
        data["state"] == "closed"
        or result["pending_review"]
        or not deadline
        or (response and result["first_response_minutes"] is not None)
        or result["response_minutes" if response else "charged_minutes"] < threshold
    ):
        raise HTTPException(409, "此时钟尚未达到提醒条件或正在核算")
    key = digest(
        [
            str(cid),
            kind,
            datetime.fromisoformat(deadline).isoformat(timespec="seconds"),
            threshold,
        ]
    )
    existing = data.get("clock_alerts", [])
    if any(r["key"] == key for r in existing):
        return
    data["clock_alerts"] = [
        *existing,
        {
            "key": key,
            "kind": kind,
            "deadline": deadline,
            "threshold_minutes": threshold,
            "actor_id": str(actor.user_id),
            "at": at.isoformat(),
            "internal": True,
            "case_revision": cmd.expected_revision,
            "events_digest": result["events_digest"],
            "terms_digest": result["terms_digest"],
        },
    ]
