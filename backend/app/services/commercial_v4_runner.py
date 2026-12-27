"""Project opt-in to a local-only, user-driven queue. No background worker or service is started."""

from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.models.commercial_v4_runner import InferenceHost as Host
from app.models.commercial_v4_runner import InferenceJob as Job
from app.services import (
    commercial_clause_check as clauses,
)
from app.services import (
    commercial_v4_runtime as rt,
)
from app.services import (
    commercial_work_record as records,
)
from app.services.commercial_business import _opportunity
from app.services.commercial_identity import utc
from app.services.commercial_runtime import digest

PROFILE = "v4_clause_runtime"
HOST = "loopback-ollama"
ACTIVE = ("queued", "running", "cancelling")


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal[
        "migrate",
        "rollback",
        "probe",
        "preview",
        "queue",
        "run",
        "cancel",
        "compare",
        "activate_candidate",
        "restore_ollama",
    ]
    expected_revision: int = Field(ge=1, strict=True)
    signal_revision: UUID
    profile_revision: int = Field(default=0, ge=0, strict=True)
    idempotency_key: str = Field(min_length=1, max_length=120)
    selected: list[int] = Field(default_factory=list, max_length=24)
    tools: list[Literal["read_selected_quote"]] = Field(
        default_factory=list, max_length=1
    )
    job_id: UUID | None = None
    force: bool = False


def now():
    return datetime.now(UTC)


def _profile(db, actor, oid):
    opp = _opportunity(db, actor, oid, "reviewer")
    rows = records.documents(db, actor, opp.space_id, PROFILE, oid, object_key=str(oid))
    return opp, rows[0] if rows else {"data": {}, "revision": 0}


def _active_config(profile):
    data = profile["data"]
    return rt.configuration(
        data.get("config", {}).get("runtime", "ollama")
        if data.get("active")
        else "ollama"
    )


def migrated(db, actor, oid):
    return bool(_profile(db, actor, oid)[1]["data"].get("active"))


def _lock(db):
    n = db.execute(update(Host).where(Host.id == HOST).values(serial=Host.serial + 1))
    if n.rowcount == 0:
        try:
            with db.begin_nested():
                db.add(Host(id=HOST, serial=0, state={}))
                db.flush()
        except IntegrityError:
            db.execute(
                update(Host).where(Host.id == HOST).values(serial=Host.serial + 1)
            )
    return db.get(Host, HOST, populate_existing=True)


def _jobs(db, expire=False):
    at = now()
    rows = db.scalars(
        select(Job)
        .where(Job.status.in_(ACTIVE))
        .order_by(Job.created_at, Job.id)
        .execution_options(populate_existing=True)
    ).all()
    pending = []
    for row in rows:
        expiry = row.lease_until if row.status != "queued" else row.deadline
        if expiry and utc(expiry) <= at:
            if expire:
                row.status = "expired"
        else:
            pending.append(row)
    return pending


def _order(rows, last):
    """Serve the longest waiting project that has not run this round."""
    projects = {}
    active = []
    for row in rows:
        if row.status == "queued":
            projects.setdefault(str(row.project_id), []).append(row)
        else:
            active.append(row)
    recent = last if isinstance(last, list) else [last]
    while projects:
        first = next((k for k in projects if k not in recent), None)
        key = first or next(k for k in recent if k in projects)
        active.append(projects[key].pop(0))
        if not projects[key]:
            del projects[key]
        recent = [k for k in recent if k != key] + [key]
    return active


def _present(row, position=None):
    return {
        "id": str(row.id),
        "state": row.status,
        "deadline": utc(row.deadline).isoformat(),
        "position": position,
        "wait_seconds": [0, max(0, (position - 1) * 90)] if position else None,
        "metrics": row.metrics,
        "tools": row.manifest.get("tools", []),
        "selected": row.manifest.get("selected", []),
    }


def _health(host, key):
    return (host.state.get("health") or {}).get(key, {}) if host else {}


