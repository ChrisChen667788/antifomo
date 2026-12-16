"""Versioned memory connector permits supplement deployment bindings and source ACL."""

from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field, model_validator
from sqlalchemy import and_, or_, select

from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_work_record as records

Provider = Literal["memmy", "memos"]
Action = Literal["search", "publish", "delete"]


class ConnectorPermit(StrictModel):
    license_ref: str = Field(min_length=1, max_length=500)
    connector_version: str = Field(min_length=1, max_length=80)
    allowed_actions: list[Action] = Field(max_length=3)
    status: Literal["enabled", "disabled", "revoked"]
    reason: str = Field(min_length=1, max_length=500)
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)

    @model_validator(mode="after")
    def valid_actions(self):
        if len(set(self.allowed_actions)) != len(self.allowed_actions):
            raise ValueError("Duplicate connector action")
        if self.status == "enabled" and not self.allowed_actions:
            raise ValueError("An enabled connector needs at least one action")
        return self


def save(db, actor, space_id: UUID, provider: Provider, command: ConnectorPermit):
    return records.write(
        db,
        actor,
        space_id=space_id,
        opportunity_id=None,
        kind="memory_connector",
        object_key=provider,
        command=command,
        expected=command.expected_revision,
        role="owner",
        create_data=lambda *_: {
            "provider": provider,
            **command.model_dump(exclude={"expected_revision", "idempotency_key"}),
        },
    )


STOP = "memory_connector_stop"


class ProjectCommand(StrictModel):
    project_id: UUID
    binding_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    permit_revision: int = Field(ge=0)
    expected_revision: int = Field(ge=0)
    action: Literal["stop", "resume"]
    idempotency_key: str = Field(min_length=1, max_length=120)


def gates(db, space_id, provider, project_id):
    terms = [
        and_(
            WorkRecord.kind == "memory_connector",
            WorkRecord.object_key == provider,
            WorkRecord.opportunity_id.is_(None),
        )
    ]
    if project_id:
        terms.append(
            and_(
                WorkRecord.kind == STOP,
                WorkRecord.object_key == f"{provider}:{project_id}",
                WorkRecord.opportunity_id == project_id,
            )
        )
    rows = db.execute(
        select(WorkRecord.kind, WorkRecordRevision)
        .join(WorkRecord, WorkRecord.id == WorkRecordRevision.record_id)
        .where(
            WorkRecord.space_id == space_id, or_(*terms), WorkRecordRevision.revision == WorkRecord.revision
        )
        .execution_options(populate_existing=True)
    ).all()
    result = dict(rows)
    return result.get("memory_connector"), result.get(STOP)


def decision(db, space_id, provider, operation, *, project_id=None, binding_key=None):
    from app.services.commercial_connector_health import binding_hash

    permit, restriction = gates(db, space_id, provider, project_id)
    stamp = (permit.revision if permit else 0, restriction.revision if restriction else 0)
    if restriction and (
        restriction.data["stopped"]
        or not binding_key
        or binding_hash(binding_key) != restriction.data["binding_hash"]
    ):
        return False, stamp
    action = "publish" if operation == "add" else operation
    # Existing deployments still require explicit server configuration and organization permission.
    return (
        permit is None or permit.data["status"] == "enabled" and action in permit.data["allowed_actions"]
    ), stamp


def allowed(db, space_id, provider, operation, *, project_id=None, binding_key=None):
    return decision(db, space_id, provider, operation, project_id=project_id, binding_key=binding_key)[0]


def project_access(db, actor, sid, provider, project_id, runtime):
    from app.services.commercial_business import _opportunity
    from app.services.commercial_connector_health import binding_hash
    from app.services.commercial_identity import require_role

    require_role(db, sid, actor, "owner")
    if _opportunity(db, actor, project_id).space_id != sid:
        raise HTTPException(404, "项目不可见")
    matches = [
        binding_hash(b.effective_binding_key)
        for b in getattr(runtime, "bindings", ())
        if b.provider == provider and b.project_id == project_id and b.space_id == sid and b.enabled
    ]
    return matches[0] if len(matches) == 1 else None


