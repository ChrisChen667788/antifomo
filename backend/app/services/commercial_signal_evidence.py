"""Per-file provenance and reversible grouping of independent source notices."""

import base64
import binascii
from difflib import SequenceMatcher
from hashlib import sha256
from io import BytesIO
from pathlib import PurePath
from zipfile import BadZipFile, ZipFile
from xml.etree import ElementTree
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import defer
from sqlalchemy.exc import IntegrityError

from app.models.commercial_intelligence import IntelligenceSignal, IntelligenceSignalRevision
from app.models.commercial_signal_evidence import SignalAttachmentRevision, SignalDuplicateDecision
from app.services import commercial_intelligence as intelligence
from app.services.commercial_migration import fingerprint


def attachment_out(row):
    return {
        "id": str(row.id),
        "signal_id": str(row.signal_id),
        "revision_id": str(row.revision_id),
        "version": row.version,
        "sha256": row.sha256,
        **row.details,
    }


def check_signal(db, actor, sid, role="viewer"):
    signal = db.get(IntelligenceSignal, sid, populate_existing=True)
    if not signal:
        intelligence.fail("signal_not_found", 404)
    return signal, intelligence.source_for(db, actor, signal.source_id, role)


def url_in_scope(url, config):
    from fastapi import HTTPException

    try:
        intelligence.column_url(url, config)
    except HTTPException:
        return False
    return True


def file_visible(row, source, actor, db):
    if actor.user_id == source.owner_id:
        return True
    latest_rules = db.scalar(
        select(SignalAttachmentRevision.details)
        .where(
            SignalAttachmentRevision.signal_id == row.signal_id, SignalAttachmentRevision.url_key == row.url_key
        )
        .order_by(SignalAttachmentRevision.version.desc())
        .limit(1)
    )
    if latest_rules is None:
        return False
    uid = str(actor.user_id)
    # A new revision may narrow access. Expanding it never exposes an older version originally withheld from this reader.
    return all(not rules.get("reader_ids") or uid in rules["reader_ids"] for rules in (row.details, latest_rules))


def attachment_source(db, actor, sid, role="viewer"):
    _, source = check_signal(db, actor, sid, role)
    if source.config.get("readable_scope", "body_only") != "body_and_attachments":
        intelligence.fail("source_attachments_not_authorized", 403)
    return source


def list_attachments(db, actor, sid):
    _, source = check_signal(db, actor, sid)
    if source.config.get("readable_scope", "body_only") != "body_and_attachments":
        return {"items": [], "attachments_authorized": False}
    rows = db.scalars(
        select(SignalAttachmentRevision)
        .options(defer(SignalAttachmentRevision.content))
        .where(SignalAttachmentRevision.signal_id == sid)
        .order_by(SignalAttachmentRevision.url_key, SignalAttachmentRevision.version.desc())
    )
    return {
        "attachments_authorized": True,
        "items": [
            attachment_out(row)
            for row in rows
            if file_visible(row, source, actor, db)
            and url_in_scope(row.details["url"], source.config)
        ]
    }


def attachment(db, actor, aid, *, with_content=True):
    row = db.get(SignalAttachmentRevision, aid, options=None if with_content else [defer(SignalAttachmentRevision.content)])
    if row is None:
        intelligence.fail("attachment_not_found", 404)
    source = attachment_source(db, actor, row.signal_id)
    if not file_visible(row, source, actor, db) or not url_in_scope(row.details["url"], source.config):
        intelligence.fail("source_attachment_domain_revoked", 403)
    info = attachment_out(row)
    if with_content:
        info["content_base64"] = base64.b64encode(row.content).decode("ascii")
    return info


