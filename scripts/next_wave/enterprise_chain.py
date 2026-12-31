"""Live, account-specific handoffs. No client-provided stage decisions."""

import enterprise_actions
import enterprise_briefing
import enterprise_calibration
import enterprise_estimate
import enterprise_fieldcheck
import enterprise_finder
import enterprise_fulfil
import enterprise_library
import enterprise_mutual
import enterprise_outlook
import enterprise_pilot
import enterprise_practicum
import enterprise_pursuit
import enterprise_response
import enterprise_rollout
import enterprise_scope
import enterprise_signoff
import enterprise_sourcing
import enterprise_strategy
import enterprise_success
import enterprise_trace
import enterprise_variance
import enterprise_vocabulary
from guarded import digest

MODULES = {
    "pursuit": enterprise_pursuit,
    "response": enterprise_response,
    "fulfil": enterprise_fulfil,
}
FIELD_LEVEL = {
    "fieldcheck": 17,
    "calibration": 18,
    "practicum": 18,
    "vocabulary": 15,
    "finder": 15,
    "trace": 16,
    "briefing": 16,
    "scope": 13,
    "estimate": 13,
    "signoff": 14,
    "variance": 14,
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
    accepted = rows.get("signoff", (0, {}))[1]
    result["_controllers"] = {
        k["by"]
        for field in ("_owner", "_reviewer")
        if (k := accepted.get(field)) and enterprise_response.live(ctx, k)
    }
    result["_rollout_started"] = bool(rows.get("rollout", (0, {}))[0])
    for name, mod in (
        ("mutual", enterprise_mutual),
        ("pilot", enterprise_pilot),
        ("rollout", enterprise_rollout),
        ("outlook", enterprise_outlook),
        ("scope", enterprise_scope),
        ("estimate", enterprise_estimate),
        ("signoff", enterprise_signoff),
        ("variance", enterprise_variance),
        ("vocabulary", enterprise_vocabulary),
        ("finder", enterprise_finder),
        ("trace", enterprise_trace),
        ("briefing", enterprise_briefing),
        ("fieldcheck", enterprise_fieldcheck),
        ("calibration", enterprise_calibration),
        ("practicum", enterprise_practicum),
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
    "fieldcheck": "先给出正确分类，再比较两代检索。",
    "calibration": "检查修订样本和反例，先试用再启用。",
    "practicum": "用相同任务比较两种检索，分别记录独立作答与用时。",
    "vocabulary": "把团队常说的词与业务原因对应，检查误命中后再核准。",
    "finder": "用工作中的说法提问，查看授权项目的整改经验。",
    "trace": "核对变更条目和有效凭据，固定交接依据。",
    "briefing": "逐项核实依据，明确下一步工作，再由接收人确认。",
    "scope": "区分原范围与新增要求，确认本轮可报价条目。",
    "estimate": "逐项估算投入，核对折让、授权与客户接受记录。",
    "signoff": "复查交付缺陷，逐项登记客户验收和实际成本。",
    "variance": "核对毛利差额，跟踪整改结果，查找其他项目的处理经验。",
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
        "scope",
        "estimate",
        "signoff",
        "variance",
        "vocabulary",
        "finder",
        "trace",
        "briefing",
        "fieldcheck",
        "calibration",
        "practicum",
    ):
        if FIELD_LEVEL[name] > live.get("_generation", 10):
            continue
        label = labels[name]
        revision, record = rows.get(name, (0, {}))
        # Personal shortcuts are independent of shared project milestones.
        if name in ("finder", "practicum", "fieldcheck"):
            revision = 0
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
    if "finder" in stages:
        stages["finder"].update(status="随时查找", started=False)
        if not stages["vocabulary"]["ready"]:
            stages["vocabulary"]["status"] = "按需维护"
    for name in ("fieldcheck", "calibration", "practicum"):
        if name in stages and not stages[name]["ready"]:
            stages[name].update(status="按需使用", started=False)
    return stages


def journey(ctx, rows, generation):
    live = ctx if "_milestones" in ctx else linked(ctx, rows)
    return [
        {k: item[k] for k in ("module", "label", "revision", "ready", "status")}
        for name, item in live["_milestones"].items()
        if FIELD_LEVEL[name] <= generation
    ]
