"""Replay redacted handoff decisions and compare customer-contact evidence.

Import schemas only. Importing the business service itself initialises the
application's database session, which is out of scope for an offline tool.
"""

import re
import sys
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.schemas.commercial_people import Job


class Rejected(ValueError):
    """Constant, redacted error code."""


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


def timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)", value
    ):
        raise ValueError("timestamp")
    return value


When = Annotated[AwareDatetime, BeforeValidator(timestamp)]
Revision = Annotated[int, Field(ge=1, strict=True)]
Reason = Literal[
    "scope_gap",
    "missing_evidence",
    "schedule_conflict",
    "wrong_assignment",
    "coverage_ended",
    "handoff_complete",
    "owner_unavailable",
]


class Person(Record):
    persona: Job
    pin: UUID


class Permanent(Record):
    action: Literal["grant", "deny"]
    pin: UUID


class Substitute(Record):
    action: Literal["delegate"]
    pin: UUID
    from_id: UUID
    from_pin: UUID
    from_epoch: tuple[UUID | None, UUID | None, UUID | None]
    project: StrictBool
    start: When
    end: When


class Roles(Record):
    roles: dict[UUID, dict[Job, Permanent | Substitute]] = Field(
        default_factory=dict, max_length=2000
    )
    job_updates: dict[UUID, dict[Job, UUID]] = Field(
        default_factory=dict, max_length=2000
    )


class Staffing(Roles):
    members_only: list[Job] = Field(default_factory=list, max_length=9)
    scope_updates: dict[Job, UUID] = Field(default_factory=dict)


class Offer(Record):
    sender: UUID = Field(alias="from")
    to: UUID
    due: When
    revision: Revision


class Ticket(Record):
    ticket: UUID
    owner: UUID
    role: Job
    revision: Revision
    offer: Offer
    closed: StrictBool = False
    # Pin a specific delegated assignment. Even a later grant of the same
    # role cannot renew this acceptance automatically.
    via: Literal["direct", "organization", "project"]
    delegation_revision: UUID | None = None


class Snapshot(Record):
    space_id: UUID
    opportunity_id: UUID
    captured_at: When
    revision: Revision
    users: dict[UUID, Person] = Field(min_length=1, max_length=2000)
    organization: Roles
    project: Staffing
    tickets: list[Ticket] = Field(min_length=1, max_length=5000)


class Decision(Record):
    ticket: UUID
    actor_id: UUID
    at: When
    expected_revision: Revision
    idempotency_key: UUID
    decision: Literal["accept", "return", "hand_back", "progress", "reclaim"]
    reason: Reason | None = None


class Journal(Record):
    space_id: UUID
    opportunity_id: UUID
    revision: Revision
    entries: list[Decision] = Field(max_length=10000)


def _assignment(s, uid, job, layer):
    grant = layer.roles.get(uid, {}).get(job)
    if uid in s.users and grant and grant.pin == s.users[uid].pin:
        return grant
    return None


def _denied(s, uid, job):
    return any(
        getattr(_assignment(s, uid, job, layer), "action", None) == "deny"
        for layer in (s.organization, s.project)
    )


def direct(s, uid, job):
    """Mirror commercial_people.effective's initial set, before delegation."""
    if uid not in s.users or _denied(s, uid, job):
        return False
    if getattr(_assignment(s, uid, job, s.project), "action", None) == "grant":
        return True
    return job not in s.project.members_only and (
        job == s.users[uid].persona
        or getattr(_assignment(s, uid, job, s.organization), "action", None) == "grant"
    )