def _set_health(host, key, code, probe=False):
    old = _health(host, key)
    values = {
        **host.state.get("health", {}),
        key: rt.health_after(old, now(), code, probe),
    }
    host.state = {**host.state, "health": values}


def overview(db, actor, oid):
    board = clauses.promises.read(db, actor, oid)
    opp, profile = _profile(db, actor, oid)
    spec = _active_config(profile)
    from app.services.commercial_identity import require_role

    owner = require_role(db, opp.space_id, actor).owner_user_id == actor.user_id
    settings = profile["data"]
    host = db.get(Host, HOST)
    queue = _order(_jobs(db), host.state.get("last") if host else None)
    own = [
        _present(row, i)
        for i, row in enumerate(queue, 1)
        if row.project_id == oid and row.actor_id == actor.user_id
    ]
    prior = db.scalars(
        select(Job)
        .where(
            Job.actor_id == actor.user_id,
            Job.project_id == oid,
            Job.status.not_in(ACTIVE),
        )
        .order_by(Job.created_at.desc())
        .limit(8)
    ).all()
    metrics = None
    if owner:
        from app.models.commercial_business import CommercialOpportunity

        batch = db.scalars(
            select(Job)
            .join(CommercialOpportunity, Job.project_id == CommercialOpportunity.id)
            .where(CommercialOpportunity.space_id == opp.space_id)
            .where(
                Job.model_key == spec["key"], Job.status.in_(["complete", "fallback"])
            )
            .order_by(Job.created_at.desc())
            .limit(100)
        ).all()
        metrics = rt.aggregate(batch)
    quote = (
        (board["proposal"] or {}).get("quote", "") if board["state"] != "stale" else ""
    )
    lines = clauses.sentences(quote)
    return {
        "revision": board["revision"],
        "signal_revision": board["signal"]["revision_id"],
        "owner": owner,
        "runtime": spec["runtime"],
        "comparison": settings.get("comparison") if owner else None,
        "can_compare": bool(
            owner
            and settings.get("active")
            and settings.get("verified")
            and spec["runtime"] == "ollama"
            and rt.llama.configured()
        ),
        "can_restore": bool(
            owner and settings.get("prior_ollama") and spec["runtime"] == rt.llama.NAME
        ),
        "model": spec["name"],
        "digest": spec["digest"] if owner else None,
        "profile_revision": profile["revision"],
        "enabled": settings.get("active", False),
        "verified": settings.get("verified")
        if settings.get("config") == spec
        else None,
        "changed": bool(settings and settings.get("config") != spec),
        "migration_snapshot": settings.get("config") if owner else None,
        "lines": lines,
        "budget": rt.budget(lines),
        "health": _health(host, spec["key"]),
        "queue": own,
        "previous": list(map(_present, prior)),
        "aggregate": metrics,
        "tools": [],
        "schema": rt.SCHEMA,
        "review_required": True,
    }


def _snapshot(db, actor, oid, cmd, profile, spec):
    quote, span, roles = clauses.snapshot(db, actor, oid, cmd)
    authority = clauses.promises.Authority(
        db, actor, _opportunity(db, actor, oid, "reviewer")
    )
    role_pins = [(job, authority.pin(str(actor.user_id), job)) for job in sorted(roles)]
    if not role_pins or any(not pin for _, pin in role_pins):
        raise HTTPException(403, "Project access changed")
    lines = clauses.sentences(quote)
    selected = cmd.selected or list(range(1, len(lines) + 1))
    if (
        selected != sorted(set(selected))
        or not selected
        or min(selected) < 1
        or max(selected) > len(lines)
    ):
        raise HTTPException(422, "Invalid selection")
    parts = [lines[i - 1] for i in selected]
    summary = rt.budget(parts)
    grant = {
        "selected": selected,
        "tools": cmd.tools,
        "force": cmd.force,
        "span": span,
        "signal": str(cmd.signal_revision),
        "revision": cmd.expected_revision,
        "profile": profile["revision"],
        "schema": rt.SCHEMA,
        "budget": summary,
    }
    pin = digest(
        [
            str(actor.user_id),
            str(actor.session_id),
            str(oid),
            role_pins,
            grant,
            spec["key"],
            parts,
        ]
    )
    return grant, pin, parts


