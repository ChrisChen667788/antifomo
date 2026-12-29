"""Local-only performance review. No arbitrary model routes or executable outputs."""

import json
import threading
import time
from hashlib import sha256

from enterprise_checks import model
from forecast_io import ensure, fields, invalid

MANIFEST = "b90a7017dc67ff2774a9c4614e0a4e3485e4aaa0b9e532cf7dedd4745302adc7"
QUESTIONS = ("S01", "S02", "P01", "P02", "D01", "D02", "H01", "H02")


def audit(raw, pin):
    ensure(
        type(raw) is str
        and len(raw.encode()) <= 380000
        and sha256(raw.encode()).hexdigest() == pin
    )
    data = json.loads(raw, object_pairs_hook=fields, parse_constant=invalid)
    ensure(type(data) is dict)
    report = model(data)
    reasons = []
    if not report["complete"]:
        reasons.append("未跑完整组")
    if not report["released"]:
        reasons.append("资源释放未确认")
    if report["attempts"]:
        ensure(data["manifest"] == MANIFEST)
        for i, row in enumerate(data["rows"]):
            ensure(row["case"] == QUESTIONS[(i // 2) % 8])
        for size, label in (("short", "短"), ("long", "长")):
            group = report["groups"].get(size)
            if not group or group["attempted"] < 8:
                reasons.append(label + "请求未覆盖一轮")
            if not group:
                continue
            if group["valid"] != group["attempted"]:
                reasons.append(label + "请求有无效答复")
            if group["service_p95_ms"] > 15000 or group["wait_p95_ms"] > 5000:
                reasons.append(label + "请求延时超标")
            if group["exact"] < group["native_exact"]:
                reasons.append(label + "请求弱于本地规则")
        if report["critical_misses_on_valid"]:
            reasons.append("存在关键漏判")
        if sum(i["exact"] - i["native_exact"] for i in report["groups"].values()) <= 0:
            reasons.append("未显示增益")
    return {
        "metrics": report,
        "reasons": reasons,
        "status": "保持本地规则" if reasons else "仅供人工复测",
        "automatic_use": False,
        "approved": False,
        "sha256": pin,
    }


def review_output(payload, pack):
    """An optional model may rank evidence, never add claims or override approvals."""
    ensure(
        type(payload) is dict
        and set(payload) == {"stamp", "selection"}
        and payload["stamp"] == pack["stamp"]
    )
    picks = payload["selection"]
    ensure(type(picks) is list and 0 < len(picks) <= len(pack["citations"]))
    by_key = {x["key"]: x for x in pack["citations"]}
    ensure(
        all(type(x) is str and x in by_key for x in picks)
        and len(picks) == len(set(picks))
    )
    return [by_key[x] for x in picks]


class Circuit:
    """One local worker, bounded waiting, timeout does not free a still-running worker."""

    def __init__(self, *, deadline=2.0, cooldown=30.0, clock=time.monotonic):
        ensure(0 < deadline <= 60 and 0 < cooldown <= 600)
        self.lock = threading.Lock()
        self.slot = threading.BoundedSemaphore(1)
        self.queue = threading.BoundedSemaphore(2)
        self.clock = clock
        self.deadline = deadline
        self.cooldown = cooldown
        self.until = None

    def select(self, pack, probe):
        from copy import deepcopy

        def fallback(reason):
            return {
                "route": "rules",
                "reason": reason,
                "items": pack["citations"],
                "approved": False,
            }

        if not pack["citations"] or probe is None:
            return fallback(
                "no_evidence" if not pack["citations"] else "not_configured"
            )
        start = self.clock()
        if not self.queue.acquire(blocking=False):
            return fallback("queue_full")
        try:
            with self.lock:
                if self.until is not None and start < self.until:
                    return fallback("cooldown")
            if not self.slot.acquire(timeout=self.deadline):
                return fallback("queue_timeout")
            with self.lock:
                if self.until is not None and self.clock() < self.until:
                    self.slot.release()
                    return fallback("cooldown")
            remaining = self.deadline - (self.clock() - start)
            if remaining <= 0:
                self.slot.release()
                return fallback("queue_timeout")
            result = []
            done = threading.Event()
            deferred = [False]

            def work():
                try:
                    result.append(review_output(probe(deepcopy(pack)), pack))
                except Exception:  # noqa: BLE001 - isolate failures of the optional local callback
                    # No model exception details or user payload in a public receipt.
                    return
                finally:
                    with self.lock:
                        done.set()
                        if deferred[0]:
                            self.slot.release()

            try:
                runner = threading.Thread(target=work, daemon=True)
                runner.start()
            except RuntimeError:
                self.slot.release()
                return fallback("unavailable")
            succeeded = done.wait(max(0, self.deadline - (self.clock() - start)))
            with self.lock:
                if not succeeded or not result:
                    self.until = self.clock() + self.cooldown
                else:
                    self.until = None
                if not succeeded:
                    if done.is_set():
                        self.slot.release()
                    else:
                        deferred[0] = True
                    return fallback("timeout")
            self.slot.release()
            if not result:
                return fallback("invalid")
            return {"route": "review", "items": result[0], "approved": False}
        finally:
            self.queue.release()


# Reuse across local calls to one trusted engine. Never register a caller-controlled URL.
_LOCAL = Circuit()


def rank_local(pack, probe=None, *, circuit=None):
    return (circuit or _LOCAL).select(pack, probe)


def compare_rank(pack, selection):
    # Manual ordering on the console cannot trip the local worker's breaker.
    try:
        items = review_output(selection, pack)
    except (ValueError, KeyError, TypeError):
        return {
            "route": "rules",
            "reason": "invalid",
            "items": pack["citations"],
            "approved": False,
        }
    return {"route": "review", "items": items, "approved": False}
