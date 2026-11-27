"""Sales priority is a reviewable ordering inside the opportunity's existing eligibility group."""

from datetime import datetime
from uuid import UUID

from fastapi import HTTPException

from app.services import commercial_business as business
from app.services import commercial_work_record as records
from app.services.commercial_runtime import digest

KIND = "followup_priority"
ORDER = {"first": 0, "normal": 1, "later": 2}


def explain(item, signal, purchase, decision):
    assessment = item.get("latest_assessment")
    facts = (
        assessment["input"].get("facts", {})
        if assessment and not assessment["stale"]
        else {}
    )
    bid = decision["data"] if decision else {}
    qualification = facts.get("qualification", {}).get("value", "unknown")
    if qualification == "yes" and purchase.get("qualification_updates"):
        cited = {r["revision_id"] for r in facts.get("qualification", {}).get("evidence", [])}
        if not set(purchase["qualification_updates"]) <= cited:
            qualification = "unknown"
    if bid.get("qualification") == "failed":
        qualification = "no"
    if bid.get("choice") in {"verify", "partner"} and qualification == "yes":
        qualification = "unknown"
    dates = [
        d["at"]
        for d in [*purchase.get("deadlines", []), *purchase.get("notice_deadlines", [])]
        if d["kind"] == "submission" and d.get("status") == "upcoming" and d.get("at")
    ]
    submission = (
        min(dates, key=datetime.fromisoformat)
        if dates and purchase.get("deadline_status") == "upcoming"
        else None
    )
    basis = {
        "stage": item["stage"],
        "opportunity_revision": item["revision"],
        "source_revision": signal["revision_id"],
        "assessment": assessment["id"] if facts else None,
        "decision_revision": decision["revision"] if decision else 0,
        "deadline_status": purchase.get("deadline_status"),
        "submission": submission,
        "qualification": qualification,
    }
    if purchase.get("lot_revisions") or purchase.get("lot_review_required"):
        basis["related_lot"] = [purchase.get("lot_revisions", []), bool(purchase.get("lot_review_required"))]
    return {
        "basis": digest(basis),
        "stage": item["stage"],
        "source_title": signal["title"],
        "source_signal_id": signal["id"],
        "source_revision": signal["revision_id"],
        "customer_fit": facts.get("capability_fit", {}).get("value", "unknown"),
        "fit_evidence": facts.get("capability_fit", {}).get("evidence", []),
        "qualification": qualification,
        "qualification_evidence": (
            facts.get("qualification", {}).get("evidence", [])
            if qualification == facts.get("qualification", {}).get("value")
            else []
        ),
        "qualification_gap": bid.get("gaps") or "",
        "bid_choice": bid.get("choice"),
        "source_type": signal.get("kind"),
        "submission": submission,
        "deadline_status": purchase.get("deadline_status"),
        "source_stage": signal.get("notice_kind"),
        "followup_due": item["deadline"],
    }


def detail(db, actor, item, signal, purchase):
    sid, oid = UUID(item["space_id"]), UUID(item["id"])
    decisions = records.documents(db, actor, sid, "bid_decision", oid)
    view = explain(item, signal, purchase, decisions[0] if decisions else None)
    previous = records.documents(db, actor, sid, KIND, oid)
    last = previous[0] if previous else None
    matches = bool(last and last["data"]["basis"] == view["basis"])
    return {
        **view,
        "can_edit": (
            actor.persona == "sales"
            or item["owner_id"] == str(actor.user_id)
            or business.require_role(db, sid, actor).owner_user_id == actor.user_id
        ),
        "revision": last["revision"] if last else 0,
        "preference": last["data"]["preference"] if matches else "normal",
        "reason": last["data"]["reason"] if matches else "",
        "requires_review": bool(last and not matches),
    }


def current_basis(db, actor, opp):
    item = business.get_opportunity(db, actor, opp.id)
    signal = business._signal(db, actor, opp.signal_id, opp.space_id)
    purchase = business.procurement(db, actor, opp.id) if signal["kind"] == "procurement" else {}
    decisions = records.documents(db, actor, opp.space_id, "bid_decision", opp.id)
    return explain(item, signal, purchase, decisions[0] if decisions else None)


def readable_priority(db, actor, opp, saved):
    if saved["data"]["basis"] != current_basis(db, actor, opp)["basis"]:
        raise HTTPException(409, "商机依据已经变化，请刷新核对")
    return saved


def save(db, actor, oid, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    if actor.persona != "sales" and actor.user_id != opp.owner_id:
        from app.services.commercial_identity import require_role

        require_role(db, opp.space_id, actor, "owner")

    def record(_id, _old):
        current = current_basis(db, actor, opp)
        if current["basis"] != cmd.basis:
            raise HTTPException(409, "商机依据已经变化，请刷新核对")
        if (
            current["stage"] in {"won", "lost"}
            or current["deadline_status"] == "ended"
            or current["qualification"] == "no"
            or current["bid_choice"] == "defer"
        ):
            raise HTTPException(409, "已结束或硬资格受阻的商机不能调整跟进顺序")
        return {
            "preference": cmd.preference,
            "reason": cmd.reason,
            "basis": current["basis"],
        }

    saved = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=str(oid),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=record,
    )
    return readable_priority(db, actor, opp, saved)


def queue_order(item):
    view = item["followup_priority"]
    due = (
        datetime.fromisoformat(view["submission"]).timestamp()
        if view["submission"]
        else float("inf")
    )
    return (
        ORDER[view["preference"]],
        -item["priority"]["lower"],
        due,
        item["deadline"] or "9999",
        item["id"],
    )
