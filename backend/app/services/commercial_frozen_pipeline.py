"""Immutable, project-scoped weekly judgments, independent of subsequent live mutations."""

from datetime import datetime, date
from decimal import Decimal
import re
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.models.entities import User

from app.models.commercial_playbook import ActionAssignment
from app.schemas.commercial_business import EvidenceRef
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_business as business, commercial_playbook as tasks
from app.services import (
    commercial_weekly_plan as planning,
    commercial_work_record as records,
)
from app.services import commercial_intelligence as intelligence
from app.services.commercial_identity import utc

ZONE = ZoneInfo("Asia/Shanghai")
MONEY = {
    "intent": "意向预算|意向金额",
    "forecast": "预计签约额|预计签约金额",
    "signed": "已签金额|已签署金额|签署金额",
    "income": "财务确认收入|财务已确认收入",
}
CURRENCY = {"CNY": "人民币|元|CNY", "USD": "美元|USD", "EUR": "欧元|EUR"}
RESULT = {
    "declined": "正式拒绝|确认流失|终止采购|未中标",
    "deferred": "推迟|延期|延后",
    "pending": "待定|未决|待确认|尚未决定",
}


class Fact(StrictModel):
    opportunity_id: UUID
    expected_revision: int = Field(ge=1)
    kind: Literal[
        "intent", "forecast", "signed", "income", "declined", "deferred", "pending"
    ]
    as_of: date
    reason: str = Field(min_length=1, max_length=500)
    evidence: EvidenceRef
    value: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    currency: Literal["CNY", "USD", "EUR"] | None = None
    confidence: Literal["likely", "uncertain", "unlikely"] | None = None