def unavailable(s, item, at):
    uid, job = item.offer.to, item.role
    if uid not in s.users or _denied(s, uid, job):
        return "recipient_unavailable"
    if item.via == "direct":
        return None if direct(s, uid, job) else "role_missing"
    local = item.via == "project"
    if not local and job in s.project.members_only:
        return "project_only"
    layer = s.project if local else s.organization
    grant = _assignment(s, uid, job, layer)
    if (
        not isinstance(grant, Substitute)
        or grant.project != local
        or item.delegation_revision is None
        or layer.job_updates.get(uid, {}).get(job) != item.delegation_revision
    ):
        return "delegation_changed"
    donor = grant.from_id
    if (
        donor == uid
        or not direct(s, donor, job)
        or grant.from_pin != s.users[donor].pin
    ):
        return "donor_unavailable"
    epoch = (
        s.organization.job_updates.get(donor, {}).get(job),
        s.project.job_updates.get(donor, {}).get(job) if local else None,
        s.project.scope_updates.get(job) if local else None,
    )
    if epoch != grant.from_epoch:
        return "donor_changed"
    if not timedelta(0) < grant.end - grant.start <= timedelta(days=90):
        return "invalid_window"
    if at < grant.start:
        return "not_started"
    if at >= grant.end:
        return "expired"
    return None


def _transition(s, item, state, cmd):
    if item.closed:
        return "closed"
    if item.offer.revision != item.revision:
        return "offer_changed"
    if cmd.expected_revision != state["revision"]:
        return "stale_revision"
    action = cmd.decision
    phase = state["state"]
    if action == "reclaim":
        if cmd.actor_id != item.owner or not direct(s, item.owner, item.role):
            return "not_original_owner"
        if phase != "accepted" or not unavailable(s, item, cmd.at):
            return "not_reclaimable"
        if cmd.reason != "coverage_ended":
            return "reason_required"
        state["state"] = "reclaimed"
        return None
    if cmd.actor_id != item.offer.to:
        return "not_recipient"
    if reason := unavailable(s, item, cmd.at):
        return reason
    if action in ("accept", "return"):
        if phase != "offered":
            return "already_decided"
        if cmd.at >= item.offer.due:
            return "offer_expired"
    elif phase != "accepted":
        return "not_accepted"
    if action in ("return", "hand_back"):
        if not cmd.reason:
            return "reason_required"
        if action == "hand_back" and not direct(s, item.owner, item.role):
            return "owner_unavailable"
    elif cmd.reason:
        return "unexpected_reason"
    state["state"] = {
        "accept": "accepted",
        "return": "returned",
        "hand_back": "handed_back",
        "progress": "accepted",
    }[action]
    return None


def replay(s, journal, *, space, project, now):
    if any((b.space_id, b.opportunity_id) != (space, project) for b in (s, journal)):
        raise Rejected("scope")
    if s.revision != journal.revision or s.captured_at > now:
        raise Rejected("snapshot_changed")
    ids = {}
    states = []
    for i, item in enumerate(s.tickets):
        if (
            item.ticket in ids
            or item.owner != item.offer.sender
            or item.owner == item.offer.to
            or (item.via == "direct") != (item.delegation_revision is None)
        ):
            raise Rejected("invalid_ticket")
        ids[item.ticket] = i
        states.append(
            {"ticket_row": i + 1, "revision": item.revision, "state": "offered"}
        )
    seen = {}
    events = []
    previous = s.captured_at
    for n, cmd in enumerate(journal.entries, 1):
        if cmd.ticket not in ids:
            raise Rejected("unknown_ticket")
        key = cmd.idempotency_key
        if key in seen:
            if seen[key] != cmd:
                raise Rejected("conflicting_replay")
            continue
        seen[key] = cmd
        if not previous <= cmd.at <= now:
            raise Rejected("event_time")
        previous = cmd.at
        i = ids[cmd.ticket]
        state = states[i]
        error = _transition(s, s.tickets[i], state, cmd)
        if error is None:
            state["revision"] += 1
        events.append(
            {
                "entry": n,
                "ticket_row": i + 1,
                "decision": cmd.decision,
                "reason": cmd.reason,
                "error": error,
            }
        )
    for item, state in zip(s.tickets, states, strict=True):
        accepted = state["state"] == "accepted"
        pending = state["state"] == "offered"
        blocker = None
        if item.closed:
            blocker = "closed"
        elif item.revision != item.offer.revision:
            blocker = "offer_changed"
        elif pending and item.offer.due <= now:
            blocker = "offer_expired"
        elif accepted or pending:
            blocker = unavailable(s, item, now)
        if not accepted and not direct(s, item.owner, item.role):
            blocker = blocker or "owner_unavailable"
        state.update(
            responsible="recipient" if accepted else "original",
            blocker=blocker,
            recipient_continuation_blocked=not accepted or bool(blocker),
        )
    return {
        "mode": "offline_replay",
        "authorization": False,
        "needs_review": any(r["error"] for r in events)
        or any(r["blocker"] or r["state"] == "offered" for r in states),
        "tickets": states,
        "entries": events,
        "duplicates": len(journal.entries) - len(events),
    }


