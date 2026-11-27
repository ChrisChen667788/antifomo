"""Revision-pinned answers and claims. Every read reauthorizes its current source chain."""

from datetime import UTC, datetime
from uuid import UUID
import re

from fastapi import HTTPException
from sqlalchemy import select
from app.models.commercial_intelligence import IntelligenceSignalRevision
from app.services import commercial_intelligence as intelligence
from app.models.commercial_migration import MigrationItem, MigrationManifest
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.schemas.commercial_business import EvidenceRef
from app.services import commercial_business as business
from app.services import commercial_migration as migration
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role

ANSWER = "knowledge_answer"
CLAIM = "capability_claim"


def check_context(db, actor, space_id, opportunity_id):
    require_role(db, space_id, actor)
    if opportunity_id and business._opportunity(db, actor, opportunity_id).space_id != space_id:
        raise HTTPException(403, "Project outside knowledge space")


def authorize_sources(db, actor, space_id, refs, *, allow_historical=False):
    fresh = True
    for ref in refs:
        if "migration_item_id" in ref:
            item = db.get(MigrationItem, UUID(ref["migration_item_id"]))
            manifest = db.get(MigrationManifest, item.manifest_id) if item else None
            if not manifest or manifest.space_id != space_id:
                raise HTTPException(404, "Source missing from this space")
            migration.read_item(db, actor, item.id)
        else:
            reference = EvidenceRef.model_validate(ref)
            current = intelligence.get_signal(db, actor, reference.signal_id)
            if str(space_id) != current["space_id"]:
                raise HTTPException(403, "Source outside this space")
            if current["revision_id"] != str(reference.revision_id):
                if not allow_historical:
                    raise HTTPException(409, "Recheck the current notice before approving this source")
                if not db.scalar(
                    select(IntelligenceSignalRevision.id).where(
                        IntelligenceSignalRevision.signal_id == reference.signal_id,
                        IntelligenceSignalRevision.revision_id == reference.revision_id,
                    )
                ):
                    raise HTTPException(404, "Historical source revision not found")
                spans = intelligence.get_evidence(db, actor, reference.revision_id)["spans"]
                fresh = False
            else:
                spans = current["spans"]
            if not any(span["id"] == str(reference.span_id) and reference.quote in span["text"] for span in spans):
                raise HTTPException(422, "Reference quote does not match the pinned source span")
    return fresh


def check_data(db, actor, space_id, project, data):
    if data["usage_scope"] == "owner" and data["owner_id"] != str(actor.user_id):
        raise HTTPException(403, "Private knowledge")
    if data["usage_scope"] == "project" and data.get("project_id") != str(project):
        raise HTTPException(403, "Project scope mismatch")
    return authorize_sources(db, actor, space_id, data["sources"], allow_historical=True)


def status(data):
    now = datetime.now(UTC)
    if data["approval"] == "revoked":
        return "revoked"
    if datetime.fromisoformat(data["expires_at"]) <= now:
        return "expired"
    if data.get("effective_at") and datetime.fromisoformat(data["effective_at"]) > now:
        return "scheduled"
    return data["approval"]


def get_record(db, space_id, entry_id):
    row = db.get(WorkRecord, entry_id, populate_existing=True)
    if not row or row.space_id != space_id or row.kind not in (ANSWER, CLAIM):
        raise HTTPException(404, "Knowledge entry not found")
    return row