def _migrate(db, actor, oid, cmd, opp, profile, spec):
    from app.services.commercial_identity import require_role

    require_role(db, opp.space_id, actor, "owner")
    if (
        cmd.action == "migrate"
        and profile["data"].get("active")
        and profile["data"].get("config") == spec
    ):
        return {"revision": profile["revision"], "changed": False}

    def create(_, old):
        # A profile change must not strand old work at the head of a shared queue.
        for before, after in (("queued", "cancelled"), ("running", "cancelling")):
            db.execute(
                update(Job)
                .where(Job.project_id == oid, Job.status == before)
                .values(status=after)
            )
        if cmd.action == "rollback":
            if not old:
                raise HTTPException(409, "No snapshot to restore")
            return {**old, "active": False, "verified": None}
        return {
            "config": spec,
            "active": True,
            "verified": None,
            "tools": [],
            "legacy": "read-only",
            "at": now().isoformat(),
        }

    result = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=PROFILE,
        object_key=str(oid),
        command=cmd,
        expected=cmd.profile_revision,
        create_data=create,
        role="owner",
    )
    return {"revision": result["revision"], "changed": True}


def _probe(db, actor, oid, cmd, opp, profile, spec):
    from app.services.commercial_identity import require_role

    require_role(db, opp.space_id, actor, "owner")
    if not spec["digest"]:
        raise HTTPException(409, "Local model not configured")
    sid = opp.space_id
    host = _lock(db)
    if _jobs(db, True) or host.state.get("probe_until", "") > now().isoformat():
        raise HTTPException(409, "A local task is active")
    try:
        rt.assert_health(_health(host, spec["key"]), True)
    except rt.adapter.Unavailable:
        raise HTTPException(409, "Probe cooldown") from None
    token = str(uuid4())
    host.state = {
        **host.state,
        "probe_until": (now() + timedelta(seconds=90)).isoformat(),
        "probe_token": token,
    }
    failed = _health(host, spec["key"]).get("failures")
    db.commit()
    code = ""
    verified = None
    try:
        identity, version = rt.identity(spec)
        old = profile["data"].get("verified")
        if old and old.get("identity") == identity and not cmd.force and not failed:
            verified = old
        else:
            minimum = rt.estimate(spec)
            free = rt.guard_memory(minimum)
            pairs, _ = rt.classify(spec, rt.PROBE)
            if (1, "payment") not in rt.validate(pairs, 2) or any(
                i == 2 for i, _ in pairs
            ):
                raise rt.adapter.Unavailable("invalid")
            if rt.identity(spec)[0] != identity:
                raise rt.adapter.Unavailable("model_changed")
            verified = {
                "identity": identity,
                "version": version,
                "at": now().isoformat(),
                "required_mib": minimum,
                "available_mib": free,
                "format": "structured",
                "tools": [],
            }
    except rt.adapter.Unavailable as exc:
        code = str(exc) if str(exc) in rt.SAFE else "invalid"
    finally:
        host = _lock(db)
        if host.state.get("probe_token") == token:
            _set_health(host, spec["key"], code, True)
            host.state = {**host.state, "probe_until": "", "probe_token": ""}
            db.commit()
        else:
            raise HTTPException(409, "Expired probe")
    if code:
        return {"verified": False, "reason": code}
    clauses.snapshot(db, actor, oid, cmd)
    if verified == profile["data"].get("verified"):
        return {"verified": True, "reused": True, "revision": profile["revision"]}
    result = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=oid,
        kind=PROFILE,
        object_key=str(oid),
        command=cmd,
        expected=cmd.profile_revision,
        create_data=lambda _, old: {**old, "verified": verified},
        role="owner",
    )
    return {"verified": True, "revision": result["revision"]}


def _enabled(profile, spec, cmd):
    data = profile["data"]
    if (
        not data.get("active")
        or data["config"] != spec
        or profile["revision"] != cmd.profile_revision
    ):
        raise HTTPException(409, "Migrate or recheck the local configuration")


