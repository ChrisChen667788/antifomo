"""Project-scoped stakeholder coverage, lot scoring and independently signed POC gates."""

import re
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.api import commercial_poc as poc
from app.models.commercial_work_record import WorkRecord
from app.services import commercial_bid as bids
from app.services import commercial_business as business
from app.services import commercial_intelligence as intel
from app.services import commercial_playbook as tasks
from app.services import commercial_work_record as records
from app.services.commercial_knowledge import authorize_sources
from app.services import commercial_poc_measurement_basis as measurement_basis
from app.schemas.commercial_business import EvidenceRef
from app.services.commercial_r7_radar import readable_revision

STAKE = "r9_stakeholder"
FOLLOW = "r9_stakeholder_followup"
SCORE = "r9_scoring"
GATE = "r9_readiness"
KINDS = {STAKE, FOLLOW, SCORE, GATE}
ROLES = {
    "decision": "决策",
    "user": "业务使用",
    "procurement": "采购",
    "technical": "技术评审",
}


def lock_basis(db, opp, record_id):
    record = db.scalar(
        select(WorkRecord)
        .where(
            WorkRecord.id == record_id,
            WorkRecord.space_id == opp.space_id,
            WorkRecord.opportunity_id == opp.id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if record is None:
        raise HTTPException(404, "项目内未找到引用的记录")


def pin_checks(db, actor, opp, kind, data, *, current=False):
    if current and kind in (SCORE, GATE):
        record_id = data["bid_id"] if kind == SCORE else data["poc_id"]
        lock_basis(db, opp, UUID(record_id))
    if kind == STAKE:
        refs = [data["evidence"]] if data.get("evidence") else []
    elif kind == SCORE:
        bid, revision = bids.record(db, actor, opp, UUID(data["bid_id"]))
        bids.safe(db, actor, opp, records.output(bid, revision))
        if current:
            bids.require_open(revision.data)
        refs = [r["evidence"] for r in data["rows"]]
    elif kind == GATE:
        record, _ = records.lookup(
            db, actor, opp.space_id, "poc", UUID(data["poc_id"]), opp.id
        )
        plan = poc.pinned_poc(
            db, actor, opp, record.id, data["poc_revision"], "internal"
        )
        for metric in plan["measurements"]:
            if ref := metric.get("evidence"):
                readable_revision(
                    db, actor, opp.space_id, ref["signal_id"], ref["revision_id"]
                )
        fresh = poc.check_sources(db, actor, opp, plan, historical=not current)
        if current and record.revision != data["poc_revision"]:
            raise HTTPException(409, "验证计划已更新，请基于新复核版本重新评审")
        verified_rule = (
            "metrics" not in data
            or data.get("measurement_basis_version") == measurement_basis.BASIS_VERSION
        )
        if current and not verified_rule:
            raise HTTPException(409, "请按当前实测依据重新评审后签署")
        return fresh and record.revision == data["poc_revision"] and verified_rule
    else:
        refs = []
    for ref in refs:
        readable_revision(db, actor, opp.space_id, ref["signal_id"], ref["revision_id"])
    return authorize_sources(
        db, actor, opp.space_id, refs, allow_historical=not current
    )


def archive_item(db, actor, sid, row, item):
    if row.kind not in KINDS or sid != row.space_id:
        return None
    try:
        opp = business._opportunity(db, actor, row.opportunity_id)
        pin_checks(db, actor, opp, row.kind, item["data"])
        if row.kind == SCORE:
            item = {**item, "data": score_summary(item["data"])}
        return item if opp.space_id == sid else None
    except HTTPException as exc:
        if exc.status_code in (403, 404, 409, 422):
            return None
        raise


def visible(db, actor, opp, kind):
    out = []
    for row in records.documents(db, actor, opp.space_id, kind, opp.id):
        try:
            fresh = pin_checks(db, actor, opp, kind, row["data"])
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409, 422):
                raise
            continue
        if kind == SCORE:
            row = {**row, "data": score_summary(row["data"])}
        out.append({**row, "fresh": fresh})
    return out


def coverage(items):
    return {
        role: (
            "confirmed"
            if any(
                x["fresh"]
                and x["data"]["role"] == role
                and x["data"]["certainty"] == "confirmed"
                for x in items
            )
            else "hypothesis"
            if any(x["data"]["role"] == role for x in items)
            else "missing"
        )
        for role in ROLES
    }


def stake(db, actor, opp, cmd):
    ref = cmd.evidence.model_dump(mode="json") if cmd.evidence else None
    if cmd.certainty == "confirmed" and not ref:
        raise HTTPException(422, "已核角色需要一段已授权的项目原文")
    if ref:
        if ref["signal_id"] != str(opp.signal_id):
            raise HTTPException(422, "角色证据须来自本商机的情报")
        authorize_sources(db, actor, opp.space_id, [ref])
    return {
        "name": cmd.name,
        "role": cmd.role,
        "certainty": cmd.certainty,
        "basis": cmd.basis,
        "evidence": ref,
    }


def followup(db, actor, opp, rid, cmd):
    if coverage(visible(db, actor, opp, STAKE))[cmd.role] == "confirmed":
        raise HTTPException(409, "该角色已核实，无需创建缺口核实任务")
    if cmd.due_at <= datetime.now(UTC):
        raise HTTPException(422, "请选择未来的核实期限")
    task = tasks.add_assignment(
        db,
        actor,
        opp.id,
        origin_key="stakeholder:" + str(rid),
        title=f"核实{ROLES[cmd.role]}角色 · {cmd.next_step}",
        owner_id=cmd.owner_id,
        due_at=cmd.due_at,
    )
    return {
        "role": cmd.role,
        "next_step": cmd.next_step,
        "owner_id": str(cmd.owner_id),
        "due_at": cmd.due_at.isoformat(),
        "assignment_id": str(task.id),
    }


SCORE_TOKEN = re.compile(
    r"(?<![\d.+-])(\d+(?:\.\d{1,2})?)\s*分(?!钟)"
    r"|(?:评分权重|分值占比|占总分|权重)\s*(?:为|占)?\s*[:：]?\s*(\d+(?:\.\d{1,2})?)\s*[%％]"
)


def scoring_clauses(text):
    """Only publish unit-bearing, unambiguous scoring subclauses from the complete source span."""
    for fragment in re.split(r"[，,、；;。\n]", text):
        clause = fragment.strip()
        matches = list(SCORE_TOKEN.finditer(clause))
        if len(matches) != 1 or re.search(r"扣分|扣\s*\d|每项得|每次得", clause):
            continue
        match = matches[0]
        points = Decimal(match.group(1) or match.group(2))
        if 0 < points <= 100 and len(clause) <= 2000:
            criterion = re.sub(
                r"(?:最高(?:得|为)?|满分(?:为)?|分值(?:为)?|评分为|总分(?:为)?|得分为|[\s（(:：])+?$",
                "",
                clause[: match.start()],
            )
            if criterion.strip():
                yield clause, criterion.strip(), points


def score_clause(source, cmd):
    span = next(s for s in source["spans"] if s["id"] == str(cmd.evidence.span_id))
    label = re.sub(r"\s+", "", cmd.label).casefold()
    matches = [
        clause
        for clause, criterion, points in scoring_clauses(span["text"])
        if clause in cmd.evidence.quote
        and points == Decimal(str(cmd.points))
        and len(label) >= 2
        and re.search(r"[^\W\d_]", label)
        and label in re.sub(r"\s+", "", criterion).casefold()
    ]
    if len(matches) != 1:
        raise HTTPException(
            422, "请选择含该评分项名称和唯一满分的完整子句。百分比须明确标注为评分权重"
        )
    quote = matches[0]
    return quote, re.sub(r"\s+", "", quote).casefold()


def add_rule(db, actor, opp, previous, cmd):
    lock_basis(db, opp, cmd.bid_id)
    bid, state = bids.record(db, actor, opp, cmd.bid_id)
    bids.safe(db, actor, opp, records.output(bid, state))
    bids.require_open(state.data)
    if previous and previous["bid_id"] != str(bid.id):
        raise HTTPException(422, "请选择同一标包")
    source = business.validate_ref(db, actor, opp.space_id, cmd.evidence)
    bids.assert_package_link(db, actor, opp, source, state.data["package_key"])
    quote, clause_key = score_clause(source, cmd)
    prior_rows = previous.get("rows", [])
    if cmd.row_id and not any(row["id"] == str(cmd.row_id) for row in prior_rows):
        raise HTTPException(422, "待修订评分项不属于本包")
    rows = [row for row in prior_rows if row["id"] != str(cmd.row_id)]
    if any(
        r.get("clause_key") == clause_key
        or r["label"].casefold() == cmd.label.casefold()
        for r in rows
    ):
        raise HTTPException(409, "该评分项已登记")
    if (
        len(rows) >= 100
        or round(sum(r["points"] for r in rows if r.get("clause_key")) + cmd.points, 2)
        > 100
    ):
        raise HTTPException(422, "本包累计满分不能超过 100")
    rule = {
        "id": str(cmd.row_id or uuid4()),
        "label": cmd.label,
        "points": cmd.points,
        "evidence": {**cmd.evidence.model_dump(mode="json"), "quote": quote},
        "clause_key": clause_key,
        "response": None,
        "estimate": None,
    }
    return score_summary(
        {
            "bid_id": str(bid.id),
            "package_key": state.data["package_key"],
            "rows": [rule if row["id"] == rule["id"] else row for row in prior_rows]
            if cmd.row_id
            else [*rows, rule],
        }
    )


def respond(previous, cmd):
    rows = []
    if not any(r["id"] == str(cmd.row_id) for r in previous["rows"]):
        raise HTTPException(422, "评分项不属于本包")
    for row in previous["rows"]:
        if row["id"] == str(cmd.row_id):
            if not row.get("clause_key"):
                raise HTTPException(409, "历史评分项需要重新选择原文子句")
            if cmd.estimate > row["points"]:
                raise HTTPException(422, "预计可获分超过该项满分")
            row = {**row, "response": cmd.response, "estimate": cmd.estimate}
        rows.append(row)
    return score_summary({**previous, "rows": rows})


def score_summary(data):
    verified = [r for r in data["rows"] if r.get("clause_key")]
    maximum = round(sum(r["points"] for r in verified), 2)
    forecast = round(sum(r["estimate"] or 0 for r in verified), 2)
    return {
        **data,
        "maximum": maximum,
        "forecast": forecast,
        "gap": round(maximum - forecast, 2),
        "missing": [r["label"] for r in verified if r["estimate"] is None],
        "unverified": [r["label"] for r in data["rows"] if not r.get("clause_key")],
    }


def evaluate(db, actor, opp, cmd):
    base = {"poc_id": str(cmd.poc_id), "poc_revision": cmd.poc_revision}
    pin_checks(db, actor, opp, GATE, base, current=True)
    plan = poc.pinned_poc(db, actor, opp, cmd.poc_id, cmd.poc_revision, "internal")
    measured = plan["measurements"]
    weights = {x.metric_index: x for x in cmd.weights}
    if (
        set(weights) != set(range(len(measured)))
        or len(cmd.weights) != len(measured)
        or sum(x.weight for x in cmd.weights) != 100
    ):
        raise HTTPException(422, "每个已复核指标必须且只可配置一次，权重合计 100")
    results = []
    for i, m in enumerate(measured):
        value, target, direction = (
            m.get("observed"),
            m["threshold"],
            m.get("comparison"),
        )
        met = None
        span = ""
        if m.get("evidence") and value is not None and direction:
            ref = EvidenceRef.model_validate(m["evidence"])
            source = business.validate_ref(db, actor, opp.space_id, ref)
            span = next(
                s["text"] for s in source["spans"] if str(s["id"]) == str(ref.span_id)
            )
        status = measurement_basis.reading_status(m, span)
        if status == "verified":
            met = {
                "at_least": value >= target,
                "at_most": value <= target,
                "equal": value == target,
            }[direction]
        results.append({
            **m, **weights[i].model_dump(), "met": met, "basis_status": status
        })
    score = sum(x["weight"] for x in results if x["met"] is True)
    blocked = any(x["required"] and x["met"] is not True for x in results)
    return {
        **base,
        "title": plan["title"],
        "metrics": results,
        "measurement_basis_version": measurement_basis.BASIS_VERSION,
        "threshold": cmd.threshold,
        "score": score,
        "recommendation": "go"
        if score >= cmd.threshold and not blocked
        else "remediate",
        "author_id": str(actor.user_id),
        "status": "pending",
    }


def sign(actor, previous, cmd):
    if previous["status"] != "pending":
        raise HTTPException(409, "评审已经签署")
    if previous["author_id"] == str(actor.user_id):
        raise HTTPException(403, "请另一位有审批权限的同事签署")
    if cmd.decision == "go" and previous["recommendation"] != "go":
        raise HTTPException(422, "必过项或准入分未达标，请签署整改意见")
    return {
        **previous,
        "status": cmd.decision,
        "reason": cmd.reason,
        "signer_id": str(actor.user_id),
    }


def evidence_options(db, actor, opp, signal_ids, *, package_key=None):
    refs = []
    for signal_id in dict.fromkeys(map(str, signal_ids)):
        try:
            signal = intel.get_signal(db, actor, UUID(signal_id))
            if package_key is not None:
                bids.assert_package_link(db, actor, opp, signal, package_key)
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 422):
                raise
            continue
        if package_key is not None:
            refs.extend(
                {
                    "signal_id": signal["id"],
                    "revision_id": signal["revision_id"],
                    "span_id": span["id"],
                    "quote": clause,
                }
                for span in signal["spans"]
                for clause, _, _ in scoring_clauses(span["text"])
            )
            continue
        refs.extend(
            {
                "signal_id": signal["id"],
                "revision_id": signal["revision_id"],
                "span_id": s["id"],
                "quote": s["text"][:2000],
            }
            for s in signal["spans"]
            if s["text"].strip()
        )
    return refs


