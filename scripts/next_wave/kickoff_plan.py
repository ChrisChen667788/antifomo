"""Offline kickoff conditions bound to a release_archive delivery snapshot."""

from typing import Annotated, Literal

from forecast_io import ensure, identifier, instant
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from release_archive import seal

Sha = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Name = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^\S(?:.*\S)?$")]
Code = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")]
Person = Annotated[str, AfterValidator(identifier)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def stamp(value):
    instant(value)
    return value


When = Annotated[str, AfterValidator(stamp)]


class Prerequisite(Record):
    id: Code
    section: Name
    proof: Sha | None = None
    by: Person | None = None
    verified_at: When | None = None
    state: Literal["verified", "pending", "revoked"] = "pending"


class Confirmation(Record):
    basis: Sha
    by: Person
    at: When
    decision: Literal["decline", "amend"]
    receipt: Sha


class ExceptionItem(Record):
    id: Code
    request_digest: Sha
    requester_id: Person
    minutes: int | None = Field(default=None, ge=0, le=525600)
    exclusion: Name | None = None
    confirmation: Confirmation | None = None


class Task(Record):
    id: Code
    section: Name
    minutes: int = Field(gt=0, le=525600)
    after: list[Code] = Field(max_length=100)


class Step(Record):
    id: Code
    procedure: Sha
    expected: Sha


class Case(Record):
    id: Code
    section: Name
    environment: Sha
    steps: list[Step] = Field(min_length=1, max_length=200)
    current_proofs: dict[Code, Sha] = Field(max_length=200)


class Finding(Record):
    step: Code
    result: Literal["pass", "fail"]
    proof: Sha


class Attempt(Record):
    card: Code
    number: int = Field(ge=1, le=1000)
    version: Sha
    previous: Sha | None = None
    tested_by: Person
    checked_by: Person
    at: When
    results: list[Finding] = Field(min_length=1, max_length=200)


class Plan(Record):
    space_id: Person
    opportunity_id: Person
    lot: Name
    snapshot: Sha
    captured_at: When
    delivery_owner_id: Person | None = None
    acceptor_id: Person | None = None
    prerequisites: list[Prerequisite] = Field(max_length=500)
    exceptions: list[ExceptionItem] = Field(max_length=200)
    start: When
    deadline: When
    zone: Name
    tasks: list[Task] = Field(max_length=1000)
    cards: list[Case] = Field(max_length=100)
    attempts: list[Attempt] = Field(max_length=1000)


class Section(Record):
    section: Name
    wording_digest: Sha


class Release(Record):
    package_digest: Sha
    snapshot: Sha
    files: int
    delivery_allowed: bool
    scope: dict


class Terms(Record):
    scope: list[Section] = Field(min_length=1, max_length=100)
    exclusions: list[Section] = Field(max_length=100)
    acceptance: list[Section] = Field(min_length=1, max_length=100)


def unique(items):
    ensure(len(items) == len(set(items)))


def bind(release, plan, *, space, project, lot, expected):
    Release.model_validate(release)
    ensure(release["delivery_allowed"] is False and release["files"] == 7)
    frozen = release["scope"]
    ensure(
        set(frozen)
        == {"schema", "requires_manual_review", "basis", "manifest", "terms"}
    )
    ensure(
        all(
            isinstance(frozen[k], str)
            and len(frozen[k]) == 64
            and all(ch in "0123456789abcdef" for ch in frozen[k])
            for k in ("basis", "manifest")
        )
    )
    ensure(
        frozen["schema"] == "af.delivery.1" and frozen["requires_manual_review"] is True
    )
    ensure(release["snapshot"] == seal(frozen) == plan.snapshot == expected)
    ensure((plan.space_id, plan.opportunity_id, plan.lot) == (space, project, lot))
    terms = Terms.model_validate(frozen["terms"])
    unique([s.section for s in terms.scope + terms.acceptance + terms.exclusions])
    for part in [plan.prerequisites, plan.exceptions, plan.tasks, plan.cards]:
        unique([item.id for item in part])
    anchor = seal(
        [
            space,
            project,
            lot,
            expected,
            release["package_digest"],
            plan.delivery_owner_id,
            plan.acceptor_id,
        ]
    )
    return terms, anchor


def readiness(plan, terms):
    reasons = []
    if not plan.delivery_owner_id:
        reasons.append("assign_delivery")
    if not plan.acceptor_id:
        reasons.append("name_acceptor")
    elif plan.acceptor_id == plan.delivery_owner_id:
        reasons.append("separate_acceptor")
    required = {s.section for s in terms.scope}
    missing = set(required)
    blocked = []
    at = instant(plan.captured_at)
    for n, item in enumerate(plan.prerequisites, 1):
        ensure(item.section in required)
        if (
            item.state != "verified"
            or not item.proof
            or not item.by
            or not item.verified_at
            or instant(item.verified_at) > at
        ):
            blocked.append(n)
        else:
            missing.discard(item.section)
    if blocked or missing:
        reasons.append("prerequisites_incomplete")
    return {
        "blockers": reasons,
        "unverified_rows": blocked,
        "scope_without_verified_prerequisite": [
            i for i, s in enumerate(terms.scope, 1) if s.section in missing
        ],
    }


def exceptions(plan, terms, anchor):
    rows = []
    at = instant(plan.captured_at)
    receipts = set()
    unique([item.request_digest for item in plan.exceptions])
    for n, item in enumerate(plan.exceptions, 1):
        ensure(
            not item.exclusion
            or item.exclusion in {s.section for s in terms.exclusions}
        )
        basis = seal([anchor, item.model_dump(exclude={"confirmation"})])
        c = item.confirmation
        if c:
            ensure(c.receipt not in receipts)
            receipts.add(c.receipt)
        if item.minutes is None:
            status = "estimate_required"
        elif not c or c.basis != basis:
            status = "reconfirm"
        elif (
            c.by != plan.acceptor_id or c.by == item.requester_id or instant(c.at) > at
        ):
            status = "invalid_confirmation"
        else:
            status = (
                "declined"
                if c.decision == "decline"
                else "new_contract_snapshot_required"
            )
        rows.append(
            {
                "request_row": n,
                "minutes": item.minutes,
                "basis": basis,
                "status": status,
            }
        )
    known = sum(item.minutes or 0 for item in plan.exceptions)
    return {
        "items": rows,
        "estimated_minutes": known,
        "all_requested_minutes": known
        if all(item.minutes is not None for item in plan.exceptions)
        else None,
        "blocked": any(r["status"] != "declined" for r in rows),
    }
