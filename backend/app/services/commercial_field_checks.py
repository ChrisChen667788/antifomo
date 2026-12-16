"""Versioned human field decisions, with current source and clause authorization on every read."""

import re
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_work_record import WorkRecord
from app.services import commercial_bid as bids
from app.services import commercial_business as business
from app.services import commercial_signal_evidence as files
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_notice_fields import DOC_NUMBER
from app.services.commercial_runtime import digest

KIND = "field_check"
POLICY_SOURCE = "field_policy_source"
FIELDS = {
    "subject": "适用主体",
    "action": "行为或要求",
    "time": "日期或时限",
    "amount": "金额或数值",
    "unit": "单位及计量口径",
}
LABELS = {
    "subject": r"申报主体|适用主体|采购人|申请人|供应商名称|责任单位",
    "action": r"资格要求|申报条件|办理事项|提交要求|服务要求",
    "time": r"投标截止时间|澄清截止时间|申报期限|申请期限|实施期限",
    "amount": r"预算金额|最高限价|补助上限|奖励金额|合同金额",
    "unit": r"计量单位|计量口径|计价单位",
}
PRINTED_PAGE = re.compile(r"^[—–-]\s*(\d+)\s*[—–-]$")


def _attachment_at_head(db, actor, attachment_id):
    pinned = files.attachment(db, actor, UUID(attachment_id), with_content=False)
    visible = files.list_attachments(db, actor, UUID(pinned["signal_id"]))["items"]
    return max((r for r in visible if r["url"] == pinned["url"]), key=lambda r: r["version"])


def _context(db, actor, opp, kind, rid, clause):
    attachment = None
    reviewer = None
    closed = False
    if kind == "bid":
        _, version = bids.record(db, actor, opp, rid)
        data = version.data
        row = next((r for r in data["rows"] if r["id"] == clause), None)
        if not row:
            raise HTTPException(404, "条款不属于本标包")
        usable = bids.visible_row(db, actor, opp, row)
        corrections = [c for c in data["corrections"] if clause in c["rows"] or c["kind"] == "termination"]
        for correction in corrections:
            bids.visible_ref(db, actor, opp, correction["evidence"])
        closed = data["terminated"] or not usable
        reviewer = row.get("reviewer_id")
        ref = row.get("evidence")
        anchor = row["quote"]
        if corrections:
            ref = corrections[-1]["evidence"]
            anchor = corrections[-1]["raw_text"]
        elif row.get("attachment_id"):
            attachment = _attachment_at_head(db, actor, row["attachment_id"])
        signal_id = attachment["signal_id"] if attachment else ref["signal_id"]
        # Approval and routine assignment changes do not rewrite the substance of a response.
        substance = [
            row.get(key) for key in ("quote", "response", "proof_evidence", "entry_id", "entry_revision")
        ]
        substance.extend(c["signature"] for c in corrections)
    else:
        _, version = records.lookup(db, actor, opp.space_id, "policy_check", rid, opp.id)
        data = version.data
        criterion = next((c for c in data["criteria"] if c["dimension"] == clause), None)
        from app.services.commercial_policy_checks import validate_evidence
        validate_evidence(db,actor,opp,data)
        if not criterion:
            raise HTTPException(404, "政策核对维度不存在")
        business._signal(db, actor, UUID(data["signal_id"]), opp.space_id)
        link = _policy_source(db, actor, opp, rid)
        signal_id, anchor = data["signal_id"], criterion.get("quote") or ""
        if link:
            entry = link["data"]["chain"][-1]
            signal_id, anchor = entry["signal_id"], entry["quote"]
            closed = entry["withdrawn"]
        substance = [data["subject"], data["as_of"], criterion, link["revision"] if link else 0]

    signal = business._signal(db, actor, UUID(signal_id), opp.space_id)
    closed = closed or signal["notice_kind"] == "termination"
    basis = {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "version": signal["version"],
        "title": signal["title"],
        "attachment_id": attachment["id"] if attachment else None,
        "attachment_version": attachment["version"] if attachment else None,
        "filename": attachment["filename"] if attachment else None,
    }
    paragraphs = []
    if attachment:
        offset = 0
        for index, line in enumerate(attachment.get("text", "").splitlines(keepends=True), 1):
            text = line.rstrip("\r\n")
            if text.strip():
                paragraphs.append(
                    {
                        "id": f"line-{index}",
                        "paragraph": index,
                        "text": text,
                        "start": offset,
                        "page": attachment.get("page_no"),
                        "page_basis": "attachment",
                    }
                )
            offset += len(line)
        # A replacement notice needs a replacement attachment or an explicit applicable correction.
        closed = closed or attachment["revision_id"] != signal["revision_id"]
    else:
        printed = None
        for span in signal["spans"]:
            page = PRINTED_PAGE.fullmatch(span["text"].strip())
            if page:
                printed = int(page[1])
                continue
            paragraphs.append(
                {
                    "id": span["id"],
                    "paragraph": len(paragraphs) + 1,
                    "text": span["text"],
                    "start": span["char_start"],
                    "page": span["page_no"] or printed,
                    "page_basis": "source" if span["page_no"] else "printed" if printed else None,
                }
            )
    token = digest([kind, str(rid), clause, substance, basis, closed])
    return {
        "basis": basis,
        "basis_token": token,
        "segments": paragraphs,
        "anchor": anchor,
        "closed": closed,
        "reviewer": reviewer,
    }


