"""Isolated team candidate for existing opportunities, never mounted on the public API."""

import os
import re
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import enterprise_actions
import enterprise_briefing
import enterprise_calibration
import enterprise_capacity
import enterprise_coach
import enterprise_commerce
import enterprise_crm
import enterprise_desk
import enterprise_estimate
import enterprise_fieldcheck
import enterprise_finder
import enterprise_fulfil
import enterprise_library
import enterprise_mutual
import enterprise_ops as ops
import enterprise_outlook
import enterprise_pilot
import enterprise_practicum
import enterprise_pursuit
import enterprise_region
import enterprise_response
import enterprise_rollout
import enterprise_scope
import enterprise_signoff
import enterprise_sourcing
import enterprise_strategy
import enterprise_success
import enterprise_tools
import enterprise_trace
import enterprise_variance
import enterprise_vocabulary
from app.api.commercial_bidroom import DB, Actor, BidRoute, private
from app.models.commercial_business import CommercialOpportunity
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_business as business
from app.services import commercial_people as people
from app.services import commercial_v5_org as org
from app.services import commercial_work_record as records
from app.services.commercial_identity import Principal, require_role
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space
from enterprise_chain import FIELD_LEVEL, journey, linked
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from guarded import digest
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, select
from sqlalchemy.exc import OperationalError

ROOT = Path(__file__).resolve().parent
PREFIX = "/api/commercial/opportunities/{oid}/enterprise"
VALUE_ACTIONS = {"compare_period", "attest_period", "replay_radar"}
MODULES = {
    "fieldcheck": enterprise_fieldcheck,
    "calibration": enterprise_calibration,
    "practicum": enterprise_practicum,
    "vocabulary": enterprise_vocabulary,
    "finder": enterprise_finder,
    "trace": enterprise_trace,
    "briefing": enterprise_briefing,
    "scope": enterprise_scope,
    "estimate": enterprise_estimate,
    "signoff": enterprise_signoff,
    "variance": enterprise_variance,
    "mutual": enterprise_mutual,
    "pilot": enterprise_pilot,
    "rollout": enterprise_rollout,
    "outlook": enterprise_outlook,
    "crm": enterprise_crm,
    "commerce": enterprise_commerce,
    "capacity": enterprise_capacity,
    "tools": enterprise_tools,
    "ops": ops,
    "region": enterprise_region,
    "desk": enterprise_desk,
    "coach": enterprise_coach,
    "pursuit": enterprise_pursuit,
    "response": enterprise_response,
    "fulfil": enterprise_fulfil,
    "actions": enterprise_actions,
    "sourcing": enterprise_sourcing,
    "strategy": enterprise_strategy,
    "success": enterprise_success,
    "library": enterprise_library,
}
FIELD_READS = {
    "fieldcheck": enterprise_fieldcheck.READS,
    "calibration": enterprise_calibration.READS,
    "practicum": enterprise_practicum.READS,
    "vocabulary": enterprise_vocabulary.READS,
    "finder": enterprise_finder.READS,
    "trace": enterprise_trace.READS,
    "briefing": enterprise_briefing.READS,
    "scope": enterprise_scope.READS,
    "estimate": enterprise_estimate.READS,
    "signoff": enterprise_signoff.READS,
    "variance": enterprise_variance.READS,
    "mutual": enterprise_mutual.READS,
    "pilot": enterprise_pilot.READS,
    "rollout": enterprise_rollout.READS,
    "outlook": enterprise_outlook.READS,
    "pursuit": {"brief", "window", "quality", "explain", "archive"},
    "response": enterprise_response.READS,
    "fulfil": set(),
    "actions": enterprise_actions.READS,
    "sourcing": enterprise_sourcing.READS,
    "strategy": enterprise_strategy.READS,
    "success": enterprise_success.READS,
    "library": enterprise_library.READS,
}
KINDS = {key: "enterprise_" + key for key in MODULES}
ASSETS = {
    "index.html": "text/html",
    "index.css": "text/css",
    "index.js": "text/javascript",
    "desk.css": "text/css",
    "coach.css": "text/css",
    **{k + ".css": "text/css" for k in FIELD_LEVEL},
    **{k + ".js": "text/javascript" for k in FIELD_LEVEL},
    **{
        k + ".js": "text/javascript"
        for k in ("crm", "commerce", "capacity", "region", "coach", "desk")
    },
}
READS = {
    "history",
    "proof",
    "lookup",
    "benchmark",
    "queue",
    "export",
    "drill",
    "restore",
    "preview",
    "trace",
    "inventory",
    "simulate",
    "close_check",
    "sensitivity",
    "replay_radar",
    "invoice",
}


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0, le=2147483647)
    basis: str = Field(pattern="^[0-9a-f]{64}$")
    idempotency_key: str = Field(pattern="^[a-zA-Z0-9_-]{12,64}$")
    cmd: dict = Field(min_length=1, max_length=50)


