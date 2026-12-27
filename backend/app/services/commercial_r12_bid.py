"""Compile a source-bound external response from the existing package, without copying internal review notes."""

import re
import unicodedata
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from html import escape
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_intelligence import IntelligenceSignalRevision
from app.models.commercial_signal_evidence import SignalAttachmentRevision
from app.services import commercial_bid as bids
from app.services import commercial_bid_impact as impact
from app.services import commercial_bid_quality as quality
from app.services.commercial_bid_proof import validity
from app.services import commercial_business as business
from app.services import commercial_intelligence as intel
from app.services import commercial_knowledge as kb
from app.services import commercial_pilot as pilot
from app.services import commercial_signal_evidence as files
from app.services import commercial_work_record as records
from app.services.commercial_identity import Principal
from app.services.commercial_r7_radar import bid_scope, readable_revision
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_r11_pursuit import closing_clock
from app.services.commercial_runtime import digest

KIND = "r12_bid_book"
DOCUMENT_FORMAT = 2
REQUIREMENT = re.compile(
    r"必须|须提供|应当|应提供|需提供|资格要求|评分要求|技术要求|提交要求|功能要求|采购需求|不得|可选|建议提供"
)
MANDATORY = re.compile(r"必须|须提供|应当|不得|资格要求|否决|无效投标")
WITHDRAWN = re.compile(r"(?:删除|取消|废止|不再要求|无需提供)")
DOUBTFUL_REMOVAL = re.compile(
    r"(?:是否|暂不|不予|不能|不得|不应|不拟|计划|拟于|拟|未)(?:[\u4e00-\u9fff]{0,2})(?:删除|取消|废止)|尚待确认|尚未确定"
)
REPLY = re.compile(
    r"^(?:[（(]?[一二三四五六七八九十0-9]+[）).、]\s*)?(?:采购人|采购单位|招标人|答疑)?(?:答复(?:意见|内容)?|答|回复|回应|澄清说明|澄清内容)\s*[：:]\s*\S"
)
EMPTY = {
    "criteria": [],
    "questions": [],
    "sections": [],
    "receipts": [],
    "order_by": None,
}


def fail(message, status=409):
    raise HTTPException(status, message)


def field_error(code, field, message, status=422):
    raise HTTPException(status, {"code": code, "field": field, "message": message})


def by_id(rows, key):
    found = next((r for r in rows if r["id"] == str(key)), None)
    if not found:
        fail("所选记录不属于本标包", 404)
    return found


def source_sentences(text):
    for line in text.splitlines():
        for sentence in re.split(r"(?<=[。；;])", line):
            if sentence.strip():
                yield sentence.strip()


def question_identity(text):
    # Preserve numbers and units inside the question, including decimal points
    # and signs. Only normalize width, whitespace and terminal punctuation.
    return " ".join(unicodedata.normalize("NFKC", text).split()).rstrip("?。.！!").strip()


def pin_key(pin):
    return digest(pin)


def escape_md(value):
    safe = escape(" ".join(value.splitlines()), quote=False)
    return re.sub(r"([\\`*_{}\[\]()#+.!|>~-])", r"\\\1", safe)


@dataclass
class Sources:
    db: object
    actor: object
    opp: object
    bid_id: UUID
    bid: dict
    bid_revision: int
    signals: dict = field(default_factory=dict)
    locator: dict = field(default_factory=dict)
    editions: dict = field(default_factory=dict)
    by_row: dict = field(default_factory=dict)
    suggestions: list = field(default_factory=list)
    replies: set = field(default_factory=set)
    tender: dict = field(default_factory=dict)
    original: dict | None = None

    def signal(self, sid):
        sid = str(sid)
        if sid not in self.signals:
            notice = intel.get_signal(self.db, self.actor, UUID(sid))
            readable_revision(
                self.db, self.actor, self.opp.space_id, sid, notice["revision_id"]
            )
            self.signals[sid] = notice
        return self.signals[sid]

    def add_lines(self, notice, *, reply=False, candidates=False):
        pins = []
        for span in notice["spans"]:
            for quote in source_sentences(span["text"]):
                # Do not trim away the unreviewed tail of a long source paragraph.
                pin = {
                    "signal_id": notice["id"],
                    "revision_id": notice["revision_id"],
                    "span_id": span["id"],
                    "quote": quote,
                }
                key = pin_key(pin)
                self.locator[key] = pin
                pins.append(key)
                if reply and REPLY.search(quote):
                    self.replies.add(key)
                if (
                    candidates
                    and REQUIREMENT.search(quote)
                    and key not in self.suggestions
                ):
                    self.suggestions.append(key)
        return pins

    def check_history(self, pin):
        if "attachment_id" in pin:
            item = files.attachment(
                self.db, self.actor, UUID(pin["attachment_id"]), with_content=False
            )
            if item["version"] != pin["version"] or pin["quote"] not in item["text"]:
                fail("附件版本或引用原句已变化")
            latest = latest_attachment(self.db, self.actor, pin["attachment_id"])
            return latest["id"] == pin["attachment_id"]
        readable_revision(
            self.db, self.actor, self.opp.space_id, pin["signal_id"], pin["revision_id"]
        )
        return self.signal(pin["signal_id"])["revision_id"] == pin["revision_id"]

    def proof_state(self, proof, now):
        if not proof:
            return {"valid": False, "reason": "absent", "expires_at": None}
        current, expires, lines = True, None, []
        if proof.get("entry_id"):
            item = kb.pinned(
                self.db, self.actor, self.opp.space_id, UUID(proof["entry_id"]),
                proof["entry_revision"], opportunity_id=self.opp.id, for_use=False,
            )
            current = item["usable"]
            expires = item["data"]["expires_at"]
            refs = item["data"]["sources"]
        else:
            refs = [proof["evidence"]]
        for pin in refs:
            if pin.get("revision_id"):
                if not self.check_history(pin):
                    current = False
                elif pin.get("signal_id"):
                    source = self.signal(pin["signal_id"])
                    lines.extend(s["text"] for s in source["spans"])
                    lines.append(source["title"])
        result = validity(self.bid["package_key"], lines, now, expires_at=expires)
        if not current:
            result.update(valid=False, reason=result["reason"] or "source_changed")
        return result

    def fresh_proof(self, proof):
        return self.proof_state(proof, datetime.now(UTC))["valid"]


