"""Offline, aggregate-only V19/V20 newcomer pilot. No app state or answer text.

--demo prints a synthetic rehearsal. --example prints its synthetic input schema.
--report FILE --mode MODE --role ROLE reads either an existing af.practicum.2
group export or a separate af.person-input.1 anonymous observation sheet.

One sheet per role and mode. Use a fresh local P0001..P9999 alias per consenting
newcomer (S for synthetic). Never enter an account, project or identity mapping.
Confirm current consent before each run. Set authorized=false on a withdrawn
alias, omitting its attempts. Set seen_before for prior exposure to either task.
Assign AB/BA in advance (A = V19, B = V20). Each block presents tasks 1 then 2 with the same
preassigned difficulty in both versions. Record each attempt in chronological
order. Include elapsed ms (1..600000), help and outcome for all assignments, with scores
and subjective effort (1 easy to 5 difficult) only for submitted work.
Missing records are not skips. Only anonymous group statistics leave memory.
"""

import re
from collections import Counter
from statistics import median

import enterprise_benefits as benefits
import enterprise_practicum as trial
from forecast_io import Parser, ensure, load, run

A, B = trial.ARMS
VERSIONS = trial.VERSIONS[20]
LIMIT_MS = trial.SECONDS * 1000
DIFFICULTIES = ("easy", "standard", "hard")
COMMON = {"arm", "task", "outcome", "ms", "helped"}
SCORES = {"exact", "wrong_cause", "wrong_action", "unsafe", "effort"}
PERSON = {"id", "authorized", "seen_before", "first", "attempts"}


def _header(mode, role, source):
    ensure(mode in trial.MODES and role in trial.ROLES)
    return {
        "schema": "af.person-trial.1",
        "source": source,
        "mode": mode,
        "role": role,
        "versions": VERSIONS.copy(),
        "human_min": trial.HUMAN_MIN,
        "real_participants": 0 if mode == "synthetic" else None,
        "human_outcome_verified": False,
        "production_approved": False,
        "limitations": [
            (
                "Synthetic outcomes and times are scripted. Human eligibility and "
                "authorization are declarations, not independently verified."
            ),
            (
                "Two repeated tasks per role. Order, practice and attrition may bias "
                "the results. No causal productivity, training cost or ROI estimate."
            ),
            (
                "Independent rate includes skips and timeouts. Error rate counts "
                "submitted tasks with either error once. Effort covers submissions only."
            ),
            (
                "Time includes waits and unsuccessful attempts. Version deltas are "
                "V20 minus V19. Period deltas are second minus first."
            ),
        ],
    }


def _orders(n, first):
    return {
        "baseline_first": first,
        "candidate_first": n - first,
        "both_orders": 0 < first < n,
        "balanced": n > 1 and abs(2 * first - n) <= 1,
    }


def _group_export(data, mode, role):
    # Reuse the product's strict validator. A group export has no raw pairs.
    ensure(data.get("schema") == "af.practicum.2")
    existing = benefits.from_report(data, mode, role)
    ensure(existing["versions"] == VERSIONS)
    out = _header(mode, role, "group_export")
    out.update(
        suppressed=existing.get("suppressed", False),
        invalid_people=None,
        by_difficulty=None,
        practice=None,
        by_order=None,
        unavailable=[
            "person_level_validation",
            "prior_exposure",
            "task_difficulty",
            "period_changes",
            "order_specific_results",
        ],
    )
    if out["suppressed"]:
        return out
    for key in ("enrolled", "paired", "incomplete"):
        out[key] = existing[key]
    if existing["paired"]:
        out["orders"] = _orders(existing["paired"], existing["baseline_first"])
        out["arms"] = existing["arms"]
        out["submitted_error_pct"] = existing["submitted_error_pct"]
        out["errors"] = next(
            g["paired_changes"]["errors"]
            for g in data["groups"]
            if g["role"] == role and g["mode"] == mode
        )
        out["paired_changes"] = existing["paired_changes"]
        out["paired_changes"]["independent_delta_pp"] = existing["delta_pp"][
            "independent"
        ]
        out["cautions"] = existing["cautions"]
    return out


