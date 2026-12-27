"""Local, exact-code review of a bounded TED snapshot. No official dictionary."""

from collections import Counter
from datetime import date, timedelta
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_REQUESTS = 32
Code = Annotated[str, Field(pattern=r"^[0-9]{8}$")]
Country = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    countries: list[Country] = Field(min_length=1, max_length=4)
    cpv: Code
    start: date
    end: date
    skip_dates: list[date] = Field(default_factory=list, max_length=7)
    pages: int = Field(strict=True, ge=1, le=3, default=1)
    limit: int = Field(strict=True, ge=1, le=20, default=5)

    @model_validator(mode="after")
    def bounded(self):
        if len(set(self.countries)) != len(self.countries) or self.cpv == "00000000":
            raise ValueError("duplicate country or invalid CPV")
        if len(set(self.skip_dates)) != len(self.skip_dates) or any(
            not self.start <= d <= self.end for d in self.skip_dates
        ):
            raise ValueError("skip dates must be distinct and in the planning interval")
        days = (self.end - self.start).days + 1
        if not 1 <= days <= 7 or days * len(self.countries) * self.pages > 24:
            raise ValueError("select up to seven days and 24 country-day pages")
        return self

    def skipped(self, key):
        return date.fromisoformat(key.split("/")[1]) in self.skip_dates

    def cell_keys(self):
        # Walk day by day so the first pass covers countries before continuations.
        return [
            f"{country}/{self.start + timedelta(days=n)}"
            for n in range((self.end - self.start).days + 1)
            for country in self.countries
        ]


def accepted_codes(cells, plan):
    """Only observed eight-digit strings. Prefix proximity is not taxonomy."""
    counts = Counter()
    seen = set()
    for cell in cells.values():
        for item in cell["items"]:
            for code in item["codes"]:
                key = item["number"], code
                if key not in seen:
                    counts[code] += 1
                    seen.add(key)
    prefix = plan.cpv.rstrip("0")
    return {
        code: {
            "notices": count,
            "same_prefix": code.startswith(prefix),
            "queried_code": code == plan.cpv,
        }
        for code, count in sorted(counts.items())
    }


def classify(item, include, exclude):
    codes = set(item["codes"])
    rejected = sorted(codes & exclude)
    selected = sorted(codes & include)
    if rejected:
        decision = "excluded"
    elif include and not selected:
        decision = "outside_selection"
    elif item["match"] != "category" or (include and codes - include):
        decision = "verify_lots"
    else:
        decision = "candidate"
    return {
        **item,
        "decision": decision,
        "included_codes": selected,
        "excluded_codes": rejected,
    }


def day_summary(countries):
    states = {entry["status"] for entry in countries.values()}
    if states == {"skipped"}:
        status = "skipped"
    elif states == {"empty"}:
        status = "empty"
    elif states <= {"complete", "empty"}:
        status = "complete"
    elif states == {"pending"}:
        status = "pending"
    elif states & {"failed", "limited"}:
        status = "failed"
    else:
        status = "incomplete"
    return {
        "status": status,
        "unresolved": [
            country
            for country, entry in countries.items()
            if entry["status"] not in {"complete", "empty"}
        ],
    }


def report(plan, cells, include=(), exclude=()):
    codes = accepted_codes(cells, plan)
    include = set(include)
    exclude = set(exclude)
    if include & exclude or not (include | exclude) <= codes.keys():
        raise ValueError("only disjoint exact observed codes can be reviewed")
    if any(not codes[code]["same_prefix"] for code in include):
        raise ValueError("other prefixes can only be excluded")
    dates = {}
    appearances = {}
    rows = []
    for key in plan.cell_keys():
        country, day = key.split("/")
        cell = cells[key]
        state = cell["state"]
        items = [classify(item, include, exclude) for item in cell["items"]]
        for item in items:
            appearances.setdefault(item["number"], []).append(key)
            rows.append({"country": country, "coverage": state, **item})
        dates.setdefault(day, {})[country] = {
            "status": state,
            "pages_read": len(cell["pages"]),
            "provider_total": cell["total"],
            "raw_rows": sum(p["retrieved"] for p in cell["pages"]),
            "invalid_rows": sum(p["invalid"] for p in cell["pages"]),
            "duplicate_rows": sum(p["duplicates"] for p in cell["pages"]),
            "valid_distinct": len(items),
            "decisions": dict(Counter(i["decision"] for i in items)),
            "error": cell.get("error"),
            "pages": cell["pages"],
        }
    return {
        "calendar": dates,
        "days": {day: day_summary(value) for day, value in dates.items()},
        "cells": dict(Counter(c["state"] for c in cells.values())),
        "distinct_notice_numbers": len(appearances),
        "repeated_numbers": {n: k for n, k in appearances.items() if len(k) > 1},
        "observed_codes": codes,
        "observed_subcode_preview": [
            {
                "code": code,
                "notices": info["notices"],
                "excluded": code in exclude,
                "selected": code not in exclude and (not include or code in include),
            }
            for code, info in codes.items()
            if info["same_prefix"] and not info["queried_code"]
        ],
        "selection": {"include": sorted(include), "exclude": sorted(exclude)},
        "notices": rows,
    }
