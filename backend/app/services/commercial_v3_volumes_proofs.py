"""Deterministic certificate chain and bounded k-of-n review. No model inference."""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import combinations, product

from app.services.commercial_bidroom import valid

POINTS = ("deadline", "opening", "performance")
DIMENSIONS = (
    "name",
    "environment",
    "hardware",
    "precision",
    "load",
    "unit",
    "mode",
    "compare",
)


def compare(actual, claim):
    if not actual:
        return ["report"]
    diff = [key for key in DIMENSIONS if actual[key] != claim[key]]
    score, target = Decimal(actual["value"]), Decimal(claim["value"])
    if score < target if claim["compare"] == "ge" else score > target:
        diff.append("value")
    return diff


def differences(doc, volume, auth):
    errors = [key for key in ("issuer", "bidder", "product") if doc[key] != volume[key]]
    if volume["lot"] not in doc["lots"]:
        errors.append("lot")
    if volume["delegated"] and not doc["delegate"]:
        errors.append("delegate")
    if doc.get("revoked"):
        errors.append("revoked")
    if not valid(auth, doc["author"]):
        errors.append("authority")
    return errors


def coverage(chain, volume):
    """Both printed endpoints are inclusive, using each milestone's civil day."""
    dates = [date.fromisoformat(volume[key][:10]).toordinal() for key in POINTS]
    periods = sorted(
        (
            date.fromisoformat(d["start"]).toordinal(),
            date.fromisoformat(d["end"]).toordinal(),
        )
        for d in chain
    )
    missing = [
        key
        for key, day in zip(POINTS, dates, strict=True)
        if not any(start <= day <= end for start, end in periods)
    ]
    cursor = min(dates)
    for start, end in periods:
        if start > cursor:
            break
        cursor = max(cursor, end + 1)
    if cursor <= max(dates):
        missing.append("gap")
    return missing


def successor_window(old, new):
    if not old:
        return None
    # Positive for uncovered days, negative for overlapping days.
    return (date.fromisoformat(new["start"]) - date.fromisoformat(old["end"])).days - 1


class _Manual(Exception):
    pass


def solve(rule, candidates):
    """Choose globally across siblings. A local greedy match can consume a sibling's only proof."""
    remaining = 4096

    def walk(node, path):
        nonlocal remaining
        if node["kind"]:
            return [
                (
                    frozenset(ids),
                    [path + " " + node["kind"]] if not ids else [],
                    [doc] if doc else [],
                )
                for ids, doc in [*candidates.get(node["kind"], ()), ((), None)]
            ]
        children = [walk(c, f"{path}.{n}") for n, c in enumerate(node["children"], 1)]
        out = {}
        for group in combinations(children, node["take"] or len(children)):
            for choices in product(*group):
                remaining -= 1
                if remaining < 0:
                    raise _Manual
                used = frozenset().union(*(item[0] for item in choices))
                if len(used) < sum(len(item[0]) for item in choices):
                    continue
                holes = [hole for _, gaps, _ in choices for hole in gaps]
                match = [proof for _, _, sources in choices for proof in sources]
                if used not in out or len(holes) < len(out[used][1]):
                    out[used] = (used, holes, match)
        return list(out.values())

    try:
        _, gaps, match = min(walk(rule, "1"), key=lambda x: (len(x[1]), len(x[2])))
        return {"manual": False, "gaps": gaps, "match": match}
    except _Manual:
        return {"manual": True, "gaps": [], "match": []}


def check(response, proofs, volume, auth):
    """Evaluate only explicitly selected versions. Never silently switch a certificate."""
    if not response or not response.get("rule"):
        return None
    errors = {}
    groups = defaultdict(list)
    candidates = defaultdict(list)
    claim = response.get("metric")
    for key in response["proofs"]:
        proof = proofs[key]
        failures = differences(proof, volume, auth)
        if claim and proof.get("metric"):
            failures += compare(proof["metric"], claim)
        if failures:
            errors[key] = failures
        else:
            groups[proof["chain"]].append(proof)
    for chain, versions in groups.items():
        misses = coverage(versions, volume)
        if misses:
            errors.update({d["id"]: misses for d in versions})
            continue
        ids = {("chain", chain)}
        for doc in versions:
            ids.add(("digest", doc["digest"]))
            if doc.get("exclusive"):
                ids.add(("exclusive", doc["exclusive"]))
        candidates[versions[0]["kind"]].append((ids, [doc["id"] for doc in versions]))
    result = solve(response["rule"], candidates)
    if claim and not any(
        all(proofs[key].get("metric") for key in match) for match in result["match"]
    ):
        result["gaps"].append("report")
    result["errors"] = errors
    result["usable"] = not (result["gaps"] or result["manual"] or errors)
    return result
