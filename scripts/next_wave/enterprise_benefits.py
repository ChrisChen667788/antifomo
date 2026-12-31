"""Read-only practicum evidence. Never load participant state from a file."""

from statistics import mean, median

import enterprise_practicum as trial
from enterprise_response import number
from forecast_io import Parser, ensure, load, run

VERSIONS = trial.VERSIONS
COUNT = [
    "tasks",
    "submitted",
    "exact",
    "exact_card",
    "unaided_correct",
    "recovered",
    "independent",
    "wrong_cause",
    "wrong_action",
    "unsafe",
    "helped",
    "skipped",
    "timeout",
]
OBSERVATIONS = (
    "independent",
    "wrong_action",
    "wrong_cause",
    "unsafe",
    "helped",
    "skipped",
    "timeout",
)
PER_ARM = trial.TOTAL // 2
MS_HOUR = 3_600_000


def _bounded(value, lo, hi):
    ensure(type(value) in (int, float) and lo <= value <= hi)
    ensure(round(value, 2) == value)


def _validate_arm(a, tasks):
    ensure(
        type(a) is dict
        and set(a)
        == {
            *COUNT,
            "independent_pct",
            "median_s",
            "independent_median_s",
            "effort_mean",
        }
    )
    for key in COUNT:
        number(a[key], 0, tasks)
    submitted = a["submitted"]
    ensure(a["tasks"] == tasks == submitted + a["skipped"])
    ensure(a["timeout"] <= a["skipped"] and a["helped"] + a["unaided_correct"] <= tasks)
    ensure(a["exact_card"] <= a["exact"] <= submitted)
    ensure(a["independent"] <= a["exact"] <= submitted - a["recovered"])
    ensure(a["unaided_correct"] == a["independent"] + a["recovered"])
    ensure(a["unsafe"] <= a["wrong_action"])
    ensure(max(a["wrong_action"], a["wrong_cause"]) + a["unaided_correct"] <= submitted)
    ensure(
        submitted
        <= a["unaided_correct"] + a["wrong_cause"] + a["wrong_action"] + a["helped"]
    )
    _bounded(a["independent_pct"], 0, 100)
    ensure(a["independent_pct"] == round(a["independent"] * 100 / tasks, 1))
    _bounded(a["median_s"], 0, trial.SECONDS)
    if a["independent"]:
        _bounded(a["independent_median_s"], 0, trial.SECONDS)
        if a["independent"] == tasks:
            ensure(a["independent_median_s"] == a["median_s"])
    else:
        ensure(a["independent_median_s"] is None)
    if submitted:
        _bounded(a["effort_mean"], 1, 5)
        ensure(
            a["effort_mean"]
            == round(round(a["effort_mean"] * submitted) / submitted, 2)
        )
    else:
        ensure(a["effort_mean"] is None)


def _validate_paired(p, arms):
    ensure(type(p) is dict and set(p) == {"errors", "median_block_delta_ms"})
    bound = trial.SECONDS * PER_ARM * 1000
    delta = p["median_block_delta_ms"]
    _bounded(delta, -bound, bound)
    ensure(delta * 2 == int(delta * 2))
    counts = p["errors"]
    ensure(type(counts) is dict and set(counts) == set(trial.ARMS))
    for arm, a in arms.items():
        lower = max(
            a["wrong_cause"],
            a["wrong_action"],
            a["submitted"] - a["unaided_correct"] - a["helped"],
        )
        upper = min(
            a["wrong_cause"] + a["wrong_action"], a["submitted"] - a["unaided_correct"]
        )
        number(counts[arm], lower, upper)


def _validate_group(g, paired_schema):
    ensure(type(g) is dict and g["mode"] in trial.MODES and g["role"] in trial.ROLES)
    human = g["mode"] == "human"
    fields = {"role", "mode"}
    if "suppressed" in g:
        ensure(human and g["suppressed"] is True and set(g) == fields | {"suppressed"})
        return
    fields.update(("enrolled", "paired"))
    n = number(g["enrolled"], 1, trial.LIMIT)
    paired = number(g["paired"], trial.HUMAN_MIN if human else 0, n)
    if not paired:
        ensure(set(g) == fields)
        return
    if paired_schema:
        fields.add("paired_changes")
    ensure(
        set(g) == fields | {"baseline_first", "arms", "change_pp", "change_median_s"}
    )
    number(g["baseline_first"], 0, paired)
    ensure(type(g["arms"]) is dict and set(g["arms"]) == set(trial.ARMS))
    before, after = (g["arms"][arm] for arm in trial.ARMS)
    for a in (before, after):
        _validate_arm(a, paired * PER_ARM)
    if paired_schema:
        _validate_paired(g["paired_changes"], g["arms"])
    _bounded(g["change_pp"], -100, 100)
    _bounded(g["change_median_s"], -trial.SECONDS, trial.SECONDS)
    ensure(
        g["change_pp"] == round(after["independent_pct"] - before["independent_pct"], 1)
    )
    ensure(g["change_median_s"] == round(after["median_s"] - before["median_s"], 2))


