"""Conservative sequence selection for already measured and safe alternatives."""

from __future__ import annotations

# A repeat is useful when comparing like-for-like figures or events. A chapter
# boundary or a user-pinned visual interrupts any run of automatic illustrations.
FIXED = {
    "timeline",
    "datePairs",
    "dates",
    "indicators",
    "gate",
    "cycle",
    "returnBranch",
    "exceptionRow",
    "conditionList",
    "planes",
    "retrieval",
    "retrievalUp",
    "blueprint",
    "inference",
    "peers",
}


def _eligible(page):
    chosen = page["selected"]
    opts = page["alternatives"]
    winner = opts[chosen]
    yield chosen, 0.0
    if (
        page["protected"]
        or page["scene"] in FIXED
        or (page["judge"] and page["judge"].get("status") == "ok")
        or "score" not in winner
    ):
        return
    for k, grade in enumerate(opts):
        if (
            k == chosen
            or "score" not in grade
            or grade["rejected"]
            or grade["flags"]
            or grade["visual"]
            or grade.get("scene") == page["scene"]
            or grade["layout"] != page["target"]
            or grade["treatment"] != "auto"
            or grade.get("scene") in {"datePairs", "timeline", "dates"}
        ):
            continue
        loss = max(0, winner["score"] - grade["score"])
        if loss <= 1:
            # Choosing an alternative always has a cost even if single-page rank
            # had kept the authored draft on a near tie.
            yield k, loss + 0.20


def plan(trace):
    """Shortest path over last two visual states, never changing order or copy."""
    paths = {(None, None): (0.0, 0, ())}
    for i, page in enumerate(trace):
        next_paths = {}
        for k, loss in _eligible(page):
            # Preserve the speaker's opening and closing beats. A blocked
            # middle panel is not a reason to change either bookend.
            if i in (0, len(trace) - 1) and k != page["selected"]:
                continue
            g = page["alternatives"][k]
            scene = (
                page["scene"] if k == page["selected"] else g.get("scene", g["layout"])
            )
            state = (
                None
                if page["protected"] or scene in FIXED
                else (scene, g.get("heavy", False))
            )
            for (a, b), (cost, changes, ids) in paths.items():
                penalty = 0
                if state and a and b:
                    if a[0] == b[0] == state[0]:
                        penalty += 1.65
                    if a[1] and b[1] and state[1]:
                        penalty += 0.75
                next_id = (b, state)
                new = (
                    round(cost + loss + penalty, 6),
                    changes + int(k != page["selected"]),
                    ids + (k,),
                )
                if next_id not in next_paths or new < next_paths[next_id]:
                    next_paths[next_id] = new
        paths = next_paths
    return min(paths.values())[2]


def apply(trace):
    for i, k in enumerate(plan(trace)):
        p = trace[i]
        if k != p["selected"]:
            p["single_page_pick"] = p["selected"]
            p["selected"] = k
            g = p["alternatives"][k]
            p["scene"] = g.get("scene", g["layout"])
            p["revision"] = {
                "reason": "deck_rhythm",
                "action": "restore_semantic_layout",
                "loss": round(
                    max(
                        0,
                        p["alternatives"][p["single_page_pick"]]["score"] - g["score"],
                    ),
                    4,
                ),
            }
            yield i