def deny(status=403, code="access_denied"):
    raise HTTPException(status, {"code": code})


def identity(db, actor, opp, region, *, directory=True):
    """Audience is internal. Reject externally bound accounts even with old editor ACLs."""
    sid = opp.space_id
    space = require_role(db, sid, actor, "editor")
    owner = str(space.owner_user_id)
    users = people.directory(db, actor, sid)
    orgr, roles = people.load(db, sid)
    pr, project = people.load(db, sid, opp.id)
    now = datetime.now(UTC)
    jobs = people.effective(users, roles, project, now)
    registry = org.state(db, actor, sid)
    external = {
        row["account"]
        for group in registry["data"].get("organizations", {}).values()
        for row in group["members"].values()
        if row["role"] == "partner"
    }
    uid = str(actor.user_id)
    editors = {}
    for key, person in users.items():
        if key in external or not jobs.get(key) or (not directory and key != uid):
            continue
        if key != uid:
            try:
                business._opportunity(
                    db,
                    Principal(UUID(key), persona=person["persona"]),
                    opp.id,
                    "editor",
                )
            except HTTPException as exc:
                if exc.status_code in (403, 404):
                    continue
                raise
        editors[key] = digest(
            [key, person["pin"], sorted(jobs[key]), orgr, pr, registry["revision"]]
        )
    if uid not in editors:
        deny()
    fields = {
        "revision": opp.revision,
        "title": opp.title,
        "stage": opp.stage,
        "next_action": opp.next_action,
    }
    ctx = {
        "space": str(sid),
        "project": str(opp.id),
        "actor": uid,
        "admins": [owner] if owner in editors else [],
        "editors": sorted(editors),
        "names": {k: users[k]["name"] for k in editors},
        "region": region,
        "now": now.isoformat(),
        "basis": digest([region, str(sid), str(opp.id), fields]),
        "_source": fields,
        "_tickets": editors,
    }
    return ctx


def key(ctx, module):
    # Never pool participant state between different comparison arms.
    if module == "practicum" and ctx.get("_generation", 18) >= 19:
        module = "practicum.19-20" if ctx["_generation"] >= 20 else "practicum.18-19"
    return digest([ctx["space"], ctx["project"], ctx["region"], module])


def partition(db, actor, opp, ctx):
    rows = db.execute(
        select(
            WorkRecord.kind,
            WorkRecord.object_key,
            WorkRecord.revision,
            WorkRecordRevision.data,
        )
        .join(
            WorkRecordRevision,
            and_(
                WorkRecordRevision.record_id == WorkRecord.id,
                WorkRecordRevision.revision == WorkRecord.revision,
            ),
        )
        .where(
            WorkRecord.space_id == opp.space_id,
            WorkRecord.opportunity_id == opp.id,
            WorkRecord.kind.in_(KINDS.values()),
            WorkRecord.object_key.in_([key(ctx, k) for k in MODULES]),
        )
    )
    index = {(kind, object_key): (rev, data) for kind, object_key, rev, data in rows}
    return {k: index.get((kind, key(ctx, k)), (0, {})) for k, kind in KINDS.items()}