def latest_attachment(db, actor, aid):
    model = SignalAttachmentRevision
    scoped = db.execute(
        select(model.signal_id, model.url_key).where(model.id == UUID(aid))
    ).one()
    current = db.scalar(
        select(model.id)
        .where(model.signal_id == scoped.signal_id, model.url_key == scoped.url_key)
        .order_by(model.version.desc())
        .limit(1)
    )
    return files.attachment(db, actor, current, with_content=False)


def load_sources(db, actor, opp, bid_id, lock=False):
    record, version = bids.record(db, actor, opp, bid_id)
    if lock:
        db.refresh(record, with_for_update=True)
        record, version = bids.record(db, actor, opp, bid_id)
    package = version.data
    from app.services.commercial_list_scope import current as list_context
    window = list_context(db, actor)
    if window is not None and window.oid == opp.id:
        window.watch(bid_id, record.revision)
        window.package(package)
    # Do not copy redacted rows into drafts. An inaccessible basis closes the entire book.
    bid_scope(db, actor, opp, package)
    for row in package["rows"]:
        bids.visible_row(db, actor, opp, row)
    ctx = Sources(db, actor, opp, bid_id, package, record.revision)
    lot = package["package_key"].strip().casefold()
    original = ctx.signal(opp.signal_id)
    row_notices = {}
    attachments = {}
    for r in package["rows"]:
        if r.get("evidence"):
            row_notices[r["id"]] = ctx.signal(r["evidence"]["signal_id"])
        elif r.get("attachment_id"):
            attachment = files.attachment(
                db, actor, UUID(r["attachment_id"]), with_content=False
            )
            attachments[r["id"]] = attachment
            row_notices[r["id"]] = ctx.signal(attachment["signal_id"])
    number = lambda s: (
        str((s["facts"].get("package_number") or {}).get("value") or "")
        .strip()
        .casefold()
    )
    if number(original) == lot or (
        not number(original)
        and len(records.documents(db, actor, opp.space_id, bids.KIND, opp.id)) == 1
    ):
        ctx.original = original
    else:
        available = {
            s["id"]: s
            for s in row_notices.values()
            if s["notice_kind"] == "invitation" and number(s) == lot
        }
        if len(available) == 1:
            ctx.original = next(iter(available.values()))
    if ctx.original:
        ctx.tender = business.procurement(
            db, actor, opp.id, package_signal_id=UUID(ctx.original["id"])
        )
        ctx.add_lines(ctx.original, candidates=True)
        for sibling in ctx.tender["lot_sources"]:
            ctx.add_lines(ctx.signal(sibling["signal_id"]), reply=True)
    for c in package["corrections"]:
        ctx.add_lines(ctx.signal(c["evidence"]["signal_id"]), reply=True)
    for r in package["rows"]:
        amendments = [
            c
            for c in package["corrections"]
            if c["kind"] == "requirements" and r["id"] in c["rows"]
        ]
        available = []
        if amendments:
            last = amendments[-1]
            source = ctx.signal(last["evidence"]["signal_id"])
            # Inspect the full span: a manually clipped correction must not select the superseded half.
            for span in source["spans"]:
                if span["id"] != last["evidence"]["span_id"]:
                    continue
                parts = bids.REPLACEMENT.split(span["text"])
                if len(parts) == 1 and re.search(
                    r"更正前|原(?:要求|条款)|修改前|调整前", span["text"]
                ):
                    continue
                effective = parts[-1].strip("：: ，,\n")
                selected = last["raw_text"]
                quote = (
                    selected
                    if selected in effective
                    else effective
                    if effective in selected
                    else ""
                )
                if quote:
                    pin = {
                        "signal_id": source["id"],
                        "revision_id": source["revision_id"],
                        "span_id": span["id"],
                        "quote": quote,
                    }
                    key = pin_key(pin)
                    ctx.locator[key] = pin
                    available.append(key)
        elif r["id"] in attachments:
            doc = latest_attachment(db, actor, attachments[r["id"]]["id"])
            if r["quote"] in doc.get("text", ""):
                pin = {
                    "attachment_id": doc["id"],
                    "signal_id": doc["signal_id"],
                    "revision_id": doc["revision_id"],
                    "version": doc["version"],
                    "page_no": doc.get("page_no"),
                    "quote": r["quote"],
                }
                key = pin_key(pin)
                ctx.locator[key] = pin
                available = [key]
        elif r["id"] in row_notices:
            notice = row_notices[r["id"]]
            old = r["evidence"]
            keys = ctx.add_lines(notice)
            if notice["revision_id"] == old["revision_id"]:
                available = [
                    k
                    for k in keys
                    if ctx.locator[k]["span_id"] == old["span_id"]
                    and (
                        r["quote"] in ctx.locator[k]["quote"]
                        or ctx.locator[k]["quote"] in r["quote"]
                    )
                ]
            else:
                # The old span id may disappear on recapture. Rebinding a changed clause requires a
                # mapped package correction; a free choice among unrelated clauses would lose scope.
                available = [k for k in keys if r["quote"] in ctx.locator[k]["quote"]]
        ctx.by_row[r["id"]] = {
            "keys": available,
            "basis": digest([sorted(set(available)), [a["signature"] for a in amendments]]),
        }
    return ctx