def view(db, actor, opp, domain):
    if domain == "stakeholders":
        items = visible(db, actor, opp, STAKE)
        return {
            "items": items,
            "coverage": coverage(items),
            "followups": visible(db, actor, opp, FOLLOW),
            "sources": evidence_options(db, actor, opp, [opp.signal_id]),
        }
    if domain == "scoring":
        packages = []
        for bid in bids.list_bids(db, actor, opp.id)["items"]:
            ids = [
                opp.signal_id,
                *(
                    r["evidence"]["signal_id"]
                    for r in bid["data"]["rows"]
                    if r.get("evidence")
                ),
            ]
            packages.append(
                {
                    "id": bid["id"],
                    "terminated": bid["data"]["terminated"],
                    "label": bid["data"]["package_key"] + " · " + bid["data"]["title"],
                    "sources": evidence_options(
                        db, actor, opp, ids, package_key=bid["data"]["package_key"]
                    ),
                }
            )
        return {"items": visible(db, actor, opp, SCORE), "packages": packages}
    plans = [
        p
        for p in poc.listing(opp.id, db, actor)["items"]
        if p["data"]["status"] == "approved" and not p["source_changed"]
    ]
    return {
        "items": visible(db, actor, opp, GATE),
        "plans": [
            {
                "id": p["id"],
                "revision": p["revision"],
                "title": p["data"]["title"],
                "metrics": [m["metric"] for m in p["data"]["measurements"]],
            }
            for p in plans
        ],
    }
