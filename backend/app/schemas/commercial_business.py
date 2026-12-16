from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import Field, model_validator
from app.schemas.commercial_workspace import StrictModel


class EvidenceRef(StrictModel):
    signal_id: UUID
    revision_id: UUID
    span_id: UUID
    quote: str = Field(min_length=1, max_length=2000)


class AccountCreate(StrictModel):
    space_id: UUID
    name: str = Field(min_length=1, max_length=240)
    signal_ids: list[UUID] = Field(default_factory=list, max_length=30)
    identifier_scheme: Literal['cn_uscc', 'uscc', 'registration', 'official_uri'] | None = None
    identifier_value: str | None = Field(default=None, min_length=1, max_length=240)
    parent_id: UUID | None = None
    legacy_slug: str | None = Field(default=None, max_length=240)
    idempotency_key: str = Field(min_length=1, max_length=120)

    @model_validator(mode='after')
    def identifier_pair(self):
        if bool(self.identifier_scheme) != bool(self.identifier_value):
            raise ValueError('Both identifier scheme and value are required')
        return self


class AccountMerge(StrictModel):
    target_id: UUID
    expected_revision: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=2000)
    idempotency_key: str = Field(min_length=1, max_length=120)


class Reason(StrictModel):
    reason: str = Field(min_length=1, max_length=2000)


class OpportunityCreate(StrictModel):
    space_id: UUID
    account_id: UUID
    signal_id: UUID
    title: str = Field(min_length=1, max_length=240)
    owner_id: UUID
    next_action: str = Field(min_length=1, max_length=2000)
    reason: str = Field(min_length=1, max_length=2000)
    deadline: datetime | None = None
    idempotency_key: str = Field(min_length=1, max_length=120)

    @model_validator(mode='after')
    def aware_date(self):
        if self.deadline and not self.deadline.tzinfo:
            raise ValueError('Deadline must include timezone')
        return self


class OpportunityUpdate(StrictModel):
    expected_revision: int = Field(ge=1)
    owner_id: UUID | None = None
    next_action: str | None = Field(default=None, min_length=1, max_length=2000)
    deadline: datetime | None = None

    @model_validator(mode='after')
    def aware_date(self):
        if self.deadline and not self.deadline.tzinfo:
            raise ValueError('Deadline must include timezone')
        if 'owner_id' in self.model_fields_set and self.owner_id is None:
            raise ValueError('Owner cannot be cleared')
        if 'next_action' in self.model_fields_set and self.next_action is None:
            raise ValueError('Next action cannot be cleared')
        return self


Stage = Literal['lead', 'discovery', 'qualified', 'solution', 'proposal', 'won', 'lost']


class StageChange(StrictModel):
    expected_revision: int = Field(ge=1)
    stage: Stage
    reason: str = Field(min_length=1, max_length=2000)
    exit_evidence: list[EvidenceRef] = Field(min_length=1, max_length=20)
    idempotency_key: str = Field(min_length=1, max_length=120)


class Finding(StrictModel):
    value: Literal['yes', 'no', 'unknown'] = 'unknown'
    evidence: list[EvidenceRef] = Field(default_factory=list, max_length=10)
    note: str = Field(default='', max_length=2000)


FACT_KEYS = frozenset({'pain_value', 'timing', 'data_ready', 'data_authorized', 'interface_ready', 'capability_fit', 'stakeholder_path', 'qualification', 'multi_step', 'hardware_only'})


class AssessmentCreate(StrictModel):
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)
    problem: str = Field(min_length=1, max_length=2000)
    value_baseline: str = Field(default='', max_length=2000)
    current_process: str = Field(default='', max_length=2000)
    problem_type: Literal['knowledge', 'automation', 'document', 'analytics', 'migration', 'process']
    one_off: bool = False
    facts: dict[str, Finding] = Field(default_factory=dict)
    capability_review_id: UUID | None = None
    memory_mode: Literal['none', 'local', 'memmy', 'memos', 'both'] = 'local'

    @model_validator(mode='after')
    def known_facts(self):
        if set(self.facts) - FACT_KEYS:
            raise ValueError('Unknown diagnosis dimension')
        return self


class DeadlineCreate(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120)
    notice_signal_id: UUID
    kind: Literal['registration', 'question', 'submission', 'opening'] = 'submission'
    raw_text: str = Field(min_length=1, max_length=2000)
    at: datetime | None = None
    evidence: EvidenceRef
    replaces_deadline_id: UUID | None = None

    @model_validator(mode='after')
    def aware_date(self):
        if self.at and not self.at.tzinfo:
            raise ValueError('Explicit timezone required; ambiguous date stays unknown')
        return self