def stored(db, actor, opp, bid_id, *, window=None):
    current = records.documents(
        db, actor, opp.space_id, KIND, opp.id, object_key=str(bid_id)
    )
    if current and window is not None:
        window.watch(current[0]["id"], current[0]["revision"])
    return (
        (current[0]["revision"], current[0]["data"])
        if current
        else (0, deepcopy(EMPTY))
    )


def external_excerpt(value):
    # Registered source URLs may contain internal identifiers. Never publish a fetched URL.
    return escape_md(
        re.sub(r"(?:https?|ftp)://[^\s，。；）〉》]+", "（网址略）", value)
    )


def notice_edition(ctx, sid, revision_id):
    revision_id = str(revision_id)
    if revision_id not in ctx.editions:
        notice = ctx.signal(sid)
        if notice["revision_id"] != revision_id:
            row = ctx.db.scalar(
                select(IntelligenceSignalRevision).where(
                    IntelligenceSignalRevision.signal_id == UUID(sid),
                    IntelligenceSignalRevision.revision_id == UUID(revision_id),
                )
            )
            if row is None:
                fail("所引公告版本已不可用", 404)
            # Exact edition and URL authorization, including a change of scope since capture.
            signal = intel.signal_for(
                ctx.db, ctx.actor, UUID(sid), check_current_url=False
            )
            notice = intel._signal_out(ctx.db, signal, row)
        ctx.editions[revision_id] = notice
    return ctx.editions[revision_id]


def citation_label(ctx, pin):
    if "attachment_id" in pin:
        doc = files.attachment(
            ctx.db, ctx.actor, UUID(pin["attachment_id"]), with_content=False
        )
        notice = notice_edition(ctx, doc["signal_id"], doc["revision_id"])
        # Only describe a filename printed in the referenced procurement notice itself.
        # A local upload name alone is never evidence of the purchaser's filename.
        posted = [a.get("url") for a in notice.get("attachments", [])]
        position = posted.index(doc["url"]) + 1 if doc["url"] in posted else None
        label = f"公告附件 {position}" if position else "采购条款附件"
        name = doc.get("filename", "").strip()
        if (
            position
            and name
            and not any(ch in name for ch in ("/", "\\", ":"))
            and any(
                "附件" in span["text"] and name in span["text"]
                for span in notice["spans"]
            )
        ):
            label += "《" + external_excerpt(name) + "》"
        page = f"，第 {doc['page_no']} 页" if doc.get("page_no") else ""
        return f"《{external_excerpt(notice['title'])}》{label}，附件第 {doc['version']} 版{page}"
    notice = notice_edition(ctx, pin["signal_id"], pin["revision_id"])
    ordinal = next(
        (
            i
            for i, span in enumerate(notice["spans"], 1)
            if span["id"] == pin["span_id"]
        ),
        None,
    )
    if ordinal is None:
        fail("引用的原文位置已不可用", 404)
    return f"《{external_excerpt(notice['title'])}》第 {notice['version']} 版，正文第 {ordinal} 段"


def public_doc(ctx, data):
    """Only externally authored wording and the purchaser's cited clauses reach the artifact."""
    text = [
        "# " + escape_md(ctx.bid["title"]),
        "",
        "标包 " + escape_md(ctx.bid["package_key"]),
        "",
    ]
    entries = {}
    for section in data["sections"]:
        text += [
            "## " + escape_md(section["heading"]),
            "",
            escape_md(section["wording"]),
            "",
        ]
        markers = []
        for cid in section["criteria"]:
            criterion = by_id(data["criteria"], cid)
            pins = [criterion["pin"]] + [
                q["reply"]
                for q in data["questions"]
                if q["target"] == cid and q["reply"] and not q.get("superseded")
            ]
            for pin in pins:
                key = pin_key(pin)
                if key not in entries:
                    entries[key] = (len(entries) + 1, pin)
                marker = "〔" + str(entries[key][0]) + "〕"
                if marker not in markers:
                    markers.append(marker)
        text += ["条款依据 " + "".join(markers), ""]
    text += ["## 引用目录", ""]
    for n, pin in entries.values():
        text += [f"{n}. {citation_label(ctx, pin)}　{external_excerpt(pin['quote'])}"]
    return "\n".join(text) + "\n", len(entries)


def row_proof(row):
    if row.get("entry_id"):
        return {"entry_id": row["entry_id"], "entry_revision": row["entry_revision"]}
    if row.get("proof_evidence"):
        return {"evidence": row["proof_evidence"]}
    return None


