"""Request-local event builder. Only numeric measurements and enumerated outcomes persist."""

from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from hashlib import sha256
from time import perf_counter
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.models.commercial_memory_entities import (
    CommercialConnectorEvent as Event,
)
from app.models.commercial_memory_entities import (
    CommercialMemoryReceipt as Receipt,
)
from app.models.commercial_memory_entities import (
    CommercialMemoryRecord as Card,
)
from app.models.commercial_memory_entities import (
    CommercialSkillEvent as Skill,
)
from app.services.commercial_identity import require_role, utc

_active = ContextVar("connector_trace", default=None)
_call = ContextVar("connector_call", default=None)
MODES = {"lexical", "vector", "hybrid", "hybrid_degraded", "empty_vector"}
PENDING = {"dispatching", "unknown", "delete_unknown", "delete_pending", "deleting"}


def binding_hash(raw):
    return sha256(raw.encode()).hexdigest()


@contextmanager
def observe(db, scope, *, local=False, expected=None, in_transaction=False):
    """Use only at HTTP boundaries or in synthetic replay. A human answer is never inferred."""
    trace = {"scope": scope, "id": uuid4(), "events": [], "expected": expected}
    token = _active.set(trace)
    started = perf_counter()
    try:
        if local:
            trace["events"].append(event(trace, "local", "", "local"))
        yield
    finally:
        _active.reset(token)
        if trace["events"] and db.is_active and not (db.new or db.dirty or db.deleted):
            if local:
                trace["events"][0].metrics["ms"] = round(1000 * (perf_counter() - started), 2)
            try:
                if in_transaction:
                    # The calling opportunity assessment owns its transaction.
                    with db.begin_nested():
                        db.add_all(trace["events"])
                else:
                    db.add_all(trace["events"])
                    db.commit()
            except SQLAlchemyError:
                # Diagnostic storage is optional and must not retry or alter the upstream request.
                if not in_transaction:
                    db.rollback()


def event(trace, name, binding, operation):
    return Event(
        request_id=trace["id"],
        space_id=trace["scope"].space_id,
        project_id=trace["scope"].project_id,
        provider=name,
        binding_hash=binding_hash(binding),
        operation=operation,
        attempt=1,
        started_at=datetime.now(UTC),
        metrics={
            "actual_mode": "unknown",
            "transport_ok": None,
            "registered_count": 0,
            "top_correct": None,
            "fallback_reason": None,
            "valid_write": False,
            "ms": 0,
        },
    )


@contextmanager
def call(provider, operation):
    trace = _active.get()
    if not trace or provider.name not in {"memmy", "memos"}:
        yield
        return
    row = event(trace, provider.name, provider.binding_key, operation)
    trace["events"].append(row)
    token = _call.set(row)
    started = perf_counter()
    try:
        yield
        row.metrics["transport_ok"] = True
        if operation == "write":
            row.metrics["valid_write"] = True
    except Exception as exc:
        code = exc.args[0] if exc.args and isinstance(exc.args[0], str) else None
        timeout = isinstance(exc, TimeoutError) or getattr(exc, "connector_timeout", False)
        row.metrics["transport_ok"] = code in ("invalid_provider_receipt", "invalid_provider_response")
        row.metrics["fallback_reason"] = (
            "timeout"
            if timeout
            else "invalid_receipt"
            if row.metrics["transport_ok"]
            else "transport_error"
        )
        raise
    finally:
        row.metrics["ms"] = round(1000 * (perf_counter() - started), 2)
        _call.reset(token)


def late_write():
    trace = _active.get()
    if trace and trace["events"]:
        trace["events"][-1].metrics.update(valid_write=False, fallback_reason="permission_changed")


def response_metadata(data, *, wrong_cube=False):
    row = _call.get()
    if row is None:
        return
    if wrong_cube:
        row.metrics["fallback_reason"] = "wrong_cube"
    meta = data.get("diagnostics") if isinstance(data, dict) else None
    if isinstance(meta, dict) and meta.get("mode_verified") is True:
        value = meta.get("actual_mode")
        if isinstance(value, str) and value in MODES:
            row.metrics["actual_mode"] = value
            if value in ("empty_vector", "hybrid_degraded"):
                row.metrics["fallback_reason"] = value


