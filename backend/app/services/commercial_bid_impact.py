"""Explain dependency changes without inheriting conclusions across lots."""

from collections import Counter
from datetime import UTC, datetime

from fastapi import HTTPException

from app.services.commercial_runtime import digest


def dependency(ctx, item, row, proof):
    return digest({
        "scope": [str(ctx.opp.space_id), str(ctx.bid_id), ctx.bid["package_key"], item["row_id"], item["id"]],
        "requirement": [item["pin"], item["check"], item["obligation"], row.get("category")],
        "proof": proof,
    })


def ambiguous(ctx, data):
    """Never resolve an absent or duplicate stable key using label or row order."""
    ids = Counter(row["id"] for row in ctx.bid["rows"])
    entries = Counter(c.get("id") for c in data["criteria"])
    if (data.get("bid_id") and data["bid_id"] != str(ctx.bid_id)) or not ctx.original:
        return True
    for c in data["criteria"]:
        keys = ctx.by_row.get(c["row_id"], {}).get("keys", [])
        if (not c.get("id") or entries[c["id"]] != 1 or ids[c["row_id"]] != 1 or
                not keys or not c.get("basis") or any(key not in ctx.locator for key in keys)):
            return True
        if len(keys) > 1:
            matches = [k for k in keys if c["pin"]["quote"] in ctx.locator[k]["quote"]]
            if len(matches) != 1:
                return True
    return False


def review(item, decision, reason, who, ctx):
    row = next(r for r in ctx.bid["rows"] if r["id"] == item["row_id"])
    item["review"] = {
        "decision": decision, "reason": reason, "by": who,
        "at": datetime.now(UTC).isoformat(),
        "dependency": dependency(ctx, item, row, item["assessment"].get("proof")),
    }
    item["edition"] += 1


def review_many(ctx, data, checks, cmd, who):
    targets = [str(t) for t in cmd.targets]
    if len(targets) != len(set(targets)) or any(
        not checks.get(target, {}).get("can_batch_review") for target in targets
    ):
        raise HTTPException(409, "请选择当前标包可独立复核的已提交子项，核对变更后重试")
    for c in data["criteria"]:
        if c["id"] in targets:
            review(c, cmd.decision, cmd.reason, who, ctx)


def changes(ctx, checks, sections, manual, terminated):
    pins, linked, uses = {}, {}, {}
    for c in checks:
        proof = (c.get("assessment") or {}).get("proof")
        if proof:
            key = digest(proof)
            pins[c["id"]] = key
            linked.setdefault(key, []).append(c["id"])
    for section in sections:
        for cid in section["criteria"]:
            uses.setdefault(cid, []).append(section["id"])
    result = []
    rows = {r["id"]: r for r in ctx.bid["rows"]}
    for c in checks:
        row = rows.get(c["row_id"], {})
        keys = ctx.by_row.get(c["row_id"], {}).get("keys", [])
        reason = "terminated" if terminated else "ambiguous" if manual else c["status"]
        result.append({
            "criterion_id": c["id"], "row_id": c["row_id"], "edition": c["edition"],
            "category": row.get("category"), "reason": reason,
            "changed": reason in {"terminated", "ambiguous", "changed", "proof_stale", "retired", "returned"},
            "current_quotes": [ctx.locator[k]["quote"] for k in keys if k in ctx.locator],
            "sections": uses.get(c["id"], []),
            "proof_digest": pins.get(c["id"]), "dependent_ids": linked.get(pins.get(c["id"]), []),
            "owner_id": (c.get("assignment") or {}).get("owner_id") or row.get("owner_id"),
            "reviewed_at": c.get("review", {}).get("at"),
        })
    return {"package_key": ctx.bid["package_key"], "bid_id": str(ctx.bid_id),
            "manual": manual, "terminated": terminated, "rows": result}
