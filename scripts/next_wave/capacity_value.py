"""Project-period cost attribution and paired labour scenarios, never cash revenue."""

from collections import defaultdict
from datetime import timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from capacity_schedule import Code, Row, Time, minute, unique
from forecast_io import day
from pydantic import Field

Money = Annotated[int, Field(ge=0, le=10**13)]
Signed = Annotated[int, Field(ge=-(10**13), le=10**13)]
Role = Literal["commercial", "delivery", "service"]


class Expense(Row):
    id: Code
    incurred: str
    category: Literal["labour", "travel", "outsourcing"]
    person: Code | None = None
    minutes: int | None = Field(default=None, gt=0, le=1440)
    day_rate_minor: Money | None = None
    fixed_minor: Money | None = None


class Change(Row):
    id: Code
    status: Literal["pending", "signed", "declined"]
    revenue_delta_minor: Signed
    cost_delta_minor: Signed


class Evidence(Row):
    id: Code
    observed_at: Time
    kind: Literal["acceptance", "incident", "feedback"]
    outcome: Literal["positive", "negative", "open"]
    authorized: bool
    verified: bool
    gap: Code | None = None


class Project(Row):
    id: Code
    expires: str
    original_minor: Money
    expenses: list[Expense] = Field(max_length=400)
    changes: list[Change] = Field(max_length=100)
    evidence: list[Evidence] = Field(max_length=300)
    owners: dict[Role, Code]


class StudyRow(Row):
    id: Code
    pair: Code
    arm: Literal["native", "local"]
    scale: Code
    seniority: Code
    job: Code
    work: Code
    seconds: int | None = Field(ge=0, le=604800)
    tooling_minor: Money


class Study(Row):
    hourly_low_minor: Money
    hourly_high_minor: Money
    missing_upper_seconds: int = Field(gt=0, le=604800)
    rows: list[StudyRow] = Field(max_length=2000)


def pct(gross, revenue):
    if not revenue:
        return None
    return str(
        (Decimal(gross) * 100 / Decimal(revenue)).quantize(
            Decimal(".01"), rounding=ROUND_HALF_EVEN
        )
    )


def margins(project, spent):
    unique(project.changes)
    results = {}
    for key, states in [
        ("original", ()),
        ("signed", ("signed",)),
        ("with_pending", ("signed", "pending")),
    ]:
        selected = [x for x in project.changes if x.status in states]
        contract = project.original_minor + sum(x.revenue_delta_minor for x in selected)
        cost = spent + sum(x.cost_delta_minor for x in selected)
        if min(contract, cost) < 0:
            raise ValueError("negative_scenario_basis")
        results[key] = {
            "change_ids": [r.id for r in selected],
            "contract_minor": contract,
            "cost_minor": cost,
            "gross_minor": contract - cost,
            "gross_pct": pct(contract - cost, contract),
        }
    return results


