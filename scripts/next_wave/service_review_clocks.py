"""Replay native service clocks and split their intervals by shift owner."""

import os
import sys
from collections import Counter
from datetime import time, timedelta
from pathlib import Path

if __package__:
    from .forecast_io import ensure, identifier, instant
else:
    from forecast_io import ensure, identifier, instant

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))


def native(data, at):
    # The native clock imports backend helpers. Only the CLI sandbox is used.
    from app.services.commercial_service_clocks import clocks

    return clocks(data, at)


def isolated():
    os.environ.update(
        DATABASE_URL="sqlite:///:memory:",
        LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
    )


def validate_calendar(cfg):
    ensure(cfg.get("calendar", "24x7") in ("custom", "24x7", "weekday_9_18"))
    start = time.fromisoformat(cfg.get("opens", "09:00"))
    end = time.fromisoformat(cfg.get("closes", "18:00"))
    ensure(not start.tzinfo and not end.tzinfo and start < end)
    weekdays = cfg.get("weekdays", range(5))
    ensure(len(weekdays) <= 7 and all(type(i) is int and 0 <= i <= 6 for i in weekdays))
    ensure(len(cfg.get("holidays", [])) + len(cfg.get("work_dates", [])) <= 2000)
    ensure(type(cfg.get("pause_while_waiting", False)) is bool)
    ensure(cfg.get("pause_rule", "contract") in ("approval", "contract"))
    if cfg.get("sla_minutes") is not None:
        ensure(type(cfg["sla_minutes"]) is int and 1 <= cfg["sla_minutes"] <= 525600)


def validate(data, at):
    from app.services.commercial_service_cases import TRANSITIONS

    events = data["events"]
    ensure(1 <= len(events) <= 500)
    validate_calendar(data)
    validate_calendar(data.get("contract_terms") or {})
    ensure(len(data.get("term_sequence", [])) <= 64)
    for version in data.get("term_sequence", []):
        validate_calendar(version["terms"])
        ensure(abs(at - instant(version["effective_at"])) <= timedelta(days=3660))
    state = None
    customer_since = None
    windows = []
    start = previous = instant(events[0]["at"])
    ensure(at - start <= timedelta(days=730))
    for index, event in enumerate(events):
        moment = instant(event["at"])
        ensure(previous <= moment <= at)
        previous = moment
        identifier(event["owner_id"])
        action = event["action"]
        if not index:
            ensure(action == "open")
            state = "open"
        elif action in TRANSITIONS:
            allowed, target = TRANSITIONS[action]
            ensure(state in allowed)
            state = target
        else:
            ensure(
                action
                in {
                    "note",
                    "respond",
                    "assign",
                    "accept_shift",
                    "return_shift",
                    "link_contract",
                    "approve_pause",
                    "clock_warning",
                    "amend_terms",
                }
            )
        ensure(event["state"] == state)
        if action == "wait":
            ensure(event.get("wait_target", "customer") in ("customer", "internal"))
            customer_since = (
                moment if event.get("wait_target", "customer") == "customer" else None
            )
            windows = []
        if event.get("pause_window"):
            window = event["pause_window"]
            ensure(action == "approve_pause" and state == "waiting")
            since, until = instant(window["approved_at"]), instant(window["until"])
            ensure(
                customer_since is not None
                and customer_since <= since <= moment
                and since < until
            )
            ensure(all(since >= b or until <= a for a, b in windows))
            windows.append((since, until))
    ensure(data["state"] == state and events[-1]["owner_id"] == data["owner_id"])


def reconcile(row, as_of):
    data = row["data"]
    reported = row["clocks"]
    at = instant(reported["as_of"])
    ensure(timedelta(0) <= as_of - at <= timedelta(minutes=5))
    validate(data, at)
    calc = native(data, at)
    for field in (
        "events_digest",
        "terms_digest",
        "segments",
        "pending_review",
        "last_verified_at",
        "overdue",
    ):
        ensure(calc[field] == reported[field])
    owners = {}
    all_time = Counter()
    for segment in calc["segments"]:
        event = data["events"][segment["event_index"]]
        owner = event["owner_id"]
        counts = owners.setdefault(owner, Counter())
        elapsed = (instant(segment["end"]) - instant(segment["start"])) // timedelta(
            microseconds=1
        )
        reason = segment["reason"]
        category = {
            "working": "processing",
            "verification": "verification",
            "internal": "internal_wait",
            "customer": "customer_wait",
            "paused": "customer_wait",
            "review": "customer_wait",
            "off_shift": "off_shift",
            "closed": "closed",
        }[reason]
        for bucket in (counts, all_time):
            bucket[category] += elapsed
            if reason == "paused":
                bucket["paused"] += elapsed
            if reason == "review":
                bucket["pause_disputed"] += elapsed
            bucket["charged"] += round(segment["charged_seconds"] * 1_000_000)

    def as_seconds(counts):
        return {
            key: counts[key] / 1_000_000
            for key in (
                "processing",
                "internal_wait",
                "verification",
                "customer_wait",
                "paused",
                "pause_disputed",
                "off_shift",
                "closed",
                "charged",
            )
        }

    return {
        "seconds": as_seconds(all_time),
        "by_owner_seconds": {k: as_seconds(v) for k, v in owners.items()},
        "pause_review": calc["pending_review"],
        "overdue": calc["overdue"],
        "last_verified_at": calc["last_verified_at"],
    }
