"""Minute-based critical path with explicit cycle witnesses and no resource assumptions."""

from collections import deque
from datetime import timedelta
from zoneinfo import ZoneInfo

from forecast_io import ensure, instant


def schedule(plan, terms):
    start = instant(plan.start)
    end = instant(plan.deadline)
    ensure(
        start < end
        and not any((start.second, start.microsecond, end.second, end.microsecond))
    )
    tz = ZoneInfo(plan.zone)
    tasks = plan.tasks
    rows = {t.id: i for i, t in enumerate(tasks)}
    scope = {s.section for s in terms.scope}
    ensure(all(t.section in scope for t in tasks))
    if {t.section for t in tasks} != scope:
        return {"blocked": True, "reason": "scope_unscheduled"}
    parents = []
    children = [[] for _ in tasks]
    for i, t in enumerate(tasks):
        ensure(len(t.after) == len(set(t.after)) and all(p in rows for p in t.after))
        parents.append([rows[p] for p in t.after])
        for p in parents[i]:
            children[p].append(i)
    pending = [len(p) for p in parents]
    ready = deque(i for i, n in enumerate(pending) if not n)
    order = []
    earliest = [start] * len(tasks)
    finish = [start] * len(tasks)
    while ready:
        i = ready.popleft()
        order.append(i)
        earliest[i] = max((finish[p] for p in parents[i]), default=start)
        finish[i] = earliest[i] + timedelta(minutes=tasks[i].minutes)
        for child in children[i]:
            pending[child] -= 1
            if not pending[child]:
                ready.append(child)
    if len(order) != len(tasks):
        i = next(i for i, n in enumerate(pending) if n)
        path = []
        seen = {}
        while i not in seen:
            seen[i] = len(path)
            path.append(i)
            i = next(p for p in parents[i] if pending[p])
        cycle = path[seen[i] :] + [i]
        return {
            "blocked": True,
            "reason": "cycle",
            "cycle_rows": [n + 1 for n in reversed(cycle)],
        }
    latest = [end] * len(tasks)
    for i in reversed(order):
        latest[i] = min((latest[c] for c in children[i]), default=end) - timedelta(
            minutes=tasks[i].minutes
        )

    def local(t):
        return t.astimezone(tz).isoformat()

    return {
        "blocked": max(finish) > end,
        "zone": tz.key,
        "earliest_finish": local(max(finish)),
        "scheduled_effort_minutes": sum(t.minutes for t in tasks),
        "elapsed_minutes": int((max(finish) - start).total_seconds() / 60),
        "tasks": [
            {
                "row": i + 1,
                "after_rows": [p + 1 for p in parents[i]],
                "earliest_start": local(earliest[i]),
                "latest_start": local(latest[i]),
                "slack_minutes": int((latest[i] - earliest[i]).total_seconds() / 60),
            }
            for i in order
        ],
    }