def checked_state(ctx, data, now, *, won_handoff=False):
    """Evaluate the latest source, proof, section and clock on every read, including download."""
    row_map = {r["id"]: r for r in ctx.bid["rows"]}
    checks = []
    blockers = []
    queue = []
    current = {}

    def block(code, label, target=None):
        blockers.append({"code": code, "label": label, "target": target})

    manual = impact.ambiguous(ctx, data)
    if manual:
        block("ambiguous", "原条款缺少唯一定位，须先按当前包逐条核对")
    for c in data["criteria"]:
        readable_and_fresh = ctx.check_history(c["pin"])
        row = row_map.get(c["row_id"])
        mapping = ctx.by_row.get(c["row_id"])
        unchanged = bool(
            readable_and_fresh
            and row
            and mapping
            and c.get("basis") == mapping["basis"]
            and any(
                pin_key({**ctx.locator[k], "quote": c["pin"]["quote"]})
                == pin_key(c["pin"])
                and c["pin"]["quote"] in ctx.locator[k]["quote"]
                for k in mapping["keys"]
            )
        )
        assessment = c.get("assessment")
        proof = assessment and assessment["proof"]
        audit = ctx.proof_state(proof, now)
        proof_current = audit["valid"]
        if (
            assessment
            and assessment["uses_row"]
            and (not row or proof != row_proof(row))
        ):
            proof_current = False
            audit.update(valid=False, reason="source_changed")
        prior = c.get("review", {}).get("dependency")
        if prior and prior != impact.dependency(ctx, c, row or {}, proof):
            unchanged = False
        reviewed = bool(
            not manual and unchanged and assessment and c.get("review", {}).get("decision") == "accept"
        )
        complete = bool(reviewed and assessment["result"] == "full" and proof_current)
        retired = bool(c.get("retired") and unchanged)
        status = (
            "changed"
            if not unchanged
            else "retired"
            if retired
            else "unassessed"
            if not assessment
            else "proof_stale"
            if proof and not proof_current
            else "verified"
            if complete
            else "deviation"
            if reviewed
            else "returned"
            if c.get("review", {}).get("decision") == "return"
            else "submitted"
            if assessment["result"] == "full"
            else assessment["result"]
        )
        current[c["id"]] = {
            "status": status, "ready": complete, "proof_check": audit,
            "can_batch_review": bool(not manual and not ctx.bid["terminated"] and status == "submitted"
                                     and proof_current and assessment["by"] != str(ctx.actor.user_id)),
        }
        if (
            not retired
            and not complete
            and not (status == "deviation" and c["obligation"] == "optional")
        ):
            block(status, f"{c['check']} · {status_label(status)}", c["id"])
        assignment = c.get("assignment")
        if assignment and not (complete or retired):
            queue.append(
                {
                    "target": c["id"],
                    **assignment,
                    "overdue": datetime.fromisoformat(assignment["due_at"]) <= now,
                }
            )
        checks.append({**c, **current[c["id"]]})
    covered_rows = {c["row_id"] for c in data["criteria"]}
    for row in ctx.bid["rows"]:
        if row["id"] not in covered_rows:
            block("unsplit", row["label"] + " · 尚未列出验收子项", row["id"])
    if not data["criteria"]:
        block("empty", "尚无验收子项")
    coverage = []
    for key in ctx.suggestions:
        pin = ctx.locator[key]
        matches = [
            r["id"]
            for r in ctx.bid["rows"]
            if r.get("evidence")
            and r["evidence"]["signal_id"] == pin["signal_id"]
            and (r["quote"] in pin["quote"] or pin["quote"] in r["quote"])
        ]
        coverage.append({"key": key, "rows": matches})
        if not matches:
            block("uncovered", "采购原句尚未登记为标包条款", key)
    for q in data["questions"]:
        if q["reply"]:
            fresh = ctx.check_history(q["reply"])
        else:
            fresh = False
        if not q.get("superseded") and not fresh:
            block("question", "需要采购方澄清 · " + q["question"], q["id"])
    if data.get("collab"):
        from app.services.commercial_response_collaboration import stops
        for code in stops(data):
            block("collaboration_" + code, {
                "unresolved":"响应簿有未处理的异议",
                "chain":"分工接力尚未完成或原文已修改",
                "blind":"暗标卷含禁用信息",
                "terms":"请先核对不一致的商业承诺",
            }[code])
    uses = Counter(cid for s in data["sections"] for cid in s["criteria"])
    for c in checks:
        if c["ready"] and not uses[c["id"]]:
            block("undrafted", c["check"] + " · 尚未编入正文", c["id"])
    by_criterion = {c["id"]: c for c in checks}
    for section in data["sections"]:
        review_state = quality.status(section, by_criterion, ctx.bid_revision)
        if review_state and review_state != "accept":
            block("section_review", section["heading"] + " · 修订尚未独立复核通过", section["id"])
        if any(
            not current[cid]["ready"]
            or section["versions"][cid] != by_id(checks, cid)["edition"]
            for cid in section["criteria"]
        ):
            block(
                "section_stale",
                section["heading"] + " · 引用的子项有变化，请重编段落",
                section["id"],
            )
    if not data["sections"]:
        block("no_sections", "尚无响应正文")
    approval = ctx.bid["approvals"].get("bid_response", {})
    tender = ctx.tender
    clock = closing_clock(tender) if tender else None
    # A won project can inherit a previously signed promise after the submission window.
    # Reconstruct the original clock only from fully visible, unambiguous recorded dates.
    handoff = won_handoff and ctx.opp.stage == "won"
    prior_clock = None
    siblings = tender.get("lot_sources", [])
    ended_by_result = any(s["notice_kind"] == "result" for s in siblings)
    terminated = any(s["notice_kind"] == "termination" for s in siblings)
    if handoff and tender and tender["deadline_status"] == "ended" and not tender["lot_review_required"] and not terminated:
        deadlines = [d for d in [*tender["deadlines"], *tender["notice_deadlines"]]
                     if d["kind"] == "submission" and d["status"] != "superseded"]
        statuses = {"expired", "upcoming"} if ended_by_result else {"expired"}
        if deadlines and all(d["status"] in statuses and d["at"] for d in deadlines):
            dates = {datetime.fromisoformat(d["at"]) for d in deadlines}
            if len(dates) == 1:
                prior_clock = dates.pop()
                clock = prior_clock
    if ctx.bid["terminated"] or terminated or not tender or (tender["deadline_status"] == "ended" and not prior_clock):
        block("lot_inactive", "标包已结束或尚未定位唯一的采购公告")
    if clock is None or (clock <= now and not handoff):
        block("clock", "本标包缺少唯一、有效且尚未到达的截标时间")
    if ctx.tender:
        mapped = {
            c["evidence"]["revision_id"]
            for c in ctx.bid["corrections"]
            if c["kind"] == "requirements"
        }
        if set(ctx.tender["qualification_updates"]) - mapped:
            block("unmapped_amendment", "新资格更正尚未关联到受影响的标包条款")
    if approval.get("status") != "frozen":
        block("freeze", "标包尚未就投标响应用途冻结")
    else:
        try:
            bids.frozen(ctx.db, ctx.actor, ctx.opp.id, ctx.bid_id, approval["revision"])
        except HTTPException as e:
            if e.status_code != 409:
                raise
            block("freeze", "标包签字或证明已失效")
    if (ctx.opp.stage in {"won", "lost"} and not handoff) or pilot.scheduling_stopped(
        ctx.db, ctx.opp.space_id
    ):
        block("closed", "项目已结案或空间试点已退出")
    document, total_refs = public_doc(ctx, data)
    checksum = sha256(document.encode()).hexdigest()
    revisions = tender.get("lot_revisions", [])
    if handoff:
        # A publication of the result closes bidding but does not revise the signed offer.
        results = {s["revision_id"] for s in siblings if s["notice_kind"] == "result"}
        revisions = [revision for revision in revisions if revision not in results]
    basis = digest(
        [
            DOCUMENT_FORMAT,
            ctx.bid_revision,
            ctx.original and ctx.original["revision_id"],
            revisions,
            str(clock),
            checksum,
        ]
    )
    return {
        "impact": impact.changes(ctx, checks, data["sections"], manual, bool(ctx.bid["terminated"] or terminated)),
        "criteria": checks,
        "coverage": coverage,
        "queue": sorted(queue, key=lambda r: datetime.fromisoformat(r["due_at"])),
        "blockers": blockers,
        "clock": clock,
        "sha256": checksum,
        "basis": basis,
        "document": document,
        "citation_count": total_refs,
    }