def collect(db, actor, opp, ctx, generation):
    if ctx["actor"] not in ctx["admins"]:
        deny()
    items = []
    ids = db.scalars(
        select(CommercialOpportunity.id)
        .where(CommercialOpportunity.space_id == opp.space_id)
        .order_by(CommercialOpportunity.id)
        .limit(501)
    ).all()
    if len(ids) > 500:
        deny(413, "partition_limit")
    size = 0
    for oid in ids:
        # Fail closed on partial tenant access; never silently omit inaccessible rows.
        unit = business._opportunity(db, actor, oid, "owner")
        current = identity(db, actor, unit, ctx["region"], directory=False)
        state = partition(db, actor, unit, current)
        # Individual training histories never belong to an operations backup.
        state.pop("coach")
        state.pop("practicum")
        for k, level in FIELD_LEVEL.items():
            if generation < level and k in state:
                if state[k][0]:
                    deny(409, "requires_newer_reader")
                del state[k]
        if generation == 5:
            # Never project v6-only contents into the older backup channel. Refuse
            # an incomplete snapshot instead of silently losing later revisions.
            if (
                any(state[k][0] for k in ("tools", "desk", "region"))
                or "value_observation" in state["capacity"][1]
            ):
                deny(409, "requires_newer_reader")
            state = {k: state[k] for k in ops.MODULES}
        size += len(ops.raw(state))
        if size > 32 * 1024**2:
            deny(413, "partition_limit")
        items.append((str(oid), current["_source"], state))
    # V19 adds no module to the operational backup. Trial data remains excluded.
    return ops.snapshot(dict(ctx, _generation=18) if generation >= 19 else ctx, items)


def cross_sources(db, actor, ctx, rows, change):
    refs = set(rows["library"][1].get("sources", []))
    if change and change.cmd.get("action") == "connect_source":
        refs.add(change.cmd["project"])
    if len(refs) > 4:
        deny(422)
    peers = {}
    for ref in refs:
        if ref == ctx["project"]:
            continue
        try:
            oid = UUID(ref)
            source = business._opportunity(db, actor, oid, "editor")
            if str(source.space_id) != ctx["space"]:
                continue
            other = identity(db, actor, source, ctx["region"])
            data = partition(db, actor, source, other)
            peers[ref] = (linked(other, data), data["library"][1])
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
    return peers


def suggestions(db, actor, opp, ctx):
    # Use a bounded, complete window. A truncated majority cannot rule out a veto.
    ids = db.scalars(
        select(CommercialOpportunity.id)
        .join(WorkRecord, WorkRecord.opportunity_id == CommercialOpportunity.id)
        .where(
            WorkRecord.kind == KINDS["calibration"],
            WorkRecord.revision > 0,
            WorkRecord.space_id == opp.space_id,
            CommercialOpportunity.space_id == opp.space_id,
            CommercialOpportunity.id != opp.id,
        )
        .distinct()
        .order_by(CommercialOpportunity.id)
        .limit(31)
    ).all()
    if not 2 <= len(ids) <= 30:
        return []
    sources = []
    for oid in ids:
        try:
            peer = business._opportunity(db, actor, oid, "editor")
            other = identity(db, actor, peer, ctx["region"])
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
            continue
        other["_generation"] = ctx["_generation"]
        data = partition(db, actor, peer, other)
        if entry := enterprise_calibration.shared(other, data["calibration"][1]):
            sources.append(entry)
    return sources


