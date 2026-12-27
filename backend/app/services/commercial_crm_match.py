"""Read-only sandbox matching; decisions are local and unique by space/system/type/id."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID
import re

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.models.commercial_business import CommercialAccount
from app.models.commercial_work_record import WorkRecord as Record, WorkRecordRevision as Revision
from app.schemas.commercial_workspace import StrictModel
from app.services import (
    commercial_business as business,
    commercial_bid as bid,
    commercial_work_record as records,
)
from app.services.commercial_identity import utc, require_role
from app.services.commercial_runtime import digest
from app.services.commercial_pilot import lock_space

KIND = "crm_read_mapping"
REJECT = "crm_rejection"
TYPES = ("account", "opportunity")


class Decision(StrictModel):
    action: Literal["confirm", "reject"]
    object_type: Literal["account", "opportunity"]
    external_id: str = Field(min_length=1, max_length=120)
    snapshot: str = Field(pattern="^[a-f0-9]{64}$")
    idempotency_key: str = Field(min_length=1, max_length=120)


class Candidate(StrictModel):
    object_type: Literal["account", "opportunity"]
    external_id: str = Field(min_length=1, max_length=120)
    external_revision: int = Field(strict=True, ge=1)
    name: str = Field(min_length=1, max_length=240)
    owner: str = Field(min_length=1, max_length=100)
    updated_at: datetime
    account_ref: str | None = Field(None, max_length=120)
    lot_id: str | None = Field(None, max_length=240)
    identifier_scheme: str | None = Field(None, max_length=40)
    identifier_value: str | None = Field(None, max_length=240)
    branch: bool = Field(False, strict=True)


def granted(adapter, sid):
    try:
        return bool(
            adapter
            and adapter.environment in ("sandbox", "loopback")
            and re.fullmatch(r"[a-zA-Z0-9_.-]{1,48}", adapter.system)
            and all(adapter.allows(str(sid), key + "_lookup") is True for key in TYPES)
        )
    except Exception:
        return False


def basis(db, actor, oid):
    opp = business._opportunity(db, actor, oid, "reviewer")
    acc = db.get(CommercialAccount, opp.account_id, populate_existing=True)
    if not acc or acc.merged_into_id:
        raise HTTPException(409, "客户归属已变化")
    packages = bid.list_bids(db, actor, oid)["items"]
    lots = sorted({row["data"]["package_key"] for row in packages if not row["data"].get("terminated")})
    if not packages:
        legacy = business._signal(db, actor, opp.signal_id, opp.space_id)
        item = (legacy.get("project") or {}).get("package_key")
        if item:
            lots = [item]
    return opp.space_id, {
        "account": {
            "id": str(acc.id),
            "name": acc.name,
            "owner": str(acc.owner_id),
            "identifier_scheme": acc.identifier_scheme,
            "identifier_value": acc.identifier_value,
            "branch": bool(acc.parent_id),
            "revision": acc.revision,
            "created_at": utc(acc.created_at).isoformat(),
        },
        "opportunity": {
            "id": str(oid),
            "name": opp.title,
            "owner": str(opp.owner_id),
            "revision": opp.revision,
            "created_at": utc(opp.created_at).isoformat(),
        },
        "lots": lots,
    }


def saved(db, sid):
    return db.execute(
        select(Record.kind, Revision.data, Record.revision)
        .join(Revision, Revision.record_id == Record.id)
        .where(
            Record.space_id == sid, Record.kind.in_((KIND, REJECT)), Revision.revision == Record.revision
        )
    ).all()


def classify(local, row):
    if row["object_type"] == "opportunity":
        return (
            "exact"
            if row["account_ref"]
            and (row["lot_id"] in local["lots"] or not row["lot_id"] and not local["lots"])
            else "lot_mismatch"
        )
    account = local["account"]
    if row["branch"] != account["branch"]:
        return "hierarchy"
    if account["identifier_value"] and row["identifier_value"]:
        if row["identifier_scheme"] != account["identifier_scheme"]:
            return "scheme"
        return "exact" if row["identifier_value"] == account["identifier_value"] else "identifier_conflict"
    return "same_name" if account["name"] == row["name"] else "similar"


def query(db, actor, oid, adapter):
    sid, local = basis(db, actor, oid)
    if not granted(adapter, sid):
        return {"status": "unavailable", "items": []}
    system = adapter.system
    history = [(kind, m, v) for kind, m, v in saved(db, sid) if m["system"] == system]
    last = max(
        (m["checked_at"] for _, m, _ in history if m["local_id"] == local[m["object_type"]]["id"]),
        default=None,
    )
    outbound = {
        "account_name": local["account"]["name"],
        "identifier_scheme": local["account"]["identifier_scheme"],
        "identifier_value": local["account"]["identifier_value"],
        "opportunity_title": local["opportunity"]["name"],
        "lots": list(local["lots"]),
    }
    try:
        raw = adapter.candidates(str(sid), outbound)
        if not isinstance(raw, list) or len(raw) > 100:
            raise ValueError
        rows = []
        keys = set()
        for entry in raw:
            value = Candidate.model_validate({k: entry[k] for k in Candidate.model_fields if k in entry})
            identity = (value.object_type, value.external_id)
            if value.updated_at.utcoffset() is None or identity in keys:
                raise ValueError
            if value.object_type == "account" and (value.account_ref or value.lot_id):
                raise ValueError
            keys.add(identity)
            rows.append(value.model_dump(mode="json"))
        status = "ready"
    except Exception as exc:
        status = "timeout" if isinstance(exc, TimeoutError) else "invalid"
        rows = []
    db.expire_all()
    if not granted(adapter, sid) or adapter.system != system:
        return {"status": "unavailable", "items": []}
    if basis(db, actor, oid) != (sid, local):
        raise HTTPException(409, "核对期间本地资料已变化")
    if status != "ready":
        return {"status": status, "items": [], "last_checked": last}
    for row in rows:
        k = row["object_type"]
        key = row["external_id"]
        local_id = local[k]["id"]
        verdict = classify(local, row)
        other = sum(x["object_type"] == k and x["lot_id"] == row["lot_id"] for x in rows) > 1
        row["needs_ops"] = other or verdict != "exact"
        row["difference"] = verdict
        row["snapshot"] = digest([system, local["account"] if k == "account" else local, row])
        row["state"] = "candidate"
        for kind, old, ver in history:
            if old["external_id"] != key or old["object_type"] != k:
                continue
            if old["local_id"] != local_id or old["lot_id"] != row["lot_id"]:
                if kind == KIND:
                    row["state"] = "occupied"
                continue
            if kind == KIND:
                row["state"] = "confirmed" if old["snapshot"] == row["snapshot"] else "recheck"
                row["checked_at"] = old["checked_at"]
            elif old["snapshot"] == row["snapshot"] and row["state"] == "candidate":
                row["state"] = "rejected"
    ready = {r["external_id"] for r in rows if r["object_type"] == "account" and r["state"] == "confirmed"}
    # An adapter may return only a page of search hits. Consult the saved bindings
    # as well so a missing sibling cannot make a local account or lot appear free.
    occupied = {
        (m["object_type"], m["local_id"], m["lot_id"]): m["external_id"]
        for category, m, _ in history if category == KIND
    }
    for row in rows:
        kind = row["object_type"]
        assigned = occupied.get((kind, local[kind]["id"], row["lot_id"]))
        blockers = []
        if row["state"] == "occupied":
            blockers.append("external_taken")
        if assigned is not None and assigned != row["external_id"]:
            blockers.append("local_taken")
        if row["difference"] in ("hierarchy", "identifier_conflict", "lot_mismatch"):
            blockers.append(row["difference"])
        if kind == "opportunity" and row["account_ref"] not in ready:
            blockers.append("parent_pending")
        row["blockers"] = blockers
        row["can_confirm"] = row["state"] != "confirmed" and not blockers
        # Preserve the local decision as history, never present an opportunity as
        # currently verified if its parent has since changed or disappeared.
        row["verified_now"] = row["state"] == "confirmed" and not blockers
        row["alternatives"] = sum(
            r["object_type"] == kind and r["lot_id"] == row["lot_id"] and r["state"] != "rejected"
            for r in rows if r is not row
        )
    coverage = []
    for lot in local["lots"] or [None]:
        group = [r for r in rows if r["object_type"] == "opportunity" and r["lot_id"] == lot]
        status = (
            "verified" if any(r["verified_now"] for r in group)
            else "missing" if not group
            else "pending" if any(r["can_confirm"] for r in group)
            else "blocked"
        )
        coverage.append({"lot_id": lot, "status": status, "count": len(group)})
    rows.sort(key=lambda r: (TYPES.index(r["object_type"]), r["difference"] != "exact", r["external_id"]))
    return {"status": "ready", "system": system, "items": rows, "local": local, "last_checked": last, "coverage": coverage}


def decide(db, actor, oid, command, adapter):
    current = query(db, actor, oid, adapter)
    row = next(
        (
            r
            for r in current["items"]
            if r["object_type"] == command.object_type and r["external_id"] == command.external_id
        ),
        None,
    )
    if not row or row["snapshot"] != command.snapshot:
        raise HTTPException(409, "候选已过期，请重新核对")
    system = current["system"]
    local = current["local"]
    sid = business._opportunity(db, actor, oid, "reviewer").space_id
    lock_space(db, sid)
    db.expire_all()
    if not granted(adapter, sid) or adapter.system != system or basis(db, actor, oid) != (sid, local):
        db.rollback()
        raise HTTPException(409, "核对条件已变化")
    confirm = command.action == "confirm"
    if confirm and row["needs_ops"]:
        require_role(db, sid, actor, "editor")
    kind = KIND if confirm else REJECT
    local_id = local[command.object_type]["id"]
    key = digest(
        [system, command.object_type, command.external_id] + ([] if confirm else [local_id, row["lot_id"]])
    )
    found = records.documents(db, actor, sid, kind, object_key=key)
    old = found[0]["data"] if found else None
    if old and old["local_id"] == local_id and old["snapshot"] == command.snapshot:
        db.rollback()
        return {"state": "confirmed" if confirm else "rejected", "revision": found[0]["revision"]}
    if confirm and command.object_type == "opportunity":
        upstream = next(
            (
                r
                for r in current["items"]
                if r["object_type"] == "account" and r["external_id"] == row["account_ref"]
            ),
            None,
        )
        if not upstream or not any(
            kind == KIND and m["snapshot"] == upstream["snapshot"] and m["system"] == system
            for kind, m, _ in saved(db, sid)
        ):
            raise HTTPException(409, "客户映射已更改，请重新核对")
    if confirm and (
        not row["can_confirm"]
        or old
        and (
            old["local_id"] != local_id
            or old["lot_id"] != row["lot_id"]
            or row["external_revision"] <= old["external_revision"]
        )
    ):
        raise HTTPException(409, "存在归属冲突或客户尚未核对")
    if confirm:
        for category, prior, _ in saved(db, sid):
            if category != KIND or prior["system"] != system or prior["object_type"] != command.object_type:
                continue
            if (
                prior["local_id"] == local_id
                and prior["lot_id"] == row["lot_id"]
                and prior["external_id"] != command.external_id
            ):
                raise HTTPException(409, "同一客户或标包已关联其他编号")
    elif row["state"] == "confirmed":
        raise HTTPException(409, "不能在核对栏覆盖已确认映射")
    data = {
        "system": system,
        "object_type": command.object_type,
        "external_id": command.external_id,
        "local_id": local_id,
        "lot_id": row["lot_id"],
        "external_revision": row["external_revision"],
        "snapshot": command.snapshot,
        "reviewer_id": str(actor.user_id),
        "checked_at": datetime.now(UTC).isoformat(),
    }
    written = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=kind,
        object_key=key,
        command=command,
        expected=found[0]["revision"] if found else 0,
        role="reviewer",
        create_data=lambda *_: data,
    )
    return {"state": "confirmed" if confirm else "rejected", "revision": written["revision"]}