def _enqueue(db, actor, oid, cmd, profile, spec, manifest, basis):
    if not manifest["budget"]["fits"]:
        raise HTTPException(422, "Select a smaller passage without truncation")
    key = digest(cmd.idempotency_key)
    host = _lock(db)
    rows = _jobs(db, True)
    old = db.scalar(
        select(Job).where(
            Job.actor_id == actor.user_id, Job.project_id == oid, Job.request_key == key
        )
    )
    if old:
        if old.basis != basis:
            raise HTTPException(409, "Request changed")
        return _present(old)
    if (
        len(rows) >= 32
        or sum(r.actor_id == actor.user_id for r in rows) >= 4
        or sum(r.project_id == oid for r in rows) >= 8
    ):
        raise HTTPException(429, "Local queue full")
    verified = profile["data"].get("verified")
    if not verified:
        raise HTTPException(409, "Synthetic verification required")
    try:
        rt.assert_health(_health(host, spec["key"]))
        rt.guard_memory(verified["required_mib"])
    except rt.adapter.Unavailable as exc:
        return {"state": "fallback", "reason": str(exc)}
    row = Job(
        id=uuid4(),
        actor_id=actor.user_id,
        project_id=oid,
        request_key=key,
        model_key=spec["key"],
        basis=basis,
        manifest=manifest,
        status="queued",
        created_at=now(),
        deadline=now() + timedelta(minutes=5),
        metrics={},
    )
    db.add(row)
    result = _present(row, _order(rows + [row], host.state.get("last")).index(row) + 1)
    db.commit()
    return result


def _find(db, actor, oid, job_id):
    row = db.get(Job, job_id, populate_existing=True) if job_id else None
    if not row or (row.actor_id, row.project_id) != (actor.user_id, oid):
        raise HTTPException(404, "Job not available")
    return row