def portfolio(db, actor, opp, ctx, module="actions"):
    """Limit displayed peers to authorized opportunities. Never write from this aggregate."""
    results = []
    ids = db.scalars(
        select(CommercialOpportunity.id)
        .join(WorkRecord, WorkRecord.opportunity_id == CommercialOpportunity.id)
        .where(
            WorkRecord.kind == KINDS[module],
            WorkRecord.revision > 0,
            WorkRecord.space_id == opp.space_id,
            CommercialOpportunity.space_id == opp.space_id,
            CommercialOpportunity.id != opp.id,
        )
        .distinct()
        .order_by(CommercialOpportunity.id)
    )
    for oid in ids:
        try:
            peer = business._opportunity(db, actor, oid, "editor")
            other = identity(db, actor, peer, ctx["region"])
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
            continue
        data = partition(db, actor, peer, other)
        other["_generation"] = ctx["_generation"]
        if not data[module][0]:
            continue
        if module == "variance":
            if (card := linked(other, data)["_variance"]) and card["lessons"]:
                if len(results) == 30:
                    return {"projects": results, "limited": True}
                results.append(card["lessons"])
            continue
        if module == "outlook":
            if len(results) == 29:
                return {"rows": results, "limited": True}
            results.append(
                enterprise_outlook.summary(linked(other, data), data[module][1])
            )
            continue
        info = enterprise_actions.summary(linked(other, data), data["actions"][1])
        if info["tasks"]:
            if len(results) == 30:
                return {"projects": results, "limited": True}
            results.append(info)
    return {"rows" if module == "outlook" else "projects": results, "limited": False}


def contextual(module, ctx, rows):
    if module in FIELD_LEVEL:
        return linked(ctx, rows)
    if module != "desk":
        return ctx
    return {
        **ctx,
        "_related": {
            name: rows[name][1] for name in ("crm", "commerce", "capacity", "ops")
        },
    }


def view(module, ctx, records_by_kind, result=None, *, generation=6):
    ctx = contextual(module, ctx, records_by_kind)
    rev, state = records_by_kind[module]
    ops_state = records_by_kind["ops"][1]
    ctx = {**ctx, "rev": rev, "readonly": ops_state.get("readonly", False)}
    info = {k: v for k, v in ctx.items() if not k.startswith("_")}
    info.update(title=ctx["_source"]["title"], stage=ctx["_source"]["stage"])
    if generation >= 7:
        info["journey"] = journey(ctx, records_by_kind, generation)
    if module == "ops":
        state = {**state, "queue": ops.queue(ctx, state)}
        state["jobs"] = {
            k: {
                field: value
                for field, value in row.items()
                if field not in ("authorization", "ticket")
            }
            for k, row in state.get("jobs", {}).items()
        }
    elif module == "capacity":
        state = enterprise_capacity.visible(ctx, state)
    elif module in ("desk", "coach", "region") or module in FIELD_LEVEL:
        state = MODULES[module].visible(ctx, state)
    # Build tool examples from the authenticated state, but never return tickets.
    examples = MODULES[module].examples(ctx, state)
    if generation == 5 and module == "capacity":
        state.pop("value_observation", None)
        examples = [x for x in examples if x["cmd"]["action"] not in VALUE_ACTIONS]
    if module == "tools":
        state = enterprise_tools.visible(ctx, state)
    return {
        "ctx": info,
        "state": state,
        "module": module,
        "result": result,
        "examples": examples,
    }


