"""Versioned same-task comparisons. Internal aggregates only, never a rollout trigger."""

from collections import Counter, defaultdict
from datetime import timedelta
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.commercial_workspace import StrictModel
from app.services.commercial_portfolio import (
    Amount,
    Currency,
    Hash,
    Name,
    Note,
    When,
    at,
    check,
    independent,
    insert,
    interval,
    require_name,
)
from app.services.commercial_portfolio_timing import (
    POLICY,
    STAGES,
    coverage,
    participant_clocks,
    seconds,
    work_time,
)
from app.services.commercial_runtime import digest


class Protocol(StrictModel):
    reference: Name
    period: Name
    metric: Name
    denominator: Name
    exclude: Note
    direction: Literal["lower", "higher"]
    unit: Literal["seconds", "rate"]
    min_tasks: int = Field(strict=True, ge=3, le=5000)
    population: Literal["synthetic", "employee"]
    target: int = Field(strict=True, ge=1, le=100)
    window_start: When | None = None
    window_end: When | None = None
    planned_tasks: int | None = Field(default=None, strict=True, ge=1, le=5000)
    min_people: int | None = Field(default=None, strict=True, ge=1, le=5000)

    @model_validator(mode="after")
    def measurement_boundaries(self):
        if (
            (self.window_start is None) != (self.window_end is None)
            or self.window_start is not None
            and self.window_start >= self.window_end
        ):
            raise ValueError("invalid_window")
        if self.planned_tasks is not None and self.planned_tasks < max(
            self.min_tasks, self.min_people or 0
        ):
            raise ValueError("invalid_sample")
        return self


class Review(StrictModel):
    reference: Name
    evidence: Name


class Measure(StrictModel):
    reference: Name
    participant: Hash | None = None
    task: Hash
    role: Literal["sales", "sa", "delivery", "service"]
    difficulty: Literal["basic", "advanced", "complex"]
    method: Literal["native", "local", "memory"]
    configuration: Name
    entry: Literal["new", "experienced"]
    population: Literal["synthetic", "employee"]
    outcome: Literal["independent", "guided", "proxy", "timeout", "refused", "wrong"]
    origin: Literal["manual", "instrumented"]
    start: When
    end: When
    stage: Literal["active", "wait", "review", "rework", "background"]
    evidence: Name
    rating: int = Field(strict=True, ge=0, le=5)


class Cost(StrictModel):
    reference: Name
    equipment: Name
    amount: Amount
    currency: Currency
    category: Literal[
        "hardware", "inference", "integration", "training", "review", "maintenance"
    ]
    native: int = Field(strict=True, ge=0, le=100)
    local: int = Field(strict=True, ge=0, le=100)


class Lesson(StrictModel):
    reference: Name
    task: Hash
    method: Literal["native", "local", "memory"]
    practice: Note
    applicability: Note
    until: When


class LessonReview(StrictModel):
    reference: Name
    task: Hash
    decision: Literal["accept", "return", "revoke"]
    evidence: Name


FORMS = {
    "protocol": ("定义指标与样本", Protocol),
    "approve_metric": ("独立复核口径", Review),
    "measure": ("记录同题操作区间", Measure),
    "cost": ("分摊期间成本", Cost),
    "lesson": ("提交去标识经验候审", Lesson),
    "review_lesson": ("复核或撤回经验", LessonReview),
    "publish": ("冻结期间复算结果", Review),
}


CATEGORIES = (
    "hardware",
    "inference",
    "integration",
    "training",
    "review",
    "maintenance",
)


def time_ledger(segments):
    """Assign each instant once. Parallel tabs and pauses never inflate effective work."""
    events = defaultdict(Counter)
    for s in segments:
        start, end = interval(s["start"], s["end"])
        events[start][s["stage"]] += 1
        events[end][s["stage"]] -= 1
    elapsed = Counter()
    active = Counter()
    last = None
    for t, changes in sorted(events.items()):
        if last is not None:
            winner = next((k for k in STAGES if active[k] > 0), None)
            if winner:
                elapsed[winner] += (t - last) // timedelta(microseconds=1)
        active.update(changes)
        last = t
    return seconds(elapsed)