def extract_page(raw, filename, page_no):
    suffix = PurePath(filename).suffix.lower()
    if suffix == ".docx":
        # OOXML positions paragraphs and cells; physical page breaks depend on the renderer.
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        try:
            with ZipFile(BytesIO(raw)) as docx:
                entry = docx.getinfo("word/document.xml")
                if entry.file_size > 8_000_000:
                    return "", None
                xml = docx.read(entry)
            if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
                return "", None
            document = ElementTree.fromstring(xml)
            paragraphs = [
                "".join(node.text or "" for node in para.iter(ns + "t")) for para in document.iter(ns + "p")
            ]
            return "\n".join(paragraphs)[:16000], None
        except (KeyError, BadZipFile, OSError, RuntimeError, ElementTree.ParseError):
            return "", None
    if suffix == ".pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(BytesIO(raw), strict=True)
            if reader.is_encrypted or len(reader.pages) > 200:
                return "", page_no
            page_no = page_no or 1
            return (reader.pages[page_no - 1].extract_text() or "")[:16000], page_no
        except Exception:
            return "", page_no
    if suffix == ".eml":
        from email import policy
        from email.parser import BytesParser

        try:
            message = BytesParser(policy=policy.default).parsebytes(raw)
            body = message.get_body(preferencelist=("plain",))
            return (str(body.get_content())[:16000] if body else ""), None
        except (ValueError, LookupError):
            return "", None
    if suffix in {".txt", ".csv", ".md"}:
        try:
            pages = raw.decode("utf-8-sig").split("\f")
            return pages[(page_no or 1) - 1][:16000], page_no or 1
        except (UnicodeError, IndexError):
            pass
    return "", page_no


def add_attachment(db, actor, sid, payload):
    source = attachment_source(db, actor, sid, "editor")
    if not db.scalar(
        select(IntelligenceSignalRevision.id).where(
            IntelligenceSignalRevision.signal_id == sid,
            IntelligenceSignalRevision.revision_id == payload.revision_id,
        )
    ):
        intelligence.fail("attachment_revision_mismatch", 422)
    url = intelligence.column_url(payload.url, source.config)
    try:
        raw = base64.b64decode(payload.content_base64, validate=True)
    except (ValueError, binascii.Error):
        intelligence.fail("attachment_invalid_base64", 422)
    if not raw or len(raw) > 5 * 1024 * 1024:
        intelligence.fail("attachment_size_exceeded", 413)
    if any(field not in intelligence.FIELDS for field in payload.changed_fields):
        intelligence.fail("attachment_unknown_field", 422)
    key, hash_ = sha256(url.encode()).hexdigest(), sha256(raw).hexdigest()
    rows = select(SignalAttachmentRevision).where(
        SignalAttachmentRevision.signal_id == sid, SignalAttachmentRevision.url_key == key
    )
    latest = db.scalar(rows.order_by(SignalAttachmentRevision.version.desc()).limit(1))
    if latest and not file_visible(latest, source, actor, db):
        intelligence.fail("attachment_reader_not_authorized", 403)
    previous_readers = latest.details.get("reader_ids", []) if latest else []
    supplied_readers = "reader_ids" in payload.model_fields_set
    readers = [str(uid) for uid in payload.reader_ids] if supplied_readers else previous_readers
    request_hash = fingerprint({
        **payload.model_dump(mode="json", exclude={"content_base64", "expected_version"}),
        "reader_ids": readers, "sha256": hash_,
    })
    if latest and set(previous_readers) != set(readers) and actor.user_id != source.owner_id:
        intelligence.fail("attachment_permission_change_requires_owner", 403)
    if payload.reader_ids:
        from app.services.commercial_business import _owner

        for uid in payload.reader_ids:
            _owner(db, actor, source.space_id, uid)
    if (
        latest
        and latest.request_digest == request_hash
        and payload.expected_version in (latest.version, latest.version - 1)
    ):
        return attachment_out(latest)
    if payload.expected_version != (latest.version if latest else 0):
        intelligence.fail("attachment_version_conflict")
    text, page = extract_page(raw, payload.filename, payload.page_no)
    from app.services.commercial_attachment_rows import located_rows
    table_rows, row_error = located_rows(raw, payload.filename)
    if not text and table_rows:
        text = "\n".join(f"【{r['table']} 第{r['row']}行】 {r['quote']}" for r in table_rows)[:16000]
    parsed = intelligence._extract(text)
    before = latest.details.get("parsed_fields", {}) if latest else {}
    fields = {field: value["value"] for field, value in parsed.items() if value["status"] == "supported"}
    changes = sorted(field for field in set(fields) | set(before) if fields.get(field) != before.get(field))
    row = SignalAttachmentRevision(
        signal_id=sid,
        revision_id=payload.revision_id,
        actor_id=actor.user_id,
        url_key=key,
        version=payload.expected_version + 1,
        sha256=hash_,
        request_digest=request_hash,
        content=raw,
        details={
            "reader_ids": readers,
            "filename": payload.filename,
            "url": url,
            "size": len(raw),
            "page_no": page,
            "locator": (
                {"kind": "paragraphs", "first": 1}
                if text.strip() and PurePath(payload.filename).suffix.lower() == ".docx"
                else {"kind": "page", "page_no": page}
                if page
                else None
            ),
            "table_rows": table_rows,
            "review_reason": row_error or ("text_unreadable" if not text.strip() else None),
            "text": text.strip(),
            "parse_status": "parsed" if text.strip() and not row_error else "needs_manual_review",
            "changed_fields": sorted(set(changes) | set(payload.changed_fields)),
            "declared_changed_fields": payload.changed_fields,
            "parsed_fields": fields,
            "previous_id": str(latest.id) if latest else None,
        },
    )
    try:
        db.add(row)
        db.commit()
    except IntegrityError:
        db.rollback()
        latest = db.scalar(rows.order_by(SignalAttachmentRevision.version.desc()).limit(1))
        if latest and latest.request_digest == request_hash and latest.version == payload.expected_version + 1:
            return attachment_out(latest)
        intelligence.fail("attachment_version_conflict")
    return attachment_out(row)


