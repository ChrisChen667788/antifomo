from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import Field, model_validator
from sqlalchemy.orm import Session

from app.api.commercial_poc import pinned_poc
from app.db.session import get_db
from app.models.commercial_signal_evidence import SignalAttachmentRevision
from app.schemas.commercial_workspace import StrictModel
from app.schemas.commercial_delivery import Purpose
from app.services import commercial_work_record as records
from app.services.commercial_business import _opportunity, _owner
from app.services.commercial_identity import Principal, current_principal
from app.services.commercial_runtime import digest
from app.services.commercial_service_pack import (
    DOCUMENT_TITLES,
    DocumentKind,
    deliverable_sections,
    render_markdown,
    render_word,
    sections,
)
from app.services.commercial_pdf_preview import PreviewUnavailable, render_pdf
from app.services.commercial_signal_evidence import attachment_source, file_visible, url_in_scope

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/service-packs", tags=["commercial-service-handover"]
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Text = Annotated[str, Field(min_length=1, max_length=1500, pattern=r"\S")]


class Issue(StrictModel):
    source_item_id: UUID | None = None
    title: Text
    owner_id: UUID


class FileRef(StrictModel):
    id: UUID
    title: Text


class Pack(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120)
    delivery_id: UUID
    delivery_revision: int = Field(ge=1)
    purpose: Purpose
    poc_id: UUID | None = None
    poc_revision: int | None = Field(default=None, ge=1)
    rollback: str = Field(default="", max_length=2500)
    open_issues: list[Issue] = Field(default_factory=list, max_length=60)
    attachments: list[FileRef] = Field(default_factory=list, max_length=40)

    @model_validator(mode="after")
    def scope(self):
        if bool(self.poc_id) != bool(self.poc_revision):
            raise ValueError("Select an exact approved POC revision")
        if self.purpose == "customer" and (self.open_issues or self.attachments or self.rollback.strip()):
            raise ValueError("Customer exports use only the approved delivery and POC revisions")
        if self.purpose != "customer" and not self.rollback.strip():
            raise ValueError("Record an operational rollback procedure")
        if len({f.id for f in self.attachments}) != len(self.attachments):
            raise ValueError("Duplicate attachment")
        return self


class Claim(StrictModel):
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)
    issue_index: int = Field(ge=0)


def source_data(db, actor, opp, values):
    from app.services.commercial_delivery import FrozenSourceAccessChanged, frozen_delivery

    delivery = frozen_delivery(
        db, actor, opp.id, UUID(values["delivery_id"]), values["delivery_revision"], values["purpose"]
    )
    delivery = {key: value for key, value in delivery.items() if key != "current"}
    poc = (
        pinned_poc(db, actor, opp, UUID(values["poc_id"]), values["poc_revision"], values["purpose"])
        if values.get("poc_id")
        else None
    )
    attachments = []
    for ref in values["attachments"]:
        row = db.get(SignalAttachmentRevision, UUID(ref["id"]))
        if not row or row.signal_id != opp.signal_id:
            raise HTTPException(404, "Attachment does not belong to this opportunity source")
        source = attachment_source(db, actor, row.signal_id)
        if not file_visible(row, source, actor, db) or not url_in_scope(row.details["url"], source.config):
            raise FrozenSourceAccessChanged("Attachment permission changed")
        attachments.append(
            {**ref, "filename": row.details["filename"], "sha256": row.sha256, "version": row.version}
        )
    basis_hash = digest({"delivery": delivery, "poc": poc, "attachments": attachments})
    if values.get("basis_hash") and values["basis_hash"] != basis_hash:
        raise HTTPException(409, "The frozen references are no longer fully readable")
    return {
        **({"render_version": values["render_version"]} if "render_version" in values else {}),
        "basis_hash": basis_hash,
        "delivery": delivery,
        "poc": poc,
        "attachments": attachments,
        "purpose": values["purpose"],
        "rollback": values["rollback"] or (poc["rollback"] if poc else "客户可见的冻结版本未收录回退步骤。"),
        "open_issues": values["open_issues"],
    }


def safe_item(db, actor, opp, item):
    snapshot = source_data(db, actor, opp, item["data"])
    return {**item, "title": snapshot["delivery"]["title"], "content_digest": digest(snapshot)}


@router.get("")
def listing(oid: UUID, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    items = []
    for item in records.documents(db, actor, opp.space_id, "service_pack", oid):
        try:
            items.append(safe_item(db, actor, opp, item))
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409, 410):
                raise
    return {"items": items}


@router.post("")
def create(oid: UUID, payload: Pack, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "editor")
    data = payload.model_dump(mode="json", exclude={"idempotency_key"})
    data["render_version"] = 2
    for issue in payload.open_issues:
        _owner(db, actor, opp.space_id, issue.owner_id)
    baseline = source_data(db, actor, opp, data)
    data["basis_hash"] = baseline["basis_hash"]
    if payload.purpose != "customer":
        inherited = baseline["delivery"]["open_issues"]
        inherited_ids = {i["item_id"] for i in inherited}
        for issue in data["open_issues"]:
            if issue.get("source_item_id") and issue["source_item_id"] not in inherited_ids:
                raise HTTPException(422, "Handover issue does not belong to this frozen scope")
        for pending in inherited:
            if not any(i.get("source_item_id") == pending["item_id"] for i in data["open_issues"]):
                data["open_issues"].append(
                    {
                        "title": pending["title"],
                        "source_item_id": pending["item_id"],
                        "owner_id": pending["owner_id"],
                    }
                )
    item = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind="service_pack",
        role="editor",
        object_key=records.new_object_key(oid, actor, payload.idempotency_key),
        command=payload,
        expected=0,
        create_data=lambda _id, _old: data,
    )
    return safe_item(db, actor, opp, item)