def process(
    db,
    actor,
    oid,
    region,
    module,
    change=None,
    *,
    generation=6,
    local_ranker=None,
    finder_model=None,
):
    if module not in MODULES or FIELD_LEVEL.get(module, 5) > generation:
        deny(404, "module_unknown")
    if (
        generation == 5
        and module == "capacity"
        and change
        and change.cmd.get("action") in tuple(VALUE_ACTIONS)
    ):
        deny(403)
    search = bool(
        generation >= 15
        and change
        and (
            (module == "fieldcheck" and change.cmd.get("action") == "compare")
            or (module == "practicum" and change.cmd.get("action") == "lookup")
            or (module == "finder" and change.cmd.get("action") in ("query", "replay"))
            or (module == "variance" and change.cmd.get("action") == "learn")
        )
    )
    advisory = search or bool(
        generation >= 10
        and change
        and (
            (module == "library" and change.cmd.get("action") == "order_selected")
            or (module == "outlook" and change.cmd.get("action") == "compare_signals")
        )
    )
    if change and not advisory:
        opp = locked_opp(db, actor, oid)
        require_open_space(db, opp.space_id)
    else:
        opp = business._opportunity(db, actor, oid, "editor")
    if advisory:
        require_open_space(db, opp.space_id)
    ctx = identity(db, actor, opp, region)
    ctx["_generation"] = generation
    rows = partition(db, actor, opp, ctx)
    if module == "actions":
        ctx["_portfolio"] = portfolio(db, actor, opp, ctx)
    if module == "library":
        ctx["_ranker"] = local_ranker
        ctx["_peers"] = cross_sources(db, actor, ctx, rows, change)
    if module == "outlook":
        ctx["_ranker"] = local_ranker
        if change and change.cmd.get("action") == "meeting":
            ctx["_forecasts"] = portfolio(db, actor, opp, ctx, "outlook")
    ctx["_finder_enabled"] = finder_model is not None
    if search:
        ctx["_finder_model"] = finder_model
        if (
            generation >= 19
            and module == "finder"
            and change.cmd.get("action") == "query"
            and not change.cmd.get("selected")
        ):
            ctx["_suggestions"] = suggestions(db, actor, opp, ctx)
    if search or (
        module == "variance" and change and change.cmd.get("action") == "learn"
    ):
        ctx["_lessons"] = portfolio(db, actor, opp, ctx, "variance")
    if not change:
        return view(module, ctx, rows, generation=generation)
    rev, state = rows[module]
    ctx["rev"] = rev
    cmd = change.cmd
    action = cmd.get("action")
    if not isinstance(action, str) or not re.fullmatch("[a-z][a-z0-9_]{0,39}", action):
        deny(422, "invalid_action")
    if len(ops.raw(cmd)) > 524288:
        deny(413, "command_too_large")
    if change.basis != ctx["basis"]:
        deny(409, "project_changed")
    maintenance = rows["ops"][1].get("readonly", False)
    if (
        maintenance
        and action not in FIELD_READS.get(module, READS)
        and (module, action) != ("ops", "maintenance")
    ):
        deny(423, "readonly")
    if change.revision != rev:
        # Never disclose an earlier response or accept a key reused for other content.
        existing = db.scalar(
            select(WorkRecordRevision.request_digest)
            .join(WorkRecord, WorkRecord.id == WorkRecordRevision.record_id)
            .where(
                WorkRecord.kind == KINDS[module],
                WorkRecord.space_id == opp.space_id,
                WorkRecord.opportunity_id == oid,
                WorkRecord.object_key == key(ctx, module),
                WorkRecordRevision.actor_id == actor.user_id,
                WorkRecordRevision.request_key == change.idempotency_key,
            )
        )
        if existing == records.digest(change.model_dump(mode="json")):
            return view(module, ctx, rows, {"replayed": True}, generation=generation)
        deny(409, "revision_changed")
    next_state = deepcopy(state)
    if module == "ops" and action in ("export", "drill", "restore"):
        if set(cmd) != (
            {"action", "package", "expected"} if action == "restore" else {"action"}
        ):
            deny(422, "invalid_action")
        snap = collect(db, actor, opp, ctx, generation)
        if action == "export":
            result = {"package": snap}
        else:
            prior = cmd.get("package", snap)
            if prior.get("schema") not in list(ops.SCHEMAS)[: generation - 4]:
                deny(409, "requires_newer_reader")
            result = ops.restore(
                prior,
                space=ctx["space"],
                region=region,
                expected=cmd.get("expected", snap["digest"]),
                current=snap,
            )
    else:
        if advisory:
            # The projection consists of copied values. Never hold the read transaction while waiting.
            db.rollback()
        context = contextual(module, ctx, rows)
        if search and module in ("fieldcheck", "practicum"):

            def practice_search(arm, question, role):
                if arm not in ("baseline", "candidate"):
                    deny(422, "invalid_arm")
                source = (
                    context
                    if arm == "candidate"
                    else dict(
                        context, _generation=generation - 1 if generation >= 19 else 16
                    )
                )
                return enterprise_finder.search(source, question, role)

            context["_practice_search"] = practice_search
        result = MODULES[module].run(context, next_state, cmd)
    if advisory:
        # The local worker may wait. Finish the read and verify the same evidence
        # under a new transaction before returning any citations.
        if next_state != state:
            deny(409, "read_only")
        db.rollback()
        fresh = business._opportunity(db, actor, oid, "editor")
        require_open_space(db, fresh.space_id)
        live = identity(db, actor, fresh, region)
        live["_generation"] = generation
        current = partition(db, actor, fresh, live)
        live.update(
            _generation=generation,
            _finder_enabled=finder_model is not None,
            _ranker=local_ranker,
            _peers=cross_sources(db, actor, live, current, None)
            if module == "library"
            else [],
        )
        if (
            live["basis"] != ctx["basis"]
            or live["_tickets"] != ctx["_tickets"]
            or current[module][0] != rev
            or (
                search
                and (
                    linked(live, current)["_vocabulary"]
                    != linked(ctx, rows)["_vocabulary"]
                    or linked(live, current)["_calibration"]
                    != linked(ctx, rows)["_calibration"]
                    or (
                        module == "fieldcheck"
                        and enterprise_fieldcheck.phase(live, current[module][1])
                        != "open"
                    )
                    or (
                        "_suggestions" in ctx
                        and suggestions(db, actor, fresh, live) != ctx["_suggestions"]
                    )
                    or portfolio(db, actor, fresh, live, "variance") != ctx["_lessons"]
                )
            )
            or (
                module == "library"
                and enterprise_library.pool(linked(live, current), current[module][1])
                != enterprise_library.pool(linked(ctx, rows), state)
            )
            or (
                module == "outlook"
                and not enterprise_outlook.same_signals(
                    linked(live, current), current[module][1], cmd["stamp"]
                )
            )
        ):
            deny(409, "authority_changed")
        return view(module, live, current, result, generation=generation)
    if next_state != state:
        if maintenance and (module, action) != ("ops", "maintenance"):
            deny(423, "readonly")
        if len(ops.raw(next_state)) > 2 * 1024**2:
            deny(413, "workspace_full")
        trial = {**rows, module: (rev + 1, next_state)}
        # Verify that the next UI and examples really serialize before committing.
        ops.raw(view(module, ctx, trial, result, generation=generation))

        def change_state(_, previous):
            if previous != state:
                deny(409, "revision_changed")
            live = identity(
                db, actor, business._opportunity(db, actor, oid, "editor"), region
            )
            if live["_tickets"] != ctx["_tickets"] or live["basis"] != ctx["basis"]:
                deny(409, "authority_changed")
            if module in FIELD_LEVEL:
                live["_generation"] = generation
                live_rows = partition(db, actor, opp, live)
                if any(
                    live_rows[k][0] != rows[k][0] for k in FIELD_LEVEL if k != module
                ):
                    deny(409, "upstream_changed")
                # records.write has already advanced this row's revision via CAS.
                # Its new payload is not inserted until this callback returns.
                live_rows[module] = (rev, previous)
                live["_generation"] = generation
                before = linked(ctx, rows)
                current = linked(live, live_rows)
                for upstream in (
                    "_pursuit",
                    "_response",
                    "_fulfil",
                    "_sourcing",
                    "_strategy",
                    "_success",
                    "_mutual",
                    "_pilot",
                    "_rollout",
                    "_outlook",
                    "_scope",
                    "_estimate",
                    "_signoff",
                    "_variance",
                    "_vocabulary",
                    "_finder",
                    "_trace",
                    "_briefing",
                    "_calibration",
                    "_rollout_started",
                    "_linked_stages",
                    "_origin_pins",
                    "_milestones",
                ):
                    if before[upstream] != current[upstream]:
                        deny(409, "authority_changed")
                if module == "library":
                    current["_peers"] = cross_sources(
                        db, actor, live, live_rows, change
                    )
                    if enterprise_library.pool(
                        current, next_state
                    ) != enterprise_library.pool(before, next_state):
                        deny(409, "authority_changed")
            return next_state

        records.write(
            db,
            actor,
            space_id=opp.space_id,
            opportunity_id=oid,
            kind=KINDS[module],
            object_key=key(ctx, module),
            command=change,
            expected=rev,
            create_data=change_state,
            role="editor",
        )
        fresh = business._opportunity(db, actor, oid, "editor")
        ctx = identity(db, actor, fresh, region)
        ctx["_generation"] = generation
        rows = partition(db, actor, fresh, ctx)
        ctx["_finder_enabled"] = finder_model is not None
        if module == "actions":
            ctx["_portfolio"] = portfolio(db, actor, fresh, ctx)
        if module == "library":
            ctx["_ranker"] = local_ranker
            ctx["_peers"] = cross_sources(db, actor, ctx, rows, None)
    return view(module, ctx, rows, result, generation=generation)


