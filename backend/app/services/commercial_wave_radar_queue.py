"""One owner-scoped TED queue per member and space.

Only explicitly confirmed 'advance' and 'retry' actions contact TED. The durable claim
is committed first; an uncertain request is never re-issued on normal continuation.
"""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.services import commercial_ted_search as ted
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_r7_radar import writable
from app.services.commercial_runtime import digest
from app.services.commercial_wave_radar_regions_report import (
    MAX_REQUESTS,
    Code,
    Plan,
    report,
)

KIND = "wave_ted_batch"
ACTIONS = {"queue", "plan", "advance", "pause", "resume", "retry", "abandon", "filter"}
LEASE_SECONDS = 120


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Version(Strict):
    revision: int = Field(ge=0)
    idempotency_key: str = Field(
        min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$"
    )


class Setup(Version):
    plan: Plan
    budget: int = Field(ge=1, le=24)
    confirmed: StrictBool


class Advance(Version):
    confirmed: StrictBool


class Filter(Strict):
    revision: int = Field(ge=1)
    include: list[Code] = Field(max_length=250)
    exclude: list[Code] = Field(max_length=250)


class Save(Version):
    action: str
    params_hash: str


def ensure(ok, code="queue_changed"):
    if not ok:
        raise HTTPException(409, {"code": code})


def current(db, actor, sid):
    require_role(db, sid, actor, "editor")
    key = digest([str(actor.user_id), str(sid)])
    rows = records.documents(db, actor, sid, KIND, object_key=key)
    if not rows:
        return key, 0, {}
    row = rows[0]
    ensure(row["actor_id"] == str(actor.user_id))
    return key, row["revision"], row["data"]


def initial(cmd):
    if not cmd.confirmed:
        raise ValueError("confirmation")
    plan = cmd.plan
    cells = {
        key: {
            "state": "skipped" if plan.skipped(key) else "pending",
            "pages": [],
            "items": [],
            "total": None,
        }
        for key in plan.cell_keys()
    }
    sentinels = sum(cell["state"] == "pending" for cell in cells.values())
    if sentinels * plan.pages != cmd.budget:
        raise ValueError("confirmation mismatch")
    return {
        "plan": plan.model_dump(mode="json"),
        "budget": cmd.budget,
        "cells": cells,
        "active": None,
        "paused": False,
        "attempts": 0,
        "id": str(uuid4()),
    }


def key_for(data, retry=False):
    states = {"failed", "limited"} if retry else {"pending", "partial"}
    # Use plan order, independent of the JSON map order in a particular database.
    candidates = (
        key
        for key in Plan.model_validate(data["plan"]).cell_keys()
        if data["cells"][key]["state"] in states
    )
    return min(candidates, key=lambda k: len(data["cells"][k]["pages"]), default=None)


def describe(version, data, selection=None):
    if not data:
        return {"revision": 0, "batch": None}
    plan = Plan.model_validate(data["plan"])
    snapshot = report(
        plan,
        data["cells"],
        selection.include if selection else (),
        selection.exclude if selection else (),
    )
    active = data["active"]
    return {
        "revision": version,
        "batch": {
            "id": data["id"],
            "plan": data["plan"],
            "budget": data["budget"],
            "attempts": data["attempts"],
            "paused": data["paused"],
            "active": active["key"] if active else None,
            "can_abandon": bool(
                active and datetime.fromisoformat(active["until"]) <= datetime.now(UTC)
            ),
            "pending": key_for(data),
            "retry": key_for(data, True) if data["attempts"] < MAX_REQUESTS else None,
            "cooldown_seconds": ted.COOLDOWN_SECONDS,
            **snapshot,
        },
    }


def persist(db, actor, sid, key, action, cmd, new_data):
    writable(db, sid)
    event = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=KIND,
        object_key=key,
        role="editor",
        expected=cmd.revision,
        command=Save(
            action=action,
            params_hash=digest(cmd.model_dump(mode="json")),
            revision=cmd.revision,
            idempotency_key=cmd.idempotency_key,
        ),
        create_data=lambda _id, _old: deepcopy(new_data),
    )
    # Replaying a claim must never issue another external call, even if two
    # transactions raced at the same input revision.
    ensure(event["data"] == new_data)
    return event["revision"]


