"""Clause-level tender response editing, bound to an existing commercial bid."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import AwareDatetime, Field, model_validator

from app.api.commercial_r8_radar import DB, Actor
from app.schemas.commercial_business import EvidenceRef
from app.schemas.commercial_skill_use import Pin
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_bid_clarifications as clarifications
from app.services import commercial_bid_meeting as meeting
from app.services import commercial_r12_bid as book
from app.services import commercial_response_collaboration as collaboration
from app.services import commercial_response_sheet as partner_sheet

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/response-book/{bid_id}",
    tags=["commercial-response-book"],
)
Text = Annotated[str, Field(min_length=1, max_length=2000)]
Label = Annotated[str, Field(min_length=1, max_length=160)]
IDs = Annotated[list[UUID], Field(min_length=1, max_length=300)]


class Command(StrictModel):
    expected_revision: int = Field(ge=0)
    bid_revision: int = Field(ge=1)
    idempotency_key: Label


class Clause(Command):
    action: Literal["split", "rebase"]
    row_id: UUID
    target: UUID | None = None
    source_key: str = Field(min_length=1, max_length=80)
    quote: Text
    check: Label
    obligation: Literal["required", "optional"]

    @model_validator(mode="after")
    def target_if_rebasing(self):
        if bool(self.target) != (self.action == "rebase"):
            raise ValueError("重新定位时须选择原子项")
        return self


class Retire(Command):
    action: Literal["retire"]
    target: UUID
    source_key: Label
    quote: Text
    removed_term: str = Field(min_length=2, max_length=160)


class Assess(Command):
    skill_ref: Pin | None = None
    action: Literal["assess", "remedy"]
    target: UUID
    result: Literal["full", "partial", "gap"]
    note: Text
    use_row_proof: bool = False
    entry_id: UUID | None = None
    entry_revision: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def proof_pair(self):
        if bool(self.entry_id) != bool(self.entry_revision) or (
            self.entry_id and self.use_row_proof
        ):
            raise ValueError("请选择一个有效的版本化证明")
        return self


class Assign(Command):
    action: Literal["assign", "assign_gap"]
    target: UUID
    owner_id: UUID
    due_at: AwareDatetime
    reason: Text


class Review(Command):
    action: Literal["review"]
    target: UUID
    decision: Literal["accept", "return"]
    reason: Text


class BatchReview(Command):
    action: Literal["review_many"]
    targets: IDs
    decision: Literal["accept", "return"]
    reason: Text


class Ask(Command):
    action: Literal["ask"]
    target: UUID
    question: Text


class Reply(Command):
    action: Literal["reply"]
    target: UUID
    source_key: Label | None = None
    evidence: EvidenceRef | None = None
    quote: Text

    @model_validator(mode="after")
    def select_one_basis(self):
        if bool(self.source_key) == bool(self.evidence):
            raise ValueError("选择已归并答复或显式关联一处采购原文")
        return self


class Paragraph(Command):
    action: Literal["paragraph"]
    target: UUID | None = None
    heading: Label
    wording: Text
    criteria: IDs


class Order(Command):
    action: Literal["order"]
    sections: IDs


class Remove(Command):
    action: Literal["remove_paragraph"]
    target: UUID


class Effort(StrictModel):
    row_id: UUID
    minutes: int = Field(strict=True, ge=1, le=480)


class Scenario(Command):
    action: Literal["simulate_bid"]
    budget: int = Field(strict=True, ge=1, le=2880)
    reserve: int = Field(strict=True, ge=0, le=2880)
    effort: list[Effort] = Field(default_factory=list, max_length=300)


class ReviseSection(Command):
    action: Literal["revise_section"]
    target: UUID
    wording: Text
    reason: Text


class ReviewSection(Command):
    action: Literal["review_section"]
    target: UUID
    decision: Literal["accept", "return"]
    reason: Text


class Sign(Command):
    action: Literal["sign"]
    expected_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Restart(Command):
    action: Literal["restart"]
    confirmation: Literal["封存旧稿并重新建稿"]
    reason: Text


class Recall(Command):
    action: Literal["recall"]
    reason: Text


Action = Annotated[
    Clause
    | Retire
    | Assess
    | Assign
    | Review
    | BatchReview
    | Ask
    | Reply
    | Paragraph
    | Order
    | Remove
    | Scenario
    | ReviseSection
    | ReviewSection
    | Sign
    | Recall
    | Restart,
    Field(discriminator="action"),
]


@router.get("")
def read(
    oid: UUID, bid_id: UUID, db: DB, actor: Actor, recovery: bool = False,
    brief: Literal["timing", "handoff", "strategy", "compete"] | None = None,
    receipt_id: UUID | None = None, criterion_id: UUID | None = None,
):
    if (brief and recovery) or (brief == "handoff") != (receipt_id is not None):
        raise HTTPException(422, "请指定一种核对方式，仅交接核对需要签发回执。")
    if (brief == "compete") != (criterion_id is not None):
        raise HTTPException(422, "仅竞品核对需要指定本包验收子项。")
    if brief == "strategy":
        from app.services.commercial_bid_strategy import read as strategy
        return strategy(db, actor, oid, bid_id)
    if brief == "compete":
        from app.services.commercial_bid_compete import candidates
        return candidates(db, actor, oid, bid_id, criterion_id)
    if brief == "timing":
        return meeting.timing(db, actor, oid, bid_id)
    if brief == "handoff":
        return meeting.handoff(db, actor, oid, bid_id, receipt_id)
    if recovery:
        return book.recovery(db, actor, oid, bid_id)
    return book.read(db, actor, oid, bid_id)


@router.post("")
def act(oid: UUID, bid_id: UUID, command: Action, db: DB, actor: Actor):
    if command.action == "simulate_bid":
        from app.services.commercial_bid_strategy import read as strategy
        return strategy(db, actor, oid, bid_id, command)
    try:
        return book.act(db, actor, oid, bid_id, command)
    except HTTPException as exc:
        if (
            exc.status_code == 409
            and isinstance(exc.detail, str)
            and exc.detail
            in {
                "The record changed. Reload before editing.",
                "Concurrent revision",
                "Concurrent save. Reload and retry.",
            }
        ):
            raise HTTPException(
                409,
                {
                    "code": "bid_revision_changed",
                    "current_revision": book.current_revision(db, actor, oid, bid_id),
                    "field": "expected_revision",
                    "message": "标包或响应稿已有更新，请核对最新版本后重新提交。",
                },
            ) from exc
        raise


@router.get("/download")
def download(oid: UUID, bid_id: UUID, receipt_id: UUID, db: DB, actor: Actor):
    content, sha = book.download(db, actor, oid, bid_id, receipt_id)
    return Response(
        content,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="bid-response-{receipt_id}.md"',
            "Cache-Control": "no-store",
            "X-Content-SHA256": sha,
        },
    )


@router.get("/verify/{receipt_id}")
def verify(oid: UUID, bid_id: UUID, receipt_id: UUID, db: DB, actor: Actor):
    return book.verify(db, actor, oid, bid_id, receipt_id)


@router.get("/clarifications")
def clarification_list(
    oid: UUID,
    bid_id: UUID,
    db: DB,
    actor: Actor,
    summary: bool = False,
    query: str = Query("", max_length=120),
    after: str | None = Query(None, max_length=160),
    limit: int = Query(20, ge=1, le=25),
):
    return clarifications.lookup(
        db, actor, oid, bid_id, query=query.strip(), after=after, limit=limit, summary=summary
    )


@router.get("/clarifications/{edition_id}")
def clarification_preview(
    oid: UUID, bid_id: UUID, edition_id: UUID, db: DB, actor: Actor
):
    return clarifications.lookup(db, actor, oid, bid_id, edition_id=edition_id)


class Edition(StrictModel):
    receipt_id: UUID
    document: Literal["bid_summary", "bid_technical", "bid_sources"]
    revision: int = Field(ge=1)


class Conversion(Edition):
    request_id: UUID


class Prepare(Conversion):
    action: Literal["prepare"]
    template_revision: int = Field(ge=1)
    idempotency_key: Label


Checksum = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class Publish(Edition):
    action: Literal["approve"]
    template_revision: int = Field(ge=1)
    idempotency_key: Label
    manifest_sha256: Checksum
    docx_sha256: Checksum
    pdf_sha256: Checksum


@router.post("/formats/jobs", status_code=202)
def queue_format(oid: UUID, bid_id: UUID, payload: Conversion, db: DB, actor: Actor):
    from app.services import commercial_bid_publication as pub
    pub.prepare(db, actor, oid, bid_id, payload.document, payload.revision, payload.receipt_id)
    return pub.queue.submit(db, actor, oid, bid_id, payload)


@router.get("/formats/jobs/{tid}")
def poll_format(oid: UUID, bid_id: UUID, tid: UUID, db: DB, actor: Actor):
    from app.services import commercial_pdf_queue
    return commercial_pdf_queue.inspect_ticket(db, actor, oid, bid_id, tid, bid=True)


@router.post("/formats/jobs/{tid}/cancel")
def cancel_format(oid: UUID, bid_id: UUID, tid: UUID, db: DB, actor: Actor):
    from app.services import commercial_pdf_queue
    return commercial_pdf_queue.inspect_ticket(db, actor, oid, bid_id, tid, "cancel", bid=True)


@router.post("/formats/inspect")
def inspect_format(oid: UUID, bid_id: UUID, payload: Edition, db: DB, actor: Actor):
    from app.services import commercial_bid_publication
    return commercial_bid_publication.status(db, actor, oid, bid_id, payload)


@router.post("/formats")
def freeze_format(oid: UUID, bid_id: UUID, payload: Annotated[Prepare | Publish, Field(discriminator="action")],
                  db: DB, actor: Actor):
    from app.services import commercial_bid_publication
    return commercial_bid_publication.commit(db, actor, oid, bid_id, payload)


@router.post("/formats/{purpose}/{extension}")
def read_format(oid: UUID, bid_id: UUID, purpose: Literal["proof","issued"], extension: Literal["pdf","docx","zip"],
                payload: Edition, db: DB, actor: Actor):
    from app.services import commercial_bid_publication
    return commercial_bid_publication.file(db, actor, oid, bid_id, payload, extension, purpose == "proof")


class ReferenceOptions(StrictModel):
    expected_revision: int = Field(strict=True, ge=0)
    targets: IDs


class Binding(StrictModel):
    epoch: int = Field(strict=True, ge=1)
    reference_ids: list[Annotated[str, Field(pattern="^[a-f0-9]{64}$")]] = Field(
        min_length=1, max_length=5000
    )


class BoundReview(Review, Binding):
    decision: Literal["accept"]


class BoundBatch(BatchReview, Binding):
    decision: Literal["accept"]


@router.post("/reference-options")
def reference_options(oid: UUID, bid_id: UUID, cmd: ReferenceOptions, db: DB, actor: Actor, response: Response):
    from app.services.commercial_reference_control import options
    response.headers["Cache-Control"] = "private, no-store"
    return options(db, actor, oid, bid_id, cmd.targets, cmd.expected_revision)


@router.post("/bound-review")
def bound_review(
    oid: UUID, bid_id: UUID, db: DB, actor: Actor, response: Response,
    command: Annotated[BoundReview | BoundBatch, Field(discriminator="action")],
):
    response.headers["Cache-Control"] = "private, no-store"
    return act(oid, bid_id, command, db, actor)


@router.get("/collaboration")
def response_collaboration(oid: UUID, bid_id: UUID, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return collaboration.read(db, actor, oid, bid_id)


@router.post("/collaboration")
def response_edit(oid: UUID, bid_id: UUID, command: collaboration.Action, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return collaboration.write(db, actor, oid, bid_id, command)


@router.post("/collaboration/package")
def response_files(oid: UUID, bid_id: UUID, command: collaboration.Dispatch, db: DB, actor: Actor):
    return collaboration.delivery.download(db, actor, oid, bid_id, command)

@router.post("/collaboration/sheet")
def response_sheet(oid: UUID, bid_id: UUID, command: partner_sheet.Request, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return partner_sheet.handle(collaboration.read(db, actor, oid, bid_id), command)
