"""Offline service, escalation, renewal and customer report eligibility."""

import json
from hashlib import sha256

if __package__:
    from .forecast_io import ensure, identifier, instant
    from .service_review_clocks import reconcile
else:
    from forecast_io import ensure, identifier, instant
    from service_review_clocks import reconcile


def roster(slots, at):
    ensure(isinstance(slots, list) and len(slots) <= 2000)
    shifts = {}
    for slot in slots:
        ensure(
            set(slot) == {"user_id", "start", "end", "online"}
            and type(slot["online"]) is bool
        )
        first, last = instant(slot["start"]), instant(slot["end"])
        ensure(first < last)
        shifts.setdefault(identifier(slot["user_id"]), []).append(
            (first, last, slot["online"])
        )
    result = {}
    for key, intervals in shifts.items():
        last = None
        for start, end, online in sorted(intervals):
            ensure(last is None or last <= start)
            last = end
            if start <= at < end:
                result[key] = online
    return result


def route(data, spec, available):
    ensure(type(spec["complaint"]) is bool)
    if not spec["complaint"] or data["state"] == "closed":
        return None
    roles = {
        "primary": identifier(data["owner_id"]),
        "backup": identifier(spec["backup_id"]),
        "lead": identifier(spec["lead_id"]),
    }
    ensure(len(set(roles.values())) == 3)
    status = {
        role: "unknown"
        if user not in available
        else "online"
        if available[user]
        else "offline"
        for role, user in roles.items()
    }
    role = next((name for name in roles if status[name] == "online"), None)
    return {
        "suggested_role": role or "manual",
        "suggested_owner": roles.get(role),
        "availability": status,
        "assignment_changed": False,
    }


def customer_allowed(data, spec, counts, at):
    release = spec.get("release")
    if (
        not release
        or data["purpose"] != "service"
        or data["state"] != "closed"
        or counts["pause_review"]
    ):
        return False
    ensure(
        set(release) == {"review_id", "publish_verified_status"}
        and type(release["publish_verified_status"]) is bool
    )
    if not release["publish_verified_status"]:
        return False
    reviews = [
        r for r in data["reviews"] if r["id"] == identifier(release["review_id"])
    ]
    if len(reviews) != 1:
        return False
    review = reviews[0]
    return (
        review.get("status") == "approved"
        and review.get("scope") == "team"
        and review.get("submitted_verification") == counts["last_verified_at"]
        and bool(counts["last_verified_at"])
        and identifier(review["author_id"]) != identifier(review["reviewer_id"])
        and instant(counts["last_verified_at"]) <= instant(review["updated_at"]) <= at
    )


def analyse(queue, plan):
    ensure(
        set(plan)
        == {"schema", "space_id", "opportunity_id", "observed_at", "roster", "cases"}
    )
    ensure(plan["schema"] == "service-review-1")
    ensure(queue["next_cursor"] is None and 1 <= len(queue["items"]) <= 200)
    at = instant(plan["observed_at"])
    space, project = identifier(plan["space_id"]), identifier(plan["opportunity_id"])
    available = roster(plan["roster"], at)
    ensure(len(plan["cases"]) == len(queue["items"]))
    specs = {identifier(x["id"]): x for x in plan["cases"]}
    ensure(len(specs) == len(plan["cases"]))
    records = []
    blockers = []
    approved = []
    for row in queue["items"]:
        ensure(
            row["kind"] == "service_case"
            and row["space_id"] == space
            and row["opportunity_id"] == project
        )
        key = identifier(row["id"])
        spec = specs.pop(key)
        ensure(
            set(spec)
            <= {"id", "revision", "complaint", "backup_id", "lead_id", "release"}
        )
        ensure(
            type(spec["revision"]) is int
            and type(row["revision"]) is int
            and spec["revision"] == row["revision"] > 0
        )
        data = row["data"]
        counts = reconcile(row, at)
        complaint = route(data, spec, available)
        reasons = []
        if data["state"] != "closed":
            reasons.append("unclosed")
        if counts["pause_review"]:
            reasons.append("clock_review")
        if counts["overdue"]:
            reasons.append("sla_review")
        if row.get("next_visit_status") in {"pending", "overdue"}:
            reasons.append("follow_up")
        if complaint:
            reasons.append("complaint")
        if reasons:
            blockers.append(
                {
                    "id": key,
                    "revision": row["revision"],
                    "state": data["state"],
                    "reasons": reasons,
                }
            )
        eligible = customer_allowed(data, spec, counts, instant(row["clocks"]["as_of"]))
        if eligible:
            approved.append(instant(counts["last_verified_at"]).date().isoformat())
        records.append(
            {
                "id": key,
                "revision": row["revision"],
                "state": data["state"],
                **counts,
                "complaint": complaint,
                "customer_status_eligible": eligible,
            }
        )
    snapshot = json.dumps(
        [queue, plan], sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return {
        "cases": records,
        "renewal": {
            "action": "review_open_items" if blockers else "review_terms",
            "blockers": blockers,
        },
        "export_confirmation": sha256(snapshot.encode()).hexdigest()
        if approved
        else None,
        "approved_dates_utc": sorted(approved),
    }
