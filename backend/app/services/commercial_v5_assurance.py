"""Offline checks for authorised CRM and portfolio snapshots. No write path."""

import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from app.schemas.commercial_v5_org import Fields
from app.schemas.commercial_workspace import StrictModel
from app.services.commercial_portfolio import Currency, Money, Name, at
from app.services.commercial_portfolio_metrics import CATEGORIES, Protocol, paired
from app.services.commercial_portfolio_timing import (
    POLICY,
    participant_clocks,
    work_time,
)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


class Deal(StrictModel):
    project: UUID
    external: Name
    until: AwareDatetime
    expected: Fields


class CRM(StrictModel):
    organization: UUID
    instance: UUID
    department_id: int = Field(strict=True, ge=1)
    stages: dict[Name, Name]
    deals: list[Deal] = Field(min_length=1, max_length=10000)


def compare_crm(snapshot: Path, plan: CRM, organization: UUID, instance: UUID):
    """Only compare mapped deals. Do not expose foreign data or CRM fields."""
    require((plan.organization, plan.instance) == (organization, instance), "scope")
    for field in ("external", "project"):
        require(
            len({getattr(m, field) for m in plan.deals}) == len(plan.deals),
            "duplicate_mapping",
        )
    path = snapshot.resolve(strict=True)
    require(
        path.is_file()
        and not any(
            Path(str(path) + ext).exists() for ext in ("-wal", "-journal", "-shm")
        ),
        "detached_snapshot_required",
    )
    now = datetime.now(UTC)
    issues = []
    with closing(
        sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        for i, m in enumerate(plan.deals, 1):
            require(m.until > now, "expired_mapping")
            exp = m.expected
            require(
                exp.stage
                and exp.currency
                and exp.amount
                and exp.status is None
                and exp.deadline is None,
                "field_set",
            )
            rows = db.execute(
                """SELECT s.name, c.name, d.amount
                   FROM crm_deal AS d
                   LEFT JOIN crm_stage AS s ON s.id=d.stage_id AND s.department_id=d.department_id
                   LEFT JOIN crm_currency AS c ON c.id=d.currency_id
                   WHERE d.ticket=? AND d.department_id=? LIMIT 2""",
                (m.external, plan.department_id),
            ).fetchall()
            if len(rows) != 1:
                issues.append({"row": i, "fields": ["missing_or_out_of_scope"]})
                continue
            stage, currency, value = rows[0]
            mismatches = []
            if plan.stages.get(stage) != exp.stage:
                mismatches.append("stage")
            if currency != exp.currency:
                mismatches.append("currency")
            if value is None or Decimal(str(value)) != Decimal(exp.amount):
                mismatches.append("amount")
            if mismatches:
                issues.append({"row": i, "fields": mismatches})
    return {
        "compared": len(plan.deals),
        "matched": len(plan.deals) - len(issues),
        "issues": issues,
        "writeback": False,
    }


class FrozenBook(StrictModel):
    organization: UUID
    project: UUID
    protocol: dict


class AllocationHorizon(StrictModel):
    # Assumption for a one-off cost only, distinct from the frozen ledger.
    category: Literal["hardware", "integration", "training"]
    period_months: int = Field(strict=True, ge=1, le=120)
    life_months: int = Field(strict=True, ge=1, le=120)


class OrganizationStudy(StrictModel):
    currency: Currency
    rate_card: Name
    hourly_minor: dict[Name, Money]
    books: list[FrozenBook] = Field(min_length=2, max_length=10000)
    amortization: list[AllocationHorizon] = Field(default_factory=list, max_length=3)


def money_round(value: Decimal):
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


def net_percent(value, incremental):
    return (
        str(
            (Decimal(value - incremental) * 100 / incremental).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_EVEN
            )
        )
        if incremental > 0
        else None
    )


def period_costs(categories, horizons):
    """One entry per category. Round once per category across the organisation."""
    basis = {}
    for entry in horizons:
        require(
            entry.category not in basis and entry.period_months <= entry.life_months,
            "invalid_horizon",
        )
        basis[entry.category] = (entry.period_months, entry.life_months)
    rows = []
    for category in CATEGORIES:
        base = categories[category]
        period, life = basis.get(category, (1, 1))
        incremental = base["local"] - base["native"]
        rows.append(
            {
                "category": category,
                "native_minor": base["native"],
                "local_minor": base["local"],
                "memory_minor": base["memory"],
                "booked_delta_minor": incremental,
                "period_share": [period, life],
                "period_delta_minor": money_round(Decimal(incremental) * period / life),
            }
        )
    return rows


