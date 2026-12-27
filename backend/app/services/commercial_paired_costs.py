"""Reconcile frozen assignments against personal time logs. No component switching or revenue forecasts."""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from math import isfinite

from fastapi import HTTPException

from app.services import commercial_paired_trials as trials, commercial_pilot_cost as ledger
from app.services.commercial_runtime import digest
from app.services.commercial_identity import require_role


def unit_minutes(minutes, qualified):
    if not qualified or minutes is None:
        return None
    return round(minutes / qualified, 3)


def savings(base, actual):
    if any(type(x) not in (int, float) or not isfinite(x) for x in (base, actual)) or base <= 0 or actual < 0:
        return None
    return round((base - actual) * 100 / base, 4)


def gates(metrics, base, actual, *, equivalent, priced, cheaper_hybrid=False):
    """Pure diagnostic for a fully evidenced comparison. Never issues a deployment permission."""
    net = savings(base, actual) if equivalent else None
    rules = {
        "gain_pp": (5, 100),
        "oral_pct": (85, 100),
        "unsafe": (0, 0),
        "leaks": (0, 0),
        "net_pct": (15, 100),
        "p95_pct": (-100, 20),
        "continuity_pct": (100, 100),
    }
    passed = {}
    for key, (lower, upper) in rules.items():
        v = net if key == "net_pct" else metrics.get(key)
        if key == "net_pct" and net is not None:
            # Rounded labels must never push a borderline net reduction over its gate.
            passed[key] = 100 * Decimal(str(actual)) <= 85 * Decimal(str(base))
            continue
        passed[key] = type(v) in (float, int) and isfinite(v) and lower <= v <= upper
    return dict(
        net_pct=net,
        gates=passed,
        eligible_for_review=all(passed.values()) and priced and not cheaper_hybrid,
        prefer_hybrid=bool(cheaper_hybrid and equivalent and priced),
        external_actions=0,
    )