class Subject(Record):
    opportunity_id: UUID
    customer_id: UUID
    topic_id: UUID
    role: Job
    audience: Literal["customer", "internal", "service"]


class Contact(Subject):
    channel: Literal["customer_email", "signed_document", "call", "meeting", "internal"]
    confirmed_at: When
    state: Literal[
        "verified", "pending_verification", "returned", "draft", "failed", "revoked"
    ]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    submitted_by: UUID
    verified_by: UUID | None = None
    verified_at: When | None = None
    item_revision: Revision
    current_revision: Revision


class Contacts(Record):
    space_id: UUID
    rows: list[Contact] = Field(max_length=10000)
    plans: list[Subject] = Field(max_length=5000)


def _skip(row, start, now):
    if row.audience != "customer" or row.channel == "internal":
        return "internal_or_service"
    if row.state != "verified":
        return "unverified"
    if (
        not row.verified_by
        or row.submitted_by == row.verified_by
        or not row.verified_at
        or not row.confirmed_at <= row.verified_at <= now
    ):
        return "verification_invalid"
    if row.item_revision != row.current_revision:
        return "revision_changed"
    if not start <= row.confirmed_at <= now:
        return "outside_window"
    return None


def warnings(data, *, space, projects, hours, now):
    if (
        data.space_id != space
        or not projects
        or any(row.opportunity_id not in projects for row in data.rows + data.plans)
    ):
        raise Rejected("scope")
    if type(hours) is not int or not 1 <= hours <= 720:
        raise Rejected("window")
    start = now - timedelta(hours=hours)
    skipped = Counter()
    evidence = {}
    revoked = {r.sha256 for r in data.rows if r.state == "revoked"}
    for i, row in enumerate(data.rows, 1):
        reason = _skip(row, start, now)
        if row.sha256 in revoked:
            reason = "revoked"
        if reason:
            skipped[reason] += 1
            continue
        if row.sha256 in evidence:
            if evidence[row.sha256][1] != row:
                raise Rejected("conflicting_evidence")
            skipped["duplicate"] += 1
            continue
        evidence[row.sha256] = (i, row)
    groups = defaultdict(dict)
    for i, row in evidence.values():
        group = groups[row.customer_id, row.topic_id]
        prior = group.get(row.role)
        if not prior or prior[0] < row.confirmed_at:
            group[row.role] = (row.confirmed_at, i)
    # Retain only the latest row per role. No source/customer keys in output.
    alerts = []
    for group in groups.values():
        if len(group) > 1:
            alerts.append(
                {
                    "kind": "recent_overlap",
                    "last_rows": sorted(x[1] for x in group.values()),
                }
            )
    for i, plan in enumerate(data.plans, 1):
        if plan.audience != "customer":
            continue
        group = groups.get((plan.customer_id, plan.topic_id), {})
        other = sorted(x[1] for k, x in group.items() if k != plan.role)
        if other:
            alerts.append(
                {"kind": "check_before_contact", "plan_row": i, "last_rows": other}
            )
    return {
        "mode": "offline_contact_review",
        "hours": hours,
        "authorization": False,
        "needs_review": bool(alerts),
        "valid_evidence": len(evidence),
        "skipped": dict(skipped),
        "alerts": alerts,
    }