def pair(a, b):
    return tuple(sorted((str(a), str(b))))


def conflict(a, b):
    if a["kind"] != b["kind"] or a["notice_kind"] != b["notice_kind"]:
        return True
    for key in ("buyer_identifier", "buyer", "project_number", "package_number"):
        left, right = a["facts"].get(key, {}).get("value"), b["facts"].get(key, {}).get("value")
        if left and right and left.strip() != right.strip():
            return True
    return False


def similarity(a, b):
    if conflict(a, b):
        return 0, "采购主体、项目、包号或公告类型不同"
    if a["cluster_key"] == b["cluster_key"]:
        return 1, "正文与公告类型相同"
    left, right = a["title"][:500].casefold(), b["title"][:500].casefold()
    ratio = SequenceMatcher(None, left, right, autojunk=False).ratio()
    date_a, date_b = a.get("published_at"), b.get("published_at")
    if date_a and date_b and date_a[:10] != date_b[:10]:
        ratio *= 0.9
    if all(
        a["facts"].get(k, {}).get("value") and a["facts"][k]["value"] == b["facts"].get(k, {}).get("value")
        for k in ("buyer", "project_number", "package_number")
    ):
        return round(max(0.82, ratio), 3), "采购主体、项目编号与标包相同，待核是否同一公告"
    return round(ratio, 3), "标题相近，待人工核实"


def decisions(db, space_id):
    result = {}
    for row in db.scalars(
        select(SignalDuplicateDecision)
        .where(SignalDuplicateDecision.space_id == space_id)
        .order_by(SignalDuplicateDecision.version.desc())
    ):
        result.setdefault(pair(row.left_id, row.right_id), row)
    return result