def _execute(db, actor, oid, cmd, profile, spec):
    host = _lock(db)
    rows = _order(_jobs(db, True), host.state.get("last"))
    row = _find(db, actor, oid, cmd.job_id)
    if row not in rows or row.status != "queued":
        result = _present(row)
        db.commit()
        return result
    if row != rows[0] or host.state.get("probe_until", "") > now().isoformat():
        return _present(row, rows.index(row) + 1)
    manifest = row.manifest
    frozen = cmd.model_copy(
        update={
            "selected": manifest["selected"],
            "tools": manifest["tools"],
            "force": manifest["force"],
        }
    )
    _, basis, lines = _snapshot(db, actor, oid, frozen, profile, spec)
    if row.basis != basis or spec["key"] != row.model_key:
        row.status = "stale"
        db.commit()
        raise HTTPException(409, "Local job scope changed")
    stamp = now()
    row.lease_until = stamp + timedelta(seconds=90)
    row.status = "running"
    queue_ms = round((stamp - utc(row.created_at)).total_seconds() * 1000)
    health = _health(host, spec["key"])
    host.state = {
        **host.state,
        "last": ([k for k in host.state.get("last", []) if k != str(oid)] + [str(oid)])[
            -32:
        ],
    }
    db.commit()
    start = monotonic()
    code = ""
    output = frozenset()
    timing = {
        "used_tool": bool(manifest["tools"]),
        "queue_ms": queue_ms,
        "generation_ms": 0,
        "validation_ms": 0,
        "identity_ms": 0,
        "cache": False,
    }
    try:
        rt.assert_health(health)
        verified = profile["data"]["verified"]
        rt.guard_memory(verified["required_mib"])
        if rt.identity(spec)[0] != verified["identity"]:
            raise rt.adapter.Unavailable("model_changed")
        timing["identity_ms"] = round((monotonic() - start) * 1000)
        # A claim consumes the one-use selected-span grant, even if inference fails.
        again = _find(db, actor, oid, cmd.job_id)
        if again.status != "running" or now() >= utc(again.deadline):
            raise rt.adapter.Unavailable("cancelled")
        current = _profile(db, actor, oid)[1]
        scope, live_pin, evidence = _snapshot(db, actor, oid, frozen, current, spec)
        if manifest["tools"]:
            if (
                manifest["tools"] != ["read_selected_quote"]
                or len("\n".join(evidence).encode()) > 4096
                or scope["span"] != manifest["span"]
            ):
                raise rt.adapter.Unavailable("expired")
            lines = evidence
        if live_pin != basis:
            raise rt.adapter.Unavailable("expired")
        db.rollback()
        previous = rt.cached(basis) if not manifest["force"] else None
        if previous is None:
            values, stats = rt.classify(spec, lines)
            timing["generation_ms"] = int(stats.get("generation_ms", 0))
            validate = monotonic()
            output = rt.validate(values, len(lines))
            timing["validation_ms"] = round((monotonic() - validate) * 1000)
        else:
            output = previous
            timing["cache"] = True
    except rt.adapter.Unavailable as exc:
        code = str(exc) if str(exc) in rt.SAFE else "invalid"
    except HTTPException:
        code = "expired"
    except (ValueError, KeyError, TypeError):
        code = "invalid"
    timing.update(total_ms=round((monotonic() - start) * 1000), reason=code)
    db.rollback()
    host = _lock(db)
    row = _find(db, actor, oid, cmd.job_id)
    if row.status != "running" or now() >= min(utc(row.deadline), utc(row.lease_until)):
        row.status = "cancelled" if row.status == "cancelling" else "expired"
        result = _present(row)
        db.commit()
        return result
    try:
        current = _profile(db, actor, oid)[1]
        if (
            _snapshot(db, actor, oid, frozen, current, _active_config(current))[1]
            != basis
        ):
            raise HTTPException(409, "Clause changed")
    except HTTPException:
        row.status = "stale"
        db.commit()
        raise
    _set_health(host, spec["key"], code)
    row.status = "fallback" if code else "complete"
    row.metrics = timing
    result = _present(row)
    db.commit()
    if not code:
        rt.remember(basis, output)
    matches = clauses.analyse("\n".join(lines), "rules")["matches"]
    rules = {(m["line"], m["topic"]) for m in matches}
    result.update(
        matches=[
            {
                "line": manifest["selected"][i - 1],
                "topic": topic,
                "rule": (i, topic) in rules,
                "model": (i, topic) in output,
            }
            for i, topic in sorted(rules | output)
        ],
        review_required=True,
        schema=rt.SCHEMA,
    )
    return result