def _key(opp, kind, rid, clause):
    return digest([str(opp.id), kind, str(rid), clause])


def _stored(db, actor, opp, kind, rid, clause):
    row = db.scalar(
        select(WorkRecord).where(
            WorkRecord.space_id == opp.space_id,
            WorkRecord.opportunity_id == opp.id,
            WorkRecord.kind == KIND,
            WorkRecord.object_key == _key(opp, kind, rid, clause),
        )
    )
    if row is None:
        return None
    record, rev = records.lookup(db, actor, opp.space_id, KIND, row.id, opp.id)
    return records.output(record, rev)


def _historical_access(db, actor, opp, field):
    basis = field["basis"]
    business._signal(db, actor, UUID(basis["signal_id"]), opp.space_id)
    if basis["attachment_id"]:
        files.attachment(db, actor, UUID(basis["attachment_id"]), with_content=False)


def _display(db, actor, opp, context, item):
    stored = item["data"]["fields"] if item else {}
    result = []
    for key, label in FIELDS.items():
        field = stored.get(key)
        if field:
            if field["basis"] != context["basis"]:
                _historical_access(db, actor, opp, field)
            status = field["status"] if field["basis_token"] == context["basis_token"] else "stale"
            result.append({"key": key, "label": label, **field, "status": status})
        else:
            result.append({"key": key, "label": label, "status": "unreviewed"})
    return result


def _candidates(context):
    # A nearby explicit label suggests where to start reading. No field is confirmed by extraction.
    anchor = context["anchor"]
    spans = [s for s in context["segments"] if anchor and anchor in s["text"]]
    if len(spans) != 1:
        return []
    span = spans[0]
    found = []
    for field, labels in LABELS.items():
        match = re.search(r"(?:^|[。；;，,\s])(?:" + labels + r")\s*[：:]\s*([^。；;\n]{1,240})", anchor)
        if match:
            quote = match[0].strip()
            found.append(
                {
                    "field": field,
                    "segment_id": span["id"],
                    "start": span["start"]
                    + span["text"].index(anchor)
                    + match.start()
                    + len(match[0])
                    - len(match[0].lstrip()),
                    "value": match[1].strip(),
                    "quote": quote,
                }
            )
    return found


def get(db, actor, oid, kind, rid, clause):
    opp = business._opportunity(db, actor, oid)
    ctx = _context(db, actor, opp, kind, rid, clause)
    item = _stored(db, actor, opp, kind, rid, clause)
    try:
        require_role(db, opp.space_id, actor, "reviewer")
        can_edit = True
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        can_edit = False
    return {
        "basis": ctx["basis"],
        "basis_token": ctx["basis_token"],
        "revision": item["revision"] if item else 0,
        "can_confirm": can_edit and not ctx["closed"] and ctx["reviewer"] in (None, str(actor.user_id)),
        "can_request": can_edit,
        "closed": ctx["closed"],
        "fields": _display(db, actor, opp, ctx, item),
        "candidates": _candidates(ctx),
    }


def segments(db, actor, oid, kind, rid, clause, search, offset):
    ctx = _context(db, actor, business._opportunity(db, actor, oid), kind, rid, clause)
    matches = [s for s in ctx["segments"] if search.casefold() in s["text"].casefold()]
    items = matches[offset : offset + 25]
    return {
        "basis_token": ctx["basis_token"],
        "items": items,
        "total": len(matches),
        "next_offset": offset + len(items) if offset + len(items) < len(matches) else None,
    }


