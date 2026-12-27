"""Compare two authorized snapshots without returning previous text or hidden object counts."""

from collections import Counter

from fastapi import HTTPException

from app.services import commercial_delivery as delivery


def outstanding(item, record):
    if item["status"] in ("returned", "pending"):
        return "scope"
    revision = item.get("revision")
    tests = [t for t in record.get("tests", ()) if revision and t.get("item_revision") == revision]
    if not tests or tests[-1].get("outcome") != "pass":
        return "measure"
    plan = item.get("measurement")
    if plan:
        checks = item.get("site_checks") or []
        if (
            not checks
            or not tests[-1].get("id")
            or checks[-1].get("id") != tests[-1]["id"]
            or not plan.get("digest")
            or tests[-1].get("plan_digest") != plan["digest"]
            or checks[-1].get("plan_digest") != plan.get("digest")
            or (checks[-1].get("item_revision") != item.get("revision"))
            or checks[-1].get("outcome") != "pass"
        ):
            return "measure"
    if item["status"] != "signed" or not record.get("active_confirmation"):
        return "receipt"
    return "checked"


GROUPS = {
    "scope": ("title", "deliverable", "prerequisites", "exclusions", "audience"),
    "assignment": ("owner_id", "milestone", "due_at"),
    "criteria": ("acceptance_criteria", "measurement"),
    "source": ("source", "source_quote", "signed_commitment"),
    "progress": ("status", "site_checks"),
}


def compare(older, latest):
    prior = {i["id"]: i for i in older["items"]}
    rows = []
    for item in latest["items"]:
        key = item["id"]
        before = prior.get(key)
        record = latest["acceptance"].get(key, {})
        changes = []
        if before:
            for group, fields in GROUPS.items():
                if any(before.get(f) != item.get(f) for f in fields):
                    changes.append(group)
            if older["acceptance"].get(key, {}) != record:
                changes.append("confirmation")
            if not changes and before.get("revision") != item.get("revision"):
                changes.append("revision")
        else:
            changes.append("visible")
        rows.append({"id": key, "changes": changes, "next": outstanding(item, record)})
    counts = Counter(r["next"] for r in rows)
    return {
        "rows": rows,
        "totals": {
            "visible": len(rows),
            "changed": sum(bool(r["changes"]) for r in rows),
            **{key: counts[key] for key in ("scope", "measure", "receipt", "checked")},
        },
    }


def review(db, actor, opp, did, previous, expected, *, summary_only):
    record, head = delivery.lookup(db, actor, opp, did)
    if record.revision != expected:
        raise HTTPException(409, "交付项目已更新，请刷新后重试")
    if previous >= expected:
        raise HTTPException(422, "请选择当前版之前的版本")
    _, older = delivery.lookup(db, actor, opp, did, previous)
    read = delivery.frozen_basis_reader(db, actor, opp)
    delta = compare(*[delivery.readable(db, actor, opp, v.data, read_basis=read) for v in (older, head)])
    return {
        "previous": previous,
        "current": expected,
        "totals": delta["totals"],
        **({} if summary_only else {"rows": delta["rows"]}),
    }