def _check_shape(row, prefix):
    # Reject free text, extra fields, nested payloads and type coercions at
    # the boundary, even for an excluded or withdrawn participant.
    ensure(type(row) is dict and set(row) == PERSON)
    ensure(type(row["id"]) is str and re.fullmatch(prefix + r"[0-9]{4}", row["id"]))
    ensure(row["id"][1:] != "0000" and row["first"] in trial.ARMS)
    ensure(type(row["authorized"]) is bool and type(row["seen_before"]) is bool)
    attempts = row["attempts"]
    ensure(type(attempts) is list and len(attempts) <= 2 * trial.TOTAL)
    ensure(row["authorized"] or not attempts)
    for t in attempts:
        ensure(type(t) is dict and COMMON <= set(t) <= COMMON | SCORES)
        ensure(
            t["arm"] in trial.ARMS and t["outcome"] in ("submitted", "skip", "timeout")
        )
        for k in ("task", "ms", "effort"):
            if k in t:
                ensure(type(t[k]) is int)
        for k in {"helped", "exact", "wrong_cause", "wrong_action", "unsafe"} & set(t):
            ensure(type(t[k]) is bool)


def _score(t):
    status = t["outcome"]
    skipped = status != "submitted"
    ensure(0 < t["ms"] <= LIMIT_MS)
    ensure((status == "timeout") == (t["ms"] == LIMIT_MS))
    ensure(set(t) == (COMMON if skipped else COMMON | SCORES))
    if not skipped:
        ensure(1 <= t["effort"] <= 5 and (not t["unsafe"] or t["wrong_action"]))
    correct = not skipped and not (t["helped"] or t["wrong_action"] or t["wrong_cause"])
    return dict(
        t,
        skipped=skipped,
        timeout=status == "timeout",
        unaided_correct=correct,
        independent=correct and t["exact"],
    )


def _collect(rows):
    ids = Counter(r["id"] for r in rows)
    withdrawn = {r["id"] for r in rows if not r["authorized"]}
    duplicates = {k for k, n in ids.items() if n > 1} - withdrawn
    counts = {
        "enrolled": len(ids),
        "withdrawn": len(withdrawn),
        "seen_before": 0,
        "invalid_people": len(duplicates),
        "duplicate_people": len(duplicates),
        "incomplete": 0,
        "missing_assignments": 0,
        "paired": 0,
    }
    complete = []
    for row in rows:
        ident, first = row["id"], row["first"]
        # Withdrawal applies to every copy. Never select a preferred duplicate.
        if ident in withdrawn or ident in duplicates:
            continue
        if row["seen_before"]:
            counts["seen_before"] += 1
            continue
        attempts = row["attempts"]
        other = B if first == A else A
        expected = [(arm, task) for arm in (first, other) for task in (1, 2)]
        try:
            ensure(
                [(t["arm"], t["task"]) for t in attempts] == expected[: len(attempts)]
            )
            scores = [_score(t) for t in attempts]
        except ValueError:
            counts["invalid_people"] += 1
            continue
        if len(scores) != trial.TOTAL:
            counts["incomplete"] += 1
            counts["missing_assignments"] += trial.TOTAL - len(scores)
            continue
        complete.append({"first": first, "attempts": scores})
    counts["paired"] = len(complete)
    return counts, complete


def _metrics(tasks):
    stats = trial._metrics(tasks)
    del stats["exact_card"]  # The anonymous input does not collect card presence.
    errors = sum(
        not t["skipped"] and (t["wrong_cause"] or t["wrong_action"]) for t in tasks
    )
    n = stats["submitted"]
    stats.update(
        errors=errors, submitted_error_pct=round(100 * errors / n, 2) if n else None
    )
    return stats


def _compare(rows, period=False, task=None):
    def blocks(row):
        attempts = row["attempts"]
        if task:
            attempts = [t for t in attempts if t["task"] == task]
        middle = len(attempts) // 2
        pair = (attempts[:middle], attempts[middle:])
        return pair if period or row["first"] == A else pair[::-1]

    pairs = [blocks(row) for row in rows]
    left, right = ("first", "second") if period else (A, B)
    before = _metrics([t for a, _ in pairs for t in a])
    after = _metrics([t for _, b in pairs for t in b])
    transitions = Counter(
        (x["independent"], y["independent"])
        for a, b in pairs
        for x, y in zip(a, b, strict=True)
    )
    delta_ms = [sum(t["ms"] for t in b) - sum(t["ms"] for t in a) for a, b in pairs]
    return {
        "people": len(rows),
        left: before,
        right: after,
        "independent_delta_pp": round(
            100 * (after["independent"] - before["independent"]) / before["tasks"], 2
        ),
        "independent_gained_tasks": transitions[False, True],
        "independent_lost_tasks": transitions[True, False],
        "median_block_delta_s": median(delta_ms) / 1000,
    }


