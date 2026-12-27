"""Isolated positive-review writer. No production router or feature toggle enables this."""

from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.core.config import get_settings
from app.models.commercial_reference import CommercialReference as Mapping
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_business as business
from app.services import commercial_formal_candidates as formal
from app.services import commercial_r12_bid as book
from app.services import commercial_reference_inventory as inventory
from app.services import commercial_reference_preview as preview
from app.services import commercial_work_record as records

Reference = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class BoundReview(StrictModel):
    """A single independent acceptance, never a sign-off or a supplier submission."""

    action: Literal["review"]
    decision: Literal["accept"]
    target: UUID
    expected_revision: int = Field(strict=True, ge=1)
    bid_revision: int = Field(strict=True, ge=1)
    inventory_id: Reference
    references: list[Reference] = Field(min_length=2, max_length=80)
    reason: str = Field(min_length=1, max_length=2000)
    idempotency_key: str = Field(min_length=1, max_length=120)


def _check(db, actor, oid, bid_id, cmd):
    plan = inventory.inventory(db, actor, oid, "formal")
    if (
        plan["plan_id"] != cmd.inventory_id
        or len(set(cmd.references)) != len(cmd.references)
        or not set(cmd.references).issubset(plan["references"])
    ):
        preview.conflict()
    # Re-resolve the target itself. A valid proof for a different clause
    # in this same project must never be accepted as a substitute.
    rows = formal.collect(db, actor, oid, criterion_scope=(bid_id, cmd.target))
    if (
        sum(r["source_kind"] == "formal_clause" for r in rows) != 1
        or not any(r["source_kind"] == "formal_proof" for r in rows)
        or len(rows) != len(cmd.references)
    ):
        preview.conflict()
    values = inventory._normalize("formal", rows)
    if any(v["reason"] for v in values):
        preview.conflict()
    expected = {r["legacy_key"]: r for r in values}
    space = preview._scope(db, actor, oid, True)
    sources = db.scalars(
        select(Mapping)
        .where(
            Mapping.id.in_(cmd.references),
            Mapping.project_id == oid,
            Mapping.space_id == space,
            Mapping.basis == plan["basis"],
        )
        .execution_options(populate_existing=True)
    ).all()
    if {s.legacy_key for s in sources} != set(expected) or any(
        getattr(s, k) != expected[s.legacy_key][k]
        for s in sources
        for k in inventory.FIELDS
    ):
        preview.conflict()


def review_copy(db, actor, oid, bid_id, payload, *, disposable_copy: Path):
    """Apply to a dedicated offline SQLite copy only, with a single migration writer."""
    uri = db.get_bind().url
    if (
        not get_settings().commercial_reference_rehearsal
        or uri.get_backend_name() != "sqlite"
        or not uri.database
        or disposable_copy.is_symlink()
        or not disposable_copy.is_file()
        or disposable_copy.name != "review-trial.sqlite"
        or Path(uri.database).resolve() != disposable_copy.resolve()
    ):
        raise HTTPException(403, {"code": "review_trial_closed"})
    cmd = BoundReview.model_validate(payload)
    opp = business._opportunity(db, actor, oid, "editor")
    ctx = book.load_sources(db, actor, opp, bid_id, lock=True)
    _check(db, actor, oid, bid_id, cmd)

    def apply(_, old):
        data = book.apply(ctx, old, cmd, str(actor.user_id))
        data["last_bound_review"] = {
            "target": str(cmd.target),
            "reference_ids": sorted(cmd.references),
            "inventory_id": cmd.inventory_id,
            "revision": cmd.expected_revision + 1,
        }
        return data

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=book.KIND,
        object_key=str(bid_id),
        command=cmd,
        expected=cmd.expected_revision,
        role="editor",
        create_data=apply,
    )
    return book.read(db, actor, oid, bid_id)
