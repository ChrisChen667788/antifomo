"""A package owns its response matrix, correction history and purpose-bound signature."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID, uuid4
import re

from fastapi import HTTPException
from app.services import commercial_business as business
from app.services import commercial_intelligence as intel
from app.services import commercial_knowledge as kb
from app.services import commercial_work_record as records
from app.services import commercial_signal_evidence as evidence
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

KIND = "bid_package"
DATE_LABELS = {
    "question": ("澄清", "答疑", "提问", "疑问"),
    "submission": ("投标截止", "递交", "提交", "响应截止"),
    "registration": ("报名", "获取文件", "获取采购文件"),
    "opening": ("开标", "开启"),
}


def record(db, actor, opp, bid_id, version=None):
    return records.lookup(db, actor, opp.space_id, KIND, bid_id, opp.id, version=version)


def visible_ref(db, actor, opp, ref):
    kb.authorize_sources(db, actor, opp.space_id, [ref], allow_historical=True)


def proof_for_package(db, actor, opp, row, package_key):
    from app.services.commercial_bid_proof import validity
    refs = [row["proof_evidence"]] if row.get("proof_evidence") else []
    until = None
    if row.get("entry_id"):
        pin = kb.pinned(db, actor, opp.space_id, UUID(row["entry_id"]), row["entry_revision"],
                        opportunity_id=opp.id, for_use=False)
        refs.extend(pin["data"]["sources"])
        until = pin["data"]["expires_at"]
    lines = []
    for ref in refs:
        if ref.get("signal_id"):
            notice = intel.get_signal(db, actor, UUID(ref["signal_id"]))
            if notice["revision_id"] != ref.get("revision_id"):
                return False
            lines.extend(span["text"] for span in notice["spans"])
            lines.append(notice["title"])
    return validity(package_key, lines, datetime.now(UTC), expires_at=until)["valid"]


def visible_row(db, actor, opp, row):
    if row.get("evidence"):
        visible_ref(db, actor, opp, row["evidence"])
    if row.get("attachment_id"):
        evidence.attachment(db, actor, UUID(row["attachment_id"]), with_content=False)
    if row.get("proof_evidence"):
        visible_ref(db, actor, opp, row["proof_evidence"])
    if row.get("entry_id"):
        pin = kb.pinned(
            db,
            actor,
            opp.space_id,
            UUID(row["entry_id"]),
            row["entry_revision"],
            opportunity_id=opp.id,
            for_use=False,
        )
        return pin["usable"]
    return True


def safe(db, actor, opp, item, *, strict=False, archive_only=False):
    # An archive proves what was decided at that revision. Every pinned source
    # must remain readable, but a later revision does not erase that history.
    if archive_only and not strict:
        raise ValueError("archive requires strict access to every reference")
    data = deepcopy(item["data"])
    for idx, row in enumerate(data["rows"]):
        try:
            current = visible_row(db, actor, opp, row)
            if strict and not archive_only and not proof_for_package(db, actor, opp, row, data["package_key"]):
                raise HTTPException(409, "证明过期、来源修订或标包范围不符，请重新核对")
            if not current:
                if strict:
                    raise HTTPException(409, "An answer citation requires review")
                row["citation_status"] = "needs_review"
        except HTTPException as exc:
            if strict or exc.status_code not in (403, 404, 409):
                raise
            data["rows"][idx] = {"id": row["id"], "status": "restricted"}
    # A correction affects deadline, approval and reminder projections. Never expose those fields if its basis is private.
    for correction in data["corrections"]:
        visible_ref(db, actor, opp, correction["evidence"])
    return {**item, "data": data}


def list_bids(db, actor, oid):
    opp = business._opportunity(db, actor, oid)
    items = []
    for item in records.documents(db, actor, opp.space_id, KIND, oid):
        try:
            items.append(safe(db, actor, opp, item))
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409):
                raise
    return {"items": items}


def create(db, actor, oid, payload):
    opp = business._opportunity(db, actor, oid, "reviewer")
    source = intel.get_signal(db, actor, opp.signal_id)
    if source["kind"] != "procurement" or source["notice_kind"] == "termination":
        raise HTTPException(409, "An active procurement opportunity is required")
    data = {
        "package_key": payload.package_key,
        "title": payload.title,
        "rows": [],
        "deadlines": {},
        "corrections": [],
        "approvals": {},
        "terminated": False,
        "disposition": None,
        "reminders": [],
        "automatic_submission": False,
    }
    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=digest([str(oid), payload.package_key.casefold().strip()]),
        command=payload,
        expected=0,
        create_data=lambda *_: data,
    )


def mutate(db, actor, oid, bid_id, payload, change):
    opp = business._opportunity(db, actor, oid, "reviewer")
    current, _ = record(db, actor, opp, bid_id)

    def apply(_id, old):
        # Validate current authorization before exposing or deriving values from any existing row.
        safe(db, actor, opp, {"data": old})
        return change(opp, deepcopy(old))

    saved = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=current.object_key,
        command=payload,
        expected=payload.expected_revision,
        create_data=apply,
    )
    return safe(db, actor, opp, saved)


def assert_package_link(db, actor, opp, signal, package_key):
    if signal["space_id"] != str(opp.space_id) or signal["kind"] != "procurement":
        raise HTTPException(422, "A procurement source in this space is required")
    pkg = signal["facts"].get("package_number", {}).get("value")
    if pkg and str(pkg).strip().casefold() != package_key.strip().casefold():
        raise HTTPException(422, "The source identifies a different package")
    if signal["id"] != str(opp.signal_id):
        original = intel.get_signal(db, actor, opp.signal_id)
        for key in ("buyer", "project_number"):
            a = original["facts"].get(key, {}).get("value")
            b = signal["facts"].get(key, {}).get("value")
            if not a or a != b:
                raise HTTPException(422, "Correction must refer to the same buyer and project")
        a = original["facts"].get("buyer_identifier", {}).get("value")
        b = signal["facts"].get("buyer_identifier", {}).get("value")
        if a and b and a != b:
            raise HTTPException(422, "Buyer identifier mismatch")


def invalidate(data):
    for approval in data["approvals"].values():
        approval["status"] = "needs_review"


def require_open(data):
    if data["terminated"]:
        raise HTTPException(409, "Procurement was terminated")


def new_row(db, actor, oid, bid_id, payload):
    def change(opp, data):
        require_open(data)
        for uid in (payload.owner_id, payload.reviewer_id):
            if uid:
                business._owner(db, actor, opp.space_id, uid)
        if payload.evidence:
            notice = business.validate_ref(db, actor, opp.space_id, payload.evidence)
            original = payload.evidence.quote
        else:
            file = evidence.attachment(db, actor, payload.attachment_id)
            notice = intel.get_signal(db, actor, UUID(file["signal_id"]))
            if payload.page_no and file.get("page_no") != payload.page_no:
                raise HTTPException(422, "File page does not match the pinned excerpt")
            original = file.get("text", "")
        assert_package_link(db, actor, opp, notice, data["package_key"])
        if payload.quote not in original:
            raise HTTPException(422, "Clause quote missing from cited span or attachment")
        if payload.owner_id and payload.owner_id == payload.reviewer_id:
            raise HTTPException(422, "Writer and reviewer must be different people")
        entry = payload.model_dump(mode="json", exclude={"expected_revision", "idempotency_key"})
        if not payload.owner_id and not entry["gap"].strip():
            entry["gap"] = "待指派撰写人"
        entry.update(
            id=str(uuid4()),
            status="open" if payload.owner_id else "unassigned",
            response="",
            entry_id=None,
            entry_revision=None,
            author_id=None,
            approver_id=None,
            proof_evidence=None,
            revision=1,
        )
        data["rows"].append(entry)
        invalidate(data)
        return data

    return mutate(db, actor, oid, bid_id, payload, change)


def respond(db, actor, oid, bid_id, row_id, payload):
    def change(opp, data):
        require_open(data)
        row = next((r for r in data["rows"] if r["id"] == str(row_id)), None)
        if not row:
            raise HTTPException(404, "Requirement missing from this package")
        visible_row(db, actor, opp, row)
        person = str(actor.user_id)
        writable = payload.model_fields_set & {
            "response",
            "gap",
            "owner_id",
            "reviewer_id",
            "entry_id",
            "entry_revision",
            "proof_evidence",
        }
        if payload.action in {"return", "approve"}:
            if (
                writable
                or row["status"] != "submitted"
                or row["reviewer_id"] != person
                or row["author_id"] == person
            ):
                raise HTTPException(
                    409, "Only the assigned independent reviewer can decide the submitted wording"
                )
            if payload.action == "return" and not payload.reason:
                raise HTTPException(422, "Return reason required")
        else:
            if row["owner_id"] and row["owner_id"] != person:
                require_role(db, opp.space_id, actor, "owner")
            for uid in (payload.owner_id, payload.reviewer_id):
                if uid:
                    business._owner(db, actor, opp.space_id, uid)
            if payload.entry_id:
                kb.pinned(
                    db, actor, opp.space_id, payload.entry_id, payload.entry_revision, opportunity_id=oid
                )
            if payload.proof_evidence:
                business.validate_ref(db, actor, opp.space_id, payload.proof_evidence)
            change_set = payload.model_dump(mode="json", include=writable)
            row.update(change_set)
            if row["owner_id"] and row["gap"] == "待指派撰写人":
                row["gap"] = ""
            if not row["owner_id"] and not (row["gap"] or "").strip():
                row["gap"] = "待指派撰写人"
            if row["owner_id"] and row["owner_id"] == row["reviewer_id"]:
                raise HTTPException(422, "Writer and reviewer must be different people")
        if payload.action in {"submit", "approve"} and not proof_for_package(db, actor, opp, row, data["package_key"]):
            raise HTTPException(409, "证明过期、来源修订或标包范围不符，请重新核对")
        if payload.action == "submit":
            if row["owner_id"] != person or not row["reviewer_id"] or not row["response"] or row["gap"]:
                raise HTTPException(409, "Resolve gaps, assign independent review and supply a response")
            if row["category"] == "hard_gate" and not (row.get("entry_id") or row.get("proof_evidence")):
                raise HTTPException(409, "Qualification needs supporting proof")
            if (
                row["category"] == "hard_gate"
                and row.get("proof_evidence")
                and row["proof_evidence"] == row.get("evidence")
            ):
                raise HTTPException(422, "A requirement alone does not prove qualification")
            if row["category"] == "hard_gate" and row.get("entry_id"):
                proof = kb.pinned(
                    db, actor, opp.space_id, UUID(row["entry_id"]), row["entry_revision"], opportunity_id=oid
                )
                if proof["data"].get("evidence_type") == "case" or proof["data"].get("claim_type") in {
                    "unknown",
                    "candidate",
                }:
                    raise HTTPException(422, "A case or candidate does not prove qualification")
            row.update(status="submitted", author_id=person, approver_id=None)
        elif payload.action == "approve":
            if not visible_row(db, actor, opp, row):
                raise HTTPException(409, "Refresh the expired proof first")
            row.update(status="approved", approver_id=person)
        elif payload.action == "return":
            row.update(status="needs_review", approver_id=None, gap=payload.reason)
        else:
            row.update(status="open" if row["owner_id"] else "unassigned", approver_id=None)
        row["revision"] += 1
        invalidate(data)
        return data

    return mutate(db, actor, oid, bid_id, payload, change)


REPLACEMENT = re.compile(r"(?:现)?(?:更正|调整|变更|延期|修改|延长|改)(?:为|至)|(?:更正|调整|变更|修改)后(?:为|[：:])?")
OLD_WORDING = re.compile(r"(?:更正|调整|变更|修改)前|原定|原(?:投标|澄清|开标|截止|报名|递交|提交|响应)")
TIMESTAMP = re.compile(r"(20\d{2})[-年/](\d{1,2})[-月/](\d{1,2})日?\s*(\d{1,2})[:：时点](\d{2})(?!\d)")


def corrected_deadline(text, instant):
    """Read the replacement timestamp in the notice's civil timezone."""
    segments = REPLACEMENT.split(text)
    if len(segments) == 1 and OLD_WORDING.search(text):
        raise HTTPException(422, {"code": "bid_correction_obsolete_text"})
    target = segments[-1]
    dates = TIMESTAMP.findall(target)
    if instant is None:
        if dates:
            raise HTTPException(422, {"code": "bid_correction_date_required"})
        return None
    if len(dates) != 1:
        raise HTTPException(422, {"code": "bid_correction_date_ambiguous"})
    # Domestic notices use Beijing time unless the cited text explicitly specifies UTC.
    offset = re.search(r"(?:UTC|GMT)\s*([+−-])(\d{1,2})(?::?(\d{2}))?\b", target, re.I)
    try:
        if offset:
            hours, minutes = int(offset[2]), int(offset[3] or 0)
            if hours > 23 or minutes > 59:
                raise ValueError("Invalid UTC offset")
            zone = timezone((1 if offset[1] == "+" else -1) * timedelta(hours=hours, minutes=minutes))
        else:
            utc = re.search(r"UTC|GMT|(?<=\d)Z\b", target, re.I)
            zone = UTC if utc else timezone(timedelta(hours=8))
        official = datetime(*map(int, dates[0]), tzinfo=zone)
    except ValueError as exc:
        raise HTTPException(422, "Invalid date or UTC offset in the source") from exc
    if official != instant:
        raise HTTPException(422, {"code": "bid_correction_date_mismatch"})
    return official.isoformat()


