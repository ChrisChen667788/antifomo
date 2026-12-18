"""Elapsed contract time on a continuous or specified weekday calendar."""

import itertools
from bisect import bisect_right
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
            total += (
                max(0, (min(closing, end) - max(opening, start)).total_seconds()) / 60
            )
        day += DAY
    return total


def formal_target(data):
    if (data.get("contract_ref") or "contract_origin" in data) and not data.get(
        "contract"
    ):
        return None
    return data.get("sla_minutes")


def _local(value):
    return datetime.fromisoformat(value).astimezone(ZONE)


def sequence(data):
    return data.get("term_sequence") or [
        {
            "revision": (data.get("contract") or {}).get("revision"),
            "terms": data.get("contract_terms") or {},
            "effective_at": data["events"][0]["at"],
        }
    ]


def _split(start, end, terms):
    """Left-closed working and non-working intervals in Shanghai civil time."""
    if terms.get("calendar") == "24x7":
        yield start, end, True
        return
    opens = time.fromisoformat(terms.get("opens", "09:00"))
    closes = time.fromisoformat(terms.get("closes", "18:00"))
    work = set(terms.get("work_dates", []))
    holidays = set(terms.get("holidays", []))
    weekdays = set(terms.get("weekdays", range(5)))
    pos = start
    while pos < end:
        day = pos.date()
        key = day.isoformat()
        right = min(end, datetime.combine(day, time.min, ZONE) + DAY)
        if key not in work and (key in holidays or day.weekday() not in weekdays):
            yield pos, right, False
        else:
            a, b = (
                datetime.combine(day, opens, ZONE),
                datetime.combine(day, closes, ZONE),
            )
            if pos < a:
                yield pos, min(a, right), False
            if pos < b and right > a:
                yield max(a, pos), min(right, b), True
            if right > b:
                yield max(pos, b), right, False
        pos = right


def _wait_mode(state, target, terms, stamp, windows, approval_pending):
    if state == "closed":
        return "closed"
    if state == "verifying":
        return "verification"
    if state != "waiting":
        return "working"
    if target == "internal":
        return "internal"
    if not terms.get("pause_while_waiting", False):
        return "customer"
    if terms.get("pause_rule") == "contract":
        return "paused"
    if any(start <= stamp < end for start, end in windows):
        return "paused"
    return "review" if approval_pending or not windows else "customer"


def response_status(data, at, first_response, due, review):
    """First-response urgency uses wall time to the contract-calendar deadline."""
    if data.get("state") == "closed":
        return "closed"
    if first_response is not None:
        return "responded"
    if not data.get("contract") or review or due is None:
        return "unverified"
    if due < at:
        return "late"
    if due <= at + timedelta(hours=1):
        return "due"
    return "waiting"