def update(db, actor, oid, kind, rid, clause, field, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    key = _key(opp, kind, rid, clause)

    def authorized():
        ctx = _context(db, actor, opp, kind, rid, clause)
        if ctx["basis_token"] != cmd.basis_token:
            raise HTTPException(409, "原文或条款已变化，请重新打开字段核查")
        if cmd.status == "confirmed":
            if ctx["closed"]:
                raise HTTPException(409, "公告已终止或附件尚待更新，请补充现行依据")
            if ctx["reviewer"] not in (None, str(actor.user_id)):
                raise HTTPException(403, "请由条款指定的复核人确认")
        return ctx

    authorized()  # Also check duplicate submissions against current authorization.

    def create(_, old):
        ctx = authorized()
        values = dict(old.get("fields", {}))
        for prior in values.values():
            if prior["basis"] != ctx["basis"]:
                _historical_access(db, actor, opp, prior)
        decision = {
            "status": cmd.status,
            "note": cmd.note.strip(),
            "basis": ctx["basis"],
            "basis_token": ctx["basis_token"],
            "actor_id": str(actor.user_id),
            "reviewed_at": datetime.now(UTC).isoformat(),
        }
        if cmd.status == "confirmed":
            segment = next((s for s in ctx["segments"] if s["id"] == cmd.segment_id), None)
            if segment is None:
                raise HTTPException(422, "原文段落不属于所选依据")
            relative = cmd.start - segment["start"]
            if (
                relative < 0
                or segment["text"][relative : relative + len(cmd.quote)] != cmd.quote
                or cmd.value not in cmd.quote
            ):
                raise HTTPException(422, "字段值、引用原文和字符位置必须一致")
            decision.update(
                value=cmd.value,
                citation={
                    "segment_id": segment["id"],
                    "paragraph": segment["paragraph"],
                    "page": segment["page"],
                    "page_basis": segment["page_basis"],
                    "start": cmd.start,
                    "end": cmd.start + len(cmd.quote),
                    "quote": cmd.quote,
                },
            )
        values[field] = decision
        return {"target": kind, "record_id": str(rid), "clause": clause, "fields": values}

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=opp.id,
        kind=KIND,
        object_key=key,
        command=cmd.model_copy(update={"idempotency_key": digest([field, cmd.idempotency_key])}),
        expected=cmd.expected_revision,
        create_data=create,
    )
    return get(db, actor, oid, kind, rid, clause)


def archive_item(db, actor, opp, item):
    data = item["data"]
    ctx = _context(db, actor, opp, data["target"], UUID(data["record_id"]), data["clause"])
    fields = _display(db, actor, opp, ctx, item)
    return {**item, "data": {**data, "fields": {f["key"]: f for f in fields if f["status"] != "unreviewed"}}}


def summary(db, actor, oid):
    opp = business._opportunity(db, actor, oid)
    total = {"confirmed": 0, "needs_evidence": 0, "stale": 0, "checked_fields": 0}
    for item in records.documents(db, actor, opp.space_id, KIND, oid):
        try:
            visible = archive_item(db, actor, opp, item)
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        for field in visible["data"]["fields"].values():
            total[field["status"]] += 1
            total["checked_fields"] += 1
    return total


def _policy_source(db, actor, opp, rid):
    key = digest([str(opp.id), str(rid)])
    row = db.scalar(
        select(WorkRecord).where(
            WorkRecord.space_id == opp.space_id,
            WorkRecord.opportunity_id == opp.id,
            WorkRecord.kind == POLICY_SOURCE,
            WorkRecord.object_key == key,
        )
    )
    if not row:
        return None
    rec, rev = records.lookup(db, actor, opp.space_id, POLICY_SOURCE, row.id, opp.id)
    return archive_policy_source(db, actor, opp, records.output(rec, rev))


def archive_policy_source(db, actor, opp, item):
    _, policy = records.lookup(
        db, actor, opp.space_id, "policy_check", UUID(item["data"]["record_id"]), opp.id
    )
    business._signal(db, actor, UUID(policy.data["signal_id"]), opp.space_id)
    for entry in item["data"]["chain"]:
        bids.visible_ref(
            db, actor, opp, {k: entry[k] for k in ("signal_id", "revision_id", "span_id", "quote")}
        )
    return item