def rechecked(allowed, ranks, status):
    trace = _active.get()
    if trace is None:
        return
    valid = {row.id: row.destination for row in allowed}
    for row in trace["events"]:
        if row.operation != "search":
            continue
        metrics = row.metrics
        if status.get(row.provider) == "external_query_not_authorized":
            metrics["fallback_reason"] = "permission_changed"
            continue
        eligible = [k for k in ranks if valid.get(k) == row.provider]
        metrics["registered_count"] = len(eligible)
        if eligible:
            if trace["expected"] is not None:
                metrics["top_correct"] = min(eligible, key=ranks.get) == trace["expected"]
        elif not metrics["fallback_reason"]:
            metrics["fallback_reason"] = "no_registered_result"


def report(db, actor, sid, provider, project=None):
    require_role(db, sid, actor, "owner")
    if project is not None:
        from app.services.commercial_business import _opportunity

        if _opportunity(db, actor, project).space_id != sid:
            raise HTTPException(404, "项目不可见")
    events = db.scalars(
        select(Event)
        .where(Event.space_id == sid, Event.project_id == project, Event.provider == provider)
        .order_by(Event.started_at.desc(), Event.attempt.desc(), Event.id.desc())
        .limit(500)
    ).all()
    local = db.scalar(
        select(func.count())
        .select_from(Event)
        .where(Event.space_id == sid, Event.project_id == project, Event.provider == "local")
    )
    pending = Counter(
        db.scalars(
            select(Receipt.status)
            .join(Card, Card.id == Receipt.memory_id)
            .where(
                Card.space_id == sid,
                Card.project_id == project,
                Receipt.provider == provider,
                Receipt.status.in_(PENDING),
            )
        )
    )
    if provider == "memos":
        pending["delete_unknown"] += db.scalar(
            select(func.count())
            .select_from(Receipt)
            .join(Card, Card.id == Receipt.memory_id)
            .where(
                Card.space_id == sid,
                Card.project_id == project,
                Receipt.provider == provider,
                Receipt.status.in_(["deleted", "deleted_verified"]),
            )
        )
        pending = +pending
    confirmations = db.scalar(
        select(func.count(func.distinct(Skill.task_ref)))
        .join(Card, Card.id == Skill.memory_id)
        .where(
            Skill.space_id == sid,
            Skill.project_id == project,
            Skill.kind == "adopt",
            Card.destination == provider,
        )
    )
    searches = [e.metrics for e in events if e.operation == "search"]
    latest = events[0] if events else None
    return {
        "provider": provider,
        "project_id": str(project) if project else None,
        "latest": (
            {
                "at": utc(latest.started_at).isoformat(),
                "attempt": latest.attempt,
                "request_id": str(latest.request_id),
                "binding_hash": latest.binding_hash,
                "operation": latest.operation,
                **latest.metrics,
            }
            if latest
            else None
        ),
        "window": 500,
        "local_total": local,
        "last_registered_at": next((
            utc(e.started_at).isoformat() for e in events
            if e.operation == "search" and e.metrics.get("registered_count", 0) > 0
        ), None),
        "explicit": len(searches),
        "transport_ok": sum(r["transport_ok"] is True for r in searches),
        "registered": sum(r["registered_count"] > 0 for r in searches),
        "assessed": sum(r["top_correct"] is not None for r in searches),
        "top_correct": sum(r["top_correct"] is True for r in searches),
        "fallback": sum(bool(r["fallback_reason"]) for r in searches),
        "timeouts": sum(r["fallback_reason"] == "timeout" for r in searches),
        "reasons": dict(Counter(m["fallback_reason"] for m in searches if m["fallback_reason"])),
        "confirmed_tasks": confirmations,
        "valid_writes": sum(e.metrics["valid_write"] for e in events),
        "pending": dict(pending),
    }