def clocks(data, at=None):
    from app.services.commercial_r7_service import advance
    from app.services.commercial_runtime import digest

    at = (at or datetime.now(UTC)).astimezone(ZONE)
    events = data["events"]
    opened = _local(events[0]["at"])
    at = max(opened, at)
    history = [e for e in events if _local(e["at"]) <= at]
    versions = sequence(data)
    points = [_local(r["effective_at"]) for r in versions]
    conflict = (
        any(a >= b for a, b in itertools.pairwise(points))
        or points[0] > opened
    )
    if conflict:
        versions = versions[:1]
        points = [opened]
    seconds = working = waiting = checking = 0
    first_response = first_close = last_verified = None
    threshold = formal_target(data)
    deadline = None
    segments = []
    target = None
    mode = "working"
    windows = []
    disputed = False
    review = conflict
    cfg = {}
    for index, entry in enumerate(history):
        start = _local(entry["at"])
        cut = _local(history[index + 1]["at"]) if index + 1 < len(history) else at
        if cut < start:
            review = True
            continue
        if entry["action"] == "wait":
            target = entry.get("wait_target") or "customer"
            windows = []
            disputed = False
            for e in history[index + 1 :]:
                if e["state"] != "waiting":
                    break
                if e.get("approval_invalid"):
                    disputed = True
                if w := e.get("pause_window"):
                    windows.append((_local(w["approved_at"]), _local(w["until"])))
        if first_response is None and (
            entry["action"] in ("respond", "resolve")
            or entry["action"] == "wait"
            and target != "internal"
        ):
            first_response = working + waiting
        if entry["action"] == "verify":
            if first_close is None:
                first_close = working + waiting
            last_verified = entry["at"]
        cuts = sorted(
            {
                start,
                cut,
                *(v for v in points if start < v < cut),
                *(v for w in windows for v in w if start < v < cut),
            }
        )
        for left, right in itertools.pairwise(cuts):
            vi = max(0, bisect_right(points, left) - 1)
            version = versions[vi]
            cfg = {
                "calendar": data["calendar"],
                "pause_while_waiting": data["pause_while_waiting"],
                "pause_rule": "contract",
                **version["terms"],
            }
            if threshold is not None:
                threshold = cfg.get("sla_minutes", threshold)
            mode = _wait_mode(entry["state"], target, cfg, left, windows, disputed)
            for a, b, active in _split(left, right, cfg):
                amount = (b - a).total_seconds() if active else 0
                reason = mode if active else "off_shift"
                if mode == "review" and active:
                    review = True
                if entry["state"] == "waiting":
                    waiting += amount
                elif mode != "closed":
                    working += amount
                    if mode == "verification":
                        checking += amount
                charged = amount if mode not in ("paused", "closed") else 0
                if (
                    threshold is not None
                    and charged
                    and deadline is None
                    and seconds + charged >= threshold * 60
                ):
                    deadline = a + timedelta(seconds=max(0, threshold * 60 - seconds))
                seconds += charged
                segments.append(
                    {
                        "start": a.isoformat(),
                        "end": b.isoformat(),
                        "reason": reason,
                        "calendar_rev": version["revision"],
                        "event_index": index,
                        "charged_seconds": charged,
                        "response_seconds": amount if first_response is None else 0,
                    }
                )
    current = versions[max(0, bisect_right(points, at) - 1)]
    cfg = {
        "calendar": data["calendar"],
        "pause_while_waiting": data["pause_while_waiting"],
        "pause_rule": "contract",
        **current["terms"],
    }
    mode = _wait_mode(history[-1]["state"], target, cfg, at, windows, disputed)
    if threshold is not None:
        threshold = cfg.get("sla_minutes", threshold)
    review = review or mode == "review" and threshold is not None
    if threshold is not None and deadline is None and mode != "paused":
        deadline = advance(
            _local(last_verified) if mode == "closed" and last_verified else at,
            max(0, threshold - seconds / 60),
            {"calendar": cfg["calendar"], "contract_terms": cfg},
        )
    if review or threshold is None:
        deadline = None
    response_due = None
    if threshold is not None and not review:
        spent = 0
        for i, version in enumerate(versions):
            if points[i] > at:
                break
            terms = version["terms"]
            calendar = terms.get("calendar", data["calendar"])
            limit = terms.get("sla_minutes", threshold)
            response_due = advance(
                points[i],
                max(0, limit - spent),
                {"calendar": calendar, "contract_terms": terms},
            )
            if (
                i + 1 == len(points)
                or points[i + 1] > at
                or (response_due and response_due <= points[i + 1])
            ):
                break
            spent += minutes(points[i], points[i + 1], calendar, terms)
    return {
        "as_of": at.isoformat(),
        "terms_digest": digest(versions),
        "events_digest": digest(history),
        "segments": segments,
        "paused": mode == "paused",
        "pending_review": review,
        "charged_minutes": round(seconds / 60, 2),
        "response_minutes": round(
            (first_response if first_response is not None else working + waiting) / 60,
            2,
        ),
        "due_at": deadline.isoformat() if deadline else None,
        "response_due_at": response_due.isoformat() if response_due else None,
        "response_status": response_status(data, at, first_response, response_due, review),
        "work_minutes": round(working / 60, 2),
        "waiting_minutes": round(waiting / 60, 2),
        "verification_minutes": round(checking / 60, 2),
        "first_response_minutes": None
        if first_response is None
        else round(first_response / 60, 2),
        "first_close_minutes": None
        if first_close is None
        else round(first_close / 60, 2),
        "last_verified_at": last_verified,
        "remaining_minutes": None
        if threshold is None or review
        else round(threshold - seconds / 60, 2),
        "overdue": None if threshold is None or review else seconds > threshold * 60,
        "reopen_count": sum(e["action"] == "reopen" for e in history),
    }