def policy_source(db, actor, oid, rid):
    opp = business._opportunity(db, actor, oid)
    _, policy = records.lookup(db, actor, opp.space_id, "policy_check", rid, oid)
    original = business._signal(db, actor, UUID(policy.data["signal_id"]), opp.space_id)
    link = _policy_source(db, actor, opp, rid)
    chain = link["data"]["chain"] if link else []
    current = business._signal(db, actor, UUID(chain[-1]["signal_id"]), opp.space_id) if chain else original
    return {
        "revision": link["revision"] if link else 0,
        "current_id": current["id"],
        "current_revision_id": current["revision_id"],
        "current_title": current["title"],
        "chain": chain,
    }


def _issuers(signal):
    issuers = set()
    for span in signal["spans"]:
        found = re.fullmatch(r"(?:发文机关|发文单位|制发机关|发布机构)\s*[:：]\s*(.+)", span["text"].strip())
        if found:
            issuers.add(found[1].strip())
    return issuers


def link_policy(db, actor, oid, rid, cmd):
    opp = business._opportunity(db, actor, oid, "editor")
    _, check = records.lookup(db, actor, opp.space_id, "policy_check", rid, oid)

    def build(_, old):
        chain = old.get("chain", [])
        if chain:
            archive_policy_source(db, actor, opp, {"data": old})
        current_id = chain[-1]["signal_id"] if chain else check.data["signal_id"]
        current = business._signal(db, actor, UUID(current_id), opp.space_id)
        if current["revision_id"] != str(cmd.prior_revision_id):
            raise HTTPException(409, "待替代政策已变更，请重新读取")
        new = business.validate_ref(db, actor, opp.space_id, cmd.evidence)
        if new["kind"] != "policy" or new["source_id"] != current["source_id"]:
            raise HTTPException(422, "请选择同一已授权发布来源的政策更正")
        if new["id"] in ({current["id"]} | {e["previous_id"] for e in old.get("chain", [])}):
            raise HTTPException(422, "政策更正不能形成循环")
        quote = cmd.evidence.quote
        docno = current["facts"].get("notice_number", {}).get("value")
        title = current["title"].strip()
        # Require a positive statement, not merely a dated attachment mentioning two policies.
        identifiers = set()
        numbers = {str(docno)} if docno else set()
        prior_issuers, new_issuers = _issuers(current), _issuers(new)
        if prior_issuers and new_issuers and prior_issuers != new_issuers:
            raise HTTPException(422, "更正文件与旧政策的发文机关不一致")
        # One portal can host identically titled documents from many offices.
        # A title alone identifies the prior policy only with a single, matching issuer.
        if len(title) >= 4 and len(prior_issuers) == 1 and prior_issuers == new_issuers:
            identifiers.add(title)
        for span in current["spans"]:
            marker = re.fullmatch(r"(?:通知文号|发文字号|文号|公告编号)\s*[:：]\s*(.+)", span["text"].strip())
            if marker and DOC_NUMBER.fullmatch(marker[1]):
                numbers.add(marker[1])
        if len(numbers) == 1:
            identifiers.update(numbers)
        action = r"(?:废止|撤销|停止执行)" if cmd.withdrawn else r"(?:修订|更正|修正|替代|修改)"
        named = "(?:" + "|".join(re.escape(v) for v in identifiers) + ")"
        join = r"[《》〈〉“”〔〕\s]*(?:(?:原|予以|正式|现行|全文|的相关条款|自即日起)[《》〈〉“”\s]*){0,2}"
        linked = identifiers and re.search(f"{action}{join}{named}|{named}{join}{action}", quote)
        speculative = re.search(
            r"是否|征求意见|拟(?:予|将|对|于)|暂不|尚未|未予|不予|并未|(?:不|拟)(?=废止|修订|更正|修正|替代|修改|撤销)",
            quote,
        )
        if not linked or speculative:
            raise HTTPException(422, "更正原文须明确提及旧政策文号或正式全名及生效行为")
        entry = {
            **cmd.evidence.model_dump(mode="json"),
            "previous_id": current["id"],
            "title": new["title"],
            "withdrawn": cmd.withdrawn,
            "actor_id": str(actor.user_id),
            "reason": cmd.reason,
        }
        return {"record_id": str(rid), "chain": [*old.get("chain", []), entry]}

    key = digest([str(oid), str(rid)])
    # Even idempotent callers must retain access to the active and submitted source.
    policy_source(db, actor, oid, rid)
    bids.visible_ref(db, actor, opp, cmd.evidence.model_dump(mode="json"))
    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=POLICY_SOURCE,
        object_key=key,
        expected=cmd.expected_revision,
        command=cmd,
        create_data=build,
        role="editor",
    )
    return policy_source(db, actor, oid, rid)
