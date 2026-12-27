"""Read-only rehearsal, driven by live project grants. No provider input or external writes."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from app.services import commercial_business as business
from app.services import commercial_v4_methods as methods
from app.services import commercial_wave_coach_practice as practice
from app.services import commercial_wave_coach_trial as trials
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest as fingerprint_native
from app.services.commercial_wave_coach_case import (
    PATTERNS,
    Check,
    Model,
    fingerprint,
    mask,
)


class Train(Model):
    action: Literal["train"]
    answers: list[
        Literal[
            "S1",
            "S2",
            "S3",
            "S4",
            "P1",
            "P2",
            "P3",
            "P4",
            "D1",
            "D2",
            "D3",
            "D4",
            "C1",
            "C2",
            "C3",
            "C4",
        ]
    ] = Field(max_length=6)


class Experiment(Model):
    action: Literal["plan", "score"]
    trial: trials.Trial
    outcomes: trials.Outcomes | None = None


def experiment(opt, scope):
    if {row.assignment for row in opt.trial.tasks} != {"train", "blind"}:
        raise ValueError("both_groups_required")
    result = trials.plan(opt.trial)
    plan_key = fingerprint([scope, result["plan_sha256"]])
    if opt.action == "score":
        if not opt.outcomes or opt.outcomes.plan_sha256 != plan_key:
            raise HTTPException(409)
        observations = opt.outcomes.model_copy(
            update={"plan_sha256": result["plan_sha256"]}
        )
        report = trials.score(opt.trial, observations)
        return {**report, "plan_sha256": plan_key}
    if opt.outcomes:
        raise ValueError("unexpected_outcomes")
    # Only row numbers leave the trial. Never echo participant labels or blind prompts.
    people_index = {row.actor: i for i, row in enumerate(opt.trial.participants, 1)}
    tasks = {row.task: i for i, row in enumerate(opt.trial.tasks, 1)}
    return {
        "plan_sha256": plan_key,
        "kind": result["kind"],
        "schedule": [
            {**r, "actor": people_index[r["actor"]], "task": tasks[r["task"]]}
            for r in result["schedule"]
        ],
        "blocked": [
            {**r, "task": tasks[r["task"]], "collides": tasks[r["collides"]]}
            for r in result["blocked"][:100]
        ],
        "collision_count": len(result["blocked"]),
    }


def independent(auth, who, authors):
    if "manager" not in auth.roles or who in authors:
        return False
    for layer in (auth.org, auth.project):
        grant = layer.get("roles", {}).get(who, {}).get("manager", {})
        if grant.get("action") == "delegate" and grant.get("from_id") in authors:
            return False
    return True


def pool(db, actor, opp, wanted=None):
    who = str(actor.user_id)
    docs = records.documents(db, actor, opp.space_id, methods.KIND, opp.id)
    if not docs:
        return []
    ctx = methods._scope(db, actor, opp.id)
    _, board, auth = ctx
    _, entries = methods.lessons.entries(db, actor, opp)
    entries = {e["id"]: e for e in entries}
    rows = []
    for doc in docs:
        row = doc["data"]
        if row["status"] not in {"draft", "published"} or (
            who != row["editor"] and "manager" not in auth.roles
        ):
            continue
        key = fingerprint(
            [str(opp.space_id), str(opp.id), doc["id"], doc["revision"], row["source"]]
        )
        if wanted and key != wanted:
            continue
        entry = entries.get(row["entry"])
        if (
            not entry
            or entry["status"] != "approved"
            or row["source"] != fingerprint_native(entry)
            or not methods.lessons.current(db, actor, opp, entry, board, auth)
            or datetime.fromisoformat(row["expires"]) <= datetime.now(UTC)
            or row["editor_pin"] != auth.pin(row["editor"], row["editor_role"])
            or any(
                methods._roster(auth, uid) != pin
                for uid, pin in row["audience"].items()
            )
        ):
            continue
        if row["status"] == "published" and not methods._current(db, actor, ctx, row):
            continue
        can_check = independent(auth, who, {row["editor"], entry["author"]})
        header = {
            "method": key,
            "revision": doc["revision"],
            "job": row["job"],
            "stage": row["stage"],
            "region": row["region"],
            "state": row["status"],
            "independent": can_check,
        }
        if wanted:
            return header, row, ctx, doc["id"]
        rows.append(header)
    return rows


def check(db, actor, opp, opt):
    selected = pool(db, actor, opp, opt.method)
    if not selected:
        raise HTTPException(409)
    header, row, ctx, ident = selected
    _, board, auth = ctx
    terms = methods._terms(db, opp, board, auth)
    aliases = {category: list(opt.aliases.get(category, [])) for category in PATTERNS}
    aliases["project"].extend(x for x in [opp.title, board["signal"]["title"]] if x)
    aliases["person"].extend(u["name"] for u in auth.users.values() if u["name"])
    redactions = []
    risks = set(row["risk"]) | set(methods.flags(row["fields"], terms))
    safe = {}
    for field, value in row["fields"].items():
        text, spans = mask(value, aliases)
        if field in risks and not spans:
            spans = [(0, len(text), "unclassified")]
        redactions.extend(
            {"field": field, "start": a, "end": b, "category": c} for a, b, c in spans
        )
        safe[field] = text
    blockers = []
    if not header["independent"]:
        blockers.append("separation")
    if opt.industry != opt.target_industry:
        blockers.append("industry")
    if opt.scale != opt.target_scale:
        blockers.append("scale")
    if opt.target_job != row["job"]:
        blockers.append("job")
    if opt.situation in opt.forbidden:
        blockers.append("forbidden")
    if risks:
        blockers.append("rewrite")
    if any(f.revision != opt.method for f in opt.failures):
        blockers.append("unresolved_revision")
    if any(f.revision == opt.method for f in opt.failures):
        blockers.append("counterexample")
    history = methods._counts(db, opp.space_id).get((ident, header["revision"]), {})
    if history.get("rework"):
        blockers.append("rework")
    trace = [
        {
            "revision": f.revision,
            "record": fingerprint([str(opp.id), f.record]),
            "reason": f.reason,
        }
        for f in opt.failures
    ]
    who = str(actor.user_id)
    key = fingerprint(
        [
            who,
            auth.pin(who, "manager"),
            opp.revision,
            header,
            redactions,
            blockers,
            history,
            opt.model_dump(exclude={"checked", "confirm"}),
            safe,
        ]
    )
    if opt.confirm:
        if not header["independent"]:
            raise HTTPException(403)
        if key != opt.confirm or blockers:
            raise HTTPException(409)
        if sorted(opt.checked) != sorted(PATTERNS):
            raise ValueError("missing_category")
    elif opt.checked:
        raise ValueError("unchecked_preview")
    return {
        "header": header,
        "fingerprint": key,
        "redactions": redactions,
        "blockers": blockers,
        "trace": trace,
        "reviewed": bool(opt.confirm),
        "fields": safe if opt.confirm else None,
    }


def review(db, actor, oid, payload):
    opp = business._opportunity(db, actor, oid, "reviewer")
    action = payload.get("action")
    scope = [str(opp.space_id), str(oid), str(actor.user_id), opp.revision]
    if payload == {}:
        result = {"pool": pool(db, actor, opp), "practice": practice.train([])}
    elif action == "train":
        command = Train.model_validate(payload)
        result = practice.train(command.answers)
        if result.get("retry"):
            result = {**practice.train(result["accepted"]), **result}
    elif action == "check":
        opt = Check.model_validate(payload)
        result = check(db, actor, opp, opt)
        if opt.confirm:
            db.expire_all()
            current = business._opportunity(db, actor, oid, "reviewer")
            result = check(db, actor, current, opt)
    elif action in ("plan", "score"):
        result = experiment(Experiment.model_validate(payload), scope)
    elif payload == {"action": "exit"}:
        result = practice.exit_drill()
    else:
        raise ValueError("unknown_action")
    require_role(db, opp.space_id, actor, "reviewer")
    return {
        **result,
        "read_only": True,
        "auto_enable": False,
        "provider": "disconnected",
    }
