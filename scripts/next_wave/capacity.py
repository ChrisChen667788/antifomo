"""Inspect a scoped, anonymized resource and cost snapshot. No writes or network."""

from typing import Literal

from capacity_schedule import (
    Booking,
    Code,
    Person,
    Request,
    Row,
    Stage,
    Time,
    delivery,
    roster,
    support,
)
from capacity_value import Project, Study, business, matched
from forecast_io import Parser, load, run
from pydantic import Field


class Snapshot(Row):
    schema_version: Literal["capacity/1"]
    organization: Code
    kind: Literal["synthetic", "anonymized"]
    as_of: Time
    zone: str = Field(min_length=1, max_length=64)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    day_minutes: int = Field(ge=60, le=1440)
    people: list[Person] = Field(min_length=1, max_length=50)
    bookings: list[Booking] = Field(max_length=500)
    requests: list[Request] = Field(max_length=100)
    stages: list[Stage] = Field(max_length=200)
    projects: list[Project] = Field(min_length=1, max_length=100)
    study: Study


def review(data):
    workers, occupied, conflicts = roster(data)
    suggestions = support(data, workers, occupied)
    # Both delivery variants keep the same outstanding sales support holds.
    for suggestion in suggestions:
        if raw := suggestion["proposal"]:
            proposal = Booking.model_validate(raw)
            occupied[proposal.person].append(proposal)
    return {
        "organization": data.organization,
        "currency": data.currency,
        "kind": data.kind,
        "as_of": data.as_of,
        "zone": data.zone,
        "day_minutes": data.day_minutes,
        "conflicts": conflicts,
        "support": suggestions,
        "delivery_assuming_support_holds": delivery(data, workers, occupied),
        "projects": business(data),
        "labour_scenarios": matched(data.study),
        "write_allowed": False,
    }


def sample():
    def time(hour, minutes=0):
        return f"2030-05-10T{hour:02d}:{minutes:02d}:00Z"

    def member(name, skills):
        return {
            "id": name,
            "skills": skills,
            "shifts": [{"start": time(8), "end": time(19)}],
        }

    def project(name):
        return {
            "id": name,
            "expires": "2030-07-20",
            "original_minor": 1000000,
            "expenses": [],
            "changes": [],
            "evidence": [],
            "owners": {
                "commercial": "lead",
                "delivery": "planner",
                "service": "support",
            },
        }

    p = project("p1")
    p.update(
        expenses=[
            {
                "id": "lab",
                "category": "labour",
                "incurred": "2030-04-10",
                "minutes": 240,
                "day_rate_minor": 80000,
                "person": "a",
            },
            {
                "id": "ticket",
                "category": "travel",
                "incurred": "2030-05-03",
                "fixed_minor": 8000,
            },
            {
                "id": "vendor",
                "category": "outsourcing",
                "incurred": "2030-05-04",
                "fixed_minor": 120000,
            },
        ],
        changes=[
            {
                "id": "change1",
                "status": "signed",
                "revenue_delta_minor": 40000,
                "cost_delta_minor": 15000,
            },
            {
                "id": "change2",
                "status": "pending",
                "revenue_delta_minor": 20000,
                "cost_delta_minor": 35000,
            },
        ],
        evidence=[
            {
                "id": "e1",
                "kind": "feedback",
                "outcome": "open",
                "gap": "reporting",
                "authorized": True,
                "verified": True,
                "observed_at": time(7),
            },
            {
                "id": "e2",
                "kind": "acceptance",
                "outcome": "positive",
                "authorized": True,
                "verified": True,
                "observed_at": time(7),
            },
            {
                "id": "e3",
                "kind": "feedback",
                "outcome": "open",
                "gap": "hidden",
                "authorized": False,
                "verified": True,
                "observed_at": time(7),
            },
        ],
    )
    task = {
        "project": "p1",
        "skill": "ai",
        "share": 100,
        "minutes": 60,
        "earliest": time(9),
        "due": time(15),
    }
    study = []
    for i, (a, b) in enumerate(((3600, 2700), (2400, None), (1500, 1800))):
        for arm, seconds in (("native", a), ("local", b)):
            study.append(
                {
                    "id": f"org-{i}-{arm}",
                    "arm": arm,
                    "pair": f"m{i}",
                    "scale": "small",
                    "seniority": "new" if i != 2 or arm == "native" else "advanced",
                    "job": "presales",
                    "work": "proof",
                    "seconds": seconds,
                    "tooling_minor": 100 if arm == "local" else 0,
                }
            )
    return {
        "schema_version": "capacity/1",
        "organization": "demo",
        "kind": "synthetic",
        "as_of": time(9),
        "zone": "UTC",
        "currency": "CNY",
        "day_minutes": 480,
        "people": [member("a", ["ai"]), member("b", ["ai", "ocr"])],
        "projects": [p, project("p2")],
        "bookings": [
            {
                "id": "event1",
                "person": "a",
                "project": "p1",
                "share": 70,
                "start": time(9),
                "end": time(11),
            },
            {
                "id": "event2",
                "person": "a",
                "project": "p2",
                "share": 40,
                "start": time(10, 30),
                "end": time(12),
            },
        ],
        "requests": [
            dict(
                task,
                id="urgent",
                respond_by=time(9),
                skill="ocr",
                escalation_owner="lead",
            )
        ],
        "stages": [
            dict(task, id="kickoff", baseline="a", proposed="b"),
            dict(task, id="accept", baseline="a", proposed="a", after=["kickoff"]),
        ],
        "study": {
            "hourly_low_minor": 8000,
            "hourly_high_minor": 16000,
            "missing_upper_seconds": 5400,
            "rows": study,
        },
    }


def main():
    cli = Parser(description=__doc__)
    actions = cli.add_subparsers(dest="cmd", required=True)
    actions.add_parser("example")
    actions.add_parser("review").add_argument("snapshot")
    args = cli.parse_args()
    return (
        sample()
        if args.cmd == "example"
        else review(Snapshot.model_validate(load(args.snapshot)))
    )


if __name__ == "__main__":
    run(main)