def change_project(db, actor, sid, provider, command, runtime):
    from app.services.commercial_pilot import lock_space

    project_id = command.project_id
    binding = project_access(db, actor, sid, provider, project_id, runtime)
    if not binding or binding != command.binding_hash:
        raise HTTPException(409, "绑定已变化或未配置")
    lock_space(db, sid)

    def build(_, old):
        permit, _ = gates(db, sid, provider, None)
        revision = permit.revision if permit else 0
        if revision != command.permit_revision:
            raise HTTPException(409, "许可已变，请刷新")
        stop = command.action == "stop"
        if not stop and (
            not old.get("stopped")
            or revision <= old["permit_revision"]
            or not permit
            or permit.data["status"] != "enabled"
        ):
            raise HTTPException(409, "须重新取得本提供方的有效许可")
        if stop and old.get("stopped"):
            raise HTTPException(409, "项目已停用")
        return {"provider": provider, "stopped": stop, "binding_hash": binding, "permit_revision": revision}

    return records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=project_id,
        kind=STOP,
        object_key=f"{provider}:{project_id}",
        command=command,
        expected=command.expected_revision,
        role="owner",
        create_data=build,
    )


def project_report(db, actor, sid, provider, project_id, runtime):
    from app.models.commercial_memory_entities import (
        CommercialMemoryReceipt as Receipt,
    )
    from app.models.commercial_memory_entities import (
        CommercialMemoryRecord as Card,
    )
    from app.services.commercial_connector_health import binding_hash
    from app.services.commercial_memory import receipt_status

    binding = project_access(db, actor, sid, provider, project_id, runtime)
    permit, restriction = gates(db, sid, provider, project_id)
    revision = permit.revision if permit else 0
    data = restriction.data if restriction else {}
    stopped = bool(data.get("stopped"))
    items = []
    rows = db.scalars(
        select(Receipt)
        .join(Card, Card.id == Receipt.memory_id)
        .where(
            Card.space_id == sid,
            Card.project_id == project_id,
            Receipt.provider == provider,
            Receipt.status.in_(
                [
                    "dispatching",
                    "unknown",
                    "deleting",
                    "delete_unknown",
                    "delete_pending",
                    "deleted",
                    "deleted_verified",
                    "deleted_control_verified",
                    "cancelled",
                ]
            ),
        )
        .order_by(Receipt.id)
        .execution_options(populate_existing=True)
    )
    for receipt in rows:
        status = receipt_status(receipt)
        verified = receipt.status == "deleted_control_verified"
        if status == "cancelled" and not receipt.reconciliation_ref:
            continue
        checks = {"graph": verified, "vector": verified, "control": verified}
        if not verified and provider == "memos" and getattr(runtime, "inspection", None):
            checks = runtime.inspection(receipt)
        items.append(
            {
                "memory_id": str(receipt.memory_id),
                "operation": binding_hash(receipt.operation_key),
                "current_binding": binding_hash(receipt.binding_key) == binding,
                "status": status,
                "checks": checks if provider == "memos" else None,
            }
        )
    # Local-only diagnostics. Do not construct a transport or expose a target endpoint.
    deployment = None
    if provider == "memos" and binding:
        from app.services.commercial_runtime import digest
        selected = next(b for b in runtime.bindings if b.provider == provider and b.space_id == sid
                        and b.project_id == project_id and b.enabled)
        from app.models.commercial_workspace import OrganizationProfile
        profile = db.scalar(select(OrganizationProfile).where(OrganizationProfile.space_id == sid)
                            .execution_options(populate_existing=True))
        policy = profile.payload.get("memory_policy", {}) if profile else {}
        processing = bool(getattr(selected, "processing_authorized", False)) and policy.get("memos_enabled") is True
        stopped_or_changed = stopped or bool(restriction and data["binding_hash"] != binding)
        def enabled(action, flag):
            return bool(processing and not stopped_or_changed and getattr(selected, flag, False)
                        and (not permit or (permit.data["status"] == "enabled" and action in permit.data["allowed_actions"])))
        flags = dict(processing=processing,
                     publish=enabled("publish","record_export_enabled") and bool(getattr(selected,"approved_source_refs",())) and policy.get("team_promotion_enabled") is True,
                     search=enabled("search","query_export_enabled"),
                     add_mode=getattr(selected,"memos_add_mode",None),
                     search_mode=getattr(selected,"memos_search_mode",None))
        deployment = {**flags, "profile": digest([binding, revision, flags])}
    return {
        "deployment": deployment,
        "binding_hash": binding,
        "stopped": stopped,
        "binding_changed": bool(restriction and data["binding_hash"] != binding),
        "permit_revision": revision,
        "revision": restriction.revision if restriction else 0,
        "can_resume": bool(
            binding
            and stopped
            and revision > data["permit_revision"]
            and permit.data["status"] == "enabled"
        ),
        "receipts": items,
    }
