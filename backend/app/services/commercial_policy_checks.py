"""Evidence-bound policy decisions for a project account or one of its branches."""

from datetime import UTC, date, datetime, time
import re
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import or_, select

from app.models.commercial_business import CommercialAccount as Account
from app.services import commercial_business as business

NAME = re.compile(r"(?:^|[\n；;。])\s*(?:申报主体|客户全称|企业名称|采购人|申请人)\s*[:：]\s*([^\n；;。]+)")
TIME = re.compile(r"(?<!\d)([01]?\d|2[0-3])(?:[:：]|时)([0-5]\d)(?!\d)")


def now():
    return datetime.now(UTC)


def account(db, actor, opp, aid):
    row = db.get(Account, aid, populate_existing=True)
    if (
        not row
        or row.space_id != opp.space_id
        or row.merged_into_id
        or (row.id != opp.account_id and row.parent_id != opp.account_id)
    ):
        raise HTTPException(404, "请选择本项目客户或其下属申报主体")
    business._account_out(db, actor, row)
    return row


def applicants(db, actor, opp):
    result = []
    for aid in db.scalars(
        select(Account.id)
        .where(
            Account.space_id == opp.space_id,
            Account.merged_into_id.is_(None),
            or_(Account.id == opp.account_id, Account.parent_id == opp.account_id),
        )
        .order_by(Account.name, Account.id)
    ):
        try:
            row = account(db, actor, opp, aid)
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        result.append(
            {"id": str(aid), "name": row.name, "revision": row.revision, "branch": aid != opp.account_id}
        )
    return result


def validate_evidence(db, actor, opp, data):
    """Re-check the selected entity and every positive and adverse source on each read."""
    if not data.get("applicant_id"):
        return
    applicant = account(db, actor, opp, UUID(data["applicant_id"]))
    if applicant.revision != data["applicant_revision"] or applicant.name != data["subject"]:
        raise HTTPException(409, "申报主体或主体版本已变化，请重新核对")
    checked = {}
    for row in data["criteria"]:
        for ref in [*row.get("proof_refs", []), *row.get("counter_refs", [])]:
            sid = ref["signal_id"]
            if sid not in checked:
                source = business._signal(db, actor, UUID(sid), opp.space_id)
                if source["revision_id"] != ref["revision_id"]:
                    raise HTTPException(409, "客户证明已有新修订，请重新核对")
                names = {s.strip() for span in source["spans"] for s in NAME.findall(span["text"])}
                if source["kind"] not in {"company", "procurement"} or names != {applicant.name}:
                    raise HTTPException(422, "客户证明必须明确且唯一标明当前申报主体的全称")
                checked[sid] = (source["revision_id"], {s["id"]: s["text"] for s in source["spans"]})
            revision, spans = checked[sid]
            if revision != ref["revision_id"]:
                raise HTTPException(409, "客户证明已有新修订，请重新核对")
            if not ref["quote"].strip() or ref["quote"] not in spans.get(ref["span_id"], ""):
                raise HTTPException(422, "客户证明的原句未能定位")


def timetable(data):
    if not data.get("window_tz"):
        return None
    try:
        return ZoneInfo(data["window_tz"])
    except (ValueError, ZoneInfoNotFoundError):
        raise HTTPException(422, "请核实申报时区") from None


def validate_rules(data, signal):
    bound = bool(data.get("applicant_id"))
    if not bound:
        if any(c["proof_refs"] or c["counter_refs"] for c in data["criteria"]) or data["expected_revision"]:
            raise HTTPException(422, "关联证明和重新评估必须先选择实际申报主体")
        return
    tz = timetable(data)
    if not tz:
        raise HTTPException(422, "请明确当期申报截止时区")
    for c in data["criteria"]:
        state = c["state"]
        if state == "unknown" and not c.get("owner_id"):
            raise HTTPException(422, "每个待核事项都需要指定核实人")
        if state == "met" and (c["counter_refs"] or (c["dimension"] != "window" and not c["proof_refs"])):
            raise HTTPException(422, "符合条件需有客户证明，存在反证请先核实")
        if state == "failed" and c["dimension"] != "window" and not c["counter_refs"]:
            raise HTTPException(422, "不适用条件需定位客户反证及排除条款")
        if state != "unknown" and c["proof_refs"] and c["counter_refs"]:
            raise HTTPException(422, "同一条件的正反证据存在冲突，请转为待核")
        if c["dimension"] != "window":
            continue
        quote = c.get("quote") or ""
        span = next((s["text"] for s in signal["spans"] if s["id"] == c.get("span_id")), "")
        stated = TIME.findall(span)
        deadline = data.get("window_end_time")
        if ("北京时间" in span and tz.key != "Asia/Shanghai") or (
            "UTC" in span.upper() and tz.key != "UTC"
        ):
            raise HTTPException(422, "申报时区与原文不一致")
        if deadline and (not data.get("window_end") or not stated):
            raise HTTPException(422, "原文未写明具体截止时分")
        if (
            stated
            and data.get("window_end")
            and (
                deadline != "%02d:%02d" % tuple(map(int, stated[-1]))
                or stated[-1] not in TIME.findall(quote)
            )
        ):
            raise HTTPException(422, "请按申报原文中的时分填写截止时间")
    if not data.get("valid_until") and any(
        re.search(r"有效(?:期)?(?:至|到|截止)[^。]{0,8}\d{4}[-./年]", s["text"]) for s in signal["spans"]
    ):
        raise HTTPException(422, "政策已写明有效期，请先登记并定位原文")
    if data.get("valid_until"):
        from app.api.commercial_policy import date_in_text

        valid = next((s["text"] for s in signal["spans"] if s["id"] == data.get("valid_span_id")), "")
        if "有效" not in valid or not date_in_text(date.fromisoformat(data["valid_until"]), valid):
            raise HTTPException(422, "政策有效期必须在所选有效期原段中出现")
        data["valid_quote"] = valid[:2000]


def status(data, needs_source_review=False):
    if needs_source_review:
        return "recheck"
    tz = timetable(data)
    if not data.get("applicant_id") or not tz:
        return "investigate"
    current = now().astimezone(tz)
    end = data.get("window_end")
    valid = data.get("valid_until")
    today = current.date()
    if valid and date.fromisoformat(valid) < today:
        return "closed"
    if end:
        final = date.fromisoformat(end)
        cutoff = time.fromisoformat(data["window_end_time"]) if data.get("window_end_time") else time.max
        if current > datetime.combine(final, cutoff, tz):
            return "closed"
    states = {c["state"] for c in data["criteria"]}
    if "failed" in states:
        return "ineligible"
    if (
        "unknown" in states
        or not end
        or not data.get("window_start")
        or date.fromisoformat(data["window_start"]) > today
        or date.fromisoformat(data["as_of"]) > today
    ):
        return "investigate"
    return "eligible"