def organization_roi(study: OrganizationStudy, organization: UUID):
    """Model paired labour value against incremental local cost, never cash ROI."""
    tasks, sources, projects = {}, set(), set()
    config = {}
    categories = {k: Counter() for k in CATEGORIES}
    project_work = 0
    definition = None
    for book in study.books:
        require(book.organization == organization, "scope")
        require(book.project not in projects, "duplicate_project")
        projects.add(book.project)
        p = book.protocol
        require(
            p.get("approved")
            and p.get("published")
            and p["approved"] != p["by"]
            and p["published"]["by"] != p["by"],
            "not_frozen",
        )
        current = Protocol.model_validate(
            {k: p[k] for k in Protocol.model_fields if k in p}
        ).model_dump(exclude={"reference", "planned_tasks"})
        require(definition is None or definition == current, "incompatible_protocol")
        definition = current
        require(
            definition["unit"] == "seconds" and definition["direction"] == "lower",
            "time_metric_required",
        )
        # A read-only import may have bypassed the HTTP enrollment path.
        if current["window_start"] is not None:
            for task in p["tasks"].values():
                for run in task["runs"].values():
                    for span in run["segments"]:
                        start, end = at(span["start"]), at(span["end"])
                        require(
                            start.tzinfo
                            and end.tzinfo
                            and current["window_start"]
                            <= start
                            < end
                            <= current["window_end"]
                            and (end - start).days == 0,
                            "out_of_period",
                        )
        report = paired(p)
        require(report == p["published"]["result"], "snapshot_drift")
        require(
            report["currency"] == study.currency and report["cost_complete"],
            "incomplete_cost",
        )
        if definition["population"] == "employee":
            require(
                p.get("clock_policy") == POLICY
                and report["eligible_for_decision"]
                and not report["coverage"]["issues"],
                "unverified_employee_sample",
            )
        require(not (tasks.keys() & p["tasks"].keys()), "duplicate_task")
        tasks.update(p["tasks"])
        for item in p["costs"].values():
            require(
                item["currency"] == study.currency
                and set(item["split"]) == {"native", "local", "memory"}
                and all(type(v) is int and v >= 0 for v in item["split"].values())
                and sum(item["split"].values()) == item["amount"],
                "invalid_allocation",
            )
            source = (item["category"], item["equipment"])
            require(source not in sources, "duplicate_allocation")
            sources.add(source)
            require(item["category"] in categories, "invalid_category")
            categories[item["category"]].update(item["split"])
        require(
            report["tasks"] >= p["min_tasks"]
            and report["pairs"]["local"]["usable"] == report["tasks"],
            "incomplete_pair",
        )
        for group in report["groups"]:
            method = group["method"]
            if method not in ("native", "local"):
                continue
            require(
                group["n"] >= p["min_tasks"] and group["origin"] == "instrumented",
                "inadequate_sample",
            )
            require(
                config.setdefault(method, group["configuration"])
                == group["configuration"],
                "mixed_configuration",
            )
            require(
                group["role"] in {"sales", "sa", "delivery", "service"}
                and group["role"] in study.hourly_minor,
                "missing_rate",
            )
            project_work += group["seconds"]
    # The same pseudonym can occur in separate, individually valid books.
    # Re-run the union once on their combined clock before applying rates.
    primary = {
        key: {"runs": {m: t["runs"][m] for m in ("native", "local")}}
        for key, t in tasks.items()
    }
    clocks, conflicts, timing = participant_clocks(primary)
    require(not conflicts, "simultaneous_methods")
    by_role = {}
    for key, task in tasks.items():
        row = by_role.setdefault(task["role"], Counter())
        row["tasks"] += 1
        for method in ("native", "local"):
            seconds = work_time(clocks[key, method])
            require(seconds > 0, "overlap_exhausted_run")
            row[method] += seconds
    roles = []
    weighted = 0
    for role, row in sorted(by_role.items()):
        rate = study.hourly_minor[role]
        seconds = row["native"] - row["local"]
        weighted += rate * seconds
        roles.append(
            {
                "role": role,
                "pairs": row["tasks"],
                "native_seconds": row["native"],
                "local_seconds": row["local"],
                "delta_seconds": seconds,
                "hourly_minor": rate,
                "value_minor": money_round(Decimal(rate * seconds) / 3600),
            }
        )
    costs = period_costs(categories, study.amortization)
    booked = sum(row["booked_delta_minor"] for row in costs)
    incremental = sum(row["period_delta_minor"] for row in costs)
    value = money_round(Decimal(weighted) / 3600)
    return {
        "population": definition["population"],
        "projects": len(projects),
        "paired": len(tasks),
        "seconds_saved": sum(row["delta_seconds"] for row in roles),
        "project_credited_seconds": project_work,
        "organization_clock": timing,
        "role_breakdown": roles,
        "role_rounding_adjustment_minor": value
        - sum(row["value_minor"] for row in roles),
        "cost_breakdown": costs,
        "booked_delta_minor": booked,
        "unamortized_roi_percent": net_percent(value, booked),
        "cost_basis": "period_scenario" if study.amortization else "booked",
        "external_reporting": False,
        "currency": study.currency,
        "time_value_minor": value,
        "incremental_cost_minor": incremental,
        "net_modelled_value_minor": value - incremental,
        "modelled_roi_percent": net_percent(value, incremental),
        "ratio_status": "estimate" if incremental > 0 else "nonpositive_increment",
        "cash_roi": None,
        "automatic_rollout": False,
    }