def business(data):
    try:
        today = minute(data.as_of).astimezone(ZoneInfo(data.zone)).date()
    except KeyError:
        raise ValueError("unknown_zone") from None
    unique([x for p in data.projects for x in p.expenses])
    unique(
        [x for p in data.projects for x in p.evidence if x.authorized and x.verified]
    )
    used = defaultdict(int)
    results = []
    for project in data.projects:
        lines = []
        periods = defaultdict(int)
        for line in project.expenses:
            when = day(line.incurred)
            if when > today:
                raise ValueError("future_cost")
            if line.category == "labour":
                if (
                    not line.person
                    or not line.minutes
                    or line.day_rate_minor is None
                    or line.fixed_minor is not None
                ):
                    raise ValueError("labour_basis")
                key = (when, line.person)
                used[key] += line.minutes
                if used[key] > 1440:
                    raise ValueError("impossible_labour")
                amount = round(
                    Fraction(line.day_rate_minor * line.minutes, data.day_minutes)
                )
            else:
                if line.fixed_minor is None or any(
                    i is not None
                    for i in (line.person, line.minutes, line.day_rate_minor)
                ):
                    raise ValueError("fixed_basis")
                amount = line.fixed_minor
            month = when.isoformat()[:7]
            periods[month] += amount
            lines.append(
                {
                    **line.model_dump(exclude_none=True),
                    "period": month,
                    "amount_minor": amount,
                }
            )
        streams = {k: [] for k in ("acceptance", "incident", "feedback")}
        candidate = []
        disputed = set()
        for evidence in project.evidence:
            if not evidence.authorized or not evidence.verified:
                continue
            if minute(evidence.observed_at) > minute(data.as_of):
                raise ValueError("future_evidence")
            streams[evidence.kind].append(
                {
                    "id": evidence.id,
                    "at": evidence.observed_at,
                    "outcome": evidence.outcome,
                }
            )
            if (
                evidence.gap
                and evidence.kind == "feedback"
                and evidence.outcome != "open"
            ):
                disputed.add(evidence.gap)
            if (
                evidence.gap
                and evidence.kind == "feedback"
                and evidence.outcome == "open"
            ):
                candidate.append({"gap": evidence.gap, "basis": evidence.id})
        candidate = [item for item in candidate if item["gap"] not in disputed]
        # An unresolved incident or rejected delivery needs resolution first.
        blockers = [
            r["id"]
            for category in ("acceptance", "incident")
            for r in streams[category]
            if r["outcome"] != "positive"
        ]
        expires = day(project.expires)
        renew = []
        for role, lead in (("service", 90), ("delivery", 60), ("commercial", 30)):
            due = expires - timedelta(days=lead)
            owner = project.owners.get(role)
            renew.append(
                {
                    "role": role,
                    "owner": owner,
                    "unassigned": not owner,
                    "due": due.isoformat(),
                    "past_due": due < today,
                    "evidence": [
                        r["id"]
                        for r in streams[
                            {
                                "service": "incident",
                                "delivery": "acceptance",
                                "commercial": "feedback",
                            }[role]
                        ]
                    ],
                }
            )
        results.append(
            {
                "project": project.id,
                "cost_lines": lines,
                "monthly_minor": dict(periods),
                "margin_scenarios": margins(project, sum(periods.values())),
                "health": streams,
                "renewal": renew,
                "expired": expires < today,
                "expansion_candidates": candidate
                if not blockers and streams["acceptance"] and expires >= today
                else [],
                "open_delivery_issues": blockers,
            }
        )
    return results


def matched(study):
    if study.hourly_low_minor > study.hourly_high_minor:
        raise ValueError("rate_order")
    unique(study.rows)
    pairs = defaultdict(dict)
    for r in study.rows:
        if r.arm in pairs[r.pair]:
            raise ValueError("duplicate_arm")
        pairs[r.pair][r.arm] = r
    excluded = []
    evidence = []
    full = low = high = extra = observed_extra = 0
    for k, v in pairs.items():
        a, b = v.get("native"), v.get("local")
        if not a or not b:
            excluded.append({"pair": k, "reason": "missing_arm"})
            continue
        mismatch = [
            attr
            for attr in ("scale", "seniority", "job", "work")
            if getattr(a, attr) != getattr(b, attr)
        ]
        if mismatch:
            excluded.append({"pair": k, "reason": "unmatched", "fields": mismatch})
            continue
        cost = b.tooling_minor - a.tooling_minor
        extra += cost
        delta = None
        if a.seconds is not None and b.seconds is not None:
            delta = a.seconds - b.seconds
            full += delta
            observed_extra += cost
        low += (a.seconds or 0) - (
            b.seconds if b.seconds is not None else study.missing_upper_seconds
        )
        high += (
            a.seconds if a.seconds is not None else study.missing_upper_seconds
        ) - (b.seconds or 0)
        evidence.append(
            {
                "pair": k,
                "native": a.id,
                "local": b.id,
                "seconds_saved": delta,
                "incremental_minor": cost,
            }
        )

    def scenarios(start, end, increment, count):
        if not count:
            return None
        corners = []
        for seconds in sorted({start, end}):
            for rate in sorted({study.hourly_low_minor, study.hourly_high_minor}):
                labour = round(Fraction(seconds * rate, 3600))
                corners.append(
                    {
                        "seconds_saved": seconds,
                        "hourly_minor": rate,
                        "labour_minor": labour,
                        "net_minor": labour - increment,
                        "net_pct": pct(labour - increment, increment)
                        if increment > 0
                        else None,
                    }
                )
        net = [p["net_minor"] for p in corners]
        return {
            "matched": count,
            "incremental_minor": increment,
            "cases": corners,
            "net_bounds_minor": [min(net), max(net)],
        }

    return {
        "pairs": evidence,
        "excluded": excluded,
        "complete_only": scenarios(
            full,
            full,
            observed_extra,
            sum(p["seconds_saved"] is not None for p in evidence),
        ),
        "assumed_missing_seconds": [0, study.missing_upper_seconds],
        "including_missing": scenarios(low, high, extra, len(evidence)),
        "cash_return_verified": False,
    }