class Checkpoint(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")
    facts: list[Fact] = Field(default_factory=list, max_length=100)


def check(valid, message, code=422):
    if not valid:
        raise HTTPException(code, message)


def original(db, actor, opp, sid):
    source = business._signal(db, actor, sid, opp.space_id)
    if sid != opp.signal_id:
        main = business._signal(db, actor, opp.signal_id, opp.space_id)
        key = main.get("project", {}).get("package_key")
        check(
            key and source.get("project", {}).get("package_key") == key,
            "仅接受本商机或同一已核项目与标包的凭证",
        )
    return source


def choices(db, actor, sid, oid, signal_id):
    opp = business._opportunity(db, actor, oid)
    check(opp.space_id == sid, "商机不可见", 404)
    source = original(db, actor, opp, signal_id or opp.signal_id)
    return {
        "revision": opp.revision,
        "sources": [
            {
                "signal_id": source["id"],
                "revision_id": source["revision_id"],
                "span_id": s["id"],
                "quote": s["text"],
            }
            for s in source["spans"]
            if s["text"].strip() and len(s["text"]) <= 2000
        ],
    }


def validate(db, actor, opp, entry, day):
    check(entry.expected_revision == opp.revision, "商机已更新，请重新读取", 409)
    check(entry.as_of <= day, "不能提前记录未来凭证")
    ref = entry.evidence
    original(db, actor, opp, ref.signal_id)
    source = business.validate_ref(db, actor, opp.space_id, ref)
    check(
        any(
            str(s["id"]) == str(ref.span_id) and s["text"] == ref.quote
            for s in source["spans"]
        ),
        "需选择完整原文段落",
    )
    quote = ref.quote
    if entry.kind in MONEY:
        check(entry.value is not None and entry.currency, "金额和币种须与凭证一起登记")
        label = MONEY[entry.kind]
        currency = CURRENCY[entry.currency]
        matches = re.findall(
            rf"(?:^|[\s，。；;])(?:{label})\s*[:：]?\s*(?:({currency})\s*)?(\d+(?:\.\d+)?)\s*({currency})?(?=$|[\s，。；;])",
            quote,
        )
        check(
            len(matches) == 1
            and any(
                (before or after) and Decimal(number) == entry.value
                for before, number, after in matches
            ),
            "缺少与该口径、币种和金额完全一致的凭证",
        )
        if entry.kind in {"signed", "income"}:
            check(
                not re.search(
                    "未签|尚未|未确认|未生效|作废|已撤销|计划|预计|举例|样例|拟签",
                    quote,
                ),
                "待签或示例金额不能登记为已实现",
            )
    else:
        check(
            entry.value is None
            and entry.currency is None
            and re.search(RESULT[entry.kind], quote),
            "客户决定缺少相符的原文",
        )
    return entry.model_dump(mode="json")


def visible_fact(db, actor, sid, entry):
    ref = entry["evidence"]
    try:
        source = intelligence.get_evidence(db, actor, UUID(ref["revision_id"]))
    except HTTPException as exc:
        if exc.status_code in planning.HIDDEN:
            return False
        raise
    return source["space_id"] == str(sid) and any(
        str(s["id"]) == ref["span_id"] and s["text"] == ref["quote"]
        for s in source["spans"]
    )


def external(facts):
    outcome = next(
        (k for k in ("signed", "declined", "deferred", "pending") if k in facts),
        "unknown",
    )
    estimates = [f for f in facts.values() if f.get("confidence")]
    latest = max(estimates, key=lambda f: f["recorded_at"], default={})
    return {
        "outcome": outcome,
        "confidence": latest.get("confidence"),
        "amounts": {
            k: (
                {"currency": facts[k]["currency"], "value": facts[k]["value"]}
                if k in facts
                else None
            )
            for k in MONEY
        },
    }


def actions(db, actor, opp):
    rows, plans = planning.context(db, opp.id)
    items = []
    for key, row in rows.items():
        try:
            tasks.authorized(db, actor, row)
        except HTTPException as exc:
            if exc.status_code in planning.HIDDEN:
                continue
            raise
        plan = plans.get(key, {})
        if not planning.visible_plan(db, actor, opp, plan):
            continue
        items.append(
            {
                "id": key,
                "revision": row.revision,
                "status": row.status,
                "title": row.title,
                "owner_id": str(row.owner_id) if row.owner_id else None,
                "due_at": utc(row.due_at).isoformat() if row.due_at else None,
                "coordination": {
                    k: plan.get(k)
                    for k in (
                        "action",
                        "reason",
                        "actor_id",
                        "proof",
                        "previous",
                        "last_transfer",
                        "pending",
                        "parents",
                        "review_id",
                        "review_revision",
                        "abandoned",
                    )
                    if plan.get(k)
                },
            }
        )
    ids = set()
    for item in items:
        action = item["coordination"]
        for uid in (
            action.get("actor_id"),
            action.get("last_transfer", {}).get("manager_id"),
        ):
            if uid:
                ids.add(UUID(uid))
    if ids:
        names = {
            str(uid): name
            for uid, name in db.execute(
                select(User.id, User.name).where(User.id.in_(ids))
            )
        }
        for item in items:
            action = item["coordination"]
            if author := action.get("actor_id"):
                action["actor_name"] = names.get(author)
            if manager := action.get("last_transfer", {}).get("manager_id"):
                action["manager_name"] = names.get(manager)
    return sorted(items, key=lambda i: i["id"])


def build(db, actor, sid, rows, payload, now, kind):
    grouped = {}
    for entry in payload.facts:
        key = str(entry.opportunity_id)
        check(key in rows, "凭证对应商机不可见", 403)
        group = grouped.setdefault(key, {})
        check(entry.kind not in group, "同一商机同一口径请只提交一次")
        if entry.kind in {"signed", *RESULT}:
            check(not set(group).intersection({"signed", *RESULT}), "客户决定相互冲突")
        group[entry.kind] = entry
    prior = records.documents(db, actor, sid, kind)
    prev = (
        max(prior, key=lambda item: item["data"].get("as_at", ""), default={})
        .get("data", {})
        .get("states", {})
    )
    states = {}
    for key, row in rows.items():
        opp = business._opportunity(db, actor, UUID(key))
        previous = prev.get(key, {}).get("facts", {})
        facts = {k: v for k, v in previous.items() if visible_fact(db, actor, sid, v)}
        changed = []
        for category, entry in grouped.get(key, {}).items():
            fact = validate(db, actor, opp, entry, now.date())
            for old in facts.values():
                if old["kind"] == category and old["evidence"] == fact["evidence"]:
                    check(
                        all(
                            old.get(k) == fact.get(k)
                            for k in (
                                "value",
                                "currency",
                                "confidence",
                                "reason",
                                "as_of",
                            )
                        ),
                        "未引入新证据，不能调整判断",
                        409,
                    )
            if previous.get(category, {}).get("evidence") == fact["evidence"]:
                continue
            if category in {"signed", *RESULT}:
                for old in {"signed", *RESULT}:
                    facts.pop(old, None)
            fact["recorded_at"] = now.isoformat()
            facts[category] = fact
            changed.append(category)
        meetings = records.documents(db, actor, sid, "meeting", opp.id)
        state = {
            **row,
            "revision": opp.revision,
            "facts": facts,
            "actions": actions(db, actor, opp),
            "meetings": sum(m["data"].get("status") != "planned" for m in meetings),
            "judged_on": now.date().isoformat(),
            "new_facts": changed,
        }
        states[key] = state
    return {"as_at": now.isoformat(), "states": states}


def project(db, actor, sid, data, visible):
    result = {}
    for key, row in data["states"].items():
        if key not in visible:
            continue
        if "facts" not in row:
            result[key] = row
            continue
        opp = business._opportunity(db, actor, UUID(key))
        facts = {
            k: v for k, v in row["facts"].items() if visible_fact(db, actor, sid, v)
        }
        allowed = []
        for action in row["actions"]:
            task = db.get(ActionAssignment, UUID(action["id"]))
            if not task or task.opportunity_id != opp.id:
                continue
            try:
                tasks.authorized(db, actor, task)
            except HTTPException as exc:
                if exc.status_code in planning.HIDDEN:
                    continue
                raise
            if planning.visible_plan(db, actor, opp, action["coordination"]):
                allowed.append(action)
        result[key] = {
            **row,
            "actions": allowed,
            "facts": facts,
            "new_facts": [k for k in row["new_facts"] if k in facts],
            **external(facts),
        }
    return result


def compare(db, actor, sid, current, kind, first, second, review_on):
    check(first != second, "请选择两份不同的快照")
    docs = []
    for identifier in [first, second]:
        _, item = records.lookup(db, actor, sid, kind, identifier)
        at = (
            datetime.fromisoformat(item.data["as_at"])
            if item.data.get("as_at")
            else utc(item.created_at).astimezone(ZONE)
        )
        docs.append((at, project(db, actor, sid, item.data, current)))
    (start, left), (end, right) = docs
    review_on = review_on or end.date()
    check(start <= end, "结束快照早于起始快照")
    check(
        end.date() <= review_on <= datetime.now(ZONE).date(),
        "复核日须处于结束快照与今天之间",
    )
    totals = {k: {} for k in MONEY}
    counts = {
        "matched": 0,
        "changed": 0,
        "unchanged": 0,
        "added": 0,
        "known": 0,
        "predicted": 0,
        "hits": 0,
        "signed": 0,
        "declined": 0,
        "deferred": 0,
        "pending": 0,
        "external_updates": 0,
        "internal_done": 0,
        "overdue_unknown": 0,
    }
    items = []
    for key, row in sorted(right.items()):
        old = left.get(key)
        if old is None:
            change = "added"
        else:
            counts["matched"] += 1
            change = (
                "changed"
                if any(
                    old.get(k) != row.get(k)
                    for k in (
                        "stage",
                        "followup",
                        "due",
                        "actions",
                        "meetings",
                        "facts",
                        "revision",
                    )
                )
                else "unchanged"
            )
            outcome = row.get("outcome", "unknown")
            if outcome in {"signed", "declined"}:
                counts["known"] += 1
                if old.get("confidence") in {"likely", "unlikely"}:
                    counts["predicted"] += 1
                    counts["hits"] += int(
                        (old["confidence"] == "likely") == (outcome == "signed")
                    )
            counts[
                outcome if outcome in {"signed", "declined", "deferred"} else "pending"
            ] += 1
            if outcome in {"pending", "unknown"} and row["followup"] == "overdue":
                counts["overdue_unknown"] += 1
            counts["internal_done"] += sum(
                a["status"] == "completed" for a in row.get("actions", [])
            )
            counts["external_updates"] += sum(
                old.get("facts", {}).get(k, {}).get("evidence") != v["evidence"]
                for k, v in row.get("facts", {}).items()
            )
            for keytype, amount in row.get("amounts", {}).items():
                if amount:
                    group = totals[keytype]
                    curr = amount["currency"]
                    group[curr] = str(
                        Decimal(group.get(curr, "0")) + Decimal(amount["value"])
                    )
        counts[change] += 1
        items.append(
            {
                "opportunity_id": key,
                "title": row.get("title", "历史商机"),
                **row,
                "before": old,
                "change": change,
            }
        )
    return {
        "id": str(first),
        "to_checkpoint": str(second),
        "from_at": start,
        "to_at": end,
        "review_on": review_on,
        "counts": counts,
        "items": items,
        "totals": totals,
    }
