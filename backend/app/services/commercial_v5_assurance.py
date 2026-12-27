"""Offline checks for authorised CRM and portfolio snapshots. No write path."""

import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from uuid import UUID

from pydantic import AwareDatetime, Field

from app.schemas.commercial_v5_org import Fields
from app.schemas.commercial_workspace import StrictModel
from app.services.commercial_portfolio import Currency, Money, Name
from app.services.commercial_portfolio_metrics import STAGES, Protocol, paired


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


class OrganizationStudy(StrictModel):
    currency: Currency
    rate_card: Name
    hourly_minor: dict[Name, Money]
    books: list[FrozenBook] = Field(min_length=2, max_length=10000)


def organization_roi(study: OrganizationStudy, organization: UUID):
    """Model paired labour value against incremental local cost, never cash ROI."""
    tasks, sources, projects = set(), set(), set()
    config = {}
    active = Counter()
    totals = Counter()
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
            {k: p[k] for k in Protocol.model_fields}
        ).model_dump(exclude={"reference"})
        require(definition is None or definition == current, "incompatible_protocol")
        definition = current
        require(
            definition["unit"] == "seconds" and definition["direction"] == "lower",
            "time_metric_required",
        )
        report = paired(p)
        require(report == p["published"]["result"], "snapshot_drift")
        require(
            report["currency"] == study.currency and report["cost_complete"],
            "incomplete_cost",
        )
        require(not tasks.intersection(p["tasks"]), "duplicate_task")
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
            require(group["role"] in study.hourly_minor, "missing_rate")
            seconds = sum(group["stage_seconds"][k] for k in STAGES[:3])
            active[group["role"]] += seconds if method == "native" else -seconds
        totals.update(report["costs"])
    incremental = totals["local"] - totals["native"]
    value = int(
        (
            Decimal(sum(study.hourly_minor[k] * v for k, v in active.items())) / 3600
        ).quantize(Decimal(1), rounding=ROUND_HALF_EVEN)
    )
    return {
        "population": definition["population"],
        "projects": len(projects),
        "paired": len(tasks),
        "seconds_saved": sum(active.values()),
        "currency": study.currency,
        "time_value_minor": value,
        "incremental_cost_minor": incremental,
        "net_modelled_value_minor": value - incremental,
        "modelled_roi_percent": str(
            (Decimal(value - incremental) * 100 / incremental).quantize(Decimal("0.01"))
        )
        if incremental > 0
        else None,
        "cash_roi": None,
        "automatic_rollout": False,
    }