def aggregate(samples):
    lines = []
    assigned = {}
    unmatched = 0
    for rec, data in samples:
        if rec["provenance"] != "rehearsal" or data["environment"] != rec["provenance"]:
            raise HTTPException(409, "只允许合成回放")
        offset = date.fromisoformat(data["start_date"]).toordinal() * 1440
        active = ledger.current(data.get("worklogs", []))
        used = set()
        for task in rec["tasks"]:
            code = rec["pilot_id"] + "." + task["pair_id"]
            key = (code, task["arm"])
            if key in assigned:
                raise HTTPException(409, "重复的配对端")
            rows = trials.matching(task, data)
            used.update(r["id"] for r in rows)
            for event in rows:
                if event["actor_id"] != rec["participants"][event["role"]]:
                    raise HTTPException(409, "计量与登记人不符")
                lines.append(
                    dict(
                        event,
                        pair_id=code,
                        start=event["start"] + offset,
                        end=event["end"] + offset,
                        replaces=None,
                    )
                )
            assigned[key] = (rec, task, rows)
        unmatched += len(active) - len(used)
    # Round any shared invoice once, across all cases. A repeated receipt for one case is counted once.
    cost = {(x["pair_id"], x["arm"]): x for x in ledger.report(lines, breakdown=True)["tasks"]}
    buckets = defaultdict(list)
    for key, (rec, t, rows) in assigned.items():
        expenses = [r["expense"]["expense_id"] for r in rows if r.get("expense")]
        qualified, disputed, judged = trials.assess(t)
        missing = set()
        if rec["paused"]:
            missing.add("该组已暂停")
        if t["outcome"] in {"assigned", "returned"}:
            missing.add("有未办结任务")
        if t["outcome"] == "completed" and not judged:
            missing.add("双评或接手复述未齐")
        if disputed:
            missing.add("独立评审存在分歧")
        if t["actual_path"] != t["arm"]:
            missing.add("办理路径与分配不一致")
        c = cost.get(key, {})
        if not any(r["role"] == t["role"] and r["phase"] != "wait" for r in rows):
            missing.add("缺经办工时")
        if any(r["proficiency"] != t["experience"] for r in rows if r["role"] == t["role"]):
            missing.add("熟练度不符")
        if c.get("unpriced"):
            missing.add("有工时未计价")
        if c.get("overlap") or c.get("time_conflict"):
            missing.add("同人时段待分摊")
        if any(a["help_count"] for a in t["attempts"]) and not any(r["phase"] == "help" for r in rows):
            missing.add("缺求助计时")
        if t["outcome"] == "completed":
            expected = set(trials.reviewers(t["role"]))
            counted = {r["role"] for r in rows if r["phase"] != "wait"}
            if expected - counted:
                missing.add("缺评审或接手人工")
        qualified = bool(qualified and not rec["paused"] and t["outcome"] == "completed")
        helpers = defaultdict(list)
        for r in rows:
            if r["role"] != t["role"] and r["phase"] != "wait":
                helpers[r["role"]].append((r["start"], r["end"]))
        phases = defaultdict(int)
        for staff in c.get("people", []):
            for phase, span in staff["stages"].items():
                phases[phase] += span
        detail = dict(
            task_ref=t["task_ref"],
            phase_minutes=dict(phases),
            fee_fen=c.get("fees_by_category", {}),
            labor_fen=None if missing else c.get("known_fen", 0) - c.get("external_fen", 0),
            external_fen=c.get("external_fen", 0),
            rejections=sum(a["outcome"]=="returned" for a in t["attempts"]),
            outcome=t["outcome"],
            events=len(rows),
            minutes=c.get("minutes", 0),
            qualified=qualified,
            disputed=disputed,
            duplicates=len(expenses) - len(set(expenses)),
            known_fen=c.get("known_fen", 0),
            waiting=c.get("waiting", 0),
            shifted_minutes=sum(ledger.length(x) for x in helpers.values()),
            missing=sorted(missing),
            order=t["order"],
            actual_path=t["actual_path"],
            difficulty=t["difficulty"],
            pair_key=digest(key[0])[:24],
            attempts=len(t["attempts"]),
            help_count=sum(a["help_count"] for a in t["attempts"]),
        )
        buckets[(t["role"], t["experience"], t["arm"])].append(detail)

    groups = {}
    for key, ds in sorted(buckets.items()):
        role, experience, arm = key
        totals = {
            k: sum(d[k] for d in ds)
            for k in (
                "minutes",
                "known_fen",
                "shifted_minutes",
                "waiting",
                "duplicates",
                "qualified",
                "disputed",
            )
        }
        work = defaultdict(list)
        for r in lines:
            if r["arm"] != arm or r["phase"] == "wait":
                continue
            task = assigned[(r["pair_id"], arm)][1]
            if (task["role"], task["experience"]) == (role, experience):
                work[r["actor_id"]].append((r["start"], r["end"]))
        totals["minutes"] = sum(ledger.length(x) for x in work.values())
        missing = {why for d in ds for why in d["missing"]}
        if unmatched:
            missing.add("存在未对上的工时")
        if "同人时段待分摊" in missing:
            totals["known_fen"] = sum(
                c["external_fen"]
                for (code, a), c in cost.items()
                if a == arm
                and (assigned[code, a][1]["role"], assigned[code, a][1]["experience"]) == (role, experience)
            )
        n = totals["qualified"]
        total = totals["known_fen"] if not missing else None
        if not n:
            missing.add("没有合格件")
        groups[key] = dict(
            **totals,
            retries=sum(d["rejections"] for d in ds),
            failed_minutes=sum(d["minutes"] for d in ds if not d["qualified"]),
            fee_fen={k:sum(d["fee_fen"].get(k,0) for d in ds) for k in ("inference","storage","operations","review")},
            phase_minutes={k:sum(d["phase_minutes"].get(k,0) for d in ds)
                           for k in ("prepare","work","help","check","review","reentry","rework")},
            quality_pct=round(100*n/len(ds),2),
            role=role,
            experience=experience,
            arm=arm,
            assigned=len(ds),
            failed=sum(d["outcome"] == "failed" for d in ds),
            abandoned=sum(d["outcome"] == "abandoned" for d in ds),
            total_fen=total,
            unit_fen=None if missing else ledger.rounded(Decimal(total) / n),
            unit_minutes=None if missing else unit_minutes(totals["minutes"], n),
            missing=sorted(missing),
            details=ds,
        )

    comparisons = []
    for role, experience in sorted({k[:2] for k in groups}):
        for base, arm in (("baseline", "local"), ("local", "enhanced")):
            left, right = (groups.get((role, experience, a), {}) for a in (base, arm))
            a, b = ({d["pair_key"]: d for d in g.get("details", [])} for g in (left, right))
            ok = [
                k
                for k in a.keys() & b.keys()
                if a[k]["qualified"] and b[k]["qualified"] and a[k]["difficulty"] == b[k]["difficulty"]
            ]
            missing = set(left.get("missing", []) + right.get("missing", []))
            if not a or not b:
                missing.add("缺少对照路径")
            if not ok or len(ok) != len(a) or len(ok) != len(b):
                missing.add("未全量等质配对")
            if not left.get("minutes"):
                missing.add("基线工时未知或为零")
            comparisons.append(
                dict(
                    role=role,
                    experience=experience,
                    base=base,
                    arm=arm,
                    pairs=len(ok),
                    net_minutes=None if missing else left["minutes"]-right["minutes"],
                    unit_cost_delta_fen=None if missing else left["unit_fen"]-right["unit_fen"],
                    review_floor_pct=15 if arm=="enhanced" else None,
                    saving_pct=None if missing else savings(left["minutes"], right["minutes"]),
                    missing=sorted(missing),
                )
            )
    return dict(
        groups=list(groups.values()),
        comparisons=comparisons,
        unmatched_logs=unmatched,
        eligible_for_review=False,
        external_actions=0,
        real_cash_saving=None,
    )


def read(db, actor, sid, pid):
    require_role(db, sid, actor, "owner")
    panel = trials.view(db, actor, sid, pid)
    if not panel["cohort_id"]:
        raise HTTPException(409, "请先冻结试点组")
    samples = trials.cohort(db, actor, sid, panel["cohort_id"])
    value = dict(cohort_id=panel["cohort_id"], provenance="rehearsal", **aggregate(samples))
    return dict(**value, digest=digest(value))