def pinned(db, actor, space_id, entry_id, revision, *, opportunity_id=None, for_use=True):
    """Check the requested version AND current privacy/revocation before a citation or export."""
    check_context(db, actor, space_id, opportunity_id)
    record = get_record(db, space_id, entry_id)
    _, current = records.lookup(db, actor, space_id, record.kind, entry_id)
    if current.data["approval"] == "revoked":
        raise HTTPException(403, "Knowledge withdrawn")
    current_fresh = check_data(db, actor, space_id, opportunity_id, current.data)
    _, row = (
        records.lookup(db, actor, space_id, record.kind, entry_id, version=revision)
        if revision != record.revision
        else (record, current)
    )
    row_fresh = current_fresh if row is current else check_data(db, actor, space_id, opportunity_id, row.data)
    state = status(row.data)
    if state in {"approved", "draft"} and not row_fresh:
        state = "source_changed"
    if state == "revoked":
        raise HTTPException(403, "Knowledge withdrawn")
    usable = state == "approved" and current.data["approval"] != "rejected"
    if for_use and not usable:
        raise HTTPException(409, "Knowledge requires review before use")
    return {**records.output(record, row), "usable": usable, "review_state": state}


def content(db, actor, kind, command):
    data = command.model_dump(
        mode="json", exclude={"space_id", "opportunity_id", "expected_revision", "idempotency_key"}
    )
    if kind == ANSWER and not data["sources"]:
        raise HTTPException(422, "An answer requires a source")
    if kind == CLAIM:
        if not data["subject_type"] or not data["subject_name"] or not data["claim_type"]:
            raise HTTPException(422, "Attach the claim to a named candidate, partner or provider")
        if data["claim_type"] in {"unknown", "candidate"}:
            if not data["verification_step"]:
                raise HTTPException(422, "Record the next verification step")
        else:
            if not data["sources"]:
                raise HTTPException(422, "A factual claim requires source evidence")
            required = {"tested": "measurement", "customer_confirmed": "customer_confirmation"}.get(
                data["claim_type"]
            )
            if required and data["evidence_type"] != required:
                raise HTTPException(422, "Evidence type does not support this claim")
    owner = command.owner_id or actor.user_id
    business._owner(db, actor, command.space_id, owner)
    if data["usage_scope"] == "owner" and owner != actor.user_id:
        raise HTTPException(422, "A private entry must be maintained by its owner")
    authorize_sources(db, actor, command.space_id, data["sources"])
    return {
        **data,
        "owner_id": str(owner),
        "author_id": str(actor.user_id),
        "approval": "draft",
        "project_id": str(command.opportunity_id) if data["usage_scope"] == "project" else None,
    }


def edit(db, actor, command, *, kind=None, entry_id=None):
    check_context(db, actor, command.space_id, command.opportunity_id)
    require_role(db, command.space_id, actor, "editor")
    record = get_record(db, command.space_id, entry_id) if entry_id else None
    if record:
        old = pinned(
            db,
            actor,
            command.space_id,
            entry_id,
            record.revision,
            opportunity_id=command.opportunity_id,
            for_use=False,
        )
        if old["data"]["owner_id"] != str(actor.user_id):
            require_role(db, command.space_id, actor, "owner")
        kind = record.kind
    data = content(db, actor, kind, command)
    key = record.object_key if record else records.new_object_key(command.space_id, actor, command.idempotency_key)
    result = records.write(
        db,
        actor,
        space_id=command.space_id,
        opportunity_id=None,
        kind=kind,
        object_key=key,
        command=command,
        expected=command.expected_revision,
        role="editor",
        create_data=lambda *_: data,
    )
    return pinned(
        db,
        actor,
        command.space_id,
        UUID(result["id"]),
        result["revision"],
        opportunity_id=command.opportunity_id,
        for_use=False,
    )


