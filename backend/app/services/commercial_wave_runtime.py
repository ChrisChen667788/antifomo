"""Only the immutable eight-case batch can reach a pinned local model."""

from typing import Literal

from fastapi import HTTPException
from pydantic import Field, ValidationError

from app.review.references import Hex, Lot, Record
from app.services import commercial_business as business
from app.services import commercial_people as people
from app.services import commercial_v4_runtime as rt
from app.services import commercial_wave_runtime_lab as lab
from app.services.commercial_identity import require_role
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_wave_evidence import snapshot

Runtime = Literal["ollama", "llama.cpp"]


class Probe(Record):
    action: Literal["probe"]
    runtime: Runtime = "ollama"


class Run(Record):
    action: Literal["baseline", "compare", "rollback"]
    runtime: Runtime = "ollama"
    revision: int = Field(ge=0)
    request_key: str = Field(pattern=r"^[A-Za-z0-9_-]{8,80}$")


class Scoped(Record):
    lot: Lot
    revision: Hex


class Budget(Scoped):
    action: Literal["budget"]
    capacity: int = Field(default=rt.adapter._CONTEXT, ge=1, le=rt.adapter._CONTEXT)
    seconds_per_slice: int = Field(default=15, ge=1, le=3600)
    limit: int = Field(default=10, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class Verify(Scoped):
    action: Literal["verify"]
    items: list[dict] = Field(min_length=1, max_length=100)


class Claim(Record):
    ref: Hex
    document: Hex
    text_digest: Hex
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    currency: Literal["CNY", "EUR", "USD", "GBP"]
    amount_minor: int = Field(ge=0, lt=10**16)


def inspect(rows, items):
    lookup = {(r["ref"], r["document"], r["text_digest"]): r["text"] for r in rows}
    decisions = []
    for position, input_row in enumerate(items, 1):
        result = "invalid_schema"
        try:
            claim = Claim.model_validate(input_row)
        except ValidationError:
            pass
        else:
            text = lookup.get((claim.ref, claim.document, claim.text_digest))
            a, b = claim.start, claim.end
            if text is None or not 0 <= a < b <= len(text):
                result = "unverified_source"
            else:
                amount = claim.amount_minor
                value = f"{claim.currency} {amount // 100}.{amount % 100:02d}"
                exact = (
                    text[a:b] == value
                    and (not a or text[a - 1] in " \n\t:：(")
                    and (b == len(text) or text[b] in " \t\n;；。)")
                )
                result = "excerpt_only" if exact else "amount_mismatch"
        decisions.append({"line": position, "state": result, "approved": False})
    return {"review": decisions, "actions_created": 0}


def slices(rows, cmd):
    if len(rows) > 10000:
        raise HTTPException(409)
    batches = []
    skipped = []
    current = []
    for i, row in enumerate(rows, 1):
        text = row["text"]
        solo = rt.budget([text])
        if not solo["fits"] or solo["total"] > cmd.capacity:
            skipped.append({"line": i, "reason": "oversize"})
            continue
        budget = rt.budget([*current, text])
        if not current or not budget["fits"] or budget["total"] > cmd.capacity:
            if len(batches) >= cmd.limit:
                skipped.append({"line": i, "reason": "limit"})
                continue
            current = []
            budget = solo
            batches.append({"lines": []})
        current.append(text)
        batches[-1]["lines"].append(i)
        batches[-1]["upper_bound"] = budget["total"]
    return {
        "batches": batches,
        "skipped": skipped,
        "estimated_seconds": len(batches) * cmd.seconds_per_slice,
        "unit": "utf8-upper-bound/1",
        "count": len(rows),
        "offset": cmd.offset,
        "sources": [
            {k: r[k] for k in ("document", "text_digest", "ref", "text", "page")}
            for r in rows[cmd.offset : cmd.offset + 10]
        ],
    }


def document_review(db, actor, oid, cmd):
    lots = snapshot(db, actor, oid)
    if cmd.lot not in lots:
        raise HTTPException(403)
    revision, rows = lots[cmd.lot]
    if cmd.revision != revision:
        raise HTTPException(409)
    result = slices(rows, cmd) if isinstance(cmd, Budget) else inspect(rows, cmd.items)
    db.expire_all()
    current = snapshot(db, actor, oid)
    if cmd.lot not in current or current[cmd.lot][0] != revision:
        raise HTTPException(409)
    return result


def review(db, actor, oid, payload):
    action = payload.get("action")
    opp = business._opportunity(db, actor, oid, "reviewer")
    key = lab.scope(opp, actor)
    owner = people.admin(db, actor, opp.space_id)
    if payload == {}:
        try:
            lots = snapshot(db, actor, oid)
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409, 410, 422):
                raise
            lots = {}
        result = {
            "lots": [
                {"lot": lot, "revision": revision, "count": len(rows)}
                for lot, (revision, rows) in lots.items()
            ],
            "capacity": rt.adapter._CONTEXT,
            "owner": owner,
            "runtimes": [
                runtime
                for runtime in ("ollama", "llama.cpp")
                if owner and rt.configuration(runtime)["digest"]
            ],
            "status": lab.status(db, key),
        }
    elif action in ("budget", "verify"):
        cmd = (Budget if action == "budget" else Verify).model_validate(payload)
        result = document_review(db, actor, oid, cmd)
    elif action == "probe":
        require_role(db, opp.space_id, actor, "owner")
        result = lab.probe(rt.configuration(Probe.model_validate(payload).runtime))
    else:
        command = Run.model_validate(payload)
        if command.action != "baseline":
            require_role(db, opp.space_id, actor, "owner")
        require_open_space(db, opp.space_id)
        result = lab.execute(db, opp, actor, command, key)
        result["status"] = lab.status(db, key)
    business._opportunity(
        db,
        actor,
        oid,
        "owner" if action in ("probe", "compare", "rollback") else "reviewer",
    )
    return {
        **result,
        "native_available": True,
        "actions_created": 0,
        "project_material_sent": False,
    }
