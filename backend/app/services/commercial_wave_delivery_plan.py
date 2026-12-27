"""Read-only critical path calculation over visible handoff items only."""

from collections import deque
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Work(Input):
    item: str = Field(min_length=1, max_length=36)
    minutes: int = Field(strict=True, ge=1, le=525600)
    after: list[str] = Field(default_factory=list, max_length=200)


class Schedule(Input):
    start: AwareDatetime
    deadline: AwareDatetime
    tasks: list[Work] = Field(min_length=1, max_length=200)


def network(spec: Schedule | None, ids: set[str]):
    if spec is None:
        return None
    start = spec.start.astimezone(UTC)
    deadline = spec.deadline.astimezone(UTC)
    if start >= deadline or any(t.second or t.microsecond for t in (start, deadline)):
        raise ValueError("minute_interval")
    tasks = {task.item: task for task in spec.tasks}
    if len(tasks) != len(spec.tasks) or set(tasks) != ids:
        raise HTTPException(409)
    children = {key: [] for key in tasks}
    degree = {}
    for key, task in tasks.items():
        if len(set(task.after)) != len(task.after) or not set(task.after) <= ids:
            raise ValueError("invalid_predecessor")
        degree[key] = len(task.after)
        for parent in task.after:
            children[parent].append(key)
    ready = deque(k for k, n in degree.items() if not n)
    earliest: dict[str, datetime] = {}
    finish: dict[str, datetime] = {}
    while ready:
        key = ready.popleft()
        earliest[key] = max((finish[k] for k in tasks[key].after), default=start)
        finish[key] = earliest[key] + timedelta(minutes=tasks[key].minutes)
        for c in children[key]:
            degree[c] -= 1
            if degree[c] == 0:
                ready.append(c)
    if len(earliest) < len(tasks):
        key = next(k for k in tasks if degree[k])
        seen, path = {}, []
        while key not in seen:
            seen[key] = len(path)
            path.append(key)
            key = next(p for p in tasks[key].after if degree[p])
        return {
            "cycle": list(reversed([*path[seen[key] :], key])),
            "blocked": True,
            "tasks": [],
        }
    latest: dict[str, datetime] = {}
    for key in reversed(earliest):
        end = min((latest[c] for c in children[key]), default=deadline)
        latest[key] = end - timedelta(minutes=tasks[key].minutes)
    return {
        "blocked": max(finish.values()) > deadline,
        "elapsed": (max(finish.values()) - start) // timedelta(minutes=1),
        "effort": sum(task.minutes for task in tasks.values()),
        "cycle": [],
        "tasks": [
            {
                "item": key,
                "after": tasks[key].after,
                "earliest": earliest[key].isoformat(),
                "latest": latest[key].isoformat(),
                "slack": (latest[key] - earliest[key]) // timedelta(minutes=1),
            }
            for key in earliest
        ],
    }
