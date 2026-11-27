"""Elapsed contract time on a continuous or specified weekday calendar."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Asia/Shanghai")
DAY = timedelta(days=1)


def minutes(start, end, calendar, contract=None):
    if end <= start:
        return 0.0
    if calendar == "24x7":
        return (end - start).total_seconds() / 60
    start, end = start.astimezone(ZONE), end.astimezone(ZONE)
    day = start.date()
    total = 0.0
    cfg = contract or {}
    weekdays = set(cfg.get("weekdays", range(5)))
    holidays, makeup = set(cfg.get("holidays", [])), set(cfg.get("work_dates", []))
    opens, closes = (
        time.fromisoformat(cfg.get("opens", "09:00")),
        time.fromisoformat(cfg.get("closes", "18:00")),
    )
    while day <= end.date():
        day_key = day.isoformat()
        if day_key in makeup or (day.weekday() in weekdays and day_key not in holidays):
            opening = datetime.combine(day, opens, ZONE)
            closing = datetime.combine(day, closes, ZONE)
            total += max(0, (min(closing, end) - max(opening, start)).total_seconds()) / 60
        day += DAY
    return total


def clocks(data, at=None):
    at = at or datetime.now(UTC)
    history = data["events"]
    opened = datetime.fromisoformat(history[0]["at"])
    waiting = working = verifying = 0.0
    first_response = first_close = last_verified = None
    for idx, current in enumerate(history):
        start = datetime.fromisoformat(current["at"])
        end = datetime.fromisoformat(history[idx + 1]["at"]) if idx + 1 < len(history) else at
        elapsed = minutes(start, end, data["calendar"], data.get("contract_terms"))
        if current["state"] == "waiting":
            waiting += elapsed
        elif current["state"] != "closed":
            working += elapsed
            if current["state"] == "verifying":
                verifying += elapsed
        if first_response is None and current["action"] in (
            "respond",
            "wait",
            "resolve",
        ):
            first_response = minutes(opened, start, data["calendar"], data.get("contract_terms"))
        if current["action"] == "verify":
            if first_close is None:
                first_close = minutes(opened, start, data["calendar"], data.get("contract_terms"))
            last_verified = start.isoformat()
    charged = working + (0 if data["pause_while_waiting"] else waiting)
    target = data.get("sla_minutes")
    return {
        "work_minutes": round(working, 2),
        "waiting_minutes": round(waiting, 2),
        "verification_minutes": round(verifying, 2),
        "first_response_minutes": None if first_response is None else round(first_response, 2),
        "first_close_minutes": None if first_close is None else round(first_close, 2),
        "last_verified_at": last_verified,
        "remaining_minutes": None if target is None else round(target - charged, 2),
        "overdue": None if target is None else charged > target,
        "reopen_count": sum(e["action"] == "reopen" for e in history),
    }
