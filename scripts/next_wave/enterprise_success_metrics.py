"""Customer-side results, independent from seller revenue and forecasts."""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from forecast_io import day, ensure, instant
from guarded import digest

PHASES = (
    ("value", "核对客户价值", 60),
    ("scope", "对齐续期范围", 30),
    ("decision", "确认客户意向", 7),
    ("notice", "记录通知回执", 0),
)
HEALTH = {
    "missing": "待补数据",
    "red": "优先干预",
    "amber": "跟进风险",
    "green": "达到目标",
}


def today(ctx):
    return instant(ctx["now"]).date()


def percentage(a, b):
    return (
        str((Decimal(a) * 100 / b).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        if b
        else None
    )


def duration(row):
    return (day(row["end"]) - day(row["start"])).days + 1


def calendar(ctx, s):
    plan = s["plan"]
    cutoff = day(plan["end"]) - timedelta(days=plan["notice"])
    now = today(ctx)
    steps = []
    for key, title, lead in PHASES:
        due = max(day(plan["start"]), cutoff - timedelta(days=lead))
        record = s["milestones"].get(key)
        status = "open"
        if record:
            status = "late" if instant(record["at"]).date() > due else "done"
        elif now > due:
            status = "overdue"
        elif now == due:
            status = "today"
        steps.append(
            {"key": key, "title": title, "due": due.isoformat(), "status": status}
        )
    return {
        "end": plan["end"],
        "cutoff": cutoff.isoformat(),
        "days": (cutoff - now).days,
        "steps": steps,
    }


def comparison(base, row):
    blockers = []
    if base["cohort"] != row["cohort"]:
        blockers.append("观察群体或口径不一致")
    if duration(base) != duration(row):
        blockers.append("统计周期天数不同")
    if min(base["cases"], row["cases"]) < 30:
        blockers.append("至少一侧不足 30 笔")
    if not (7 <= duration(row) <= 90):
        blockers.append("观察窗口应为 7 至 90 天")
    # Estimate how much time the current volume would have taken at baseline
    # speed, never compare raw totals or round the ratio before the gate.
    projected = base["minutes"] * row["cases"]
    delta = projected - row["minutes"] * base["cases"]
    change = None if blockers else percentage(delta, projected)
    hours = (
        None
        if blockers
        else str(
            (Decimal(delta) / (base["cases"] * 60)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        )
    )
    return {"blockers": blockers, "saved_hours": hours, "change": change}


def diagnostic(ctx, s):
    plan = s["plan"]
    target = s.get("target")
    risk = []
    gaps = []
    stats = {}
    row = s.get("observations", [])[-1] if s.get("observations") else {}
    if not target:
        gaps.append("缺少客户成功标准")
    if not s.get("base"):
        gaps.append("缺少基线记录")
    if not row:
        gaps.append("缺少观察窗口")
    if row:
        stats.update(comparison(s["base"], row))
        age = (today(ctx) - day(row["end"])).days
        stats["age"] = age
        gaps.extend(stats["blockers"])
        if age > 45:
            gaps.append("最近一次观察已超过 45 天")
        if "active" in row:
            stats.update(
                adoption=percentage(row["active"], plan["seats"]),
                idle=plan["seats"] - row["active"],
            )
            if 100 * row["active"] < target["adoption"] * plan["seats"]:
                risk.append("活跃席位未达标")
        else:
            gaps.append("缺席位采纳记录")
        if "core" in row:
            stats["core_use"] = percentage(row["core"], plan["seats"])
            stats["login_only"] = row["active"] - row["core"]
            if 100 * row["core"] < target["usage"] * plan["seats"]:
                risk.append("有效使用不足")
        else:
            gaps.append("缺核心功能使用记录")
        if "passed" in row:
            stats["pass_rate"] = percentage(row["passed"], row["cases"])
            stats["failed"] = row["cases"] - row["passed"]
            if 100 * row["passed"] < target["quality"] * row["cases"]:
                risk.append("服务质量未达标")
            if row["critical"]:
                risk.append("存在严重故障")
        else:
            gaps.append("缺质量核验记录")
        allowed = (100 - target["saving"]) * s["base"]["minutes"] * row["cases"]
        actual = 100 * row["minutes"] * s["base"]["cases"]
        if not stats["blockers"] and actual > allowed:
            risk.append("处理效率未达标")
    overdue = any(x["status"] == "overdue" for x in calendar(ctx, s)["steps"])
    if overdue:
        risk.append("续约节点逾期")
    if today(ctx) > day(plan["end"]):
        risk.append("服务期已结束")
    actions = [x for x in s["actions"] if x["state"] != "closed"]
    if actions:
        risk.append("干预尚未复验")
    late = any(day(x["due"]) < today(ctx) for x in actions)
    if late:
        risk.append("干预已逾期")
    critical = late or row.get("critical", 0) or "服务期已结束" in risk
    level = (
        "red"
        if critical or len(risk) >= 2
        else ("missing" if gaps else ("amber" if risk else "green"))
    )
    return {
        "health": level,
        "stats": stats,
        "risk": risk,
        "gaps": gaps,
        "eligible": not (risk or gaps),
    }


def expansion(ctx, s, demand, price):
    analysis = diagnostic(ctx, s)
    ensure(analysis["eligible"])
    # Demand is incremental *additional* users, existing idle seats first.
    released = analysis["stats"]["idle"]
    additional = max(0, demand - released)
    return {
        "demand": demand,
        "price": price,
        "reuse": min(demand, released),
        "additional": additional,
        "total": s["plan"]["seats"] + additional,
        "annual_minor": additional * price,
        "currency": s["plan"]["currency"],
    }


def scenarios(s, report):
    """Compare alternatives without turning a model output into a proposed commitment."""
    current = s["plan"]["seats"]
    row = s["observations"][-1] if s["observations"] else {}
    active = row.get("active")
    minimum = max(1, active or 0)
    extra = s.get("proposal") if report["eligible"] else None
    proposal = extra["total"] if extra and extra["additional"] else None
    return [
        {"option": "retain", "seats": current, "attention": "确认本期问题及使用范围"},
        {
            "option": "reduce",
            "seats": minimum if active is not None and minimum < current else None,
            "attention": "优先保留本期活跃人群，调整前需复核"
            if active is not None and minimum < current
            else "暂无可核实的闲置余量",
        },
        {
            "option": "expand",
            "seats": proposal,
            "attention": (
                "先复用闲置席位，核实增购审批"
                if proposal
                else ("无需增购" if extra else "需先通过门槛并完成测算")
            ),
        },
        {"option": "exit", "seats": 0, "attention": "确认业务迁移与停服交接"},
    ]


def customer_record(ctx, s):
    """Build the actual internal review draft. No copied free text or private roster."""
    analysis = diagnostic(ctx, s)
    options = s["decision"]
    base = s["base"]
    current = s["observations"][-1]

    def window(data):
        return {k: data[k] for k in ("start", "end", "cases", "minutes")}

    return {
        "schema": "af.success-review.1",
        "period": s["cycle"],
        "service": {k: s["plan"][k] for k in ("start", "end", "seats")},
        "baseline": window(base),
        "observed": window(current),
        "targets_pct": {
            k: s["target"][k] for k in ("adoption", "usage", "quality", "saving")
        },
        "metrics": {
            k: v for k, v in analysis["stats"].items() if k not in {"age", "blockers"}
        },
        "health": analysis["health"],
        "alerts": analysis["risk"],
        "interventions_closed": sum(x["state"] == "closed" for x in s["actions"]),
        "next_period": {
            "option": options["option"],
            "seats": options["seats"],
            "due": options["due"],
        },
        "cutoff": calendar(ctx, s)["cutoff"],
        "next_action": {
            "retain": "对齐使用范围及本期改进事项",
            "reduce": "逐项确认拟保留人员与业务连续性",
            "expand": "确认额外需求、可复用席位和审批安排",
            "exit": "核实迁移、数据交接及停服安排",
        }[options["option"]],
        "evidence_digest": digest(
            [
                s["_scope"],
                s["cycle"],
                s["target"]["proof"],
                base["proof"],
                *[
                    current[k]
                    for k in ("proof", "active_proof", "core_proof", "quality_proof")
                ],
                options["proof"],
            ]
        ),
        "limitations": "同口径观测估算，不代表已实现金额。方案仅供讨论，未签约或向外发送。",
    }