VERSIONS = {
    5: "5.49.0-alpha.1",
    6: "6.49.0-alpha.1",
    7: "7.49.0-alpha.1",
    8: "8.49.0-alpha.1",
    9: "9.49.0-alpha.1",
    10: "10.49.0-alpha.1",
    11: "11.49.0-alpha.1",
    12: "12.49.0-alpha.1",
    13: "13.49.0-alpha.1",
    14: "14.49.0-alpha.1",
    15: "15.49.0-alpha.1",
    16: "16.49.0-alpha.1",
    17: "17.49.0-alpha.1",
    18: "18.49.0-alpha.1",
    19: "19.0.0-alpha.7",
    # Preserve generation 20's wire schema and storage keys for existing trials.
    20: "24.49.0-alpha.3",
}


def growth_app():
    return create_app(generation=9)


def operations_app():
    from enterprise_order import configured

    return create_app(generation=10, local_ranker=configured())


def evaluation_app():
    from enterprise_order import configured

    return create_app(generation=11, local_ranker=configured())


def assurance_app():
    from enterprise_order import configured

    return create_app(generation=12, local_ranker=configured())


def pricing_app():
    from enterprise_order import configured

    return create_app(generation=13, local_ranker=configured())


def resolution_app():
    from enterprise_order import configured

    return create_app(generation=14, local_ranker=configured())


