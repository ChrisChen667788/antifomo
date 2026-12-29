"""Separate historical acquisition estimates from independently attested outcomes."""

from copy import deepcopy
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from typing import Annotated, Literal

import radar_quality
from forecast_io import ensure, instant
from guarded import digest
from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[int, Field(ge=0, le=10**12)]
Proof = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Count = Annotated[int, Field(ge=0, le=10**6)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Costs(Strict):
    seconds: int = Field(gt=0, le=86400)
    hourly_fen: int = Field(gt=0, le=10**7)
    capture_fen: int = Field(ge=0, le=10**7)


class Arm(Strict):
    observed: Count
    selected: Count
    verified: Count
    valid: Count
    review_seconds: int = Field(ge=0, le=10**9)
    acquisition_fen: Money
    tool_fen: Money
    settled_fen: Money
    refunds_fen: Money
    direct_cost_fen: Money
    # Distinct supporting records for lead adjudication, time and verified payment.
    judgements: Proof
    timesheet: Proof
    settlement: Proof


class Window(Strict):
    population: Literal["synthetic", "reported"]
    start: str
    end: str
    currency: Literal["CNY"]
    hourly_fen: int = Field(gt=0, le=10**7)
    matching: Proof
    baseline: Arm
    pilot: Arm


def percentage(a, b):
    if not b:
        return None
    return str((Decimal(a) * 100 / b).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def compare(value, now):
    w = Window.model_validate(value)
    start, end = date.fromisoformat(w.start), date.fromisoformat(w.end)
    ensure(start.isoformat() == w.start and end.isoformat() == w.end)
    ensure(start <= end <= instant(now).date() and (end - start).days < 366)
    ensure(w.baseline.observed == w.pilot.observed > 0)
    receipts = {w.matching}
    out = {}
    for key, a in (("baseline", w.baseline), ("pilot", w.pilot)):
        ensure(a.valid <= a.verified <= a.selected <= a.observed)
        ensure(a.refunds_fen <= a.settled_fen and (not a.selected or a.review_seconds))
        ensure(a.valid or not a.settled_fen)
        receipts.update([a.judgements, a.timesheet, a.settlement])
        labor = (a.review_seconds * w.hourly_fen + 1800) // 3600
        out[key] = {
            "observed": a.observed,
            "selected": a.selected,
            "unjudged": a.selected - a.verified,
            "precision_pct": percentage(a.valid, a.verified),
            "confirmed_yield_pct": percentage(a.valid, a.observed),
            "labor_fen": labor,
            "cost_fen": a.acquisition_fen + labor + a.tool_fen,
            "contribution_fen": a.settled_fen - a.refunds_fen - a.direct_cost_fen,
            "valid": a.valid,
        }
    ensure(len(receipts) == 7)
    if w.population == "reported":
        template = str(sample())
        ensure(not any(x in template for x in receipts))
    extra = out["pilot"]["cost_fen"] - out["baseline"]["cost_fen"]
    delta = out["pilot"]["contribution_fen"] - out["baseline"]["contribution_fen"]
    partial = any(x["unjudged"] for x in out.values())
    eligible = not partial and extra > 0
    return dict(
        **out,
        delta_cost_fen=extra,
        delta_contribution_fen=delta,
        net_fen=delta - extra,
        pending=partial,
        scenario_pct=percentage(delta - extra, extra) if eligible else None,
        organizational_roi=None,
        production_approved=False,
    )


@lru_cache(maxsize=1)
def _archived():
    return radar_quality.notices()


def replay(params):
    p = Costs.model_validate(params)
    rows = _archived()
    data = radar_quality.report(
        rows, p.seconds, p.hourly_fen, p.capture_fen, "historical"
    )
    return {
        "historical": True,
        "estimated": True,
        "assumptions": data["assumptions"],
        "all": data["all"],
        "manifest": digest(sorted([r["sha256"] for r in rows])),
        "organizational_roi": None,
    }


def _view(ctx, row):
    data = row["window"]
    result = compare(data, ctx["now"])
    owner = row["owner"]
    live = (
        owner in ctx["_tickets"]
        and ctx["_tickets"][owner] == row["ticket"]
        and row["basis"] == ctx["basis"]
    )
    approved = row.get("review")
    valid = bool(
        live
        and approved
        and approved["reviewer"] in ctx["admins"]
        and ctx["_tickets"].get(approved["reviewer"]) == approved["ticket"]
    )
    can_attest = (
        live
        and not valid
        and not result["pending"]
        and ctx["actor"] in ctx["admins"]
        and owner != ctx["actor"]
    )
    if valid and data["population"] == "reported":
        result["organizational_roi"] = result["scenario_pct"]
    return {
        "period": data["start"] + " – " + data["end"],
        "stamp": row["stamp"],
        "population": data["population"],
        "can_attest": can_attest,
        "current": live,
        "reviewed": valid,
        "summary": result,
        "window": deepcopy(data),
    }


def project(ctx, state):
    if state.get("value_observation"):
        state["value_observation"] = _view(ctx, state["value_observation"])


def run(ctx, state, cmd):
    action = cmd["action"]
    if action == "replay_radar":
        ensure(set(cmd) == {"action", "rates"})
        return replay(cmd["rates"])
    if action == "compare_period":
        ensure(set(cmd) == {"action", "window"})
        data = cmd["window"]
        result = compare(data, ctx["now"])
        ensure(state["kind"] != "synthetic" or data["population"] == "synthetic")
        stamp = digest(
            [
                ctx["space"],
                ctx["region"],
                ctx["project"],
                ctx["basis"],
                ctx["actor"],
                data,
            ]
        )
        previous = state.get("value_observation")
        ensure(
            not previous
            or previous["stamp"] != stamp
            or not _view(ctx, previous)["current"]
        )
        state["value_observation"] = {
            "stamp": stamp,
            "window": deepcopy(data),
            "owner": ctx["actor"],
            "ticket": ctx["_tickets"][ctx["actor"]],
            "basis": ctx["basis"],
            "at": ctx["now"],
        }
        return result
    ensure(action == "attest_period" and set(cmd) == {"action", "stamp", "receipt"})
    proof = cmd["receipt"]
    row = state["value_observation"]
    ensure(_view(ctx, row)["can_attest"] and row["stamp"] == cmd["stamp"])
    ensure(
        type(proof) is str
        and len(proof) == 64
        and set(proof) <= set("0123456789abcdef")
        and proof not in str(row["window"])
    )
    if "review" in row:
        ensure(row["review"]["receipt"] != proof)
    row["review"] = {
        "reviewer": ctx["actor"],
        "receipt": proof,
        "at": ctx["now"],
        "ticket": ctx["_tickets"][ctx["actor"]],
    }
    return _view(ctx, row)["summary"]


def sample():
    def arm(n, valid, fees, cash):
        return {
            "observed": 40,
            "selected": 12,
            "verified": 12,
            "valid": valid,
            "review_seconds": 1080,
            "acquisition_fen": 800,
            "tool_fen": fees,
            "settled_fen": cash,
            "refunds_fen": 0,
            "direct_cost_fen": 4000,
            "judgements": digest([n, 1]),
            "timesheet": digest([n, 2]),
            "settlement": digest([n, 3]),
        }

    return {
        "population": "synthetic",
        "start": "2026-01-01",
        "end": "2026-01-31",
        "currency": "CNY",
        "hourly_fen": 12000,
        "matching": digest(["synthetic", 1]),
        "baseline": arm("a", 6, 0, 12000),
        "pilot": arm("b", 8, 3000, 16000),
    }