def _experiment(db, actor, oid, cmd, opp, profile, spec):
    from app.services import commercial_v4_comparison as comparison
    from app.services.commercial_identity import require_role

    sid = opp.space_id
    require_role(db, sid, actor, "owner")
    settings = profile["data"]
    if not settings.get("active") or cmd.profile_revision != profile["revision"]:
        raise HTTPException(409, "Verify the active profile")
    if cmd.action == "compare":
        candidate = rt.configuration(rt.llama.NAME)
        _enabled(profile, spec, cmd)
        if (
            spec["runtime"] != "ollama"
            or not candidate["digest"]
            or not settings.get("verified")
        ):
            raise HTTPException(409, "No registered local candidate")
        host = _lock(db)
        if _jobs(db, True) or host.state.get("probe_until", "") > now().isoformat():
            raise HTTPException(409, "A local task is active")
        try:
            rt.assert_health(_health(host, spec["key"]))
            rt.assert_health(_health(host, candidate["key"]), True)
        except rt.adapter.Unavailable:
            raise HTTPException(409, "Probe cooldown") from None
        token = str(uuid4())
        host.state = {
            **host.state,
            "probe_token": token,
            "probe_until": (now() + timedelta(seconds=150)).isoformat(),
        }
        db.commit()
        report = None
        try:
            report = comparison.compare(spec, candidate)
            if (
                report["identities"]["current"]
                and settings["verified"]["identity"]
                != report["identities"]["current"]["identity"]
            ):
                report["blocked"].append("model_changed")
        except rt.adapter.Unavailable:
            raise HTTPException(409, "The fixed comparison does not fit") from None
        finally:
            host = _lock(db)
            if (
                host.state.get("probe_token") != token
                or host.state["probe_until"] <= now().isoformat()
            ):
                raise HTTPException(409, "Expired experiment")
            if report:
                for arm, config in (("current", spec), ("candidate", candidate)):
                    reason = report[arm]["rows"][0]["error"]
                    _set_health(host, config["key"], reason, True)
            host.state = {**host.state, "probe_token": "", "probe_until": ""}
            db.commit()
        next_data = {**settings, "comparison": report}
    else:
        if cmd.action == "activate_candidate":
            _enabled(profile, spec, cmd)
            report = settings.get("comparison")
            if (
                not report
                or report["blocked"]
                or report["manifest"] != comparison.MANIFEST
                or report["configs"]["current"] != spec
                or spec["runtime"] != "ollama"
                or datetime.fromisoformat(report["at"]) + timedelta(hours=24) < now()
            ):
                raise HTTPException(409, "Complete a passing paired comparison first")
            target = report["configs"]["candidate"]
            verified = report["identities"]["candidate"]
            prior = {"config": spec, "verified": settings["verified"]}
            next_data = {
                **settings,
                "config": target,
                "verified": verified,
                "prior_ollama": prior,
            }
        else:
            prior = settings.get("prior_ollama")
            if not prior or spec["runtime"] != rt.llama.NAME:
                raise HTTPException(409, "No previous Ollama profile")
            target = prior["config"]
            verified = prior["verified"]
            next_data = {**settings, **prior, "prior_ollama": None, "comparison": None}
        try:
            if rt.identity(target)[0] != verified["identity"]:
                raise rt.adapter.Unavailable("model_changed")
            rt.guard_memory(verified["required_mib"])
        except rt.adapter.Unavailable:
            raise HTTPException(
                409, "Local runtime identity or memory changed"
            ) from None
    clauses.snapshot(db, actor, oid, cmd)

    def apply(_, old):
        host = _lock(db)
        if _jobs(db, True) or host.state.get("probe_until", "") > now().isoformat():
            raise HTTPException(409, "A local task is active")
        if cmd.action != "compare":
            try:
                rt.assert_health(_health(host, next_data["config"]["key"]))
            except rt.adapter.Unavailable:
                raise HTTPException(409, "Candidate needs recovery") from None
        return next_data

    result = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=oid,
        kind=PROFILE,
        object_key=str(oid),
        command=cmd,
        expected=cmd.profile_revision,
        create_data=apply,
        role="owner",
    )
    return {
        "revision": result["revision"],
        "runtime": result["data"]["config"]["runtime"],
    }


def act(db, actor, oid, cmd):
    opp, profile = _profile(db, actor, oid)
    if cmd.action == "cancel":
        _lock(db)
        row = _find(db, actor, oid, cmd.job_id)
        if row.status in ("queued", "running"):
            row.status = "cancelling" if row.status == "running" else "cancelled"
        result = _present(row)
        db.commit()
        return result
    spec = _active_config(profile)
    if cmd.action == "rollback":
        return _migrate(db, actor, oid, cmd, opp, profile, spec)
    if cmd.action == "run":
        _enabled(profile, spec, cmd)
        return _execute(db, actor, oid, cmd, profile, spec)
    manifest, basis, lines = _snapshot(db, actor, oid, cmd, profile, spec)
    if cmd.action in {"compare", "activate_candidate", "restore_ollama"}:
        return _experiment(db, actor, oid, cmd, opp, profile, spec)
    if cmd.action == "preview":
        return {"manifest": manifest, "lines": lines, "basis": basis}
    if cmd.action == "migrate":
        return _migrate(db, actor, oid, cmd, opp, profile, rt.configuration())
    _enabled(profile, spec, cmd)
    if cmd.action == "probe":
        return _probe(db, actor, oid, cmd, opp, profile, spec)
    return _enqueue(db, actor, oid, cmd, profile, spec, manifest, basis)