def from_report(report, mode, role):
    """One selected cohort only. A marginal median is never a paired change."""
    ensure(
        type(report) is dict
        and set(report)
        == {"schema", "arms", "human_min", "limit_s", "notice", "groups"}
    )
    ensure(report["arms"] in VERSIONS.values())
    paired_schema = report["arms"] == VERSIONS[20]
    ensure(
        report["schema"] == ("af.practicum.2" if paired_schema else "af.practicum.1")
    )
    ensure(
        report["human_min"] == trial.HUMAN_MIN and report["limit_s"] == trial.SECONDS
    )
    ensure(
        report["notice"]
        == "合成情境，真人身份与新人经历为自报。仅供内部试用，不代表生产验收。"
    )
    groups = report["groups"]
    ensure(
        type(groups) is list and 0 < len(groups) <= len(trial.MODES) * len(trial.ROLES)
    )
    by_key = {}
    for g in groups:
        _validate_group(g, paired_schema)
        key = (g["mode"], g["role"])
        ensure(key not in by_key)
        by_key[key] = g
    ensure(sum(g.get("enrolled", 1) for g in groups) <= trial.LIMIT)
    ensure((mode, role) in by_key)
    g = by_key[mode, role]
    out = {
        "schema": "af.benefits.1",
        "source": "group_export",
        "mode": mode,
        "population": trial.MODES[mode],
        "role": role,
        "versions": report["arms"].copy(),
        "production_approved": False,
        "organizational_roi": None,
        "paired_changes": None,
        "conditional_scenario": None,
    }
    if g.get("suppressed"):
        return dict(out, suppressed=True)
    out.update(
        enrolled=g["enrolled"],
        paired=g["paired"],
        incomplete=g["enrolled"] - g["paired"],
    )
    if not g["paired"]:
        return out
    a, b = (g["arms"][arm] for arm in trial.ARMS)
    if paired_schema:
        p = g["paired_changes"]
        out["paired_changes"] = {
            "median_block_delta_s": p["median_block_delta_ms"] / 1000
        }
        out["submitted_error_pct"] = {
            arm: round(100 * p["errors"][arm] / a["submitted"], 2)
            if a["submitted"]
            else None
            for arm, a in g["arms"].items()
        }
    checks = {
        "incomplete": bool(out["incomplete"]),
        "missing_order": g["baseline_first"] in (0, g["paired"]),
        "fewer_independent": b["independent"] < a["independent"],
        "more_wrong_actions": b["wrong_action"] > a["wrong_action"],
        "unsafe_candidate": b["unsafe"] > 0,
    }
    return dict(
        out,
        cautions=[k for k, v in checks.items() if v],
        baseline_first=g["baseline_first"],
        arms=g["arms"],
        delta_pp={k: round(100 * (b[k] - a[k]) / a["tasks"], 2) for k in OBSERVATIONS},
        difference_of_medians_s=g["change_median_s"],
    )


def _validate_costs(costs):
    ensure(
        type(costs) is dict
        and set(costs)
        == {
            "training_s",
            "setup_s",
            "review_s_per_task",
            "hourly_fen",
            "fixed_fen",
            "per_task_fen",
        }
    )
    for k, value in costs.items():
        number(value, int(k == "hourly_fen"), 10**9)


def _scenario(costs, saved_ms, n):
    """Contribution in fen times milliseconds/hour. Keep exact units until display."""
    rate = costs["hourly_fen"]
    fixed_ms = 1000 * (costs["training_s"] + costs["setup_s"])
    marginal_ms = saved_ms - n * costs["review_s_per_task"] * 1000
    fixed = fixed_ms * rate + costs["fixed_fen"] * MS_HOUR
    marginal = marginal_ms * rate - n * costs["per_task_fen"] * MS_HOUR
    return {
        "scope": "all_independent_only",
        "assumptions": costs.copy(),
        "matched_tasks": n,
        "gross_saved_s": saved_ms / 1000,
        "net_saved_s": (marginal_ms - fixed_ms) / 1000,
        "net_time_value_less_fees_fen": round((marginal - fixed) / MS_HOUR, 2),
        "break_even_tasks": (fixed * n + marginal - 1) // marginal
        if marginal > 0
        else None,
    }


