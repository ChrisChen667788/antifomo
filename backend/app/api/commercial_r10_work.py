"""Commercial radar review, ownership and cross-role handoff."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, Field, model_serializer, model_validator

from app.api.commercial_r8_radar import Actor, DB
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_r10_work as work

router = APIRouter(prefix="/api/commercial/spaces/{sid}/radar-work", tags=["commercial-radar-work"])
Role = Literal["sales", "presales", "delivery", "service"]
Status = Literal["all", "new", "claimed", "handed_off", "accepted", "returned"]


class RadarAction(StrictModel):
    action: Literal["claim", "return", "handoff", "accept", "ack_change", "review", "annotate"]
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)
    role: Role | None = None
    recipient_id: UUID | None = None
    note: str = Field(default="", max_length=1000)
    track: str | None = Field(default=None, min_length=1, max_length=120)
    verdict: Literal["relevant", "irrelevant", "missed"] | None = None
    evidence_id: UUID | None = None
    span_id: UUID | None = None
    check: Literal["qualification", "scope", "clarification", "delivery_risk"] | None = None
    change_token: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def check_fields(self):
        if self.action == "handoff" and (not self.recipient_id or not self.role):
            raise ValueError("交接时请选择接手人和岗位")
        if self.recipient_id and self.action != "handoff":
            raise ValueError("接手人仅用于交接")
        if self.action == "review" and not (self.track and self.verdict and self.role):
            raise ValueError("赛道复核需要赛道、岗位和判断结果")
        if (self.track or self.verdict) and self.action != "review":
            raise ValueError("赛道与判定仅用于复核")
        if self.action in {"annotate", "return"} and not self.note:
            raise ValueError("请填写核查意见或退回原因")
        if self.check and self.action != "annotate":
            raise ValueError("核查类别仅用于岗位意见")
        if self.span_id and not self.evidence_id:
            raise ValueError("引文需要绑定原文修订")
        if self.action == "ack_change" and not self.change_token:
            raise ValueError("请携带刚查看的修订快照")
        return self


class RadarView(StrictModel):
    name: str = Field(min_length=1, max_length=80)
    scope: Literal["personal", "team"]
    role: Role
    status: Status = "all"
    idempotency_key: str = Field(min_length=1, max_length=120)
    expected_revision: int = Field(default=0, ge=0)
    columns: list[Literal["title", "lot", "status", "next_role", "owner", "revision", "source"]] | None = Field(default=None, min_length=1, max_length=7)
    sort: Literal["recent", "title", "status"] | None = None

    @model_validator(mode="after")
    def validate_columns(self):
        if self.columns is not None and ("title" not in self.columns or len(set(self.columns)) != len(self.columns)):
            raise ValueError("岗位视图必须保留项目名称，所选字段不能重复")
        return self

    @model_serializer(mode="wrap")
    def command_payload(self, serialize):
        data = serialize(self)
        # Keep existing idempotency receipts replayable after these optional fields were introduced.
        for key in ("columns", "sort"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


@router.get("/board")
def board(sid: UUID, db: DB, actor: Actor, view_id: UUID | None = None):
    return work.board(db, actor, sid, view_id)


@router.post("/views")
def save_view(sid: UUID, cmd: RadarView, db: DB, actor: Actor):
    return work.save_view(db, actor, sid, cmd)


@router.get("/opportunities/{opportunity_id}/sources")
def opportunity_sources(sid: UUID, opportunity_id: UUID, db: DB, actor: Actor,
                        lot: Annotated[str | None, Query(min_length=1, max_length=80)] = None):
    return work.opportunity_sources(db, actor, sid, opportunity_id, lot)


@router.get("/signals/{signal_id}")
def detail(sid: UUID, signal_id: UUID, db: DB, actor: Actor):
    return work.detail(db, actor, sid, signal_id)


@router.post("/signals/{signal_id}/actions")
def act(sid: UUID, signal_id: UUID, cmd: RadarAction, db: DB, actor: Actor):
    return work.act(db, actor, sid, signal_id, cmd)


class MatchCommand(StrictModel):
    action: Literal["reuse", "link", "verify"]
    account_id: UUID
    opportunity_id: UUID | None = None
    lot_id: str | None = Field(default=None, max_length=80)
    token: str = Field(pattern="^[0-9a-f]{64}$")
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)


@router.post("/signals/{signal_id}/match")
def match(sid: UUID, signal_id: UUID, cmd: MatchCommand, db: DB, actor: Actor):
    from app.services.commercial_claim_match import verify
    return verify(db, actor, sid, signal_id, cmd)


class DispatchCommand(StrictModel):
    action: Literal["dispatch", "accept", "return", "defer", "withdraw", "abandon", "reassign", "confirm_customer", "realign", "reclaim"]
    role: Literal["sales", "presales"]
    lot_id: str | None = Field(default=None, max_length=80)
    assignee_id: UUID | None = None
    due_at: AwareDatetime | None = None
    expected_revision: int = Field(ge=0)
    match_revision: int | None = Field(default=None, ge=1)
    owner_revision: int = Field(ge=0)
    note: str = Field(default="", max_length=1000)
    purpose: str = Field(default="", max_length=400)
    customer_todo: str = Field(default="", max_length=400)
    next_contact: str = Field(default="", max_length=400)
    hypothesis: str = Field(default="", max_length=400)
    deliverable: str = Field(default="", max_length=400)
    idempotency_key: str = Field(min_length=1, max_length=120)


@router.post("/signals/{signal_id}/assignments")
def dispatch(sid: UUID, signal_id: UUID, cmd: DispatchCommand, db: DB, actor: Actor):
    from app.services.commercial_claim_pair import dispatch
    return dispatch(db, actor, sid, signal_id, cmd)