def review(db, actor, eid, command):
    check_context(db, actor, command.space_id, command.opportunity_id)
    require_role(db, command.space_id, actor, "reviewer")
    record = get_record(db, command.space_id, eid)
    _, latest = records.lookup(db, actor, record.space_id, record.kind, eid)
    # Source permission is required even to replay an old review result.
    current_source = check_data(db, actor, command.space_id, command.opportunity_id, latest.data)
    if not current_source and command.decision == "approve":
        raise HTTPException(409, "Updated source requires a new reviewed revision")
    if latest.data["approval"] == "revoked" and command.decision != "revoke":
        raise HTTPException(403, "Withdrawn entry")
    if command.decision == "revoke":
        if latest.data["owner_id"] != str(actor.user_id):
            require_role(db, record.space_id, actor, "owner")
    elif latest.data["author_id"] == str(actor.user_id):
        raise HTTPException(403, "Assign a different reviewer")

    def decide(_record_id, data):
        if command.decision != "revoke" and data["approval"] != "draft":
            raise HTTPException(409, "Only draft revisions can be reviewed")
        if command.decision == "approve" and status(data) == "expired":
            raise HTTPException(409, "Extend the validity with fresh evidence first")
        return {
            **data,
            "approval": {"approve": "approved", "reject": "rejected", "revoke": "revoked"}[command.decision],
            "reviewer_id": str(actor.user_id),
            "review_reason": command.reason,
        }

    saved = records.write(
        db,
        actor,
        space_id=record.space_id,
        opportunity_id=None,
        kind=record.kind,
        object_key=record.object_key,
        command=command,
        expected=command.expected_revision,
        create_data=decide,
    )
    if command.decision == "revoke":
        return {"id": str(eid), "revision": saved["revision"], "review_state": "revoked", "usable": False}
    return pinned(
        db, actor, record.space_id, eid, saved["revision"], opportunity_id=command.opportunity_id, for_use=False
    )


def terms(text):
    tokens = set(re.findall(r"[a-z0-9]+", text.casefold()))
    for word in re.findall(r"[\u3400-\u9fff]+", text):
        tokens.update(word[i : i + 2] for i in range(len(word) - 1))
    return tokens


def relevance(q, data):
    fields = [
        str(data.get(field, "")).casefold()
        for field in (
            "title",
            "body",
            "scenario",
            "product_version",
            "subject_name",
            "limitations",
            "verification_step",
            "partner_responsibility",
        )
    ]
    if not q:
        return 1.0
    if any(q in field for field in fields):
        return 3.0 if q in fields[0] else 2.0
    query_terms = terms(q)
    common = query_terms & terms(" ".join(fields))
    # Conservative lexical fallback, especially for short Chinese questions. No match returns an empty page.
    coverage = len(common) / max(len(query_terms), 1)
    return coverage if len(common) >= 2 and coverage >= 0.5 else 0.0


def search(db, actor, space_id, *, kind=None, opportunity_id=None, q="", offset=0, limit=30, queue=False):
    check_context(db, actor, space_id, opportunity_id)
    stmt = (
        select(WorkRecord)
        .where(WorkRecord.space_id == space_id, WorkRecord.kind.in_((kind,) if kind else (ANSWER, CLAIM)))
        .order_by(WorkRecord.id)
    )
    matches = []
    term = q.casefold().strip()
    for record in db.scalars(stmt):
        try:
            item = pinned(
                db, actor, space_id, record.id, record.revision, opportunity_id=opportunity_id, for_use=False
            )
        except HTTPException as exc:
            if exc.status_code in (403, 404, 409):
                continue
            raise
        if queue and item["review_state"] not in {"draft", "rejected", "expired", "source_changed"}:
            continue
        score = relevance(term, item["data"])
        if score:
            matches.append((score, item))
    matches.sort(key=lambda match: -match[0])
    return {
        "items": [item for _, item in matches[offset : offset + limit]],
        "total": len(matches),
        "offset": offset,
        "limit": limit,
    }


def history(db, actor, space_id, eid, project):
    check_context(db, actor, space_id, project)
    record = get_record(db, space_id, eid)
    pinned(db, actor, space_id, eid, record.revision, opportunity_id=project, for_use=False)
    items = []
    for version in db.scalars(
        select(WorkRecordRevision.revision)
        .where(WorkRecordRevision.record_id == eid)
        .order_by(WorkRecordRevision.revision.desc())
    ):
        try:
            items.append(pinned(db, actor, space_id, eid, version, opportunity_id=project, for_use=False))
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409):
                raise
    return {"items": items}
