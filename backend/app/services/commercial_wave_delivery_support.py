"""Project service review. A customer export has only fixed columns and verified counts."""

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from app.services.commercial_runtime import digest
from app.services.commercial_wave_delivery_plan import Input

ROLES = ("primary", "backup", "lead")
Status = Literal["online", "offline", "unknown"]


class Complaint(Input):
    case: str = Field(min_length=1, max_length=36)
    backup: str = Field(min_length=1, max_length=36)
    lead: str = Field(min_length=1, max_length=36)
    primary_state: Status = "unknown"
    backup_state: Status = "unknown"
    lead_state: Status = "unknown"


def escalation(data, choice, members):
    """Availability is the operator's what-if input, not a personnel system assignment."""
    people = [data["owner_id"], choice.backup, choice.lead]
    if (
        data["state"] == "closed"
        or len(set(people)) != 3
        or not set(people[1:]) <= members
    ):
        raise ValueError("invalid_duty")
    states = [choice.primary_state, choice.backup_state, choice.lead_state]
    for role, uid, state in zip(ROLES, people, states, strict=True):
        if state == "online" and uid in members:
            return {"role": role, "owner": uid, "assigned": False}
    return {"role": "manual", "owner": None, "assigned": False}


CATEGORIES = {
    "working": "processing",
    "verification": "verifying",
    "internal": "internal_wait",
    "customer": "customer_wait",
    "paused": "customer_wait",
    "review": "customer_wait",
    "off_shift": "off_shift",
    "closed": "closed",
}


def durations(row):
    """Preserve native clock splits. Paused/disputed are subsets of customer_wait."""
    by_owner = defaultdict(Counter)
    total = Counter()
    for segment in row["clocks"]["segments"]:
        owner = row["data"]["events"][segment["event_index"]]["owner_id"]
        ts = [
            datetime.fromisoformat(segment[k]).astimezone(UTC) for k in ("start", "end")
        ]
        us = (ts[1] - ts[0]) // timedelta(microseconds=1)
        reason = segment["reason"]
        if us < 0:
            raise ValueError("out_of_order")
        for bucket in (total, by_owner[owner]):
            bucket[CATEGORIES[reason]] += us
            bucket["charged"] += round(segment["charged_seconds"] * 1_000_000)
            if reason in {"review", "paused"}:
                bucket[reason] += us

    def seconds(counts):
        return {k: v / 1_000_000 for k, v in counts.items()}

    return {
        "seconds": seconds(total),
        "owners": {k: seconds(v) for k, v in by_owner.items()},
    }


def approved_date(row):
    """Never treat a private, revoked, outdated or same-person review as a shareable fact."""
    data, measured = row["data"], row["clocks"]
    at = measured.get("last_verified_at")
    if (
        data["state"] != "closed"
        or data["purpose"] != "service"
        or not at
        or measured["pending_review"]
        or row.get("next_visit_status") in ("pending", "overdue")
    ):
        return None
    verified = datetime.fromisoformat(at)
    for decision in data["reviews"]:
        if (
            decision.get("scope") == "team"
            and decision.get("status") == "approved"
            and decision.get("reviewer_id")
            and decision.get("author_id")
            and decision["author_id"] != decision["reviewer_id"]
            and decision.get("submitted_verification") == at
            and verified
            <= datetime.fromisoformat(decision["updated_at"])
            <= datetime.fromisoformat(measured["as_of"])
        ):
            return verified.astimezone(UTC).date().isoformat()
    return None


def summarize(rows, specs, members, can_export):
    incidents = {x.case: x for x in specs}
    if len(incidents) != len(specs):
        raise ValueError("duplicate_case")
    items = []
    for row in rows:
        key = row["id"]
        data = row["data"]
        clock = row["clocks"]
        reasons = []
        if data["state"] != "closed":
            reasons.append("unclosed")
        if clock["pending_review"]:
            reasons.append("pause")
        if clock["overdue"]:
            reasons.append("sla")
        if row.get("next_visit_status") in {"pending", "overdue"}:
            reasons.append("visit")
        route = None
        if key in incidents:
            reasons.append("complaint")
            route = escalation(data, incidents.pop(key), members)
        items.append(
            {
                "id": key,
                "revision": row["revision"],
                "title": data["title"],
                "owner": data["owner_id"],
                "state": data["state"],
                "reasons": reasons,
                "route": route,
                **durations(row),
                "share_date": approved_date(row) if can_export else None,
            }
        )
    if incidents:
        raise HTTPException(409)
    return items


def export_preview(rows, selected, confirmation, scope, permitted):
    if not selected and not confirmation:
        return None
    if not permitted:
        raise HTTPException(403)
    eligible = {r["id"]: r["share_date"] for r in rows if r["share_date"]}
    if (
        not selected
        or len(set(selected)) != len(selected)
        or not set(selected) <= eligible.keys()
    ):
        raise HTTPException(409)
    dates = sorted(Counter(eligible[key] for key in selected).items())
    token = digest(["af.service.status.1", scope, sorted(selected), dates])
    if confirmation and token != confirmation:
        raise HTTPException(409)
    return {
        "confirmation": token,
        "counts": dates,
        "csv": "verified_utc_date,case_count\r\n"
        + "".join(f"{date},{count}\r\n" for date, count in dates)
        if confirmation
        else None,
    }
