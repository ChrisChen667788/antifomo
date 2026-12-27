"""Half-open capacity sweeps and non-preemptive what-if scheduling."""

from collections import defaultdict
from datetime import timedelta
from typing import Annotated

from forecast_io import instant
from pydantic import BaseModel, ConfigDict, Field


class Row(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


Code = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,47}$")]
Time = Annotated[str, Field(max_length=42)]
Percent = Annotated[int, Field(ge=1, le=100)]
Minutes = Annotated[int, Field(ge=1, le=43200)]


class Window(Row):
    start: Time
    end: Time


class Person(Row):
    id: Code
    limit: Percent = 100
    skills: list[Code] = Field(min_length=1, max_length=40)
    shifts: list[Window] = Field(min_length=1, max_length=60)


class Booking(Window):
    id: Code
    project: Code
    person: Code
    share: Percent


class Work(Row):
    id: Code
    project: Code
    skill: Code
    share: Percent
    minutes: Minutes
    earliest: Time
    due: Time


class Request(Work):
    respond_by: Time
    escalation_owner: Code


class Stage(Work):
    baseline: Code
    proposed: Code
    after: list[Code] = Field(default_factory=list, max_length=20)


def unique(rows):
    mapping = {r.id: r for r in rows}
    if len(mapping) != len(rows):
        raise ValueError("duplicate")
    return mapping


def minute(value):
    t = instant(value)
    if t.second or t.microsecond:
        raise ValueError("minute_required")
    return t


def segments(person, allocations):
    """Start and end edges share one timestamp. Adjacent work never overlaps."""
    edges = defaultdict(list)
    for shift in person.shifts:
        a, b = minute(shift.start), minute(shift.end)
        if a >= b:
            raise ValueError("shift")
        edges[a].append((1, None))
        edges[b].append((-1, None))
    for booking in allocations:
        a, b = minute(booking.start), minute(booking.end)
        if a >= b:
            raise ValueError("booking")
        edges[a].append((1, booking))
        edges[b].append((-1, booking))
    ticks = sorted(edges)
    active = {}
    on = 0
    for i, t in enumerate(ticks[:-1]):
        for sign, item in edges[t]:
            if item is None:
                on += sign
            elif sign < 0:
                del active[item.id]
            else:
                active[item.id] = item
        if not 0 <= on <= 1:
            raise ValueError("overlapping_shifts")
        left = on * person.limit - sum(b.share for b in active.values())
        yield t, ticks[i + 1], left, active


def free(person, assigned, task, earliest):
    opening = None
    need = timedelta(minutes=task.minutes)
    for start, end, left, _ in segments(person, assigned):
        if end <= earliest or left < task.share:
            opening = None
            continue
        opening = opening or max(start, earliest)
        if end - opening >= need:
            return opening, opening + need
    return None


def reserve(job, person, times):
    start, end = times
    return Booking(
        id=job.id,
        project=job.project,
        person=person,
        share=job.share,
        start=start.isoformat(),
        end=end.isoformat(),
    )


def roster(data):
    workers = unique(data.people)
    projects = unique(data.projects)
    assigned = {k: [] for k in workers}
    unique([*data.requests, *data.stages, *data.bookings])
    for row in data.bookings:
        if row.person not in workers or row.project not in projects:
            raise ValueError("unknown_booking")
        assigned[row.person].append(row)
    for row in [*data.requests, *data.stages]:
        if row.project not in projects or minute(row.due) <= minute(row.earliest):
            raise ValueError("work_scope")
    conflicts = []
    for name, person in workers.items():
        for start, end, left, active in segments(person, assigned[name]):
            if left < 0:
                conflicts.append(
                    {
                        "person": name,
                        "start": start.isoformat(),
                        "end": end.isoformat(),
                        "over_pct": -left,
                        "projects": sorted({b.project for b in active.values()}),
                        "bookings": sorted(active),
                    }
                )
    return workers, assigned, conflicts


def support(data, people, current):
    now = minute(data.as_of)
    occupied = {k: list(v) for k, v in current.items()}
    proposals = []
    # Input includes outstanding requests only. A suggestion does not satisfy an SLA.
    for r in sorted(
        data.requests, key=lambda r: (minute(r.due), minute(r.respond_by), r.id)
    ):
        if minute(r.respond_by) > minute(r.due):
            raise ValueError("response_after_deadline")
        choices = []
        for name, p in people.items():
            if r.skill not in p.skills or p.limit < r.share:
                continue
            slot = free(p, occupied[name], r, max(now, minute(r.earliest)))
            if slot and slot[1] <= minute(r.due):
                choices.append((slot, name))
        candidate = None
        if choices:
            slot, name = min(choices)
            candidate = reserve(r, name, slot)
            occupied[name].append(candidate)
        proposals.append(
            {
                "request": r.id,
                "proposal": candidate.model_dump() if candidate else None,
                "escalate_to": r.escalation_owner
                if now >= minute(r.respond_by)
                else None,
            }
        )
    return proposals


def simulate(data, people, current, field):
    todo = unique(data.stages)
    occupied = {k: list(v) for k, v in current.items()}
    done = {}
    while todo:
        ready = [r for r in todo.values() if set(r.after) <= done.keys()]
        if not ready:
            raise ValueError("unknown_or_cyclic_dependency")
        row = min(ready, key=lambda r: (minute(r.due), r.id))
        person = getattr(row, field)
        if person not in people or len(set(row.after)) != len(row.after):
            raise ValueError("invalid_stage")
        del todo[row.id]
        if (
            any(done[d] is None for d in row.after)
            or row.skill not in people[person].skills
        ):
            done[row.id] = None
            continue
        start = max(
            [
                minute(data.as_of),
                minute(row.earliest),
                *[minute(done[d].end) for d in row.after],
            ]
        )
        slot = free(people[person], occupied[person], row, start)
        done[row.id] = reserve(row, person, slot) if slot else None
        if slot:
            occupied[person].append(done[row.id])
    return done


def delivery(data, people, current):
    before = simulate(data, people, current, "baseline")
    after = simulate(data, people, current, "proposed")
    project_finish = {}
    rows = []
    for r in data.stages:
        a, b = before[r.id], after[r.id]
        rows.append(
            {
                "id": r.id,
                "project": r.project,
                "before": a.model_dump() if a else None,
                "after": b.model_dump() if b else None,
                "delta_minutes": int(
                    (minute(b.end) - minute(a.end)).total_seconds() / 60
                )
                if a and b
                else None,
                "late": minute(b.end) > minute(r.due) if b else None,
            }
        )
        project_finish.setdefault(r.project, []).append(r.id)

    def span(keys, schedule):
        if any(schedule[k] is None for k in keys):
            return None
        finish = max(minute(schedule[k].end) for k in keys)
        return int((finish - minute(data.as_of)).total_seconds() / 60)

    return {
        "milestones": rows,
        "from_as_of_minutes": {
            p: {"baseline": span(keys, before), "proposed": span(keys, after)}
            for p, keys in project_finish.items()
        },
    }
