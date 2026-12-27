"""Signed scope and decision records for commercial pilots."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field, model_validator
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_business import EvidenceRef
from app.services import commercial_trial_options as options
from app.services import commercial_paired_trials as paired
from app.services import commercial_release_review as releases
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_pilot as svc, commercial_pilot_cost as cost
from app.services import commercial_work_record as records
from app.services.commercial_identity import Principal, current_principal, require_role

router = APIRouter(
    prefix="/api/commercial/spaces/{space_id}/pilot", tags=["commercial-pilot"]
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Text = Annotated[str, Field(min_length=1, max_length=1700, pattern=r"\S")]
Role = Literal["sales", "sa", "delivery", "service"]
Kind = Literal["ai", "digital", "insufficient"]
Count = Annotated[float, Field(ge=0, le=10_000_000, allow_inf_nan=False)]


class RequestKey(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120)


class Edit(RequestKey):
    expected_revision: int = Field(ge=1)


class Case(StrictModel):
    opportunity_id: UUID
    kind: Kind
    difficulty: Literal["routine", "complex", "uncertain"]


class Pilot(RequestKey):
    title: Text
    environment: Literal["rehearsal", "internal", "customer"]
    start_date: date
    end_date: date
    data_permission: Text
    baseline_tool: Text
    success_criteria: Text
    exit_procedure: Text
    participants: dict[Role, UUID]
    role_tasks: dict[Role, Text] = Field(default_factory=dict)
    cases: list[Case] = Field(min_length=3, max_length=20)

    @model_validator(mode="after")
    def verify(self):
        if (
            self.end_date < self.start_date
            or set(self.participants) != set(svc.ROLES)
            or len(set(self.participants.values())) != 4
        ):
            raise ValueError(
                "Check the trial window and nominate four different role participants"
            )
        if {c.kind for c in self.cases} != {"ai", "digital", "insufficient"} or len(
            {c.opportunity_id for c in self.cases}
        ) != len(self.cases):
            raise ValueError("Select distinct projects covering all three scenarios")
        return self


class Confirmation(Edit):
    attestation: Literal["rehearsal", "participant"]
    note: Text


class Observation(Edit):
    opportunity_id: UUID
    outcome: Literal["completed", "failed", "abandoned"]
    baseline: Count | None = None
    result: Count | None = None
    baseline_minutes: Count | None = None
    assisted_minutes: Count | None = None
    missed_items: int | None = Field(default=None, ge=0)
    rework_count: int | None = Field(default=None, ge=0)
    human_checks: int | None = Field(default=None, ge=0)
    actual_cost_fen: int | None = Field(default=None, ge=0)
    maintenance_minutes: Count
    note: Text

    @model_validator(mode="after")
    def completed_needs_metric(self):
        if self.outcome == "completed" and self.result is None:
            raise ValueError("Record the observed metric for a completed task")
        return self


class Decision(Edit):
    decision: Literal["expand", "revise", "exit"]
    reason: Text
    next_review: Text


class Exit(RequestKey):
    reason: Text
    reconciliation_owner_id: UUID


class Erasure(RequestKey):
    action: Literal["propose", "approve"]
    expected_revision: int = Field(ge=0)
    manifest_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    reason: Text


@router.get("")
def listing(space_id: UUID, db: DB, actor: Actor):
    items = svc.eligible_items(db, actor, space_id)
    result = {
        "items": [{**x, "metrics": svc.evidence(x["data"])} for x in items],
        "role_tasks": svc.TASKS,
        "scheduling_stopped": svc.scheduling_stopped(db, space_id),
    }
    try:
        require_role(db, space_id, actor, "owner")
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
    else:
        from app.api.commercial_business import assignees
        from app.models.commercial_identity import CommercialCredential

        result["participants"] = [
            {**p, "persona": db.get(CommercialCredential, UUID(p["user_id"])).persona}
            for p in assignees(space_id, db, actor)
        ]
        result["exit"] = svc.exit_with_current_memory(db, space_id, next(
            iter(records.documents(db, actor, space_id, svc.EXIT)), None
        ))
        result["erasure_review"] = next(
            iter(records.documents(db, actor, space_id, svc.ERASURE)), None
        )
    if "erasure_review" not in result:
        try:
            require_role(db, space_id, actor, "editor")
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
        else:
            result["erasure_review"] = next(
                iter(records.documents(db, actor, space_id, svc.ERASURE)), None
            )
    return result


@router.post("")
def new(space_id: UUID, cmd: Pilot, db: DB, actor: Actor):
    return svc.start(db, actor, space_id, cmd)


@router.post("/{pid}/confirm")
def confirm(space_id: UUID, pid: UUID, cmd: Confirmation, db: DB, actor: Actor):
    return svc.confirm(db, actor, space_id, pid, cmd)


@router.post("/{pid}/observation")
def observe(space_id: UUID, pid: UUID, cmd: Observation, db: DB, actor: Actor):
    return svc.observe(db, actor, space_id, pid, cmd)


@router.post("/{pid}/decision")
def decide(space_id: UUID, pid: UUID, cmd: Decision, db: DB, actor: Actor):
    return svc.decide(db, actor, space_id, pid, cmd)


@router.post("/exit")
def stop(space_id: UUID, cmd: Exit, db: DB, actor: Actor):
    return svc.exit_space(db, actor, space_id, cmd)


@router.get("/archive")
def archive(space_id: UUID, db: DB, actor: Actor, request: Request):
    from app.services.commercial_workspace_archive import build_archive

    raw, digest = build_archive(
        db,
        actor,
        space_id,
        memory_runtime=getattr(request.app.state, "commercial_memory_runtime", None),
    )
    return Response(
        raw,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="workspace-{space_id}.zip"',
            "X-Content-Digest": digest,
            "Cache-Control": "no-store",
        },
    )


@router.post("/erasure-review")
def review_erasure(
    space_id: UUID, cmd: Erasure, db: DB, actor: Actor, request: Request
):
    from app.services.commercial_workspace_archive import archive_manifest

    role = "owner" if cmd.action == "propose" else "editor"
    require_role(db, space_id, actor, role)
    svc.lock_space(db, space_id)
    if not svc.scheduling_stopped(db, space_id):
        raise HTTPException(409, "Exit the workspace before reviewing an erasure plan")
    plan = next(iter(records.documents(db, actor, space_id, svc.ERASURE)), None)
    if cmd.action == "approve" and (
        not plan or plan["data"]["proposer"] == str(actor.user_id)
    ):
        raise HTTPException(
            403, "An independent editor must review the owner's proposal"
        )
    # Recompute only the original owner's inventory. Reviewers receive counts, never private contents.
    exporter = (
        actor if cmd.action == "propose" else Principal(UUID(plan["data"]["proposer"]))
    )
    manifest, _ = archive_manifest(
        db,
        exporter,
        space_id,
        memory_runtime=getattr(request.app.state, "commercial_memory_runtime", None),
    )
    if manifest["digest"] != cmd.manifest_digest:
        raise HTTPException(
            409, "Workspace data changed. Export a new manifest before review"
        )

    def review(_id, old):
        if cmd.action == "propose":
            if old.get("manifest_digest") == cmd.manifest_digest:
                raise HTTPException(409, "This manifest already has a review record")
            return {
                "status": "proposed",
                "manifest_digest": cmd.manifest_digest,
                "counts": manifest["counts"],
                "proposer": str(actor.user_id),
                "reason": cmd.reason,
                "erased_objects": 0,
            }
        if (
            old.get("status") != "proposed"
            or old["manifest_digest"] != cmd.manifest_digest
        ):
            raise HTTPException(409, "Propose this manifest before approval")
        if old["proposer"] == str(actor.user_id):
            raise HTTPException(403, "An independent workspace editor must approve")
        return {
            **old,
            "status": "approved",
            "approver": str(actor.user_id),
            "review_note": cmd.reason,
            "approved_at": svc.now(),
        }

    return svc.store(
        db, actor, space_id, svc.ERASURE, "erasure", cmd, review, role=role
    )


class ProviderOutput(StrictModel):
    answer: Text
    latency_ms: Count | None = None
    cost_fen: int | None = Field(default=None, ge=0)


class OptionCompare(Edit):
    task_role: Role | None = None
    capability: Literal["memos", "memmy", "harness"]
    opportunity_id: UUID
    question: Text
    source: EvidenceRef
    provenance: Literal["rehearsal", "observed"]
    baseline: ProviderOutput
    candidate: ProviderOutput


class OptionVote(Edit):
    comparison_id: UUID
    a: Literal["correct","wrong","insufficient"]
    b: Literal["correct","wrong","insufficient"]
    reason: Text


RecoveryReference = Annotated[str, Field(min_length=1, max_length=96, pattern=r"^[\w.:-]+$")]


class MobileRecoveryEvidence(StrictModel):
    lost_notes: int = Field(ge=1, le=10000, strict=True)
    receipt: RecoveryReference
    owner_consent: RecoveryReference
    retention_minutes: int = Field(ge=1, le=1440, strict=True)
    fields: list[Literal["follow_up_owner", "unknowns"]] = Field(min_length=1, max_length=2)


class OptionDecision(Edit):
    mobile_evidence: MobileRecoveryEvidence | None = None
    opportunity_id: UUID
    capability: Literal["memos","memmy","harness","crm","mobile_offline"]
    choice: Literal["hold","revise","scoped_trial","exit"]
    reason: Text
    authorization: str = Field(default="", max_length=1700)
    measured_loss_minutes: Count | None = None
    crm_case_id: UUID | None = None
    field_map: str = Field(default="", max_length=1700)
    idempotency_receipt: str = Field(default="", max_length=1700)
    reconciliation_receipt: str = Field(default="", max_length=1700)


@router.post("/{pid}/option-comparisons")
def compare_options(space_id: UUID, pid: UUID, cmd: OptionCompare, db: DB, actor: Actor):
    return options.compare(db,actor,space_id,pid,cmd)


@router.post("/{pid}/option-votes")
def vote_options(space_id: UUID, pid: UUID, cmd: OptionVote, db: DB, actor: Actor):
    return options.vote(db,actor,space_id,pid,cmd)


@router.post("/{pid}/option-decisions")
def decide_options(space_id: UUID, pid: UUID, cmd: OptionDecision, db: DB, actor: Actor):
    return options.decision(db,actor,space_id,pid,cmd)


@router.post("/{pid}/worklogs")
def add_worklog(space_id: UUID, pid: UUID, cmd: cost.WorkLog, db: DB, actor: Actor):
    item = cost.submit(db,actor,space_id,pid,cmd)
    return {"revision":item["revision"],"id":item["id"]}


@router.get("/{pid}/costs")
def cost_snapshot(space_id: UUID, pid: UUID, revision: int, db: DB, actor: Actor, response: Response):
    require_role(db,space_id,actor,"reviewer")
    _, state = records.lookup(db,actor,space_id,svc.PILOT,pid,version=revision)
    svc.check_projects(db,actor,space_id,state.data)
    if str(actor.user_id) not in state.data["participants"].values():
        require_role(db,space_id,actor,"owner")
    response.headers["Cache-Control"] = "private, no-store"
    return cost.snapshot(state.data,pid,revision)

@router.get("/{pid}/paired-tasks")
def paired_tasks(space_id: UUID, pid: UUID, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"]="no-store"
    return paired.view(db,actor,space_id,pid)


@router.post("/{pid}/paired-tasks")
def update_paired_tasks(space_id: UUID, pid: UUID, cmd: paired.Command, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"]="no-store"
    return paired.write(db,actor,space_id,pid,cmd)


@router.get("/{pid}/paired-costs")
def paired_costs(space_id: UUID, pid: UUID, db: DB, actor: Actor, response: Response):
    from app.services import commercial_paired_costs
    response.headers["Cache-Control"]="no-store"
    return commercial_paired_costs.read(db,actor,space_id,pid)


@router.get("/{pid}/release-review")
def release_review(space_id: UUID, pid: UUID, db: DB, actor: Actor, response: Response, build_digest: releases.Hash | None = None):
    response.headers["Cache-Control"]="no-store"
    return releases.view(db, actor, space_id, pid, build_digest)


@router.post("/{pid}/release-review")
def release_decision(space_id: UUID, pid: UUID, cmd: releases.Register, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"]="no-store"
    return releases.append(db, actor, space_id, pid, cmd)