def paired(p):
    tasks = p.get("tasks", {})
    by = defaultdict(list)
    score = Counter()
    failures = Counter()
    # Old frozen snapshots must still replay byte-for-field. New protocols
    # carry a marker even when a gap prevents assigning a participant.
    tracked = p.get("clock_policy") == POLICY or any(
        run.get("participant") for t in tasks.values() for run in t["runs"].values()
    )
    clocks, conflicts, audit = participant_clocks(tasks) if tracked else ({}, set(), {})
    for task_id, t in tasks.items():
        for method, item in t["runs"].items():
            if not tracked:
                clocks[task_id, method] = time_ledger(item["segments"])
            ledger = clocks[task_id, method]
            use = work_time(ledger)
            key = (
                t["role"],
                t["difficulty"],
                t["entry"],
                method,
                item["origin"],
                item["configuration"],
            )
            by[key].append((item["outcome"], use or None, item["rating"], ledger))
            score[method] += 1
            if item["outcome"] != "independent":
                failures[method] += 1
    groups = []
    for key, values in by.items():
        outcomes = dict(Counter(v[0] for v in values))
        groups.append(
            {
                "role": key[0],
                "difficulty": key[1],
                "entry": key[2],
                "method": key[3],
                "origin": key[4],
                "configuration": key[5],
                "n": len(values),
                "outcomes": outcomes,
                "independent_rate": outcomes.get("independent", 0) / len(values),
                "seconds": sum(v[1] or 0 for v in values),
                "missing": sum(v[1] is None for v in values),
                "stage_seconds": {k: sum(v[3][k] for v in values) for k in STAGES},
                "missing_rate": sum(v[1] is None for v in values) / len(values),
                "mean_rating": sum(v[2] for v in values) / len(values),
            }
        )
    deltas = {}
    for method in ("local", "memory"):
        reasons = Counter()
        matched = []
        differences = Counter()
        for task_id, task in tasks.items():
            native, variant = (task["runs"].get(name) for name in ("native", method))
            if not native or not variant:
                reasons["missing_run"] += 1
                continue
            if native["origin"] != variant["origin"]:
                reasons["origin_mismatch"] += 1
                continue
            if any(run["outcome"] != "independent" for run in (native, variant)):
                reasons["assisted_or_failed"] += 1
                continue
            if (task_id, "native") in conflicts or (task_id, method) in conflicts:
                reasons["simultaneous_methods"] += 1
                continue
            pair = [clocks[(task_id, m)] for m in ("native", method)]
            times = [sum(c[k] for k in STAGES[:3]) for c in pair]
            if min(times) <= 0:
                reasons["no_active_time"] += 1
                continue
            matched.append(times[0] - times[1])
            differences.update({k: pair[0][k] - pair[1][k] for k in STAGES})
        comparable = len(tasks) - reasons["missing_run"] - reasons["origin_mismatch"]
        deltas[method] = {
            "paired": comparable,
            "usable": len(matched),
            "delta_seconds": sum(matched) if matched else None,
            "stage_delta_seconds": dict(differences) if matched else None,
            "excluded": comparable - len(matched),
            "exclusion_reasons": dict(reasons),
            "failures": failures[method],
            "denominator": score[method],
        }
    costs = p.get("costs", {})
    missing_categories = sorted(
        set(CATEGORIES) - {c["category"] for c in costs.values()}
    )
    checked_groups = [
        g for g in groups if not tracked or g["method"] in ("native", "local")
    ]
    enough = (
        len(tasks) >= p["min_tasks"]
        and score["native"] == len(tasks)
        and deltas["local"]["paired"] == len(tasks)
        and deltas["local"]["usable"] >= p["min_tasks"]
        and not any(g["missing"] for g in checked_groups)
        and len({g["origin"] for g in checked_groups}) == 1
        and all(
            len({g["configuration"] for g in groups if g["method"] == m}) == 1
            for m in ("native", "local")
        )
        and not missing_categories
        and all(
            g["n"] >= p["min_tasks"]
            for g in groups
            if g["method"] in ("native", "local")
        )
    )
    extra = {}
    if tracked:
        sample = coverage(p, tasks, clocks, conflicts)
        if not enough:
            if missing_categories:
                sample["issues"].append("missing_costs")
            if len({g["origin"] for g in checked_groups}) > 1:
                sample["issues"].append("mixed_origins")
            if any(
                len({g["configuration"] for g in checked_groups if g["method"] == m})
                > 1
                for m in ("native", "local")
            ):
                sample["issues"].append("mixed_configurations")
            if any(g["missing"] for g in checked_groups):
                sample["issues"].append("missing_time")
            if deltas["local"]["paired"] != len(tasks):
                sample["issues"].append("unpaired_tasks")
        enough = enough and not sample["issues"]
        # Bind clock identities, input times, allocation details and review
        # references to the snapshot without publishing any identifiers.
        extra = {
            "timing": audit,
            "coverage": sample,
            "input_digest": digest([tasks, costs, p["min_tasks"], POLICY]),
        }
    decision = "insufficient"
    if enough and p["population"] == "employee":
        decision = (
            "restrict"
            if failures["local"] * 100 > (100 - p["target"]) * score["local"]
            else "manual_review"
        )
    currency = next((v["currency"] for v in costs.values()), None)
    allocated = {
        m: sum(x["split"][m] for x in costs.values())
        for m in ("native", "local", "memory")
    }
    return {
        **extra,
        "groups": groups,
        "tasks": len(tasks),
        "pairs": deltas,
        "costs": allocated,
        "currency": currency,
        "decision": decision,
        "roi": None,
        "eligible_for_decision": bool(enough and p["population"] == "employee"),
        "cost_complete": not missing_categories,
        "missing_cost_categories": missing_categories,
        "cost_by_category": {
            category: sum(
                v["amount"] for v in costs.values() if v["category"] == category
            )
            for category in CATEGORIES
        },
        "disclosable_groups": sum(g["n"] >= p["min_tasks"] for g in groups),
        "automatic_rollout": False,
        "definition": {
            k: p[k]
            for k in (
                "reference",
                "metric",
                "period",
                "direction",
                "unit",
                "population",
                "denominator",
                "exclude",
                "target",
            )
        },
    }


