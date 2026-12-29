"""Calendar arithmetic in elapsed UTC intervals between local working boundaries."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from forecast_io import day, ensure, instant

PLANS = {"P1": (30, 240, 60), "P2": (120, 480, 240)}


def checked_calendar(spec):
    ensure(set(spec) == {"zone", "weekdays", "start_hour", "end_hour", "holidays"})
    name = spec["zone"]
    ensure(type(name) is str and 0 < len(name) < 80)
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError("unknown_timezone") from error
    a, b = spec["start_hour"], spec["end_hour"]
    ensure(type(a) is type(b) is int and 0 <= a < b <= 24)
    weekdays = spec["weekdays"]
    ensure(
        type(weekdays) is list
        and 0 < len(weekdays) <= 7
        and all(type(x) is int and 1 <= x <= 7 for x in weekdays)
    )
    ensure(len(set(weekdays)) == len(weekdays))
    holidays = spec["holidays"]
    ensure(type(holidays) is list and len(holidays) <= 90)
    ensure(len({day(x) for x in holidays}) == len(holidays))
    return spec


def _boundary(date, hour, zone):
    naive = datetime.combine(date, datetime.min.time()) + timedelta(hours=hour)
    # Reject ambiguous or skipped endpoints rather than shifting a contract.
    local = naive.replace(tzinfo=zone)
    utc = local.astimezone(UTC)
    ensure(
        utc.astimezone(zone).replace(tzinfo=None) == naive
        and local.utcoffset() == local.replace(fold=1).utcoffset()
    )
    return utc


def _windows(t, calendar):
    zone = ZoneInfo(calendar["zone"])
    date = t.astimezone(zone).date()
    for _ in range(733):
        if (
            date.isoweekday() in calendar["weekdays"]
            and date.isoformat() not in calendar["holidays"]
        ):
            lower = _boundary(date, calendar["start_hour"], zone)
            end = _boundary(date, calendar["end_hour"], zone)
            ensure(end > lower)
            if t < end:
                yield max(lower, t), end
        date += timedelta(days=1)
    raise ValueError("calendar_window_exhausted")


def advance(start, duration, calendar):
    ensure(duration >= timedelta())
    if not duration:
        return start
    for low, high in _windows(start, calendar):
        if high - low >= duration:
            return low + duration
        duration -= high - low


def elapsed(start, end, calendar):
    ensure(start <= end)
    total = timedelta()
    for low, high in _windows(start, calendar):
        if low >= end:
            return total
        total += min(end, high) - low
        if high >= end:
            return total


def wait_end(row, now):
    hold = row["waiting"]
    return min(now, instant(hold["until"]))


def deadlines(row, now):
    base = instant(row["restore_base"])
    credit = timedelta(microseconds=row["credit_us"])
    if row.get("waiting"):
        credit += elapsed(
            instant(row["waiting"]["at"]), wait_end(row, now), row["calendar"]
        )
    due = advance(base, credit, row["calendar"])
    first = instant(row["first_due"])
    reply = instant(row["response"]["at"]) if row.get("response") else now
    # A proposed repair only stops the clock on independent confirmation.
    restored = instant(row["restored"]) if row.get("restored") else now
    return {
        "restore_due": due.isoformat(),
        "first_late": reply > first,
        "restore_late": restored > due,
        "excluded_seconds": int(credit.total_seconds()),
    }
