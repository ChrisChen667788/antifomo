"""Live, account-specific handoffs. No client-provided stage decisions."""

import enterprise_fulfil
import enterprise_library
import enterprise_pursuit
import enterprise_response

MODULES = {
    "pursuit": enterprise_pursuit,
    "response": enterprise_response,
    "fulfil": enterprise_fulfil,
}
FIELD_LEVEL = {"pursuit": 7, "response": 7, "fulfil": 8, "library": 8}


def linked(ctx, rows):
    # Recompute the handoff chain from current server records. Never accept a
    # client-supplied projection or copy an older decision into the next stage.
    result = ctx.copy()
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
    return result


def journey(ctx, rows, generation):
    live = linked(ctx, rows)
    path = []
    for name, label in (
        ("pursuit", "商机资格"),
        ("response", "应标签收"),
        ("fulfil", "履约复盘"),
        ("library", "经验发布"),
    ):
        if FIELD_LEVEL[name] > generation:
            continue
        revision, record = rows[name]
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
        path.append(
            {
                "module": name,
                "label": label,
                "revision": revision,
                "ready": ready,
                "status": "已核实" if ready else ("待核对" if revision else "未开始"),
            }
        )
    return path