def group_signals(db, space_id, rows):
    if not rows:
        return []
    choices = decisions(db, space_id)
    by_id = {r["id"]: r for r in rows}
    groups = {sid: {sid} for sid in by_id}

    def compatible(a, b):
        choice = choices.get(pair(a, b))
        return not (choice and choice.decision == "separate") and not conflict(by_id[a], by_id[b])

    def join(a, b):
        if a not in by_id or b not in by_id or groups[a] is groups[b]:
            return
        left, right = groups[a], groups[b]
        if all(compatible(i, j) for i in left for j in right):
            merged = left | right
            for sid in merged:
                groups[sid] = merged

    for (a, b), choice in choices.items():
        if choice.decision == "merged":
            join(a, b)
    exact = {}
    for sid, row in by_id.items():
        bucket = exact.setdefault((row["kind"], row["cluster_key"]), [])
        for other in bucket:
            join(sid, other)
        bucket.append(sid)
    result, seen = [], set()
    for row in rows:
        sid = row["id"]
        if sid not in seen:
            group = groups[sid]
            result.append({**row, "duplicate_signal_ids": sorted(group - {sid})})
            seen.update(group)
    return result


def duplicates(db, actor, sid):
    signal, _ = check_signal(db, actor, sid)
    current = intelligence._signal_out(db, signal)
    choices = decisions(db, signal.space_id)
    from fastapi import HTTPException

    result = []
    for other in db.scalars(
        select(IntelligenceSignal).where(
            IntelligenceSignal.space_id == signal.space_id,
            IntelligenceSignal.id != sid,
            IntelligenceSignal.kind == signal.kind,
        )
    ):
        try:
            intelligence.source_for(db, actor, other.source_id)
        except HTTPException as exc:
            if exc.status_code == 403:
                continue
            raise
        candidate = intelligence._signal_out(db, other)
        score, reason = similarity(current, candidate)
        choice = choices.get(pair(sid, other.id))
        if score >= 0.72 or choice:
            result.append(
                {
                    "other_signal_id": str(other.id),
                    "title": candidate["title"],
                    "score": score,
                    "reason": choice.reason if choice else reason,
                    "status": choice.decision if choice else "candidate",
                    "version": choice.version if choice else 0,
                    "compatible": not conflict(current, candidate),
                }
            )
    return {"items": sorted(result, key=lambda v: (-v["score"], v["other_signal_id"]))}


def decide(db, actor, sid, payload):
    record, _ = check_signal(db, actor, sid, "editor")
    other, _ = check_signal(db, actor, payload.other_signal_id, "editor")
    if sid == other.id or record.space_id != other.space_id:
        intelligence.fail("different_events_required", 422)
    if payload.decision == "merged" and conflict(
        intelligence._signal_out(db, record), intelligence._signal_out(db, other)
    ):
        intelligence.fail("incompatible_signal_scope", 422)
    left, right = (UUID(v) for v in pair(sid, other.id))
    prior = db.scalar(
        select(SignalDuplicateDecision)
        .where(SignalDuplicateDecision.left_id == left, SignalDuplicateDecision.right_id == right)
        .order_by(SignalDuplicateDecision.version.desc())
        .limit(1)
    )
    if prior and (prior.version, prior.decision, prior.reason, prior.actor_id) == (
        payload.expected_version + 1,
        payload.decision,
        payload.reason,
        actor.user_id,
    ):
        return {"version": prior.version, "status": prior.decision}
    if (prior.version if prior else 0) != payload.expected_version:
        intelligence.fail("duplicate_choice_conflict")
    choice = SignalDuplicateDecision(
        space_id=record.space_id,
        left_id=left,
        right_id=right,
        actor_id=actor.user_id,
        decision=payload.decision,
        version=payload.expected_version + 1,
        reason=payload.reason,
    )
    try:
        db.add(choice)
        db.commit()
    except IntegrityError:
        db.rollback()
        intelligence.fail("duplicate_choice_conflict")
    return {"version": choice.version, "status": choice.decision}