def evaluate(data, mode, role):
    ensure(type(data) is dict)
    if data.get("schema") == "af.practicum.2":
        return _group_export(data, mode, role)
    ensure(set(data) == {"schema", "mode", "role", "versions", "difficulty", "people"})
    ensure(data["schema"] == "af.person-input.1" and data["versions"] == VERSIONS)
    ensure(data["mode"] == mode and data["role"] == role)
    out = _header(mode, role, "anonymous_observations")
    levels = data["difficulty"]
    ensure(
        type(levels) is list
        and len(levels) == 2
        and all(k in DIFFICULTIES for k in levels)
    )
    people = data["people"]
    ensure(type(people) is list and len(people) <= trial.LIMIT)
    for row in people:
        _check_shape(row, "S" if mode == "synthetic" else "P")
    counts, rows = _collect(people)
    minimum = trial.HUMAN_MIN if mode == "human" else 1
    if len(rows) < minimum:
        return dict(out, suppressed=True, **(counts if mode == "synthetic" else {}))
    out.update(counts, suppressed=False)
    orders = {a: [r for r in rows if r["first"] == a] for a in trial.ARMS}
    out["orders"] = _orders(len(rows), len(orders[A]))
    out["paired_changes"] = _compare(rows)
    successful = [r for r in rows if all(t["independent"] for t in r["attempts"])]
    out["all_independent"] = (
        {
            "people": len(successful),
            "median_block_delta_s": _compare(successful)["median_block_delta_s"],
        }
        if len(successful) >= minimum
        else None
    )
    # With both period and version changes, differencing would also recover
    # subgroup deltas. Suppress both views when an order is underpowered.
    show_orders = all(len(entries) >= minimum for entries in orders.values())
    out["practice"] = _compare(rows, period=True) if show_orders else None
    out["by_difficulty"] = [
        {"task": i, "difficulty": level, **_compare(rows, task=i)}
        for i, level in enumerate(levels, 1)
    ]
    # Omit BOTH order subgroups if subtraction could expose a small group.
    out["by_order"] = (
        {a + "_first": _compare(entries) for a, entries in orders.items()}
        if show_orders
        else None
    )
    out["cautions"] = [
        k
        for k, flag in {
            "missing_order": not out["orders"]["both_orders"],
            "order_imbalance": not out["orders"]["balanced"],
            "order_breakdown_suppressed": not show_orders,
            "incomplete": counts["incomplete"],
            "invalid": counts["invalid_people"],
            "unsafe_candidate": out["paired_changes"][B]["unsafe"],
            "fewer_independent": out["paired_changes"]["independent_delta_pp"] < 0,
            "more_wrong_actions": out["paired_changes"][B]["wrong_action"]
            > out["paired_changes"][A]["wrong_action"],
        }.items()
        if flag
    ]
    return out


def example():
    people = []
    for i in range(16):
        first, other = (A, B) if i % 2 == 0 else (B, A)
        attempts = []
        for j, arm in enumerate((first, first, other, other)):
            task = 1 + j % 2
            ms = (30 + i + 10 * task - 6 * (j >= 2) + 3 * (arm == B)) * 1000
            t = {
                "arm": arm,
                "task": task,
                "ms": ms,
                "helped": False,
                "outcome": "submitted",
            }
            if i == 1 and j == 3:
                t.update(outcome="timeout", ms=LIMIT_MS)
            elif i == 2 and j == 1:
                t.update(outcome="skip")
            else:
                wrong = i % 5 == 0 and j == 1
                t.update(
                    exact=i != 3 or j != 0,
                    helped=i == 4 and j == 2,
                    wrong_cause=wrong,
                    wrong_action=wrong,
                    unsafe=wrong and i == 0,
                    effort=task + 2 - int(j >= 2),
                )
            attempts.append(t)
        people.append(
            {
                "id": f"S{i + 1:04d}",
                "authorized": i != 15,
                "seen_before": i == 14,
                "first": first,
                "attempts": attempts if i != 15 else [],
            }
        )
    people[12]["attempts"].pop()
    people[13]["attempts"][0]["task"] = 2
    return {
        "schema": "af.person-input.1",
        "mode": "synthetic",
        "role": "销售",
        "versions": VERSIONS.copy(),
        "difficulty": ["easy", "hard"],
        "people": people,
    }


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--example", action="store_true")
    source.add_argument("--report")
    parser.add_argument("--mode", choices=trial.MODES)
    parser.add_argument("--role", choices=trial.ROLES)
    args = parser.parse_args()
    if args.demo or args.example:
        ensure(args.mode is args.role is None)
        return example() if args.example else evaluate(example(), "synthetic", "销售")
    ensure(args.mode and args.role)
    return evaluate(load(args.report), args.mode, args.role)


if __name__ == "__main__":
    run(main)