def status_label(status):
    return {
        "changed": "原条款已变化",
        "retired": "条款已取消",
        "unassessed": "待判断满足度",
        "proof_stale": "证明已变化",
        "verified": "已复核满足",
        "deviation": "已复核偏差",
        "returned": "退回补证",
        "submitted": "待独立复核",
        "partial": "部分满足",
        "gap": "尚无满足证明",
    }.get(status, status)


def valid_receipt(data, state, receipt):
    return bool(
        not state["blockers"]
        and data.get("active") == receipt["id"]
        and receipt["basis"] == state["basis"]
    )


def present(ctx, revision, data):
    state = checked_state(ctx, data, datetime.now(UTC))
    return {
        "revision": revision,
        "bid_revision": ctx.bid_revision,
        "package_key": ctx.bid["package_key"],
        "rows": [
            {
                "id": r["id"],
                "label": r["label"],
                "proof_available": bool(row_proof(r)),
                "source_keys": ctx.by_row[r["id"]]["keys"],
            }
            for r in ctx.bid["rows"]
        ],
        "sources": ctx.locator,
        "reply_keys": sorted(ctx.replies),
        "questions": data["questions"],
        "sections": [
            {**section, "redline_state": quality.status(
                section, {c["id"]: c for c in state["criteria"]}, ctx.bid_revision,
            )} if section.get("redlines") else section
            for section in data["sections"]
        ],
        "order_by": data.get("order_by"),
        "receipts": [
            {**r, "valid": valid_receipt(data, state, r)} for r in data["receipts"]
        ],
        "recall": data.get("recall"),
        "restart": data.get("restart"),
        **{k: v for k, v in state.items() if k != "basis"},
    }


def current_revision(db, actor, oid, bid_id):
    # Never rebuild sealed contents for a stale write, especially during a restart.
    opp = business._opportunity(db, actor, oid)
    return stored(db, actor, opp, bid_id)[0]


def read(db, actor, oid, bid_id, *, check_references=True):
    opp = business._opportunity(db, actor, oid)
    ctx = load_sources(db, actor, opp, bid_id)
    from app.services.commercial_reference_control import current
    result = present(ctx, *stored(db, actor, opp, bid_id))
    if check_references and any(r["valid"] for r in result["receipts"]):
        from app.services.commercial_reference_control import check_release
        try:
            check_release(db,actor,opp,bid_id)
        except HTTPException as exc:
            if exc.status_code not in (403,404,409):
                raise
            for item in result["receipts"]:
                item["valid"]=False
            result["reference_recheck_required"]=True
    epoch, mode = current(db, opp.space_id, oid)
    if epoch:
        result.update(reference_mode=mode, reference_epoch=epoch)
    return result


def requires_restart(ctx, data):
    if (
        not data
        or ctx.bid["terminated"]
        or ctx.opp.stage in {"won", "lost"}
        or pilot.scheduling_stopped(ctx.db, ctx.opp.space_id)
    ):
        return False
    # load_sources has already authorized the *current* project and entire underlying package.
    # Only a now-inaccessible historical book dependency can enter this flow.
    try:
        checked_state(ctx, data, datetime.now(UTC))
    except HTTPException as exc:
        if exc.status_code in {403, 404}:
            return True
        raise
    return False


def recovery(db, actor, oid, bid_id):
    opp = business._opportunity(db, actor, oid, "editor")
    ctx = load_sources(db, actor, opp, bid_id)
    revision, data = stored(db, actor, opp, bid_id)
    return {
        "restart_available": bool(revision and requires_restart(ctx, data)),
        "revision": revision,
        "bid_revision": ctx.bid_revision,
    }


def new_edition(ctx, old, cmd, who):
    if cmd.bid_revision != ctx.bid_revision or not requires_restart(ctx, old):
        fail("标包修订或资料权限已变化；请重新检查当前状态")
    data = deepcopy(EMPTY)
    # No withdrawn text, proof, derived names, prior receipts, or remaining questions are inherited.
    # The history is retained in immutable revisions and sealed even if access is later restored.
    data.update(
        bid_id=str(ctx.bid_id),
        sealed_through=cmd.expected_revision,
        restart={
            "by": who,
            "at": datetime.now(UTC).isoformat(),
            "reason": cmd.reason,
            "sealed_through": cmd.expected_revision,
        },
    )
    return data