def query(data, cell):
    region, day = cell.split("/")
    plan = data["plan"]
    return ted.Search(
        action="ted_search",
        country=region,
        since=day,
        until=day,
        cpv=plan["cpv"],
        limit=plan["limit"],
        page=len(data["cells"][cell]["pages"]) + 1,
        confirmed=True,
    )


def absorb(target, result, cap):
    if target["total"] is not None and target["total"] != result["total"]:
        target.update(state="changed", error="total_changed")
        return
    seen = {item["number"] for item in target["items"]}
    fresh = [item for item in result["items"] if item["number"] not in seen]
    # Do not commit arbitrarily large dictionaries returned by a provider.
    if any(len(item["codes"]) > 48 for item in fresh):
        target.update(state="limited", error="classifications_limit")
        return
    target["total"] = result["total"]
    target["items"].extend(fresh)
    target["pages"].append(
        {
            "page": result["page"],
            "sha256": result["response_sha256"],
            "retrieved": result["retrieved"],
            "duplicates": result["duplicates"] + len(result["items"]) - len(fresh),
            "invalid": result["invalid"],
        }
    )
    target.pop("error", None)
    if not result["total"]:
        state = "empty"
    elif result["short_page"]:
        state = "short"
    elif result["truncated"]:
        state = "partial" if result["page"] < cap else "capped"
    else:
        state = (
            "check"
            if any(p["duplicates"] or p["invalid"] for p in target["pages"])
            else "complete"
        )
    target["state"] = state


def advance(db, actor, sid, key, action, cmd, data):
    if not cmd.confirmed:
        raise ValueError("confirmation")
    ensure(not data["paused"] and data["attempts"] < MAX_REQUESTS)
    cell = key_for(data, retry=action == "retry")
    ensure(cell, "nothing_to_read")
    q = query(data, cell)
    ensure(q.page <= data["plan"]["pages"])
    lease = ted.lease.describe(db, actor, datetime.now(UTC), provider=ted.PROVIDER)
    if lease:
        raise HTTPException(429, {"code": "ted_limited", "until": lease["until"]})
    claim = str(uuid4())
    data["attempts"] += 1
    data["active"] = {
        "key": cell,
        "id": claim,
        "until": (datetime.now(UTC) + timedelta(seconds=LEASE_SECONDS)).isoformat(),
    }
    reserved = persist(db, actor, sid, key, action, cmd, data)
    target = data["cells"][cell]
    try:
        result = ted.search(db, actor, sid, q)
    except HTTPException as exc:
        if exc.status_code not in {429, 409, 502}:
            raise
        state = {429: "limited", 409: "changed", 502: "failed"}[exc.status_code]
        target.update(
            state=state,
            error={429: "provider_cooldown", 409: "page_changed", 502: "unavailable"}[
                exc.status_code
            ],
        )
    else:
        absorb(target, result, data["plan"]["pages"])
    # If a concurrent caller won the first compare-and-swap, it owns this work.
    _, revision, latest = current(db, actor, sid)
    ensure(revision == reserved and (latest.get("active") or {}).get("id") == claim)
    data["active"] = None
    done = Version(revision=reserved, idempotency_key="done_" + claim)
    rev = persist(db, actor, sid, key, "finish", done, data)
    return describe(rev, data)


def execute(db, actor, sid, action, params):
    key, version, saved = current(db, actor, sid)
    if action == "queue":
        Strict.model_validate(params)
        return describe(version, saved)
    if action == "filter":
        selected = Filter.model_validate(params)
        ensure(version == selected.revision)
        return describe(version, saved, selected)
    cls = (
        Setup
        if action == "plan"
        else Advance
        if action in {"advance", "retry"}
        else Version
    )
    cmd = cls.model_validate(params)
    ensure(cmd.revision == version)
    data = deepcopy(saved)
    if action == "abandon":
        active = data.get("active")
        ensure(active and datetime.fromisoformat(active["until"]) <= datetime.now(UTC))
        data["cells"][active["key"]].update(state="failed", error="interrupted")
        data["active"] = None
    else:
        ensure(not data.get("active"), "batch_in_progress")
        if action == "plan":
            data = initial(cmd)
        else:
            ensure(data)
            if action in ("advance", "retry"):
                return advance(db, actor, sid, key, action, cmd, data)
            ensure(
                action in {"pause", "resume"} and data["paused"] == (action == "resume")
            )
            data["paused"] = action == "pause"
    return describe(persist(db, actor, sid, key, action, cmd, data), data)
