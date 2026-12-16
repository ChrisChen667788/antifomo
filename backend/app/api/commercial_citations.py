from typing import Annotated, Literal
from unicodedata import normalize
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.entities import User
from app.models.commercial_work_record import WorkRecord
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_work_record as records, commercial_demand_events as events
from app.services import commercial_demand_check as checks
from app.services.commercial_business import _opportunity, _owner
from app.services.commercial_identity import Principal, current_principal, require_role

router = APIRouter(prefix="/api/commercial", tags=["commercial-project-citations"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Text = Annotated[str, Field(min_length=1, max_length=1500, pattern=r"\S")]


class Citation(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120)
    field: str = Field(min_length=1, max_length=250)
    disposition: Literal["adopted", "not_applicable", "missing"]
    entry_id: UUID | None = None
    entry_revision: int | None = Field(default=None, ge=1)
    reason: Text
    owner_id: UUID

    @model_validator(mode="after")
    def validate_pin(self):
        if (self.entry_id is None) != (self.entry_revision is None) or (
            self.disposition == "adopted" and not self.entry_id
        ):
            raise ValueError("Select an exact knowledge revision for a citation")
        return self


class CitationRevision(Citation):
    expected_revision: int = Field(ge=1)


class GapReview(StrictModel):
    separate: bool | None = None
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)
    group: Text
    follow_up: Text
    owner_id: UUID


def resolve_pin(db, actor, opp, data, for_use):
    if data.get("source_kind"):
        events.visible(db, actor, opp, data)
        return None
    if data.get("entry_id"):
        from app.services.commercial_knowledge import pinned

        return pinned(
            db,
            actor,
            opp.space_id,
            UUID(data["entry_id"]),
            data["entry_revision"],
            opportunity_id=opp.id,
            for_use=for_use,
        )
    return None


def readable(db, actor, opp, item):
    record, current = records.lookup(db, actor, opp.space_id, "project_citation", UUID(item["id"]), opp.id)
    if item["revision"] != record.revision:
        resolve_pin(db, actor, opp, current.data, False)
    version = resolve_pin(db, actor, opp, item["data"], False)
    return {**item, "source": version}


@router.get("/opportunities/{oid}/citations")
def citations(oid: UUID, db: DB, actor: Actor, updates: bool = False):
    opp = _opportunity(db, actor, oid)
    result = []
    for item in records.documents(db, actor, opp.space_id, "project_citation", oid):
        try:
            result.append(readable(db, actor, opp, item))
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 410):
                raise
    if updates:
        checks.callbacks(db, actor, opp, result)
    return {"items": result}


@router.post("/opportunities/{oid}/citations/{cid}/verification")
def verify_gap(oid: UUID, cid: UUID, payload: checks.Check, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    return checks.verify(db, actor, opp, cid, payload)


@router.post("/opportunities/{oid}/citations")
def save(oid: UUID, payload: Citation | events.Event, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    _owner(db, actor, opp.space_id, payload.owner_id)
    if isinstance(payload, events.Event):
        return readable(db, actor, opp, events.save(db, actor, opp, payload))
    data = payload.model_dump(mode="json", exclude={"idempotency_key"})
    resolve_pin(db, actor, opp, data, payload.disposition == "adopted")
    saved = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind="project_citation",
        object_key=records.new_object_key(oid, actor, payload.idempotency_key),
        command=payload,
        expected=0,
        create_data=lambda _id, _old: data,
    )
    return readable(db, actor, opp, saved)


@router.post("/opportunities/{oid}/citations/{cid}/revisions")
def revise(oid: UUID, cid: UUID, payload: CitationRevision, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    doc, latest = records.lookup(db, actor, opp.space_id, "project_citation", cid, oid)
    resolve_pin(db, actor, opp, latest.data, False)
    if latest.data.get("source_kind"):
        raise HTTPException(409, "请从原始事件修订产品缺口")
    _owner(db, actor, opp.space_id, payload.owner_id)
    data = payload.model_dump(mode="json", exclude={"expected_revision", "idempotency_key"})
    resolve_pin(db, actor, opp, data, payload.disposition == "adopted")

    def update(_id, old):
        if old["disposition"] == data["disposition"] == "missing":
            return {**old, **data}
        return data

    saved = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=doc.kind,
        object_key=doc.object_key,
        command=payload,
        expected=payload.expected_revision,
        create_data=update,
    )
    return readable(db, actor, opp, saved)


@router.post("/opportunities/{oid}/citations/{cid}/review")
def review(oid: UUID, cid: UUID, payload: GapReview, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "editor")
    doc, latest = records.lookup(db, actor, opp.space_id, "project_citation", cid, oid)
    resolve_pin(db, actor, opp, latest.data, False)
    if payload.separate is not None:
        require_role(db, opp.space_id, actor, "owner")
        if not latest.data.get("source_kind"):
            raise HTTPException(422, "仅业务事件支持拆分")
    if latest.data["disposition"] != "missing":
        raise HTTPException(422, "Only a reported gap can enter product follow-up")
    _owner(db, actor, opp.space_id, payload.owner_id)
    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=doc.kind,
        object_key=doc.object_key,
        expected=payload.expected_revision,
        command=payload,
        role="editor",
        create_data=lambda _id, old: {
            **old,
            **payload.model_dump(mode="json", exclude={"expected_revision", "idempotency_key", "separate"}),
            **({"separate_id": str(cid) if payload.separate else None} if payload.separate is not None else {}),
        },
    )


@router.get("/product-gaps")
def gaps(space_id: UUID, db: DB, actor: Actor):
    require_role(db, space_id, actor)
    deals = db.scalars(
        select(WorkRecord.opportunity_id)
        .where(WorkRecord.kind == "project_citation", WorkRecord.space_id == space_id)
        .distinct()
    )
    groups = {}
    for oid in deals:
        try:
            items = citations(oid, db, actor)["items"]
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        for item in items:
            value = item["data"]
            if value["disposition"] != "missing":
                continue
            title = value.get("group", value["reason"]).strip()
            key = " ".join(normalize("NFKC", title).casefold().split())
            is_event = "source_kind" in value
            if is_event:
                key = ("event", events.grouping(value))
                title = value["reason"]
            group = groups.setdefault(
                key, {"question": title, "owners": set(), "opportunities": set(), "items": []}
            )
            extra = {}
            if is_event:
                group["event_group"] = key[1]
                member = db.get(User, UUID(value["owner_id"]))
                extra["event"] = {
                    **value,
                    "owner_name": member.name if member else "原成员",
                    "excerpt": events.visible(db, actor, _opportunity(db, actor, oid), value),
                }
            group["owners"].add(value["owner_id"])
            group["opportunities"].add(str(oid))
            group["items"].append(
                {
                    **extra,
                    "citation_id": item["id"],
                    "revision": item["revision"],
                    "opportunity_id": str(oid),
                    "owner_id": value["owner_id"],
                    "follow_up": value.get("follow_up", ""),
                }
            )
    return {
        "items": [
            {
                **g,
                "count": len(g["items"]),
                "owners": sorted(g["owners"]),
                "opportunities": sorted(g["opportunities"]),
            }
            for g in sorted(groups.values(), key=lambda x: x["question"])
        ]
    }