def set_clause(ctx, data, cmd, who):
    row = by_id(ctx.bid["rows"], cmd.row_id)
    mapping = ctx.by_row[row["id"]]
    if (
        cmd.source_key not in mapping["keys"]
        or cmd.quote not in ctx.locator[cmd.source_key]["quote"]
    ):
        field_error("bid_clause_quote", "quote", "选择这条要求当前对应的原句")
    raw = ctx.locator[cmd.source_key]
    if cmd.obligation == "optional" and (
        row["category"] == "hard_gate" or MANDATORY.search(raw["quote"])
    ):
        field_error("bid_obligation_required", "obligation", "该原句含硬性条件，不能列为可选")
    pin = {**raw, "quote": cmd.quote}
    if any(
        c["id"] != str(cmd.target)
        and c["row_id"] == row["id"]
        and c["pin"] == pin
        and c["check"] == cmd.check
        for c in data["criteria"]
    ):
        fail("这项验收要求已登记")
    if cmd.target:
        criterion = by_id(data["criteria"], cmd.target)
        if criterion["row_id"] != row["id"]:
            fail("重新定位须保留原条款", 422)
        for q in data["questions"]:
            if q["target"] == criterion["id"]:
                q["superseded"] = True
        criterion.update(edition=criterion["edition"] + 1, assessment=None, review={})
    else:
        criterion = {"id": str(uuid4()), "row_id": row["id"], "edition": 1}
        data["criteria"].append(criterion)
    criterion.update(
        retired=False,
        pin=pin,
        check=cmd.check,
        obligation=cmd.obligation,
        basis=mapping["basis"],
        edited_by=who,
    )


def assessment(ctx, data, cmd, target, who):
    row = by_id(ctx.bid["rows"], target["row_id"])
    if cmd.action == "remedy" or target.get("assignment"):
        assignment = target.get("assignment")
        if not assignment or assignment["owner_id"] != who:
            fail("应由当前缺口负责人补证", 403)
    proof = row_proof(row) if cmd.use_row_proof else None
    if cmd.entry_id:
        proof = {"entry_id": str(cmd.entry_id), "entry_revision": cmd.entry_revision}
    if proof:
        checked = ctx.proof_state(proof, datetime.now(UTC))
        if not checked["valid"]:
            message = {
                "lot_conflict": "证明适用标包与本包不符或存在多包歧义",
                "expired": "能力证明已过期，请补交有效版本",
                "date_uncertain": "证明有效期无法确认，请核实后补证",
            }.get(checked["reason"], "能力证明需要重新复核")
            field_error("bid_proof_stale", "proof", message, 409)

    def independent(reference):
        if reference.get("migration_item_id"):
            return True
        if reference["signal_id"] in {p.get("signal_id") for p in ctx.locator.values()}:
            return False
        source = ctx.signal(reference["signal_id"])
        return not (
            source["kind"] == "procurement"
            and source["notice_kind"] in {"invitation", "correction", "intention"}
        )

    if proof and proof.get("evidence") and not independent(proof["evidence"]):
        field_error("bid_supplier_proof_required", "proof", "采购要求或采购方答复不能充当供应商的能力证明")
    if proof and proof.get("entry_id"):
        item = kb.pinned(
            ctx.db,
            ctx.actor,
            ctx.opp.space_id,
            UUID(proof["entry_id"]),
            proof["entry_revision"],
            opportunity_id=ctx.opp.id,
        )
        d = item["data"]
        if not any(independent(ref) for ref in d["sources"]):
            field_error("bid_supplier_proof_required", "proof", "这份知识材料仅转述采购条件，仍缺供应商的证明")
        if d["usage_scope"] == "owner":
            field_error("bid_team_proof_required", "proof", "团队响应编审请使用经授权的项目或空间证明")
        if d.get("claim_type") in {"unknown", "candidate"} or (
            row["category"] == "hard_gate" and d.get("evidence_type") == "case"
        ):
            field_error("bid_qualification_proof_required", "proof", "待验证的主张或案例不能证明相应资质")
    if cmd.result == "full" and not proof:
        field_error("bid_proof_required", "proof", "完全满足须选择独立、已核验的能力证明")
    target.update(
        assessment={
            "result": cmd.result,
            "note": cmd.note,
            "proof": proof,
            "uses_row": cmd.use_row_proof,
            "by": who,
        },
        review={},
        edition=target["edition"] + 1,
    )