def retrieval_app():
    from enterprise_finder_bge import local_model
    from enterprise_order import configured

    return create_app(
        generation=15, local_ranker=configured(), finder_model=local_model()
    )


def briefing_app():
    from enterprise_finder_bge import local_model
    from enterprise_order import configured

    return create_app(
        generation=16, local_ranker=configured(), finder_model=local_model()
    )


def semantic_app():
    from enterprise_finder_bge import local_model
    from enterprise_order import configured

    return create_app(
        generation=17, local_ranker=configured(), finder_model=local_model()
    )


def learning_app():
    from enterprise_finder_bge import local_model
    from enterprise_order import configured

    return create_app(
        generation=18, local_ranker=configured(), finder_model=local_model()
    )


def structured_app():
    from enterprise_finder_bge import local_model
    from enterprise_order import configured

    return create_app(
        generation=20, local_ranker=configured(), finder_model=local_model()
    )


def reliability_app():
    from enterprise_finder_bge import local_model
    from enterprise_order import configured

    return create_app(
        generation=19, local_ranker=configured(), finder_model=local_model()
    )


def bid_app():
    return create_app(generation=7)


def field_app():
    return create_app(generation=8)


def commercial_app():
    """V5 permits plugin inventory only. The newer execution protocol is not implicit."""
    return create_app(generation=5)


