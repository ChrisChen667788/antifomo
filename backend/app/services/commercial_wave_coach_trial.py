"""Matched arm scheduling and explicit missingness for role-based local trials."""

import math
import re
from collections import defaultdict
from random import Random
from typing import Literal

from pydantic import Field, model_validator

from app.services.commercial_wave_coach_case import (
    Code,
    Digest,
    Model,
    Role,
    Text,
    fingerprint,
    normalize,
)

ARMS = ("local", "hybrid", "optional")


class Task(Model):
    task: Code
    project: Code
    # Original project is mandatory, even for a rewritten problem.
    origin: Code
    assignment: Literal["train", "blind"]
    role: Role
    prompt: Text


class Participant(Model):
    actor: Code
    role: Role
    days: int = Field(ge=0, le=50000)


class Attempt(Model):
    actor: Code
    task: Code
    arm: Literal["local", "hybrid", "optional"]
    period: int = Field(ge=1, le=3)
    completed: bool
    hints: int = Field(ge=0, le=100)
    unsafe: bool
    can_stop: bool
    latency_ms: int = Field(ge=0, le=86_400_000)
    cost_minor: int = Field(ge=0, le=10**10)


class Trial(Model):
    kind: Literal["synthetic", "human"]
    seed: Code
    participants: list[Participant] = Field(min_length=1, max_length=200)
    tasks: list[Task] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def distinct(self):
        if len({p.actor for p in self.participants}) != len(self.participants) or len(
            {t.task for t in self.tasks}
        ) != len(self.tasks):
            raise ValueError("duplicate_key")
        if len(self.tasks) * len(self.participants) > 500:
            raise ValueError("schedule_limit")
        return self


class Outcomes(Model):
    plan_sha256: Digest
    observations: list[Attempt] = Field(max_length=1500)


def tenure(days):
    return "0-29" if days < 30 else "30-89" if days < 90 else "90+"


def plan(trial):
    source = {}
    blocked = []
    phrases = []
    for task in trial.tasks:
        prompt = re.sub(r"[^\w]", "", normalize(task.prompt).casefold())
        if not prompt:
            raise ValueError("empty_prompt")
        if len(prompt) >= 12:
            grams = {prompt[i : i + 3] for i in range(len(prompt) - 2)}
            for other, seen, signature in phrases:
                if task.assignment == other.assignment or prompt == seen:
                    continue
                if 2 * len(grams & signature) >= 0.85 * (len(grams) + len(signature)):
                    blocked.append(
                        {
                            "task": task.task,
                            "collides": other.task,
                            "reason": "near_duplicate",
                        }
                    )
            phrases.append((task, prompt, grams))
        for name, key in dict.fromkeys(
            [("project", task.project), ("project", task.origin), ("prompt", prompt)]
        ):
            previous = source.setdefault((name, key), task)
            if previous.assignment != task.assignment:
                blocked.append(
                    {"task": task.task, "collides": previous.task, "reason": name}
                )
    schedule = []
    if not blocked:
        for actor in trial.participants:
            for t in trial.tasks:
                if t.assignment == "blind" and t.role == actor.role:
                    arms = list(ARMS)
                    Random(fingerprint([trial.seed, actor.actor, t.task])).shuffle(arms)
                    schedule.append(
                        {
                            "actor": actor.actor,
                            "task": t.task,
                            "arms": arms,
                            "role": t.role,
                            "tenure": tenure(actor.days),
                        }
                    )
        if (
            not schedule
            or {s["actor"] for s in schedule} != {p.actor for p in trial.participants}
            or {s["task"] for s in schedule}
            != {t.task for t in trial.tasks if t.assignment == "blind"}
        ):
            raise ValueError("unassigned_blind_task")
    return {
        "kind": trial.kind,
        "plan_sha256": fingerprint([trial.model_dump(), schedule]),
        "blocked": blocked,
        "schedule": schedule,
    }


def aggregate(attempts):
    completed = sum(
        a.completed and not a.hints and not a.unsafe and a.can_stop for a in attempts
    )
    times = sorted(a.latency_ms for a in attempts)
    spent = sum(a.cost_minor for a in attempts)
    return {
        "n": len(attempts),
        "independent": completed,
        "rate": completed / len(attempts) if attempts else None,
        "p95_ms": times[math.ceil(len(times) * 0.95) - 1] if times else None,
        "spent_minor": spent,
        "per_independent_minor": spent / completed if completed else None,
    }


def score(trial, outcomes):
    roster = plan(trial)
    if roster["blocked"] or roster["plan_sha256"] != outcomes.plan_sha256:
        raise ValueError("invalid_roster")
    keys = {(s["actor"], s["task"]): s for s in roster["schedule"]}
    received = {}
    blocked = False
    for attempt in outcomes.observations:
        key = (attempt.actor, attempt.task)
        row = keys.get(key)
        if not row or row["arms"][attempt.period - 1] != attempt.arm:
            raise ValueError("not_assigned")
        if (key, attempt.arm) in received:
            raise ValueError("duplicate_attempt")
        received[key, attempt.arm] = attempt
        blocked |= attempt.unsafe or not attempt.can_stop
    grouped = defaultdict(list)
    for key, s in keys.items():
        grouped[s["role"], s["tenure"]].append(key)
    reports = []
    for (role, band), scheduled in sorted(grouped.items()):
        matched = [k for k in scheduled if all((k, a) in received for a in ARMS)]
        arms = {a: aggregate([received[k, a] for k in matched]) for a in ARMS}
        difference = {
            a: arms["optional"]["rate"] - arms[a]["rate"] if matched else None
            for a in ("local", "hybrid")
        }
        reports.append(
            {
                "role": role,
                "days": band,
                "expected": len(scheduled),
                "matched": len(matched),
                "incomplete": len(scheduled) - len(matched),
                "arms": arms,
                "optional_minus": difference,
            }
        )
    return {
        "plan_sha256": roster["plan_sha256"],
        "kind": trial.kind,
        "reports": reports,
        "safety_blocked": blocked,
        "decision": "blocked" if blocked else "keep_local",
        "auto_enable": False,
    }