def apply(ctx, old, cmd, who):
    data = deepcopy(old or EMPTY)
    if cmd.bid_revision != ctx.bid_revision:
        field_error("bid_revision_changed", "expected_revision", "标包修订已变化，请重新查看原文", 409)
    state = checked_state(ctx, data, datetime.now(UTC))
    if ctx.opp.stage in {"won", "lost"} or state["impact"]["terminated"]:
        fail("项目已结案或标包已终止")
    kind = cmd.action
    checks = {c["id"]: c for c in state["criteria"]}
    if kind in {"split", "rebase"}:
        set_clause(ctx, data, cmd, who)
    elif kind == "review_many":
        impact.review_many(ctx, data, checks, cmd, who)
    elif kind == "retire":
        c = by_id(data["criteria"], cmd.target)
        mapping = ctx.by_row[c["row_id"]]
        if not any(
            am["kind"] == "requirements" and c["row_id"] in am["rows"]
            for am in ctx.bid["corrections"]
        ):
            fail("原标包尚无关联到此条款的更正")
        if (
            cmd.source_key not in mapping["keys"]
            or cmd.quote not in ctx.locator[cmd.source_key]["quote"]
            or not WITHDRAWN.search(cmd.quote)
            or DOUBTFUL_REMOVAL.search(ctx.locator[cmd.source_key]["quote"])
            or cmd.removed_term not in c["pin"]["quote"]
            or cmd.removed_term not in cmd.quote
        ):
            field_error("bid_retire_quote", "quote", "须引用本标包更正中明确取消该项的原句")
        c.update(
            retired=True,
            pin={**ctx.locator[cmd.source_key], "quote": cmd.quote},
            basis=mapping["basis"],
            assessment=None,
            review={},
            edition=c["edition"] + 1,
            edited_by=who,
        )
        for q in data["questions"]:
            if q["target"] == c["id"]:
                q["superseded"] = True
    elif kind in {"assess", "remedy", "assign", "assign_gap", "review", "ask"}:
        c = by_id(data["criteria"], cmd.target)
        if checks[c["id"]]["status"] in {"changed", "retired"} or (kind == "review" and state["impact"]["manual"]):
            fail("原条款已更正，请重新定位当前依据")
        if kind in {"assess", "remedy"}:
            assessment(ctx, data, cmd, c, who)
        elif kind in {"assign", "assign_gap"}:
            if checks[c["id"]]["ready"]:
                fail("该子项已复核满足")
            business._owner(ctx.db, ctx.actor, ctx.opp.space_id, cmd.owner_id)
            recipient = Principal(cmd.owner_id)
            opp = business._opportunity(ctx.db, recipient, ctx.opp.id, "reviewer")
            read(ctx.db, recipient, opp.id, ctx.bid_id)
            if kind == "assign_gap":
                # A missing-proof declaration and its handoff share one revision.
                # Never replace another person's assessment or active assignment.
                if state["impact"]["manual"] or checks[c["id"]]["status"] != "unassessed" or c.get("assignment"):
                    field_error("bid_gap_changed", "reason", "请核对当前判断与已有分派", 409)
                if not state["clock"] or not datetime.now(UTC) < cmd.due_at < state["clock"]:
                    field_error("bid_gap_deadline", "due_at", "补证须晚于当前时间且早于截标")
                c.update(
                    assessment=dict(result="gap", note=cmd.reason, proof=None, uses_row=False, by=who),
                    review={},
                    edition=c["edition"] + 1,
                )
            c["assignment"] = {
                "owner_id": str(cmd.owner_id),
                "due_at": cmd.due_at.isoformat(),
                "reason": cmd.reason,
            }
        elif kind == "review":
            a = c.get("assessment")
            if (
                not a
                or a["by"] == who
                or c.get("review", {}).get("decision") == "accept"
                or (
                    cmd.decision == "accept"
                    and a["result"] == "full"
                    and not ctx.fresh_proof(a["proof"])
                )
            ):
                fail("须由另一位成员复核当前提交的证明")
            impact.review(c, cmd.decision, cmd.reason, who, ctx)
        else:
            identity = question_identity(cmd.question)
            if not identity:
                field_error("bid_empty_question", "question", "请填写需要采购方明确的内容。")
            if any(
                q["target"] == c["id"] and not q.get("superseded")
                and question_identity(q["question"]) == identity
                for q in data["questions"]
            ):
                field_error("bid_duplicate_question", "question", "本子项已登记该问题，请查看原问题与正式答复。", 409)
            data["questions"].append(
                {
                    "id": str(uuid4()),
                    "target": c["id"],
                    "question": cmd.question,
                    "reply": None,
                }
            )
    elif kind == "reply":
        q = by_id(data["questions"], cmd.target)
        if cmd.evidence:
            try:
                notice = business.validate_ref(
                    ctx.db, ctx.actor, ctx.opp.space_id, cmd.evidence
                )
            except HTTPException as exc:
                if exc.status_code == 409 and exc.detail == "Evidence revision changed; re-read the source":
                    field_error("bid_reply_revision_changed", "pick", "采购方已发布新修订，请重新选取有效答复。", 409)
                if exc.status_code == 422:
                    field_error("bid_reply_quote", "quote", "所填答复不在选中的采购原文段落中。")
                raise
            bids.assert_package_link(
                ctx.db, ctx.actor, ctx.opp, notice, ctx.bid["package_key"]
            )
            lot = (notice["facts"].get("package_number") or {}).get("value")
            if (
                not lot
                or str(lot).strip().casefold()
                != ctx.bid["package_key"].strip().casefold()
            ):
                fail("单独关联的答复必须在原文中明确本标包", 422)
            keys = ctx.add_lines(ctx.signal(notice["id"]), reply=True)
            key = next(
                (
                    key
                    for key in keys
                    if key in ctx.replies
                    and ctx.locator[key]["span_id"] == str(cmd.evidence.span_id)
                    and cmd.quote in ctx.locator[key]["quote"]
                    and cmd.quote in cmd.evidence.quote
                ),
                None,
            )
        else:
            key = cmd.source_key
        pin = ctx.locator.get(key)
        if (
            q.get("superseded")
            or not pin
            or key not in ctx.replies
            or cmd.quote not in pin["quote"]
        ):
            field_error("bid_reply_quote", "quote", "选择本标包正式答疑原文中的答复")
        q["reply"] = {**pin, "quote": cmd.quote}
        by_id(data["criteria"], q["target"])["edition"] += 1
    elif kind in {"revise_section", "review_section"}:
        if state["impact"]["manual"]:
            fail("请先重新定位当前依据")
        quality.redact(ctx, data, checks, cmd, who)
    elif kind == "paragraph":
        ids = list(map(str, cmd.criteria))
        if len(set(ids)) != len(ids) or any(
            cid not in checks or not checks[cid]["ready"] for cid in ids
        ):
            fail("每个段落只能引用已复核满足的子项")
        row = (
            by_id(data["sections"], cmd.target) if cmd.target else {"id": str(uuid4())}
        )
        row.update(
            heading=cmd.heading,
            wording=cmd.wording,
            criteria=ids,
            author=who,
            versions={cid: checks[cid]["edition"] for cid in ids},
        )
        if not cmd.target:
            data["sections"].append(row)
    elif kind == "remove_paragraph":
        row = by_id(data["sections"], cmd.target)
        if str(cmd.target) in data.get("collab", {}).get("chains", {}) or any(
            c["section"] == str(cmd.target) and not c["closed"]
            for c in data.get("collab", {}).get("comments", [])
        ):
            fail("请先处理段落接力或批注")
        if data.get("collab",{}).get("imports"):
            data["collab"]["imports"] = {k:v for k,v in data["collab"]["imports"].items() if v["section"]!=row["id"]}
        data["sections"].remove(row)
        data["order_by"] = who
    elif kind == "order":
        order = list(map(str, cmd.sections))
        if len(order) != len(data["sections"]) or set(order) != {
            s["id"] for s in data["sections"]
        }:
            fail("必须完整排列全部段落且不可重复", 422)
        data["sections"] = [by_id(data["sections"], i) for i in order]
        data["order_by"] = who
    elif kind == "sign":
        extra = data.get("collab", {})
        if who in {entry["author"] for entry in extra.get("imports", {}).values()} or any(
            who == step["actor"] for chain in extra.get("chains", {}).values() for step in chain["steps"][:3]
        ):
            fail("参与原稿撰写的人员不能签发",403)
        if state["blockers"] or state["sha256"] != cmd.expected_sha256:
            fail("请先处理截标前检查，核对当前正文指纹")
        if who in {s["author"] for s in data["sections"]} or who == data["order_by"]:
            fail("正文撰写或编排人员不能签发本稿", 403)
        previous = next(
            (r for r in data["receipts"] if valid_receipt(data, state, r)), None
        )
        if previous:
            fail("本稿已签发")
        receipt = {
            "id": str(uuid4()),
            "by": who,
            "at": datetime.now(UTC).isoformat(),
            "sha256": state["sha256"],
            "basis": state["basis"],
            "bid_revision": ctx.bid_revision,
            "purpose": "bid_response",
            "document_format": DOCUMENT_FORMAT,
            "file_trace": True,
            "file_layout": 2,
        }
        data["receipts"].append(receipt)
        data["active"] = receipt["id"]
    elif kind == "recall":
        if not data.get("active"):
            fail("当前没有可撤回的签发")
        data["recall"] = {"receipt_id": data["active"], "by": who, "reason": cmd.reason}
    if kind != "sign":
        data["active"] = None
    data["bid_id"] = str(ctx.bid_id)
    return data


