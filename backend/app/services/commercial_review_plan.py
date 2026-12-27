"""Read-only separation-of-duty check. No assignments or grants are made here."""

from itertools import combinations


def shortage(candidates):
    """Maximum deficit over all subsets (Hall's theorem), at most four roles."""
    missing, bottleneck = 0, ()
    for size in range(1, len(candidates) + 1):
        for group in combinations(candidates, size):
            pool = set().union(*(candidates[key] for key in group))
            if size - len(pool) > missing:
                missing, bottleneck = size - len(pool), group
    return missing, list(bottleneck)


def review_plan(jobs, viewer, data, state, reviews, departments):
    if state not in ("ready", "review") or data.get("handoff"):
        return None
    used = {data["proposal"]["author"], *(r["actor"] for r in reviews.values())}
    candidates = {
        key: {uid for uid, roles in jobs.items() if uid not in used and key in roles}
        for key in (*departments, "manager")
        if key not in reviews
    }
    missing, bottleneck = shortage(candidates)
    # Only report this viewer's choices. Do not expose a directory of grants.
    preserve = []
    avoid = []
    for key, members in candidates.items():
        if viewer in members:
            remaining = {k: v - {viewer} for k, v in candidates.items() if k != key}
            after, _ = shortage(remaining)
            (avoid if after > missing else preserve).append(key)
    return {
        "counts": {role: len(members) for role, members in candidates.items()},
        "missing": missing,
        "bottleneck": bottleneck,
        "preserve": preserve,
        "avoid": avoid,
    }
