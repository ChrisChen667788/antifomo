"""Opt-in, SQL-backed LangGraph stage runner for read-only business workflows.

Server-owned handlers must put metered/external calls through StageContext.
The runtime is not a Python sandbox and never authorizes external writes. The
old research engine remains unchanged and is not made durable by this module.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import json
from typing import Any, TypedDict
from uuid import UUID, uuid4

from fastapi import HTTPException
from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple, WRITES_IDX_MAP
from langgraph.graph import END, START, StateGraph
from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models.commercial_runtime import (
    CommercialGraphCheckpoint, CommercialGraphWrite, CommercialRun,
    CommercialStageCheckpoint, CommercialToolCall,
)
from app.models.task_envelope_entities import TaskEnvelope
from app.schemas.commercial_runtime import CommercialRunCreate, CommercialToolReconcile
from app.schemas.task_envelopes import TaskBudget, TaskEnvelopeCreateRequest
from app.services.commercial_identity import Principal, require_role
from app.services.task_envelope_service import _append_receipt, create_envelope


SessionFactory = sessionmaker[Session]
READ_POLICY = "system:commercial.read_policy.v1"
TERMINAL = {"succeeded", "failed", "cancelled"}


class RuntimeFailure(RuntimeError):
    def __init__(self, code: str, status_code: int = 409):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


class LeaseLost(RuntimeFailure):
    def __init__(self):
        super().__init__("lease_lost_or_run_stopped")


class ToolOutcomeUnknown(RuntimeFailure):
    """A call may have happened; reconcile before any automatic retry."""
    def __init__(self):
        super().__init__("tool_outcome_unknown")


def utcnow() -> datetime:
    return datetime.now(UTC)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _json(value: Any) -> str:
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise RuntimeFailure("checkpoint_requires_finite_json", 422) from exc
    if len(encoded.encode()) > 2_000_000:
        raise RuntimeFailure("checkpoint_payload_too_large", 422)
    return encoded


def _payload(value: Any) -> dict:
    if not isinstance(value, dict):
        raise RuntimeFailure("stage_payload_must_be_object", 422)
    return json.loads(_json(value))


def digest(value: Any) -> str:
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _receipt(db: Session, run: CommercialRun, event: str, state: str, *, actor: str, payload: dict | None = None) -> None:
    # Run row is locked by a conditional UPDATE before any transition. Lock the
    # linked envelope too, so the existing append-only receipt chain is reused.
    db.execute(update(TaskEnvelope).where(TaskEnvelope.task_id == run.task_envelope_id).values(updated_at=utcnow()))
    envelope = db.get(TaskEnvelope, run.task_envelope_id, populate_existing=True)
    if envelope is None:
        raise RuntimeFailure("envelope_missing")
    previous = envelope.state
    # A revoked/cancelled governing envelope must never be revived by a worker.
    if envelope.state == "cancelled" and state != "cancelled":
        state = "cancelled"
    envelope.state = state
    _append_receipt(db, envelope=envelope, event_type=event, from_state=previous,
                    to_state=state, actor=actor,
                    payload={"run_id": str(run.id), "fence": run.fence,
                             "runtime_revision": run.revision, **(payload or {})})


def _request_contract(request: CommercialRunCreate, actor_id: UUID) -> dict:
    data = request.model_dump(mode="json", exclude={"task_envelope_id"})
    data["actor_id"] = str(actor_id)
    return _payload(data)


def create_run(db: Session, *, principal: Principal, request: CommercialRunCreate) -> CommercialRun:
    from app.services.commercial_pilot import lock_space, scheduling_stopped

    require_role(db, request.space_id, principal, minimum_role="editor")
    contract = _request_contract(request, principal.user_id)
    request_hash = digest(contract)
    existing = db.scalar(select(CommercialRun).where(CommercialRun.space_id == request.space_id,
                         CommercialRun.idempotency_key == request.idempotency_key))
    if existing:
        if existing.request_digest != request_hash or (request.task_envelope_id and existing.task_envelope_id != request.task_envelope_id):
            raise RuntimeFailure("idempotency_conflict")
        return existing
    if scheduling_stopped(db, request.space_id):
        raise RuntimeFailure("workspace_scheduling_stopped")
    now = utcnow()
    stages = [stage.model_dump() for stage in request.stages]
    plan_hash = digest(stages)
    content_hash = digest(request.input_payload)
    effect_hash = digest({"effect": "read", "space_id": str(request.space_id)})
    scopes = [f"space:{request.space_id}:read"]
    budget = TaskBudget(max_cost_minor_units=request.budget_minor_units, max_runtime_seconds=request.max_runtime_seconds)
    if request.task_envelope_id is None:
        result = create_envelope(
            db, user_id=principal.user_id, actor=str(principal.user_id),
            request=TaskEnvelopeCreateRequest(
                request_id=f"commercial:{request_hash}", mode="ask",
                capability_key=f"commercial.{request.workflow_key}",
                context_digest=request_hash, plan_digest=plan_hash,
                content_digest=content_hash, effects_digest=effect_hash,
                budget=budget, required_scopes=scopes,
                deadline=None,  # Runtime budget is measured from the stable envelope creation time.
                idempotency_key=f"commercial:{request.space_id}:{hashlib.sha256(request.idempotency_key.encode()).hexdigest()}",
                request_payload={"commercial_contract": contract},
            ),
        )
        envelope_id = UUID(str(result["envelope"]["task_id"]))
    else:
        envelope_id = request.task_envelope_id
    envelope = db.get(TaskEnvelope, envelope_id, populate_existing=True)
    if envelope is None or envelope.user_id != principal.user_id:
        raise RuntimeFailure("envelope_owner_mismatch", 403)
    if (envelope.mode != "ask" or envelope.capability_key != f"commercial.{request.workflow_key}"
            or envelope.context_digest != request_hash or envelope.plan_digest != plan_hash
            or envelope.content_digest != content_hash or envelope.effects_digest != effect_hash
            or envelope.budget_payload != budget.model_dump(mode="json")
            or envelope.required_scope_payload != scopes
            or envelope.request_payload.get("request_payload", {}).get("commercial_contract") != contract):
        raise RuntimeFailure("envelope_contract_mismatch")
    if envelope.state not in {"planned", "approved"}:
        # A concurrent creator may already have committed the exact run.
        concurrent = db.scalar(select(CommercialRun).where(CommercialRun.task_envelope_id == envelope_id))
        if concurrent and concurrent.request_digest == request_hash:
            return concurrent
        raise RuntimeFailure("envelope_not_eligible")
    require_role(db, request.space_id, principal, minimum_role="editor")
    # Envelope creation may have committed. Serialize the actual queue insertion with an exit.
    lock_space(db, request.space_id)
    if scheduling_stopped(db, request.space_id):
        raise RuntimeFailure("workspace_scheduling_stopped")
    run = CommercialRun(id=uuid4(), space_id=request.space_id, actor_id=principal.user_id,
        task_envelope_id=envelope_id, envelope_epoch=envelope.revocation_epoch,
        workflow_key=request.workflow_key, stages_payload=stages,
        input_payload=_payload(request.input_payload), request_digest=request_hash,
        idempotency_key=request.idempotency_key, status="queued", fence=0,
        budget_minor_units=request.budget_minor_units, max_tool_calls=request.max_tool_calls,
        spent_minor_units=0, reserved_minor_units=0, tool_calls_used=0, revision=1,
        output_payload={}, created_at=now, updated_at=now)
    db.add(run)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        other = db.scalar(select(CommercialRun).where(CommercialRun.space_id == request.space_id,
                          CommercialRun.idempotency_key == request.idempotency_key))
        if other and other.request_digest == request_hash:
            return other
        raise RuntimeFailure("idempotency_conflict") from None
    db.refresh(run)
    return run


def get_run(db: Session, *, principal: Principal, run_id: UUID, role: str = "viewer") -> CommercialRun:
    run = db.get(CommercialRun, run_id, populate_existing=True)
    if run is None:
        raise RuntimeFailure("run_not_found", 404)
    require_role(db, run.space_id, principal, minimum_role=role)
    return run


@dataclass(frozen=True)
class RunLease:
    run_id: UUID
    worker_id: str
    fence: int
    lease_seconds: int = 60


def _authorize_worker(db: Session, run: CommercialRun) -> None:
    from app.services.commercial_pilot import scheduling_stopped

    if scheduling_stopped(db, run.space_id):
        raise RuntimeFailure("workspace_scheduling_stopped")
    try:
        require_role(db, run.space_id, Principal(user_id=run.actor_id), minimum_role="editor")
    except HTTPException as exc:
        raise RuntimeFailure("runtime_access_revoked", 403) from exc
    envelope = db.get(TaskEnvelope, run.task_envelope_id, populate_existing=True)
    if (envelope is None or envelope.revocation_epoch != run.envelope_epoch
            or envelope.state not in {"planned", "approved", "running"}
            or envelope.context_digest != run.request_digest):
        raise RuntimeFailure("runtime_policy_revoked", 403)
    frozen_contract = envelope.request_payload.get("request_payload", {}).get("commercial_contract", {})
    if (envelope.mode != "ask" or envelope.user_id != run.actor_id
            or envelope.capability_key != f"commercial.{run.workflow_key}"
            or digest(frozen_contract) != run.request_digest
            or envelope.plan_digest != digest(run.stages_payload)
            or envelope.content_digest != digest(run.input_payload)
            or envelope.effects_digest != digest({"effect": "read", "space_id": str(run.space_id)})
            or envelope.required_scope_payload != [f"space:{run.space_id}:read"]
            or envelope.budget_payload.get("max_cost_minor_units") != run.budget_minor_units
            or frozen_contract.get("max_tool_calls") != run.max_tool_calls):
        raise RuntimeFailure("runtime_contract_integrity_failed", 403)
    runtime_limit = envelope.budget_payload.get("max_runtime_seconds")
    budget_deadline = _utc(envelope.created_at) + timedelta(seconds=runtime_limit) if runtime_limit else None
    if (envelope.deadline and _utc(envelope.deadline) <= utcnow()) or (budget_deadline and budget_deadline <= utcnow()):
        raise RuntimeFailure("runtime_deadline_exceeded")


def _lock_lease(db: Session, lease: RunLease, *, authorize: bool = True) -> CommercialRun:
    now = utcnow()
    result = db.execute(update(CommercialRun).where(
        CommercialRun.id == lease.run_id, CommercialRun.status == "running",
        CommercialRun.worker_id == lease.worker_id, CommercialRun.fence == lease.fence,
        CommercialRun.lease_expires_at > now,
    ).values(updated_at=now).execution_options(synchronize_session=False))
    if result.rowcount != 1:
        raise LeaseLost()
    run = db.get(CommercialRun, lease.run_id, populate_existing=True)
    if authorize:
        _authorize_worker(db, run)
    return run


def claim_run(factory: SessionFactory, *, run_id: UUID, worker_id: str, lease_seconds: int = 60) -> RunLease | None:
    if not worker_id.strip() or len(worker_id) > 120 or not 1 <= lease_seconds <= 3600:
        raise RuntimeFailure("invalid_lease", 422)
    now = utcnow()
    with factory() as db:
        result = db.execute(update(CommercialRun).where(
            CommercialRun.id == run_id,
            or_(CommercialRun.status == "queued", and_(CommercialRun.status == "running", CommercialRun.lease_expires_at <= now)),
        ).values(status="running", worker_id=worker_id, fence=CommercialRun.fence + 1,
                 lease_expires_at=now + timedelta(seconds=lease_seconds), updated_at=now)
          .execution_options(synchronize_session=False))
        if result.rowcount != 1:
            db.rollback()
            return None
        run = db.get(CommercialRun, run_id, populate_existing=True)
        try:
            _authorize_worker(db, run)
        except RuntimeFailure as exc:
            for call in db.scalars(select(CommercialToolCall).where(
                    CommercialToolCall.run_id == run_id, CommercialToolCall.status == "reserved")):
                call.status = "unknown"
                call.error_code = "worker_lost_before_receipt"
            run.status = "failed"
            run.error_code = exc.code
            run.lease_expires_at = None
            _receipt(db, run, "runtime_rejected", "failed", actor=READ_POLICY, payload={"code": exc.code})
            db.commit()
            raise
        unresolved = db.scalars(select(CommercialToolCall).where(
            CommercialToolCall.run_id == run_id, CommercialToolCall.status.in_(["reserved", "unknown"]))).all()
        if unresolved:
            for call in unresolved:
                call.status = "unknown"
                call.error_code = "worker_lost_before_receipt"
            run.status = "reconcile_required"
            run.lease_expires_at = None
            _receipt(db, run, "runtime_reconcile_required", "reconcile_required", actor=READ_POLICY)
            db.commit()
            raise ToolOutcomeUnknown()
        _receipt(db, run, "runtime_read_policy_authorized", "running", actor=READ_POLICY,
                 payload={"policy": "read_only", "human_approval": False, "request_digest": run.request_digest})
        lease = RunLease(run.id, worker_id, run.fence, lease_seconds)
        db.commit()
        return lease


def heartbeat(factory: SessionFactory, lease: RunLease) -> None:
    with factory() as db:
        run = _lock_lease(db, lease)
        run.lease_expires_at = utcnow() + timedelta(seconds=lease.lease_seconds)
        db.commit()


def cancel_run(db: Session, *, principal: Principal, run_id: UUID, reason: str) -> CommercialRun:
    run = get_run(db, principal=principal, run_id=run_id, role="editor")
    if run.status in TERMINAL:
        return run
    if not reason.strip():
        raise RuntimeFailure("cancel_reason_required", 422)
    changed = db.execute(update(CommercialRun).where(CommercialRun.id == run_id,
               CommercialRun.status.not_in(TERMINAL)).values(status="cancelled", fence=CommercialRun.fence + 1,
               lease_expires_at=None, updated_at=utcnow()).execution_options(synchronize_session=False))
    db.refresh(run)
    if changed.rowcount != 1:
        return run
    for call in db.scalars(select(CommercialToolCall).where(CommercialToolCall.run_id == run_id, CommercialToolCall.status == "reserved")):
        call.status = "unknown"
        call.error_code = "cancelled_before_receipt"
    envelope = db.get(TaskEnvelope, run.task_envelope_id, populate_existing=True)
    envelope.revocation_epoch += 1
    _receipt(db, run, "runtime_cancelled", "cancelled", actor=str(principal.user_id), payload={"reason": reason})
    db.commit()
    db.refresh(run)
    return run


def _stop_run(factory: SessionFactory, lease: RunLease, code: str, *, unknown: bool = False) -> None:
    with factory() as db:
        try:
            run = _lock_lease(db, lease, authorize=False)
        except LeaseLost:
            return
        for call in db.scalars(select(CommercialToolCall).where(
                CommercialToolCall.run_id == run.id, CommercialToolCall.status == "reserved")):
            call.status = "unknown"
            call.error_code = "stopped_before_receipt"
        run.status = "reconcile_required" if unknown else "failed"
        run.error_code = code
        run.lease_expires_at = None
        _receipt(db, run, "runtime_stopped", run.status, actor=READ_POLICY, payload={"code": code})
        db.commit()


@dataclass(frozen=True)
class StageDefinition:
    version: str
    handler: Callable[["StageContext", dict], dict]


@dataclass(frozen=True)
class StageContext:
    factory: SessionFactory
    lease: RunLease
    stage_key: str

    def check_active(self) -> None:
        heartbeat(self.factory, self.lease)

    def call_tool(self, tool_key: str, *, idempotency_key: str, input_payload: dict,
                  call: Callable[[], dict], cost_ceiling: int = 0,
                  actual_cost: int | None = None, effect: str = "read") -> dict:
        """Reserve before calling. Crash/uncertain outcome never auto-repeats.

        Costs default to the conservative ceiling. External writes require a
        separate approved outbox and cannot be enabled with an effect string.
        """
        if effect != "read":
            raise RuntimeFailure("external_write_not_supported", 403)
        if not tool_key or len(tool_key) > 100 or not idempotency_key or len(idempotency_key) > 160:
            raise RuntimeFailure("invalid_tool_identity", 422)
        cost = cost_ceiling if actual_cost is None else actual_cost
        if not isinstance(cost_ceiling, int) or not isinstance(cost, int) or not 0 <= cost <= cost_ceiling:
            raise RuntimeFailure("invalid_tool_cost", 422)
        request_hash = digest({"input": _payload(input_payload), "tool": tool_key, "cost_ceiling": cost_ceiling})
        with self.factory() as db:
            run = _lock_lease(db, self.lease)
            previous = db.scalar(select(CommercialToolCall).where(
                CommercialToolCall.run_id == run.id, CommercialToolCall.stage_key == self.stage_key,
                CommercialToolCall.idempotency_key == idempotency_key))
            if previous:
                if previous.input_digest != request_hash:
                    raise RuntimeFailure("tool_idempotency_conflict")
                if previous.status == "succeeded":
                    result = _payload(previous.output_payload)
                    db.commit()
                    return result
                if previous.status in {"reserved", "unknown"}:
                    raise ToolOutcomeUnknown()
                raise RuntimeFailure("tool_previously_failed")
            if run.tool_calls_used >= run.max_tool_calls or run.spent_minor_units + run.reserved_minor_units + cost_ceiling > run.budget_minor_units:
                raise RuntimeFailure("tool_budget_exceeded")
            run.tool_calls_used += 1
            run.reserved_minor_units += cost_ceiling
            row = CommercialToolCall(id=uuid4(), run_id=run.id, stage_key=self.stage_key,
                tool_key=tool_key, idempotency_key=idempotency_key, input_digest=request_hash,
                fence=self.lease.fence, effect="read", status="reserved", cost_ceiling=cost_ceiling,
                actual_cost=0, created_at=utcnow(), reconciliation_payload={})
            db.add(row)
            call_id = row.id
            db.commit()
        # No database transaction is held while external code executes.
        try:
            self.check_active()
            result = _payload(call())
        except BaseException as exc:
            # Process death leaves reserved on disk; ordinary exceptions also
            # cannot prove a remote call did not happen. Preserve the ceiling.
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            with self.factory() as db:
                try:
                    _lock_lease(db, self.lease, authorize=False)
                except LeaseLost:
                    raise LeaseLost() from None
                row = db.get(CommercialToolCall, call_id)
                row.status = "unknown"
                row.error_code = "tool_outcome_unknown"
                db.commit()
            raise ToolOutcomeUnknown() from None
        with self.factory() as db:
            run = _lock_lease(db, self.lease)
            row = db.get(CommercialToolCall, call_id)
            row.output_payload = result
            row.status = "succeeded"
            row.actual_cost = cost
            row.completed_at = utcnow()
            run.reserved_minor_units -= cost_ceiling
            run.spent_minor_units += cost
            db.commit()
        return result


def reconcile_tool(db: Session, *, principal: Principal, run_id: UUID, request: CommercialToolReconcile) -> CommercialRun:
    run = get_run(db, principal=principal, run_id=run_id, role="owner")
    if run.status not in {"reconcile_required", "cancelled", "failed"}:
        raise RuntimeFailure("run_not_reconcilable")
    # Serialize all accounting and receipt mutations on the run row.
    changed = db.execute(update(CommercialRun).where(CommercialRun.id == run_id,
        CommercialRun.status.in_(["reconcile_required", "cancelled", "failed"])).values(updated_at=utcnow()).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        raise RuntimeFailure("run_not_reconcilable")
    db.refresh(run)
    call = db.get(CommercialToolCall, request.tool_call_id, populate_existing=True)
    if call is None or call.run_id != run.id or call.status != "unknown":
        raise RuntimeFailure("unknown_call_not_found")
    if request.actual_cost > call.cost_ceiling:
        raise RuntimeFailure("reconciled_cost_exceeds_ceiling", 422)
    call.status = request.resolution
    call.actual_cost = request.actual_cost
    call.output_payload = _payload(request.output_payload) if request.resolution == "succeeded" else None
    call.completed_at = utcnow()
    call.reconciliation_payload = {"actor_id": str(principal.user_id), "evidence_ref": request.evidence_ref,
                                  "note": request.note, "at": utcnow().isoformat()}
    run.reserved_minor_units -= call.cost_ceiling
    run.spent_minor_units += request.actual_cost
    db.flush()
    remaining = db.scalar(select(CommercialToolCall.id).where(CommercialToolCall.run_id == run.id,
                          CommercialToolCall.status.in_(["unknown", "reserved"])).limit(1))
    if remaining is None and run.status == "reconcile_required":
        failed = db.scalar(select(CommercialToolCall.id).where(CommercialToolCall.run_id == run.id,
                           CommercialToolCall.status == "failed").limit(1))
        from app.services.commercial_pilot import scheduling_stopped
        if scheduling_stopped(db, run.space_id):
            run.status, run.error_code = "cancelled", "workspace_scheduling_stopped"
        else:
            run.status = "failed" if failed else "queued"
            run.error_code = "reconciled_tool_failed" if failed else None
    _receipt(db, run, "runtime_tool_reconciled", "planned" if run.status == "queued" else run.status,
             actor=str(principal.user_id), payload={"tool_call_id": str(call.id), "resolution": request.resolution,
                                                  "evidence_ref": request.evidence_ref})
    db.commit()
    db.refresh(run)
    return run


class SqlStageGraphSaver(BaseCheckpointSaver):
    """JSON-only LangGraph saver bound to one run and fencing generation.

    Reclaimed generations start a new technical thread and rehydrate completed
    stage outputs from the authoritative stage table. Old graph writers cannot
    publish to a newer generation. No pickle or process-only checkpoint is used.
    """
    def __init__(self, factory: SessionFactory, lease: RunLease):
        super().__init__()
        self.factory = factory
        self.lease = lease
        self.thread_id = f"{lease.run_id}:{lease.fence}"

    def _config(self, checkpoint_id: str) -> dict:
        return {"configurable": {"thread_id": self.thread_id, "checkpoint_ns": "", "checkpoint_id": checkpoint_id}}

    def _validate(self, config: dict | None) -> None:
        if config and config.get("configurable", {}).get("thread_id") != self.thread_id:
            raise RuntimeFailure("checkpoint_thread_mismatch")

    def get_tuple(self, config: dict) -> CheckpointTuple | None:
        self._validate(config)
        with self.factory() as db:
            query = select(CommercialGraphCheckpoint).where(CommercialGraphCheckpoint.run_id == self.lease.run_id,
                    CommercialGraphCheckpoint.fence == self.lease.fence)
            if checkpoint_id := config.get("configurable", {}).get("checkpoint_id"):
                query = query.where(CommercialGraphCheckpoint.checkpoint_id == checkpoint_id)
            row = db.scalar(query.order_by(CommercialGraphCheckpoint.checkpoint_id.desc()).limit(1))
            return self._tuple(db, row) if row else None

    def _tuple(self, db: Session, row: CommercialGraphCheckpoint) -> CheckpointTuple:
        writes = db.scalars(select(CommercialGraphWrite).where(
            CommercialGraphWrite.run_id == row.run_id, CommercialGraphWrite.fence == row.fence,
            CommercialGraphWrite.checkpoint_id == row.checkpoint_id).order_by(CommercialGraphWrite.task_id, CommercialGraphWrite.write_index)).all()
        return CheckpointTuple(config=self._config(row.checkpoint_id), checkpoint=json.loads(row.checkpoint_json),
            metadata=row.metadata_payload, parent_config=self._config(row.parent_checkpoint_id) if row.parent_checkpoint_id else None,
            pending_writes=[(w.task_id, w.channel, json.loads(w.value_json)) for w in writes])

    def list(self, config: dict | None, *, filter: dict | None = None, before: dict | None = None, limit: int | None = None) -> Iterator[CheckpointTuple]:
        self._validate(config)
        with self.factory() as db:
            query = select(CommercialGraphCheckpoint).where(CommercialGraphCheckpoint.run_id == self.lease.run_id,
                    CommercialGraphCheckpoint.fence == self.lease.fence)
            if before:
                query = query.where(CommercialGraphCheckpoint.checkpoint_id < before["configurable"]["checkpoint_id"])
            rows = db.scalars(query.order_by(CommercialGraphCheckpoint.checkpoint_id.desc())).all()
            count = 0
            for row in rows:
                if filter and any(row.metadata_payload.get(k) != v for k, v in filter.items()):
                    continue
                if limit is not None and count >= limit:
                    break
                yield self._tuple(db, row)
                count += 1

    def put(self, config: dict, checkpoint: dict, metadata: dict, new_versions: dict) -> dict:
        self._validate(config)
        encoded = _json(checkpoint)
        with self.factory() as db:
            _lock_lease(db, self.lease)
            row = db.scalar(select(CommercialGraphCheckpoint).where(
                CommercialGraphCheckpoint.run_id == self.lease.run_id,
                CommercialGraphCheckpoint.fence == self.lease.fence,
                CommercialGraphCheckpoint.checkpoint_id == checkpoint["id"]))
            if row is None:
                db.add(CommercialGraphCheckpoint(run_id=self.lease.run_id, fence=self.lease.fence,
                    checkpoint_id=checkpoint["id"], parent_checkpoint_id=config.get("configurable", {}).get("checkpoint_id"),
                    checkpoint_json=encoded, metadata_payload=json.loads(_json(metadata)), created_at=utcnow()))
            elif row.checkpoint_json != encoded:
                raise RuntimeFailure("immutable_checkpoint_conflict")
            db.commit()
        return self._config(checkpoint["id"])

    def put_writes(self, config: dict, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str = "") -> None:
        self._validate(config)
        checkpoint_id = config["configurable"]["checkpoint_id"]
        with self.factory() as db:
            _lock_lease(db, self.lease)
            for index, (channel, value) in enumerate(writes):
                index = WRITES_IDX_MAP.get(channel, index)
                row = db.scalar(select(CommercialGraphWrite).where(
                    CommercialGraphWrite.run_id == self.lease.run_id, CommercialGraphWrite.fence == self.lease.fence,
                    CommercialGraphWrite.checkpoint_id == checkpoint_id, CommercialGraphWrite.task_id == task_id,
                    CommercialGraphWrite.write_index == index))
                if row is None:
                    db.add(CommercialGraphWrite(run_id=self.lease.run_id, fence=self.lease.fence,
                        checkpoint_id=checkpoint_id, task_id=task_id, write_index=index, channel=channel,
                        value_json=_json(value)))
                elif index < 0:
                    row.value_json = _json(value)
            db.commit()


class _GraphState(TypedDict):
    request: dict
    outputs: dict


def _run_stage(factory: SessionFactory, lease: RunLease, key: str, definition: StageDefinition, state: _GraphState) -> dict:
    stage_input = _payload({"request": state["request"], "outputs": state["outputs"]})
    input_hash = digest(stage_input)
    with factory() as db:
        _lock_lease(db, lease)
        row = db.scalar(select(CommercialStageCheckpoint).where(
            CommercialStageCheckpoint.run_id == lease.run_id, CommercialStageCheckpoint.stage_key == key))
        if row and (row.schema_version != 1 or row.stage_version != definition.version or row.input_digest != input_hash):
            raise RuntimeFailure("stage_contract_changed_create_new_run")
        if row and row.status == "completed":
            if digest(row.output_payload) != row.output_digest:
                raise RuntimeFailure("checkpoint_integrity_failed")
            output = _payload(row.output_payload)
            db.commit()
            return {"outputs": {**state["outputs"], key: output}}
        if row is None:
            row = CommercialStageCheckpoint(run_id=lease.run_id, stage_key=key,
                stage_version=definition.version, schema_version=1, status="running", fence=lease.fence,
                attempt=1, input_digest=input_hash, input_payload=stage_input, created_at=utcnow())
            db.add(row)
        else:
            row.status = "running"
            row.fence = lease.fence
            row.attempt += 1
        db.commit()
    context = StageContext(factory, lease, key)
    context.check_active()
    try:
        output = _payload(definition.handler(context, stage_input))
    except (RuntimeFailure, KeyboardInterrupt, SystemExit):
        raise
    except Exception:
        # Do not persist potentially secret-bearing provider exception text.
        raise RuntimeFailure("stage_handler_failed") from None
    with factory() as db:
        _lock_lease(db, lease)
        row = db.scalar(select(CommercialStageCheckpoint).where(
            CommercialStageCheckpoint.run_id == lease.run_id, CommercialStageCheckpoint.stage_key == key))
        if row.fence != lease.fence:
            raise LeaseLost()
        row.output_payload = output
        row.output_digest = digest(output)
        row.status = "completed"
        row.completed_at = utcnow()
        db.commit()
    return {"outputs": {**state["outputs"], key: output}}


def execute_run(factory: SessionFactory, *, run_id: UUID, worker_id: str,
                registry: Mapping[str, StageDefinition], lease_seconds: int = 60) -> dict:
    """Claim and execute one registered linear graph; no arbitrary API tools.

    Pure read handlers may repeat after a crash before their stage commit.
    Completed stages and receipted tool calls are reused. Unreceipted calls
    require reconciliation, even when they were read-only and merely billable.
    """
    lease = claim_run(factory, run_id=run_id, worker_id=worker_id, lease_seconds=lease_seconds)
    if lease is None:
        raise RuntimeFailure("run_not_claimable")
    try:
        with factory() as db:
            run = _lock_lease(db, lease)
            specs = list(run.stages_payload)
            request = _payload(run.input_payload)
            db.commit()
        for spec in specs:
            if spec["key"] not in registry or registry[spec["key"]].version != spec["version"]:
                raise RuntimeFailure("unregistered_stage_version")
        builder = StateGraph(_GraphState)
        previous = START
        for spec in specs:
            key = spec["key"]
            definition = registry[key]
            def node(state, key=key, definition=definition):
                return _run_stage(factory, lease, key, definition, state)
            builder.add_node(key, node)
            builder.add_edge(previous, key)
            previous = key
        builder.add_edge(previous, END)
        saver = SqlStageGraphSaver(factory, lease)
        graph = builder.compile(checkpointer=saver)
        result = graph.invoke({"request": request, "outputs": {}},
                              {"configurable": {"thread_id": saver.thread_id}, "recursion_limit": 40})
        output = _payload(result["outputs"])
        with factory() as db:
            run = _lock_lease(db, lease)
            run.output_payload = output
            run.output_digest = digest(output)
            run.revision += 1
            run.status = "succeeded"
            run.lease_expires_at = None
            _receipt(db, run, "runtime_succeeded", "succeeded", actor=READ_POLICY,
                     payload={"output_digest": run.output_digest, "review_required_for_external_use": True})
            db.commit()
        return output
    except (KeyboardInterrupt, SystemExit):
        # Simulates a real worker loss: committed checkpoints and lease remain.
        raise
    except LeaseLost:
        raise
    except RuntimeFailure as exc:
        _stop_run(factory, lease, exc.code, unknown=isinstance(exc, ToolOutcomeUnknown))
        raise
    except Exception:
        _stop_run(factory, lease, "graph_execution_failed")
        raise RuntimeFailure("graph_execution_failed") from None


def serialize_run(db: Session, run: CommercialRun) -> dict:
    stages = db.scalars(select(CommercialStageCheckpoint).where(CommercialStageCheckpoint.run_id == run.id)
                       .order_by(CommercialStageCheckpoint.created_at)).all()
    calls = db.scalars(select(CommercialToolCall).where(CommercialToolCall.run_id == run.id)
                      .order_by(CommercialToolCall.created_at)).all()
    track_output = run.workflow_key == "radar.track" or (run.workflow_key == "intelligence.source" and "track_cursor" in run.input_payload)
    return {"id": str(run.id), "space_id": str(run.space_id), "actor_id": str(run.actor_id),
        "task_envelope_id": str(run.task_envelope_id), "workflow_key": run.workflow_key,
        "status": run.status, "fence": run.fence, "revision": run.revision,
        "output_digest": run.output_digest, "output_payload": {} if track_output else run.output_payload,
        "error_code": run.error_code, "budget_minor_units": run.budget_minor_units,
        "spent_minor_units": run.spent_minor_units, "reserved_minor_units": run.reserved_minor_units,
        "tool_calls_used": run.tool_calls_used, "max_tool_calls": run.max_tool_calls,
        "created_at": run.created_at, "updated_at": run.updated_at,
        "stages": [{"key": s.stage_key, "version": s.stage_version, "schema_version": s.schema_version,
                    "status": s.status, "attempt": s.attempt, "input_digest": s.input_digest,
                    "output_digest": s.output_digest} for s in stages],
        "tool_calls": [{"id": str(c.id), "stage_key": c.stage_key, "tool_key": c.tool_key,
                        "status": c.status, "cost_ceiling": c.cost_ceiling, "actual_cost": c.actual_cost,
                        "reconciliation": c.reconciliation_payload} for c in calls],
        "execution_engine": "langgraph", "external_write_supported": False,
        "review": {"status": "managed_by_review_binding", "revision": run.revision, "output_digest": run.output_digest}}
