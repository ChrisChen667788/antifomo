"""Load only an explicitly selected private server JSON file; never CLI config."""
from __future__ import annotations

import json
import os
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.commercial_memory import MemOSAbsenceProof, SourceGuard
from app.services.commercial_memory_bridge import CommercialMemoryRuntime, SubjectSourceGuard
from app.services.commercial_memory_transport import MemoryBindingSettings


class MemoryConfigurationError(ValueError):
    pass


class ReconciliationGrant(BaseModel):
    """An administrator's externally verified, expiring proof; never an API body."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    memory_id: UUID
    binding_key: str = Field(min_length=1, max_length=128)
    operation_key: str = Field(min_length=1, max_length=128)
    proof_ref: str = Field(min_length=1, max_length=120)
    remote_ids: tuple[str, ...] = Field(default=(), max_length=100)
    confirmed_absent: bool = False
    inspected_remote_ids: tuple[str, ...] = Field(default=(), max_length=100)
    graph_evidence_ref: str = Field(default="", max_length=240)
    vector_evidence_ref: str = Field(default="", max_length=240)
    expires_at: datetime

    @model_validator(mode="after")
    def validate_proof(self):
        import re
        if bool(self.remote_ids) == self.confirmed_absent or self.expires_at.tzinfo is None:
            raise ValueError("A targeted result and timezone-aware expiry are required.")
        if any(not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", value) for value in (*self.remote_ids, *self.inspected_remote_ids)):
            raise ValueError("Invalid remote ID.")
        return self


class MemoryRuntimeConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal[1] = 1
    bindings: tuple[MemoryBindingSettings, ...] = Field(default=(), max_length=100)
    opportunity_projects: dict[UUID, UUID] = Field(default_factory=dict)
    reconciliation_grants: tuple[ReconciliationGrant, ...] = Field(default=(), max_length=100)

    @model_validator(mode="after")
    def validate_unique_bindings(self):
        keys, scopes = set(), set()
        for setting in self.bindings:
            scope = (setting.provider, setting.space_id, setting.project_id, setting.owner_user_id)
            if setting.binding_key in keys or scope in scopes:
                raise ValueError("Duplicate memory binding key or scope.")
            keys.add(setting.binding_key)
            scopes.add(scope)
        return self


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise MemoryConfigurationError("duplicate_memory_configuration_key")
        result[key] = value
    return result


def load_memory_runtime(config_path: str | Path | None = None, *, source_guard: SourceGuard | None = None,
                        source_subject_allowed: SubjectSourceGuard | None = None) -> CommercialMemoryRuntime:
    """Validate configuration without constructing transports or making requests.

    The caller passes COMMERCIAL_MEMORY_CONFIG_PATH explicitly. Empty means local-only.
    Errors deliberately omit file contents, secret values and validation input echoes.
    """
    if config_path is None or not str(config_path).strip():
        return CommercialMemoryRuntime(source_guard=source_guard, source_subject_allowed=source_subject_allowed)
    try:
        path = Path(config_path).expanduser().resolve(strict=True)
        if path.suffix.lower() != ".json" or any(part in {".memos", ".memmy"} for part in path.parts):
            raise MemoryConfigurationError("personal_cli_configuration_not_allowed")
        metadata = path.stat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > 131_072:
            raise MemoryConfigurationError("invalid_memory_configuration_file")
        if os.name == "posix" and metadata.st_mode & 0o077:
            raise MemoryConfigurationError("memory_configuration_requires_private_file_permissions")
        with path.open("rb") as handle:
            raw = handle.read(131_073)
        if len(raw) > 131_072:
            raise MemoryConfigurationError("memory_configuration_too_large")
        parsed = json.loads(raw, object_pairs_hook=_unique_object)
        configuration = MemoryRuntimeConfiguration.model_validate(parsed)
    except MemoryConfigurationError:
        raise
    except (OSError, ValueError, TypeError):
        raise MemoryConfigurationError("invalid_memory_server_configuration") from None

    def reconciliation_guard(db, principal, scope, receipt, proof_ref, remote_ids, confirmed_absent):
        current = datetime.now(UTC)
        for grant in configuration.reconciliation_grants:
            if not (
                grant.memory_id == receipt.memory_id and grant.binding_key == receipt.binding_key
                and grant.operation_key == receipt.operation_key and grant.proof_ref == proof_ref
                and grant.expires_at.astimezone(UTC) > current and grant.confirmed_absent == confirmed_absent
                and set(grant.remote_ids) == set(remote_ids or [])
            ):
                continue
            if confirmed_absent and receipt.provider == "memos":
                proof = MemOSAbsenceProof(
                    grant.memory_id, grant.binding_key, grant.operation_key, grant.inspected_remote_ids,
                    grant.graph_evidence_ref, grant.vector_evidence_ref,
                )
                if proof.covers(receipt):
                    return proof
            else:
                return True
        return False

    return CommercialMemoryRuntime(source_guard=source_guard, source_subject_allowed=source_subject_allowed,
        bindings=configuration.bindings, opportunity_projects=tuple(configuration.opportunity_projects.items()),
        reconciliation_guard=reconciliation_guard if configuration.reconciliation_grants else None)
