"""Advisory deadlines and bidder-specific evidence coverage, never a bid verdict."""

from collections import defaultdict
from datetime import UTC, date
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import BeforeValidator, Field, StrictBool, model_validator

from app.services.commercial_wave_radar_notices_source import (
    Code,
    Digest,
    Invalid,
    Number,
    Publication,
    Record,
    citation,
    clock,
    corrections,
    load,
)


def exact_moment(v):
    if not (instant := clock(v)):
        raise ValueError("offset_required")
    return instant


def printed(v):
    if not isinstance(v, str) or len(v) != 10 or date.fromisoformat(v).isoformat() != v:
        raise ValueError("iso_day_required")
    return v


Day = Annotated[date, BeforeValidator(printed)]
Moment = Annotated[str, BeforeValidator(lambda v: exact_moment(v).isoformat())]


class Check(Record):
    task: Code
    appointment: Moment
    done: StrictBool


class Requirement(Record):
    criterion: Code
    kind: Code
    issuer: Code
    product: Code


class Party(Record):
    bidder: Code
    delegated: StrictBool


class Scope(Record):
    lot: Code
    opening: Moment
    performance: Moment
    reviewed_notice: Number
    checks: list[Check] = Field(max_length=100)
    bidders: list[Party] = Field(min_length=1, max_length=20)
    requirements: list[Requirement] = Field(max_length=50)


class Proof(Record):
    serial: Code
    chain: Code
    digest: Digest
    kind: Code
    bidder: Code
    issuer: Code
    product: Code
    lots: list[Code] = Field(min_length=1, max_length=12)
    start: Day
    end: Day
    delegate: StrictBool
    reviewed: StrictBool
    revoked: StrictBool

    @model_validator(mode="after")
    def validate_dates(self):
        if self.start > self.end or len(set(self.lots)) != len(self.lots):
            raise ValueError("proof_interval")
        return self


def unique(keys):
    vals = list(keys)
    if len(vals) != len(set(vals)):
        raise Invalid("duplicate_mapping")


class Plan(Record):
    original: Number
    publications: list[Publication] = Field(min_length=1, max_length=40)
    team_zone: str = Field(max_length=60)
    lots: list[Scope] = Field(min_length=1, max_length=20)
    proofs: list[Proof] = Field(max_length=1000)

    @model_validator(mode="after")
    def mapping(self):
        unique(x.lot for x in self.lots)
        unique(x.digest for x in self.proofs)
        unique((x.issuer, x.serial) for x in self.proofs)
        if (
            len(self.publications) > 40
            or sum(len(lot.bidders) * len(lot.requirements) for lot in self.lots) > 1500
        ):
            raise Invalid("review_limit")
        for lot in self.lots:
            unique(b.bidder for b in lot.bidders)
            unique(r.criterion for r in lot.requirements)
            unique(task.task for task in lot.checks)
        return self


def _appointment(item, previous, new, now, zone):
    old = clock(item.appointment)
    candidate = None
    if item.done:
        status = "completed"
    elif previous is None or new is None:
        status = "deadline_unresolved"
    elif new <= now:
        status = "submission_closed"
    elif old > previous:
        status = "original_after_deadline"
    elif new == previous:
        status = "unchanged"
    else:
        shift = new.astimezone(UTC) - previous.astimezone(UTC)
        candidate = (old.astimezone(UTC) + shift).astimezone(zone)
        status = "past_proposal" if candidate <= now else "review_change"
    return {
        "task": item.task,
        "appointment": item.appointment,
        "proposed": candidate.isoformat() if candidate else None,
        "state": status,
    }


def _coverage(rows, dates):
    # Identical printed-date convention to commercial_v3_volumes_proofs.coverage.
    missing = [
        label
        for label, d in dates.items()
        if not any(p.start <= d <= p.end for _, p in rows)
    ]
    cursor = min(dates.values()).toordinal()
    for _, p in sorted(rows, key=lambda pair: pair[1].start):
        if p.start.toordinal() > cursor:
            break
        cursor = max(cursor, p.end.toordinal() + 1)
    if cursor <= max(dates.values()).toordinal():
        missing.append("gap")
    return missing


