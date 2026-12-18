"""Owner-only coordination across the entire visible queue, before pagination."""
from collections import Counter
from datetime import timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from app.services.commercial_identity import utc
from app.services.commercial_runtime import digest

Focus = Literal["all", "urgent", "owner", "handoff", "dependency"]
LABELS = ("urgent", "owner", "handoff", "dependency")
ZONE = ZoneInfo("Asia/Shanghai")


def classify(task, issue, day):
    if issue == "abandoned" or task.status == "completed":
        return []
    tags = []
    if task.due_at and utc(task.due_at).astimezone(ZONE).date() <= day + timedelta(days=2):
        tags.append("urgent")
    if task.owner_id is None:
        tags.append("owner")
    if issue in {"pending", "returned"}:
        tags.append("handoff")
    if issue == "blocked":
        tags.append("dependency")
    return tags


def agenda(rows, day, focus):
    """Input rows must already have passed the project, source and assignment checks."""
    counts = Counter(tag for row in rows for tag in row["flags"])
    subset = [r for r in rows if (r["included"] if focus == "all" else focus in r["flags"])]
    entries = sorted(subset, key=lambda row: row["id"])
    return {
        "focus": focus,
        "counts": {k: counts[k] for k in LABELS},
        "rows": len(entries),
        "fingerprint": digest([day.isoformat(), focus, entries]),
    }


def brief(rows, summary, day, expected):
    """No customer, assignment IDs, free text, account IDs or absolute timestamps."""
    if expected != summary["fingerprint"]:
        raise HTTPException(409, "行动或权限已变化，请刷新周会清单后重试")
    groups = Counter()
    for r in rows:
        if r["included"] if summary["focus"] == "all" else summary["focus"] in r["flags"]:
            groups[(r["stage"], r["issue"] or "clear", tuple(r["flags"]))] += 1
    return {
        "day": day, "scope": summary["focus"], "rows": summary["rows"],
        "fingerprint": expected, "external_actions": 0,
        "groups": [{"stage": stage, "issue": issue, "flags": list(flags), "count": count}
                   for (stage, issue, flags), count in sorted(groups.items())],
    }
