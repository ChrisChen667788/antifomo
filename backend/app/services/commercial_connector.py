"""Versioned memory connector permits supplement deployment bindings and source ACL."""

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator
from sqlalchemy import select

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


def allowed(db, space_id, provider, operation):
    row = db.scalar(
        select(WorkRecordRevision)
        .join(WorkRecord, WorkRecord.id == WorkRecordRevision.record_id)
        .where(
            WorkRecord.space_id == space_id,
            WorkRecord.kind == "memory_connector",
            WorkRecord.object_key == provider,
            WorkRecord.opportunity_id.is_(None),
            WorkRecordRevision.revision == WorkRecord.revision,
        )
        .execution_options(populate_existing=True)
    )
    if row is None:
        # Existing configured deployments keep their stricter environment/organization approval path.
        return True
    action = "publish" if operation == "add" else operation
    return row.data["status"] == "enabled" and action in row.data["allowed_actions"]