def verify_deadline_excerpt(signal, payload):
    # A short, valid quote can select the obsolete half of the cited source.
    span = next(s["text"] for s in signal["spans"] if str(s["id"]) == str(payload.evidence.span_id))
    raw = payload.raw_text
    for match in re.finditer(re.escape(raw), span):
        before = re.split(r"[。；;\n]", span[:match.start()])[-1]
        after = re.split(r"[。；;\n]", span[match.end():], maxsplit=1)[0]
        clause = before + raw + after
        if clause != raw and (REPLACEMENT.search(clause) or OLD_WORDING.search(clause)):
            corrected_deadline(clause, payload.at)


def correct(db, actor, oid, bid_id, payload):
    opp = business._opportunity(db, actor, oid, "reviewer")
    current, ver = record(db, actor, opp, bid_id)
    ev = payload.evidence.model_dump(mode="json")
    at = corrected_deadline(payload.raw_text, payload.at) if payload.kind in DATE_LABELS else None
    signature = digest(
        {
            "kind": payload.kind,
            "evidence": ev,
            "at": at,
            "text": payload.raw_text,
            "rows": sorted(str(r) for r in payload.affected_row_ids),
        }
    )
    if any(c["signature"] == signature for c in ver.data["corrections"]):
        return safe(db, actor, opp, records.output(current, ver))

    def change(opp, data):
        require_open(data)
        notice = business.validate_ref(db, actor, opp.space_id, payload.evidence)
        assert_package_link(db, actor, opp, notice, data["package_key"])
        if payload.raw_text not in payload.evidence.quote:
            raise HTTPException(422, "Correction text must occur in the cited source")
        if (
            payload.kind == "termination"
            and notice["notice_kind"] != "termination"
            and not any(x in payload.raw_text for x in ("终止", "废标", "撤销"))
        ):
            raise HTTPException(422, "Termination requires explicit evidence")
        if payload.kind in DATE_LABELS:
            verify_deadline_excerpt(notice, payload)
            if not any(label in payload.raw_text for label in DATE_LABELS[payload.kind]):
                raise HTTPException(422, "The date type must match the source wording")
        elif payload.at:
            raise HTTPException(422, "Only a date correction may contain a timestamp")
        selected = {str(id_) for id_ in payload.affected_row_ids}
        if selected - {r["id"] for r in data["rows"]} or (payload.kind == "requirements" and not selected):
            raise HTTPException(422, "Select affected requirements in this package")
        rows = []
        recipients = set()
        for row in data["rows"]:
            relevant = (row["id"] in selected if selected else True) and (
                payload.kind in {"termination", "requirements"} or row["deadline_kind"] == payload.kind
            )
            if row["id"] in selected and not relevant:
                raise HTTPException(422, "Requirement tracks another date type")
            if relevant:
                row.update(status="needs_review", approver_id=None, revision=row["revision"] + 1)
                rows.append(row["id"])
                recipients.update(v for v in (row["owner_id"], row["reviewer_id"]) if v)
        if payload.kind in DATE_LABELS:
            data["deadlines"][payload.kind] = {
                "raw_text": payload.raw_text,
                "at": at,
                "source_revision_id": str(payload.evidence.revision_id),
            }
        if payload.kind == "termination":
            data["terminated"] = True
        data["corrections"].append(
            {
                "kind": payload.kind,
                "signature": signature,
                "evidence": ev,
                "raw_text": payload.raw_text,
                "rows": rows,
                "actor_id": str(actor.user_id),
                "reason": payload.reason,
            }
        )
        data["reminders"].extend(
            {"actor_id": uid, "signature": signature, "kind": payload.kind} for uid in sorted(recipients)
        )
        invalidate(data)
        return data

    return mutate(db, actor, oid, bid_id, payload, change)


