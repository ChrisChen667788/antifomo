"""Compile an opt-in visit agenda without converting report text to customer facts."""
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_business import CommercialAccount
from app.models.commercial_playbook import PlaybookRevision
from app.services import commercial_intelligence as intel
from app.services import commercial_playbook as plans
from app.services.commercial_claim_pair import _member
from app.services.commercial_r10_packages import package_rows
from app.services.commercial_runtime import digest

QUESTIONS = {
    "sales": [
        "资金从哪里出，何时能确认预算？",
        "谁有权决定采购，谁能否决？",
        "立项、采购和签约各在哪一天？",
    ],
    "sa": [
        "请用一笔实际业务还原场景、输入和输出。",
        "哪一份样本获准使用，有哪些使用限制？",
        "由谁验收，按什么指标和基准判断？",
    ],
}


def choices(db, actor, opp):
    signal = intel.get_signal(db, actor, opp.signal_id)
    account = db.get(CommercialAccount, opp.account_id)
    lots = list(dict.fromkeys(p["lot"] for p in package_rows(signal) if p["lot"]))
    latest = db.scalar(select(PlaybookRevision).where(
        PlaybookRevision.opportunity_id == opp.id
    ).order_by(PlaybookRevision.revision.desc()).limit(1))
    plan = plans.plan_out(db, actor, opp, latest) if latest else None
    pin = {
        "opportunity_id": str(opp.id), "opportunity_revision": opp.revision,
        "account_id": str(account.id), "account_revision": account.revision,
        "source_revision": signal["revision_id"], "source_id": signal["id"],
        "plan_id": plan["id"] if plan else None, "plan_revision": plan["revision"] if plan else None,
    }
    cards = [
        {"action_type": card["action_type"], "title": card["title"], "summary": card["summary"]}
        for card in plan["cards"]
    ] if plan and plan["mode"] == "formal" else []
    return {
        **pin, "account": account.name, "project_number": signal["project"].get("number"),
        "lots": lots, "basis": digest([pin, lots]), "cards": cards, "questions": QUESTIONS,
    }


def confirm(db, actor, oid, command):
    opp = plans.locked_opp(db, actor, oid)
    current = choices(db, actor, opp)
    brief = command.brief
    agenda = brief.agenda
    if agenda.basis != current["basis"] or agenda.lot_id not in (current["lots"] or [None]):
        raise HTTPException(409, "客户、商机、标包或计划版本已变化，请刷新后重新选择")
    if not set(agenda.cards).issubset({row["action_type"] for row in current["cards"]}):
        raise HTTPException(409, "议题不是本商机当前可用的行动卡")
    if not command.due_at or command.due_at <= datetime.now(UTC):
        raise HTTPException(422, "联访须填写未来跟进日期")
    if not brief.partner_id or not brief.partner_action:
        raise HTTPException(422, "联访须同时指定销售和售前，分别写清下一步")
    signal = {"id": current["source_id"]}
    for uid, is_sales in ((command.owner_id, command.role == "sales"), (brief.partner_id, command.role != "sales")):
        _member(db, actor, opp.space_id, uid, "sales" if is_sales else "presales", signal, oid)
    # Store identifiers only. The recipient must still have report access to see card detail.
    return {
        **{k: current[k] for k in ("account_id", "account_revision", "opportunity_id", "plan_id", "plan_revision", "source_revision")},
        "lot_id": agenda.lot_id, "cards": agenda.cards,
        "original_owner_id": str(opp.owner_id), "requires_sample": not bool(brief.input),
    }