def create_app(
    region=None, *, generation=6, spaces=None, local_ranker=None, finder_model=None
):
    if finder_model is not None and (
        generation not in (15, 16, 17, 18, 19, 20) or not callable(finder_model)
    ):
        raise ValueError("invalid_finder_model")
    if local_ranker is not None and (
        generation not in (8, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20)
        or not callable(local_ranker)
    ):
        raise ValueError("invalid_local_ranker")
    if generation not in VERSIONS:
        raise ValueError("invalid_generation")
    region = region or os.getenv("AF_ENTERPRISE_REGION", "LOCAL")
    if spaces is None:
        spaces = [
            v.strip()
            for v in os.getenv("AF_ENTERPRISE_SPACES", "").split(",")
            if v.strip()
        ]
    allowed = frozenset(str(UUID(str(s))) for s in spaces)
    if not allowed and region != "LOCAL":
        raise ValueError("region_requires_explicit_spaces")
    if not re.fullmatch("[A-Z][A-Z0-9_-]{1,15}", region):
        raise ValueError("invalid_region")
    app = FastAPI(
        title="Anti-FOMO Enterprise",
        version=VERSIONS[generation],
        docs_url=None,
        openapi_url=None,
        redoc_url=None,
        redirect_slashes=False,
    )

    @app.middleware("http")
    async def privacy(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "private, no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "X-AF-Region": region,
                "X-AF-Contract": app.version,
                "Content-Security-Policy": "default-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'",
            }
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": {"code": "invalid_request"}}, status_code=422)

    @app.get("/console")
    def console():
        return asset("index.html")

    @app.get("/assets/{filename}")
    def asset(filename: str):
        if filename not in ASSETS:
            deny(404, "unknown_asset")
        return Response(
            (ROOT / ("enterprise_" + filename)).read_bytes(),
            media_type=ASSETS[filename],
        )

    router = APIRouter(
        prefix=PREFIX, dependencies=[Depends(private)], route_class=BidRoute
    )

    def request(db, actor, oid, module, change=None):
        try:
            if (
                allowed
                and str(
                    db.scalar(
                        select(CommercialOpportunity.space_id).where(
                            CommercialOpportunity.id == oid
                        )
                    )
                )
                not in allowed
            ):
                deny(403)
            if generation == 5 and module in {"desk", "region", "coach"}:
                deny(404)
            if generation == 5 and module == "tools":
                if change and change.cmd.get("action") != "inventory":
                    deny(403)
                data = process(
                    db, actor, oid, region, module, change, generation=generation
                )
                data["state"] = {}
                data["examples"] = [
                    item
                    for item in data["examples"]
                    if item["cmd"]["action"] == "inventory"
                ]
                return data
            return process(
                db,
                actor,
                oid,
                region,
                module,
                change,
                generation=generation,
                local_ranker=local_ranker,
                finder_model=finder_model,
            )
        except HTTPException as exc:
            return JSONResponse(
                {
                    "detail": {
                        "code": {
                            401: "session",
                            403: "forbidden",
                            409: "conflict",
                            423: "readonly",
                            413: "size",
                            404: "not_found",
                        }.get(exc.status_code, "invalid")
                    }
                },
                status_code=exc.status_code,
            )
        except OperationalError:
            db.rollback()
            deny(409, "busy")
        except (
            KeyError,
            TypeError,
            ValueError,
            IndexError,
            StopIteration,
            AttributeError,
            ArithmeticError,
            RecursionError,
        ):
            db.rollback()
            deny(422, "invalid_or_out_of_scope")

    @router.get("/{module}")
    def show(oid: UUID, module: str, db: DB, actor: Actor):
        return request(db, actor, oid, module)

    @router.post("/{module}")
    def command(oid: UUID, module: str, change: Change, db: DB, actor: Actor):
        return request(db, actor, oid, module, change)

    app.include_router(router)
    return app