def _proofs(proofs, scope, party, rule, dates, now):
    groups = defaultdict(list)
    excluded = []
    for i, doc in proofs:
        reasons = []
        for field in ("product", "issuer"):
            if getattr(doc, field) != getattr(rule, field):
                reasons.append(field)
        if scope.lot not in doc.lots:
            reasons.append("lot")
        if doc.revoked:
            reasons.append("revoked")
        if party.delegated and not doc.delegate:
            reasons.append("delegate")
        if not doc.reviewed:
            reasons.append("not_reviewed")
        if reasons:
            excluded.append(
                {"proof_row": i, "expires": doc.end.isoformat(), "issues": reasons}
            )
        else:
            groups[doc.chain].append((i, doc))
    chains = []
    for records in groups.values():
        windows = [
            {
                "proof_row": i,
                "start": r.start.isoformat(),
                "expires": r.end.isoformat(),
                "expired_today": r.end < now.date(),
            }
            for i, r in records
        ]
        missing = _coverage(records, dates) if dates else ["milestones_unresolved"]
        chains.append({"windows": windows, "uncovered": missing})
    flags = []
    if not dates:
        flags.append("milestones_unresolved")
    if not groups:
        flags.append("missing_evidence")
    elif dates and not any(not c["uncovered"] for c in chains):
        flags.append("coverage_gap")
    return {
        "criterion": rule.criterion,
        "kind": rule.kind,
        "issues": flags,
        "chains": chains,
        "excluded": excluded,
    }


def review(plan, files, now):
    if now.tzinfo is None:
        raise Invalid("clock")
    zone = ZoneInfo(plan.team_zone)
    notices, translations = load(plan.publications, files)
    timeline = corrections(notices, plan.original)
    root = notices[plan.original]
    blockers = []
    if any(event["issues"] for event in timeline):
        blockers.append("correction_unresolved")
    if any(v["fields"] for v in translations):
        blockers.append("translation_conflict")
    if any(n.source.published > now.astimezone(UTC).date() for n in notices.values()):
        blockers.append("future_publication")
    evidence = defaultdict(list)
    for i, doc in enumerate(plan.proofs, 1):
        evidence[doc.bidder, doc.kind].append((i, doc))
    lots = []
    if not {item.lot for item in plan.lots} <= root.lots.keys():
        raise Invalid("lot_not_in_original")
    budget = 0
    for request in plan.lots:
        key = request.lot
        previous = root.lots[key].due()
        selected = root
        for node in timeline:
            if not node["issues"] and key in node["sections"]:
                selected = notices[node["notice"]]
        active = selected.lots[key]
        due = active.due() if not blockers else None
        issues = []
        if due is None:
            issues.append("deadline_unresolved")
        elif due <= now:
            issues.append("submission_closed")
        if previous is None:
            issues.append("old_deadline_unresolved")
        opening = clock(request.opening)
        performance = clock(request.performance)
        dates = None
        if not due or not due <= opening <= performance:
            issues.append("milestones_unresolved")
        else:
            dates = {
                "deadline": due.date(),
                "opening": opening.date(),
                "performance": performance.date(),
            }
        if request.reviewed_notice != selected.source.number:
            issues.append("review_mapping_again")
        if not active.criteria or set(active.criteria) != {
            r.criterion for r in request.requirements
        }:
            issues.append("criterion_mapping")
        if "criterion_mapping" in issues or "review_mapping_again" in issues:
            dates = None
        candidates = []
        for party in request.bidders:
            checklist = []
            for rule in request.requirements:
                rows = evidence.get((party.bidder, rule.kind), [])
                budget += len(rows)
                if budget > 12000:
                    raise Invalid("evidence_limit")
                checklist.append(
                    _proofs(rows, request, party, rule, dates, now.astimezone(zone))
                )
            candidates.append(
                {"bidder": party.bidder, "criteria": checklist, "eligibility": None}
            )
        tasks = [_appointment(x, previous, due, now, zone) for x in request.checks]
        # The planned order uses elapsed UTC time, including repeated civil hours.
        order = sorted(
            range(len(tasks)),
            key=lambda i: clock(tasks[i]["proposed"] or tasks[i]["appointment"]),
        )
        lots.append(
            {
                "lot": key,
                "issues": issues,
                "candidate_notice": selected.source.number if not blockers else None,
                "previous_deadline": previous.isoformat() if previous else None,
                "candidate_deadline": due.isoformat() if due else None,
                "candidate_team_time": due.astimezone(zone).isoformat()
                if due
                else None,
                "checks": [tasks[i] for i in order],
                "bidders": candidates,
                "criteria_in_source": list(active.criteria) if not blockers else [],
            }
        )
    return {
        "status": "blocked" if blockers else "manual_review",
        "as_of": now.isoformat(),
        "automatic_bid": False,
        "appointments_changed": False,
        "blockers": blockers,
        "corrections": timeline,
        "originals": [citation(x) for x in notices.values()],
        "translations": translations,
        "unreviewed_lots": sorted(root.lots.keys() - {x.lot for x in plan.lots}),
        "lots": lots,
    }
