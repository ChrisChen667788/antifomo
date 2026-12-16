"""Typed, independently authorised feedback on project work."""

from datetime import date
from typing import Annotated, Literal
from unicodedata import normalize
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field

from app.schemas.commercial_workspace import StrictModel
from app.services import (
    commercial_r7_sales as sales,
    commercial_r11_delivery as lots,
    commercial_r12_bid as books,
    commercial_service_cases as tickets,
    commercial_work_record as records,
)
from app.services.commercial_runtime import digest
from app.services.commercial_identity import Principal
from app.services.commercial_business import _opportunity

Text = Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]


class Event(StrictModel):
    source_kind: Literal[
        "competitor_objection", "r12_bid_book", "r11_acceptance_lot", "service_case"
    ]
    event_id: UUID
    event_rev: int = Field(ge=1)
    issue_key: str = Field(min_length=1, max_length=160, pattern=r"\S")
    cause: Literal["process", "data", "config", "training", "product", "custom"]
    reason: Text
    blocked_at: Text
    conditions: Text
    input: Text
    expected: Text
    actual: Text
    workaround: Text
    cost_minutes: int | None = Field(default=None, ge=0, le=100000)
    counterexample: Text
    hypothesis: Text
    owner_id: UUID
    due_on: date
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")
    expected_revision: int = Field(default=0, ge=0)


def norm(value):
    return " ".join(normalize("NFKC", value).casefold().split())


def grouping(d):
    return digest(
        [
            "feedback",
            d["cause"],
            norm(d["issue_key"]),
            norm(d["conditions"]),
            d.get("separate_id"),
        ]
    )


def source(db, actor, opp, data):
    kind = data["source_kind"]
    eid = UUID(data["event_id"])
    if kind == books.KIND:
        book = books.read(db, actor, opp.id, eid)
        if book["revision"] != data["event_rev"] or not book["criteria"]:
            raise HTTPException(409, "请核实标包最新审查版本")
        labels = [c["check"] for c in book["criteria"]]
        return "标包 " + book["package_key"] + " · " + "；".join(labels)[:260]
    head, rev = records.lookup(db, actor, opp.space_id, kind, eid, opp.id)
    if head.revision != data["event_rev"]:
        raise HTTPException(409, "请核实事件最新修订")
    item = records.output(head, rev)
    if kind == sales.OBJECTION:
        value = sales.objection_view(db, actor, opp, item)["data"]
        if value["state"] == "needs_review":
            raise HTTPException(403, "原依据需核实")
        return value["unresolved"][:260]
    if kind == lots.KIND:
        lot = lots.readable(db, actor, opp, item)
        if not any(not s["meets"] for s in lot["data"]["samples"]):
            raise HTTPException(422, "请核对返工记录")
        return lot["scope_title"] + " · " + lot["data"]["title"]
    if kind == tickets.KIND:
        return tickets.get(db, actor, opp.id, eid)["data"]["title"]
    raise HTTPException(404, "来源不可读")


def visible(db, actor, opp, data):
    try:
        return source(db, actor, opp, data)
    except HTTPException as exc:
        if exc.status_code in (403, 404, 409, 410, 422):
            raise HTTPException(403, "请核对事件和证据范围")
        raise


def save(db, actor, opp, cmd):
    data = cmd.model_dump(mode="json", exclude={"expected_revision", "idempotency_key"})
    source(db, actor, opp, data)
    owner = Principal(cmd.owner_id)
    source(db, owner, _opportunity(db, owner, opp.id), data)
    kind = "project_citation"
    key = digest(
        [str(opp.id), data["source_kind"], data["event_id"], norm(cmd.issue_key)]
    )
    found = records.documents(db, actor, opp.space_id, kind, opp.id, object_key=key)
    expected = cmd.expected_revision
    if found:
        last = found[0]["data"]
        if all(last.get(k) == v for k, v in data.items()):
            return found[0]
        if not expected and last["event_rev"] < cmd.event_rev:
            expected = found[0]["revision"]

    def create(_id, old):
        if old and old["reporter_id"] != str(actor.user_id):
            raise HTTPException(403, "请由原提报人更新")
        return {
            **data,
            "field": cmd.issue_key,
            "disposition": "missing",
            "reporter_id": str(actor.user_id),
            "loss_amount": None,
            "entry_id": None,
            "entry_revision": None,
            "separate_id": old.get("separate_id"),
        }

    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=opp.id,
        kind=kind,
        object_key=key,
        expected=expected,
        command=cmd,
        create_data=create,
    )