def handle(ctx, data, action, f):
    reports = data.setdefault("protocols", {})
    who = ctx["who"]
    key = f["reference"]
    if action == "protocol":
        if f["population"] == "employee":
            check(
                all(
                    f.get(k)
                    for k in (
                        "window_start",
                        "window_end",
                        "planned_tasks",
                        "min_people",
                    )
                ),
                "portfolio_employee_plan",
                422,
            )
        insert(
            reports,
            key,
            {
                **f,
                "clock_policy": POLICY,
                "by": who,
                "tasks": {},
                "costs": {},
                "lessons": {},
            },
        )
        return
    p = require_name(reports, key)
    if action == "approve_metric":
        independent(p, who)
        check(not p.get("approved"))
        p.update(approved=who, approval=f["evidence"])
        return
    check(p.get("approved"), "portfolio_definition_unapproved")
    if action in ("lesson", "review_lesson"):
        if action == "lesson":
            t = require_name(p["tasks"], f["task"])
            sample = require_name(t["runs"], f["method"])
            check(at(f["until"]) > ctx["now"])
            insert(
                p["lessons"],
                f["task"],
                {
                    **f,
                    "role": t["role"],
                    "by": who,
                    "counterexample": sample["outcome"] != "independent",
                    "state": "pending",
                },
            )
        else:
            lesson = require_name(p["lessons"], f["task"])
            independent(lesson, who)
            check(
                lesson["state"] != "revoke"
                and (not lesson["counterexample"] or f["decision"] != "accept")
            )
            lesson.update(state=f["decision"], reviewer=who, evidence=f["evidence"])
        return
    check(not p.get("published"), "portfolio_period_locked")
    if action == "measure":
        start, end = interval(f["start"], f["end"])
        check(
            f["population"] == p["population"]
            and end <= ctx["now"]
            and end - start < timedelta(days=1)
        )
        if p["population"] == "employee" and p.get("clock_policy") == POLICY:
            check(f.get("participant"), "portfolio_measure_identity", 422)
        if p.get("window_start"):
            check(
                at(p["window_start"]) <= start < end <= at(p["window_end"]),
                "portfolio_measure_window",
            )
        if p.get("planned_tasks") and f["task"] not in p["tasks"]:
            check(len(p["tasks"]) < p["planned_tasks"], "portfolio_measure_capacity")
        task = p["tasks"].setdefault(
            f["task"],
            {
                "difficulty": f["difficulty"],
                "role": f["role"],
                "entry": f["entry"],
                "runs": {},
            },
        )
        check(all(f[k] == task[k] for k in ("difficulty", "role", "entry")))
        fields = {k: f[k] for k in ("configuration", "outcome", "origin", "rating")}
        if f.get("participant") or p.get("clock_policy") == POLICY:
            fields["participant"] = f.get("participant")
        run = task["runs"].setdefault(f["method"], {**fields, "segments": []})
        check(
            run.get("participant") == f.get("participant"), "portfolio_measure_person"
        )
        check(all(run[k] == v for k, v in fields.items()))
        segment = {k: f[k] for k in ("stage", "start", "end", "evidence")}
        check(segment not in run["segments"])
        run["segments"].append(segment)
    elif action == "cost":
        check(all(e["currency"] == f["currency"] for e in p["costs"].values()))
        check(f["native"] + f["local"] <= 100)
        a, b = (f["amount"] * f[k] // 100 for k in ("native", "local"))
        memory = f["amount"] - a - b
        if f["native"] + f["local"] == 100:
            if f["local"]:
                b += memory
            else:
                a += memory
            memory = 0
        insert(
            p["costs"],
            digest([f["category"], f["equipment"]]),
            {**f, "split": {"native": a, "local": b, "memory": memory}},
        )
    elif action == "publish":
        independent(p, who)
        p["published"] = {
            "result": paired(p),
            "by": who,
            "at": ctx["now"].isoformat(),
            "evidence": f["evidence"],
            "funnel": funnel(data, ctx["award_key"]),
        }
    else:
        check(False, "portfolio_action", 422)


def funnel(data, award):
    current = [
        c
        for c in data.get("contracts", {}).values()
        if award and c["award"] == award and not c.get("revoked")
    ]
    return {
        "opportunities": 1,
        "awards": int(bool(award)),
        "verified_contracts": sum(bool(c.get("verified")) for c in current),
        "collection": int(
            any(
                sum(
                    (-r["amount"] if r["reverse"] else r["amount"])
                    for r in c["receipts"].values()
                )
                > 0
                for c in current
            )
        ),
        "completed": sum(bool(c.get("closed")) for c in current),
    }


def report(data, now, award):
    protocols = {}
    for k, p in data.get("protocols", {}).items():
        published = p.get("published")
        protocols[k] = {
            "approved": bool(p.get("approved")),
            "published": bool(published),
            "result": published["result"] if published else paired(p),
            "snapshot": published and published["funnel"],
            "lessons": [
                l
                for l in p["lessons"].values()
                if l["state"] == "accept" and at(l["until"]) > now
            ],
            "pending": [l for l in p["lessons"].values() if l["state"] == "pending"],
        }
    windows = sorted(
        (at(c["end"]) - timedelta(days=c["notice_days"]), k)
        for k, c in data.get("contracts", {}).items()
        if c["award"] == award and not c.get("revoked")
    )
    return {
        "protocols": protocols,
        "current": funnel(data, award),
        "earliest_notice": windows[0][1] if windows else None,
        "eligible_for_external_reporting": False,
    }
