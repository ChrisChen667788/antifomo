"""One clock per anonymous participant, including simultaneous project work.

No person key is emitted from this module. All inputs belong to the caller's
already authorised project or organisation and the same measurement period.
"""

import re
from collections import Counter, defaultdict
from datetime import timedelta

from app.services.commercial_portfolio import interval

STAGES = ("rework", "review", "active", "wait", "background")
METHODS = ("native", "local", "memory")
POLICY = "participant-union-v1"
SECOND = 1_000_000


def seconds(elapsed):
    # Carry sub-second fragments through stages of one run only. A fraction
    # never creates positive work where no actual work was observed.
    result = {}
    carry = 0
    for stage in STAGES:
        result[stage], carry = divmod(elapsed[stage] + carry, SECOND)
    return result


def work_time(ledger):
    return sum(ledger[k] for k in STAGES[:3])


def _unions(runs):
    """Allocate half-open intervals by precedence, then evenly within a tie."""
    events = defaultdict(Counter)
    for key, run in runs.items():
        for segment in run["segments"]:
            start, end = interval(segment["start"], segment["end"])
            stage = segment["stage"]
            if stage not in STAGES:
                raise ValueError("unknown_stage")
            events[start][key, stage] += 1
            events[end][key, stage] -= 1

    booked = defaultdict(Counter)
    concurrent = set()
    active = {stage: Counter() for stage in STAGES}
    raw, union = 0, 0
    previous = None
    for instant, changes in sorted(events.items()):
        if previous is not None:
            duration = (instant - previous) // timedelta(microseconds=1)
            working = set().union(*(active[stage] for stage in STAGES[:3]))
            if len({key[1] for key in working}) > 1:
                concurrent.update(working)
            raw += duration * len(working)
            if working:
                union += duration
            for stage in STAGES:
                if not active[stage]:
                    continue
                # Multiple tabs for one task are a single vote, never a
                # multiplier. Sort for reproducibility across import orders.
                winners = sorted(active[stage])
                share, spare = divmod(duration, len(winners))
                for n, key in enumerate(winners):
                    booked[key][stage] += share + int(n < spare)
                break
        for (key, stage), change in changes.items():
            active[stage][key] += change
            if not active[stage][key]:
                del active[stage][key]
        previous = instant
    return {k: seconds(booked[k]) for k in runs}, concurrent, raw, union


def participant_clocks(tasks):
    people, unlinked = defaultdict(dict), 0
    for task, entry in tasks.items():
        for method, run in entry["runs"].items():
            key = task, method
            person = run.get("participant")
            if person is not None and (
                not isinstance(person, str) or not re.fullmatch("[a-f0-9]{64}", person)
            ):
                raise ValueError("invalid_participant")
            if person is None:
                # Historical runs have no person identity. Never silently
                # assume every unknown actor is the same person.
                unlinked += 1
                person = key
            people[person][key] = run
    clocks, conflicts = {}, set()
    raw, union = 0, 0
    for runs in people.values():
        ledgers, concurrent, observed, unique = _unions(runs)
        clocks.update(ledgers)
        conflicts.update(concurrent)
        raw += observed
        union += unique
    # Show the difference between lost duplicates and the residual from
    # whole-second display. Neither is "time saved" by the product.
    credited = sum(work_time(c) for c in clocks.values())
    audit = {
        "policy": POLICY,
        "participants": len(people) - unlinked,
        "unlinked_runs": unlinked,
        "conflicting_runs": len(conflicts),
        "observed_us": raw,
        "removed_us": raw - union,
        "credited_seconds": credited,
        "rounding_us": union - credited * SECOND,
    }
    return clocks, conflicts, audit


def coverage(p, tasks, clocks, conflicts):
    """Keep absent observations and insufficient paired strata visible."""
    expected = p.get("planned_tasks")
    threshold = p.get("min_people")
    window = (p.get("window_start"), p.get("window_end"))
    missing = max(expected - len(tasks), 0) if expected is not None else None
    issues = []
    if not all(window):
        issues.append("unbounded_period")
    if expected is None:
        issues.append("unplanned_sample")
    elif expected != len(tasks):
        issues.append("incomplete_assignment")
    if threshold is None:
        issues.append("no_people_minimum")
    strata = defaultdict(Counter)
    participants = defaultdict(set)
    methods = {}
    for method in METHODS:
        runs = []
        for key, task in tasks.items():
            run = task["runs"].get(method)
            if not run:
                continue
            runs.append(run)
            if method == "memory":
                continue
            group = (task["role"], task["entry"], task["difficulty"])
            cell = strata[group]
            cell[method] += 1
            if not run.get("participant"):
                cell["unlinked"] += 1
            elif (
                run["outcome"] == "independent"
                and work_time(clocks[key, method]) > 0
                and (key, method) not in conflicts
                and all(m in task["runs"] for m in METHODS[:2])
            ):
                other = "local" if method == "native" else "native"
                paired_run = task["runs"][other]
                if (
                    paired_run["origin"] == run["origin"]
                    and paired_run["outcome"] == "independent"
                    and work_time(clocks[key, other]) > 0
                    and (key, other) not in conflicts
                ):
                    cell[method + "_paired"] += 1
                    participants[group, method].add(run["participant"])
        independent = sum(r["outcome"] == "independent" for r in runs)
        methods[method] = {
            "observed": len(runs),
            "independent": independent,
            "unobserved": expected - len(runs) if expected is not None else None,
            "lower_rate": independent / expected if expected else None,
            "upper_rate": (independent + expected - len(runs)) / expected
            if expected
            else None,
        }
    if any(cell["unlinked"] for cell in strata.values()):
        issues.append("unlinked_participant")
    if any(method in METHODS[:2] for _, method in conflicts):
        issues.append("simultaneous_methods")
    weak_groups = sum(
        any(
            cell[m + "_paired"] < p["min_tasks"]
            or (threshold is not None and len(participants[group, m]) < threshold)
            for m in METHODS[:2]
        )
        for group, cell in strata.items()
    )
    if not strata or weak_groups:
        issues.append("insufficient_strata")
    return {
        "planned_tasks": expected,
        "missing_tasks": missing,
        "min_people": threshold,
        "min_tasks": p["min_tasks"],
        "window_start": window[0],
        "window_end": window[1],
        "methods": methods,
        "weak_groups": weak_groups,
        "issues": issues,
    }