@router.post("/{pack_id}/claim")
def claim(oid: UUID, pack_id: UUID, payload: Claim, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    record, current = records.lookup(db, actor, opp.space_id, "service_pack", pack_id, oid)
    source_data(db, actor, opp, current.data)

    def accept(_id, value):
        issues = [dict(i) for i in value["open_issues"]]
        if payload.issue_index >= len(issues):
            raise HTTPException(404, "No such handover issue")
        issue = issues[payload.issue_index]
        if issue["owner_id"] != str(actor.user_id):
            raise HTTPException(403, "Only the designated service owner may accept this issue")
        if issue.get("claimed_by"):
            raise HTTPException(409, "This issue has already been accepted")
        issue["claimed_by"] = str(actor.user_id)
        return {**value, "open_issues": issues}

    item = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=record.kind,
        object_key=record.object_key,
        command=payload,
        expected=payload.expected_revision,
        create_data=accept,
    )
    return safe_item(db, actor, opp, item)


@router.get("/{pack_id}/export")
def export(
    oid: UUID,
    pack_id: UUID,
    revision: Annotated[int, Query(ge=1)],
    format: Literal["markdown", "docx", "pdf"],
    db: DB,
    actor: Actor,
    document: DocumentKind = "full",
):
    from app.services.commercial_delivery import FrozenSourceAccessChanged

    opp = _opportunity(db, actor, oid)
    _, state = records.lookup(db, actor, opp.space_id, "service_pack", pack_id, oid, revision)
    try:
        snapshot = source_data(db, actor, opp, state.data)
    except HTTPException as exc:
        if isinstance(exc, FrozenSourceAccessChanged) or (
            exc.status_code == 403 and exc.detail == {"code": "source_attachments_not_authorized"}
        ):
            raise HTTPException(403, {"code": "commercial_service_pack_source_revoked"}) from exc
        raise
    snapshot_digest = digest(snapshot)
    title = DOCUMENT_TITLES[document] + " · " + snapshot["delivery"]["title"]
    if document == "full":
        blocks, checksum, prefix = sections(snapshot), snapshot_digest, "handover"
    else:
        blocks = deliverable_sections(document, snapshot, state.data, snapshot_digest)
        checksum = digest({"document": document, "revision": revision, "title": title, "sections": blocks})
        prefix = document
    if format in ("pdf", "docx"):
        body = render_word(title, revision, checksum, blocks)
        mime, ext = "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"
        if format == "pdf":
            try:
                body = render_pdf(body)
            except PreviewUnavailable as exc:
                raise HTTPException(
                    503, {"code": "commercial_pdf_unavailable", "reason": str(exc)},
                    headers={"Retry-After": "3"} if str(exc) == "preview_busy" else None,
                ) from exc
            mime, ext = "application/pdf", "pdf"
    else:
        body = render_markdown(title, revision, checksum, blocks)
        mime, ext = "text/markdown; charset=utf-8", "md"
    return Response(
        body,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="{prefix}-{pack_id}-r{revision}.{ext}"',
            "X-Content-Digest": checksum,
            "X-Snapshot-Digest": snapshot_digest,
            "Cache-Control": "no-store",
        },
    )


class PreviewJob(StrictModel):
    request_id: UUID
    revision: int = Field(ge=1)
    document: DocumentKind = "full"


@router.post("/{pack_id}/pdf-jobs", status_code=202)
def enqueue_pdf(oid: UUID, pack_id: UUID, payload: PreviewJob, db: DB, actor: Actor, response: Response):
    from app.services.commercial_pdf_queue import submit
    response.headers["Cache-Control"] = "private, no-store"
    return submit(db, actor, oid, pack_id, payload)


@router.get("/{pack_id}/pdf-jobs/{tid}")
def job_status(oid: UUID, pack_id: UUID, tid: UUID, db: DB, actor: Actor, response: Response):
    from app.services.commercial_pdf_queue import inspect_ticket
    response.headers["Cache-Control"] = "private, no-store"
    return inspect_ticket(db, actor, oid, pack_id, tid)


@router.post("/{pack_id}/pdf-jobs/{tid}/cancel")
def cancel_pdf(oid: UUID, pack_id: UUID, tid: UUID, db: DB, actor: Actor, response: Response):
    from app.services.commercial_pdf_queue import inspect_ticket
    response.headers["Cache-Control"] = "private, no-store"
    return inspect_ticket(db, actor, oid, pack_id, tid, "cancel")


@router.get("/{pack_id}/pdf-jobs/{tid}/file")
def get_pdf(oid: UUID, pack_id: UUID, tid: UUID, db: DB, actor: Actor):
    from app.services.commercial_pdf_queue import inspect_ticket
    return inspect_ticket(db, actor, oid, pack_id, tid, "file")