def act(db, actor, oid, bid_id, cmd):
    role = (
        "editor"
        if cmd.action
        in {"assign", "assign_gap", "review", "review_many", "review_section", "sign", "recall", "rebase", "retire", "restart"}
        else "reviewer"
    )
    opp = business._opportunity(db, actor, oid, role)
    require_open_space(db, opp.space_id)
    opp = business._opportunity(db, actor, oid, role)
    ctx = load_sources(db, actor, opp, bid_id, lock=True)
    from app.services.commercial_reference_control import guard
    binding = guard(db, actor, opp, bid_id, cmd)

    def save(_, old):
        result = (new_edition if cmd.action == "restart" else apply)(
            ctx, old, cmd, str(actor.user_id)
        )
        if binding:
            result["last_bound_review"] = {**binding, "revision": cmd.expected_revision + 1}
        return result

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=str(bid_id),
        command=cmd,
        expected=cmd.expected_revision,
        role=role,
        create_data=save,
    )
    return read(db, actor, oid, bid_id)


def current_signed_state(ctx, data):
    return checked_state(ctx, data, datetime.now(UTC))


def receipt_state(db, actor, oid, bid_id, rid, role):
    opp = business._opportunity(db, actor, oid, role)
    ctx = load_sources(db, actor, opp, bid_id)
    _, data = stored(db, actor, opp, bid_id)
    from app.services.commercial_reference_control import check_release
    check_release(db,actor,opp,bid_id)
    receipt = by_id(data["receipts"], rid)
    state = current_signed_state(ctx, data)
    return receipt, state, valid_receipt(data, state, receipt)


def verify(db, actor, oid, bid_id, rid):
    receipt, _, valid = receipt_state(db, actor, oid, bid_id, rid, "viewer")
    return {
        "id": receipt["id"],
        "sha256": receipt["sha256"],
        "valid": valid,
        "purpose": receipt["purpose"],
        "signed_at": receipt["at"],
        "bid_revision": receipt["bid_revision"],
    }


def download(db, actor, oid, bid_id, rid):
    _, state, valid = receipt_state(db, actor, oid, bid_id, rid, "editor")
    if not valid:
        fail("正文、标包签字、来源权限或截标时间已变化，请重新审阅")
    return state["document"].encode(), state["sha256"]


def archive_item(db, actor, sid, row, item):
    if row.kind != KIND or row.space_id != sid:
        return None
    # Team archives carry signed-receipt metadata only. Draft wording, private proof and internal
    # assessor notes are read through the project and the byte-for-byte export is purpose gated.
    opp = business._opportunity(db, actor, row.opportunity_id)
    if opp.space_id != sid:
        return None
    bid_id = UUID(item["data"]["bid_id"])
    _, current = stored(db, actor, opp, bid_id)
    if item["revision"] <= current.get("sealed_through", 0):
        return None
    read(db, actor, opp.id, bid_id)
    return {
        **item,
        "data": {
            "bid_id": str(bid_id),
            "receipt_ids": [r["id"] for r in item["data"]["receipts"]],
        },
    }