def decide(db, actor, oid, bid_id, payload):
    def change(opp, data):
        if payload.decision == "freeze":
            require_open(data)
            require_role(db, opp.space_id, actor, "editor")
            safe(db, actor, opp, {"data": data}, strict=True)
            gaps = [r["id"] for r in data["rows"] if r["status"] != "approved"]
            if not data["rows"] or (payload.purpose == "bid_response" and gaps):
                raise HTTPException(409, "Approve the pending response rows before freezing for submission")
            data["approvals"][payload.purpose] = {
                "status": "frozen",
                "revision": payload.expected_revision + 1,
                "actor_id": str(actor.user_id),
                "reason": payload.reason,
                "unresolved": gaps,
            }
        else:
            invalidate(data)
        data["disposition"] = {"decision": payload.decision, "reason": payload.reason}
        return data

    return mutate(db, actor, oid, bid_id, payload, change)


def frozen(db, actor, opportunity_id, bid_id, revision, purpose="bid_response", *, for_use=True):
    opp = business._opportunity(db, actor, opportunity_id)
    rec, version = record(db, actor, opp, bid_id, revision)
    current, latest = record(db, actor, opp, bid_id)
    approval = version.data["approvals"].get(purpose)
    live = latest.data["approvals"].get(purpose, {})
    if not approval or approval["revision"] != revision or approval["status"] != "frozen":
        raise HTTPException(409, "No signature for this exact version and purpose")
    current_signature = (
        not latest.data["terminated"] and live.get("revision") == revision and live.get("status") == "frozen"
    )
    if for_use and not current_signature:
        raise HTTPException(409, "A change has invalidated this frozen package; review the current rows")
    result = safe(db, actor, opp, records.output(rec, version), strict=True)
    return {
        **result,
        "purpose": purpose,
        "current_signature": current_signature,
        "content_digest": digest(result["data"]),
    }


def revisions(db, actor, oid, bid_id):
    opp = business._opportunity(db, actor, oid)
    rec, latest = record(db, actor, opp, bid_id)
    safe(db, actor, opp, records.output(rec, latest))
    result = []
    for i in range(rec.revision, 0, -1):
        _, version = record(db, actor, opp, bid_id, i)
        try:
            result.append(safe(db, actor, opp, records.output(rec, version)))
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409):
                raise
    return {"items": result}


def calendar(db, actor, oid):
    records_ = list_bids(db, actor, oid)["items"]
    return {
        "packages": [
            {
                "id": p["id"],
                "package_key": p["data"]["package_key"],
                "revision": p["revision"],
                "terminated": p["data"]["terminated"],
                "deadlines": p["data"]["deadlines"],
                "reminders": [r for r in p["data"]["reminders"] if r["actor_id"] == str(actor.user_id)],
            }
            for p in records_
        ]
    }
