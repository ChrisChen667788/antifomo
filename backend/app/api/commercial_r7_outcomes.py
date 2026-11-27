"""Cross-pilot paired commercial outcomes with live project visibility checks."""

import csv
import io
from datetime import date, datetime
from statistics import median
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import commercial_pilot as pilot
from app.services.commercial_identity import Principal, current_principal, require_role

router = APIRouter(
    prefix="/api/commercial/spaces/{space_id}/outcomes", tags=["commercial-outcomes"]
)
Environment = Literal["rehearsal", "internal", "customer"]
Difficulty = Literal["routine", "complex", "uncertain"]
Role = Literal["sales", "sa", "delivery", "service"]
Cohort = Literal["all", "paired", "slower", "unpaired", "failed", "abandoned"]
SHANGHAI = ZoneInfo("Asia/Shanghai")


def observations(
    space_id: UUID,
    environment: Environment,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[Principal, Depends(current_principal)],
    since: date | None = None,
    until: date | None = None,
    difficulty: Difficulty | None = None,
):
    require_role(db, space_id, actor, "owner")
    if since and until and since > until:
        raise HTTPException(422, "Start date follows end date")
    rows = []
    for item in pilot.eligible_items(db, actor, space_id):
        trial = item["data"]
        if trial["environment"] != environment:
            continue
        cases = {case["opportunity_id"]: case for case in trial["cases"]}
        for obs in trial["observations"]:
            role = obs["role"]
            case = cases.get(obs["opportunity_id"])
            confirmation = trial["confirmations"].get(role, {})
            if not case or (difficulty and case["difficulty"] != difficulty):
                continue
            day = datetime.fromisoformat(obs["at"]).astimezone(SHANGHAI).date()
            if (since and day < since) or (until and day > until):
                continue
            before, after = obs.get("baseline_minutes"), obs.get("assisted_minutes")
            attested = confirmation.get("actor_id") == obs[
                "actor_id"
            ] and confirmation.get("attestation") == (
                "rehearsal" if environment == "rehearsal" else "participant"
            )
            paired = (
                attested
                and obs["outcome"] == "completed"
                and before is not None
                and after is not None
            )
            rows.append(
                dict(
                    day=day.isoformat(),
                    pilot_id=item["id"],
                    opportunity_id=obs["opportunity_id"],
                    role=role,
                    difficulty=case["difficulty"],
                    outcome=obs["outcome"],
                    attested=attested,
                    baseline_minutes=before,
                    assisted_minutes=after,
                    saved_minutes=round(before - after, 3) if paired else None,
                    missed_items=obs.get("missed_items"),
                    rework_count=obs.get("rework_count"),
                    actual_cost_fen=obs.get("actual_cost_fen"),
                )
            )
    return sorted(
        rows,
        key=lambda r: (r["day"], r["pilot_id"], r["opportunity_id"], r["role"]),
        reverse=True,
    )


def summarize(rows):
    paired = [r["saved_minutes"] for r in rows if r["saved_minutes"] is not None]
    cost = [
        r["actual_cost_fen"]
        for r in rows
        if r["attested"] and r["actual_cost_fen"] is not None
    ]
    return dict(
        observations=len(rows),
        completed=sum(r["outcome"] == "completed" for r in rows),
        failed=sum(r["outcome"] == "failed" for r in rows),
        abandoned=sum(r["outcome"] == "abandoned" for r in rows),
        unattested=sum(not r["attested"] for r in rows),
        pairs=len(paired),
        slower=sum(n < 0 for n in paired),
        median_saved_minutes=median(paired) if paired else None,
        known_cost_fen=sum(cost) if cost else None,
        cost_samples=len(cost),
    )


def drill_rows(rows, role, cohort):
    def included(row):
        value = row["saved_minutes"]
        if cohort == "paired":
            return value is not None
        if cohort == "unpaired":
            return value is None
        if cohort == "slower":
            return value is not None and value < 0
        return cohort == "all" or row["outcome"] == cohort

    return [row for row in rows if (role is None or row["role"] == role) and included(row)]


@router.get("")
def report(
    rows: Annotated[list, Depends(observations)],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    role: Role | None = None,
    cohort: Cohort = "all",
):
    details = drill_rows(rows, role, cohort)
    return {
        "detail_total": len(details),
        "summary": summarize(rows),
        "by_role": {
            role: summarize([r for r in rows if r["role"] == role])
            for role in pilot.ROLES
        },
        "items": details[offset : offset + limit],
        "offset": offset,
        "limit": limit,
    }


@router.get("/export")
def download(
    rows: Annotated[list, Depends(observations)],
    environment: Environment,
    role: Role | None = None,
    cohort: Cohort = "all",
    include_scope: bool = False,
    since: date | None = None,
    until: date | None = None,
    difficulty: Difficulty | None = None,
):
    columns = [
        "day",
        "pilot_id",
        "opportunity_id",
        "role",
        "difficulty",
        "outcome",
        "attested",
        "baseline_minutes",
        "assisted_minutes",
        "saved_minutes",
        "missed_items",
        "rework_count",
        "actual_cost_fen",
    ]
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    scope = {"environment": environment}
    if include_scope:
        scope.update(filter_since=since, filter_until=until, filter_difficulty=difficulty,
                     filter_role=role, filter_cohort=cohort)
    writer.writerow([*scope, *columns])
    writer.writerows([*scope.values(), *(row[c] for c in columns)] for row in drill_rows(rows, role, cohort))
    return Response(
        "\ufeff" + buffer.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="commercial-outcomes.csv"',
            "Cache-Control": "no-store",
        },
    )