def from_practicum(ctx, state, mode, role, costs=None):
    """Call with the current trusted admin context and practicum state in memory."""
    generation = ctx.get("_generation", 18)
    ensure(type(generation) is int and generation in VERSIONS)
    report = trial.run(ctx, state, {"action": "export"})["report"]
    ensure(report["arms"] == VERSIONS[generation])
    if costs is not None:
        _validate_costs(costs)
    out = from_report(report, mode, role)
    out["source"] = "authorized_practicum"
    if not out.get("paired"):
        return out

    elapsed, success, difficulty = [], [], []
    gains = losses = 0
    for row in state["rows"].values():
        if (row["mode"], row["role"]) != (mode, role) or "consented" not in row:
            continue
        if not trial._live(ctx, row) or len(row["attempts"]) != trial.TOTAL:
            continue
        arms = {a: [t for t in row["attempts"] if t["arm"] == a] for a in trial.ARMS}
        pairs = list(zip(arms["baseline"], arms["candidate"], strict=True))
        ensure(len(pairs) == PER_ARM)
        delta = []
        for a, b in pairs:
            gains += int(b["independent"] and not a["independent"])
            losses += int(a["independent"] and not b["independent"])
            delta.append(b["ms"] - a["ms"])
        elapsed.append(sum(delta))
        # Equal weight per participant. Never turn skips or faster mistakes into savings.
        if all(a["independent"] and b["independent"] for a, b in pairs):
            success.append(sum(delta))
        if all(not a["skipped"] and not b["skipped"] for a, b in pairs):
            difficulty.append(mean(b["effort"] - a["effort"] for a, b in pairs))

    ensure(len(elapsed) == out["paired"])
    changes = {
        "median_block_delta_s": median(elapsed) / 1000,
        "independent_gained_tasks": gains,
        "independent_lost_tasks": losses,
        "all_independent": None,
        "all_rated": None,
    }
    out["paired_changes"] = changes
    minimum = trial.HUMAN_MIN if mode == "human" else 1
    if len(difficulty) >= minimum:
        changes["all_rated"] = {
            "people": len(difficulty),
            "mean_effort_delta": round(mean(difficulty), 2),
        }
    if len(success) >= minimum:
        changes["all_independent"] = {
            "people": len(success),
            "median_block_delta_s": median(success) / 1000,
        }
        if costs is not None:
            out["conditional_scenario"] = _scenario(
                costs, -sum(success), len(success) * PER_ARM
            )
    return out


def demo(generation=18):
    """Legacy arithmetic fixture through V19. V20 runs the actual local search."""
    if generation == 20:
        from enterprise_paired20 import rehearse

        return rehearse()
    from test_enterprise_practicum import Lab

    class FixedLab(Lab):
        def ctx(self, who="editor"):
            return {**super().ctx(who), "_generation": generation}

    ensure(generation in VERSIONS)
    lab = FixedLab(size=4)
    lab.lookup = lab.exact_lookup
    for i, who in enumerate(("editor", "other", "user2", "user3")):
        lab.start(who)
        for j in range(trial.TOTAL):
            if j:
                lab.act("begin", who)
            candidate = (j >= PER_ARM) != bool(i % 2)
            lab.advance(((28, 64) if candidate else (40, 72))[j % 2] + i)
            if i == 3 and j == 1:
                choices = lab.get(who)["state"]["rows"][0]["choices"]
                wrong = trial.CASES["销售"][1][2][2]
                lab.answer(who, decision=choices.index(wrong) + 1)
            else:
                lab.answer(who, effort=2 if candidate else 3)
    costs = {
        "training_s": 120,
        "setup_s": 60,
        "review_s_per_task": 2,
        "hourly_fen": 18000,
        "fixed_fen": 300,
        "per_task_fen": 5,
    }
    result = from_practicum(lab.ctx("admin"), lab.s, "synthetic", "销售", costs)
    ensure(result["versions"] == VERSIONS[generation])
    return dict(
        result, scripted_clock=True, scripted_exact_lookup=True, real_participants=0
    )


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--report")
    parser.add_argument("--generation", type=int, choices=VERSIONS)
    parser.add_argument("--mode", choices=trial.MODES)
    parser.add_argument("--role", choices=trial.ROLES)
    args = parser.parse_args()
    if args.demo:
        ensure(args.mode is args.role is None)
        return demo(args.generation or 18)
    ensure(args.mode and args.role)
    summary = from_report(load(args.report), args.mode, args.role)
    if args.generation is not None:
        ensure(summary["versions"] == VERSIONS[args.generation])
    return summary


if __name__ == "__main__":
    run(main)
