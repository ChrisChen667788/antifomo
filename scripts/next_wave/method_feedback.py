"""Bind a reviewed rework outcome to its exact original method and suspend reuse."""

from uuid import UUID

from app.api.commercial_bidroom import DB, Actor, BidRoute
from app.services import commercial_v4_methods as methods
from app.services import commercial_work_record as records
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab", route_class=BidRoute
)


class Dispute(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: UUID
    version: int = Field(strict=True, ge=1)
    target: UUID
    use: UUID
    idempotency_key: str = Field(pattern="^[A-Za-z0-9_-]{8,64}$")


@router.post("/counterexample")
def close(oid: UUID, cmd: Dispute, db: DB, actor: Actor):
    if cmd.target == oid:
        raise HTTPException(422, "distinct_target_required")
    for project in sorted([oid, cmd.target]):
        locked_opp(db, actor, project)
    origin = methods._scope(db, actor, oid)
    sid = origin[0].space_id
    require_open_space(db, sid)
    target, board, review = methods._scope(db, actor, cmd.target)
    if target.space_id != sid or any(
        "manager" not in a.roles for a in (origin[2], review)
    ):
        raise HTTPException(403, "independent_manager_required")
    _, event = records.lookup(db, actor, sid, methods.USE, cmd.use, cmd.target)
    source, previous = records.lookup(
        db, actor, sid, methods.KIND, cmd.method, oid, cmd.version
    )
    row = event.data
    if not (
        row["method"] == str(cmd.method)
        and row["version"] == cmd.version
        and row["status"] == "reviewed"
        and row["outcome"] == "rework"
        and row["user"] != str(actor.user_id)
        and row["pin"] == review.pin(row["user"], row["job"])
        and row["reviewer_pin"] == review.pin(row["reviewed_by"], "manager")
        and row["basis"]
        == digest(
            [
                board["revision"],
                board["signal"]["revision_id"],
                target.revision,
                methods.lessons.results(board),
            ]
        )
    ):
        raise HTTPException(409, "review_current_use")
    link = digest(
        [str(cmd.use), event.revision, str(cmd.method), cmd.version, row["target"]]
    )

    def apply(_, old):
        if (
            old != previous.data
            or old["status"] != "published"
            or not methods._current(db, actor, origin, old)
        ):
            raise HTTPException(409, "review_method_version")
        return {
            **old,
            "status": "suspended",
            "reason": "rework",
            "counterexample": {
                "receipt": link,
                "method_revision": cmd.version,
                "source_digest": digest(previous.data),
                "use_revision": event.revision,
            },
        }

    result = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=oid,
        kind=methods.KIND,
        object_key=source.object_key,
        command=cmd,
        expected=cmd.version,
        create_data=apply,
    )
    return {
        "receipt": link,
        "revision": result["revision"],
        "method_version": cmd.version,
        "decision": "suspended_at_revision",
        "source_digest": result["data"]["counterexample"]["source_digest"],
    }
