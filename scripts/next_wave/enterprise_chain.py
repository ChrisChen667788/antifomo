"""Live, account-specific handoffs. No client-provided stage decisions."""

import enterprise_actions
import enterprise_fulfil
import enterprise_library
import enterprise_mutual
import enterprise_outlook
import enterprise_pilot
import enterprise_pursuit
import enterprise_response
import enterprise_rollout
import enterprise_sourcing
import enterprise_strategy
import enterprise_success
from guarded import digest

MODULES = {
    "pursuit": enterprise_pursuit,
    "response": enterprise_response,
    "fulfil": enterprise_fulfil,
}
FIELD_LEVEL = {
    "pursuit": 7,
    "response": 7,
    "fulfil": 8,
    "library": 8,
    "strategy": 9,
    "sourcing": 9,
    "success": 10,
    "actions": 10,
    "mutual": 11,
    "pilot": 11,
    "rollout": 12,
    "outlook": 12,
}


def linked(ctx, rows):
    # Recompute the handoff chain from current server records. Never accept a
    # client-supplied projection or copy an older decision into the next stage.
    result = ctx.copy()
    source = rows.get("sourcing", (0, {}))[1]
    result["_sourcing"] = enterprise_sourcing.bridge(ctx, source)
    result["_origin_pins"] = {}
    for row in rows["pursuit"][1].get("items", {}).values():
        if (origin := row.get("source_link")) and (
            ref := enterprise_sourcing.bridge(ctx, source, origin["id"])
        ):
            result["_origin_pins"][origin["id"]] = ref["stamp"]
    result["_bid_origin"] = rows["response"][1].get("source", {}).get("stamp")
    for name in ("pursuit", "response", "fulfil"):
        state = rows[name][1]
        # Browsing a different lead must never move (or break) an existing bid.
        if name == "pursuit" and rows["response"][1].get("linked"):
            state = (
                {**state, "selected": rows["response"][1]["source"]["id"]}
                if state
                else {}
            )
        result["_" + name] = MODULES[name].bridge(result, state)
    result["_strategy"] = enterprise_strategy.bridge(
        result, rows.get("strategy", (0, {}))[1]
    )
    result["_success"] = enterprise_success.bridge(
        result, rows.get("success", (0, {}))[1]
    )
    # Independent pilots and standalone cutovers may coexist with a customer plan.
    # An approved record counts as a chain only if it actually imports its parent.
    result["_linked_stages"] = {
        m: bool(rows.get(m, (0, {}))[1].get("source")) for m in ("pilot", "rollout")
    }
    result["_rollout_started"] = bool(rows.get("rollout", (0, {}))[0])
    for name, mod in (
        ("mutual", enterprise_mutual),
        ("pilot", enterprise_pilot),
        ("rollout", enterprise_rollout),
        ("outlook", enterprise_outlook),
    ):
        state = rows.get(name, (0, {}))[1]
        result["_" + name] = (
            mod.bridge(result, state)
            if state and ctx.get("_generation", 10) >= FIELD_LEVEL[name]
            else None
        )
    result["_milestones"] = _stages(result, rows)
    return result


HINTS = {
    "mutual": "核对双方行动与客户确认记录",
    "pilot": "安排可复验的技术验证",
    "rollout": "检查上线窗口与回滚条件",
    "outlook": "复核预测及实际成交依据",
    "sourcing": "核对公告、有效期与转交依据",
    "pursuit": "确认标包、资格与跟进责任人",
    "strategy": "比较竞标方案并核准关键假设",
    "response": "核对答复与接收凭据",
    "fulfil": "复查交付承诺与履约结果",
    "success": "复核续约风险与客户回顾",
    "library": "核准并发布可复用经验",
}


def _stages(live, rows):
    stages = {}
    labels = enterprise_actions.LABELS | enterprise_actions.NEW_STAGES
    for name in (
        "sourcing",
        "pursuit",
        "strategy",
        "mutual",
        "pilot",
        "response",
        "rollout",
        "fulfil",
        "success",
        "library",
        "outlook",
    ):
        if FIELD_LEVEL[name] > live.get("_generation", 10):
            continue
        label = labels[name]
        revision, record = rows.get(name, (0, {}))
        ref = live.get("_" + name)
        if name == "library":
            lesson = live["_fulfil"]
            ready = bool(
                lesson
                and any(
                    item.get("live", {}).get("proof") == lesson["stamp"]
                    and enterprise_library.valid(live, item["live"])
                    for item in record.get("cards", {}).values()
                )
            )
        else:
            ref = live["_" + name]
            ready = bool(
                ref
                and (
                    not ref.get("expired")
                    or (
                        name == "pursuit"
                        and rows["response"][1].get("source", {}).get("stamp")
                        == ref["stamp"]
                        and live["_response"]
                    )
                )
            )
        stages[name] = {
            "module": name,
            "label": label,
            "revision": revision,
            "ready": ready,
            "status": "已核实" if ready else ("待核对" if revision else "未开始"),
            "started": bool(revision),
            "hint": HINTS[name] if not ready else "复查" + label + "的最新依据",
            "stamp": digest(
                [
                    live.get("basis"),
                    name,
                    revision,
                    ready,
                    ref.get("stamp") if ref else None,
                ]
            ),
        }
    return stages


def journey(ctx, rows, generation):
    live = ctx if "_milestones" in ctx else linked(ctx, rows)
    return [
        {k: item[k] for k in ("module", "label", "revision", "ready", "status")}
        for name, item in live["_milestones"].items()
        if FIELD_LEVEL[name] <= generation
    ]
