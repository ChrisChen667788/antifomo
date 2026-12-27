"""Exercise the V5 metric recorder, its freeze step and a four-role economics replay."""

import json
import sys
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.services import commercial_portfolio_metrics as metrics
from app.services.commercial_v5_assurance import OrganizationStudy, organization_roi

ORG = UUID(int=1)
RATES = {"sales": 7200, "sa": 9600, "delivery": 7800, "service": 6000}


def frozen(project):
    data = {}
    ref = f"project-{project}"
    start = datetime(2026, 6, 1 + project, 10, tzinfo=UTC)

    def record(action, **fields):
        role = "reviewer" if action in ("approve_metric", "publish") else "recorder"
        ctx = {"who": role, "award_key": None, "now": start + timedelta(days=2)}
        body = metrics.FORMS[action][1].model_validate({"reference": ref, **fields})
        metrics.handle(ctx, data, action, body.model_dump(mode="json"))

    record(
        "protocol",
        period="2026-06",
        metric="effective",
        denominator="all",
        exclude="none",
        direction="lower",
        unit="seconds",
        population="synthetic",
        target=90,
        min_tasks=3,
    )
    record("approve_metric", evidence="trial-protocol")
    for role_index, role in enumerate(RATES):
        for n in range(3):
            task = f"{project}-{role}-{n}"
            key = sha256(task.encode()).hexdigest()
            for method, seconds in (("native", 300), ("local", 210 + 30 * role_index)):
                at = start + timedelta(
                    hours=role_index, minutes=n * 15 + int(method == "local") * 7
                )
                record(
                    "measure",
                    task=key,
                    role=role,
                    difficulty="basic",
                    method=method,
                    configuration="synthetic-v1",
                    entry="new",
                    population="synthetic",
                    outcome="independent",
                    origin="instrumented",
                    start=at,
                    end=at + timedelta(seconds=seconds),
                    stage="active",
                    evidence=f"{task}-{method}",
                    rating=4,
                )
    for category in metrics.CATEGORIES:
        record(
            "cost",
            equipment=f"{ref}-{category}",
            category=category,
            amount=300,
            currency="SGD",
            native=25,
            local=75,
        )
    record("publish", evidence="synthetic-freeze")
    return {
        "organization": ORG,
        "project": UUID(int=100 + project),
        "protocol": data["protocols"][ref],
    }


if __name__ == "__main__":
    study = OrganizationStudy(
        currency="SGD",
        rate_card="assumed",
        hourly_minor=RATES,
        books=[frozen(1), frozen(2)],
    )
    replay = OrganizationStudy.model_validate_json(study.model_dump_json())
    result = organization_roi(replay, ORG)
    if (
        result["seconds_saved"] != 1080
        or result["incremental_cost_minor"] != 1800
        or result["time_value_minor"] != 2430
    ):
        raise RuntimeError("Economics replay inconsistent")
    if "--plan" in sys.argv:
        print(study.model_dump_json(indent=2))
    else:
        print(json.dumps(result, indent=2))
