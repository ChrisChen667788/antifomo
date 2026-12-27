"""Verified local-only clause comparison. The topics and line references are the entire result schema."""

from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic

from app.services import commercial_clause_check as clauses
from app.services import commercial_local_inference as adapter
from app.services import commercial_v4_llama as llama
from app.services.commercial_runtime import digest

SCHEMA = "clause-topics/1"
PROBE = ["Payment is due after acceptance.", "The weather is fine."]
_CACHE = OrderedDict()
_LOCK = Lock()
SAFE = {
    "invalid",
    "busy",
    "timeout",
    "unavailable",
    "incomplete",
    "budget",
    "model_changed",
    "disabled",
    "low_memory",
    "paused",
    "expired",
    "cancelled",
    "not_verified",
}


def configuration(runtime="ollama"):
    pair = adapter.configured()
    params = {
        "context": adapter._CONTEXT,
        "output": adapter._OUTPUT,
        "temperature": 0,
        "tools": [],
        "schema": SCHEMA,
        "prompt": digest(adapter.prompt([])[0]),
        "topics": digest(clauses.TOPICS),
        "tokenizer": "utf8-upper-bound/1",
    }
    if runtime == llama.NAME:
        pins = llama.configured()
        return {
            "runtime": runtime,
            "name": llama.ALIAS if pins else None,
            "digest": pins.weights_sha if pins else None,
            "binary": pins.binary_sha if pins else None,
            "key": digest(
                [
                    runtime,
                    pins.binary_sha if pins else None,
                    pins.weights_sha if pins else None,
                    params,
                ]
            ),
            "params": params,
        }
    if runtime != "ollama":
        raise adapter.Unavailable("not_verified")
    return {
        "runtime": "ollama",
        "name": pair[0] if pair else None,
        "digest": pair[1] if pair else None,
        "key": digest([pair, params]),
        "params": params,
    }


def budget(lines):
    instructions, body = adapter.prompt(lines)
    parts = {
        "instructions": len(instructions.encode()),
        "input": len(body.encode()),
        "output": adapter._OUTPUT,
        "tool_results": 0,
        "template": 768,
    }
    total = sum(parts.values())
    return {
        **parts,
        "unit": "utf8-upper-bound/1",
        "capacity": adapter._CONTEXT,
        "total": total,
        "excess": max(0, total - adapter._CONTEXT),
        "segments": len(lines),
        "fits": total <= adapter._CONTEXT and 0 < len(lines) <= 24,
    }


def identity(spec):
    if not spec["digest"] or spec != configuration(spec["runtime"]):
        raise adapter.Unavailable("model_changed")
    if spec["runtime"] == llama.NAME:
        return digest(
            [spec["key"], llama.attest(llama.configured())]
        ), "binary-" + spec["binary"][:12]
    adapter._verify(spec["name"], spec["digest"])
    version = adapter._request("/api/version").get("version")
    if not isinstance(version, str) or not version or len(version) > 64:
        raise adapter.Unavailable("invalid")
    return digest([spec["key"], version]), version


def validate(pairs, length):
    if not isinstance(pairs, (set, frozenset)) or not all(
        isinstance(pair, tuple)
        and len(pair) == 2
        and type(pair[0]) is int
        and 1 <= pair[0] <= length
        and pair[1] in clauses.TOPICS
        for pair in pairs
    ):
        raise adapter.Unavailable("invalid")
    return frozenset(pairs)


def free_mib():
    try:
        import psutil

        return psutil.virtual_memory().available // 1048576
    except (ImportError, OSError, AttributeError):
        import sys

        if sys.platform == "darwin":
            import re
            import subprocess

            try:
                raw = subprocess.run(
                    ["/usr/bin/vm_stat"],
                    capture_output=True,
                    check=True,
                    text=True,
                    timeout=2,
                ).stdout
                page = int(re.search(r"page size of (\d+) bytes", raw)[1])
                pages = sum(
                    int(n) for n in re.findall(r"Pages (?:free|inactive):\s+(\d+)", raw)
                )
                return page * pages // 1048576
            except (ValueError, TypeError, OSError, subprocess.SubprocessError):
                return None
        try:
            with open("/proc/meminfo", encoding="ascii") as source:
                return next(
                    int(row.split()[1]) // 1024
                    for row in source
                    if row.startswith("MemAvailable:")
                )
        except (OSError, ValueError, StopIteration):
            return None


def classify(spec, lines):
    if spec != configuration(spec["runtime"]):
        raise adapter.Unavailable("model_changed")
    if spec["runtime"] == llama.NAME:
        return llama.classify(lines, clauses.TOPICS, spec)
    return adapter.classify(lines, clauses.TOPICS)


def estimate(spec):
    if spec["runtime"] == llama.NAME:
        pins = llama.configured()
        llama.attest(pins)
        try:
            return (pins.weights.stat().st_size + 1048575) // 1048576 + 1536
        except OSError:
            raise adapter.Unavailable("not_verified") from None
    values = adapter._request("/api/tags").get("models")
    for row in values if isinstance(values, list) else []:
        if (
            isinstance(row, dict)
            and row.get("name") == spec["name"]
            and row.get("digest") == spec["digest"]
        ):
            size = row.get("size")
            if type(size) is int and size > 0:
                return (size + 1048575) // 1048576 + 1536
    raise adapter.Unavailable("low_memory")


def guard_memory(required):
    available = free_mib()
    if available is None or available < required:
        raise adapter.Unavailable("low_memory")
    return available


def cached(key):
    with _LOCK:
        now = monotonic()
        for token, (stamp, _) in list(_CACHE.items()):
            if now - stamp >= 120:
                del _CACHE[token]
        return _CACHE.get(key, (0, None))[1]


def remember(key, matches):
    with _LOCK:
        _CACHE[key] = (monotonic(), matches)
        while len(_CACHE) > 32:
            _CACHE.popitem(last=False)


def health_after(old, now, reason, probe):
    count = old.get("failures", 0)
    if reason in {"timeout", "invalid", "incomplete", "unavailable", "model_changed"}:
        count += 1
        return {
            "failures": count,
            "recoveries": 0,
            "until": (now + timedelta(minutes=5)).isoformat() if count >= 3 else None,
        }
    if reason:
        return old
    if count >= 3:
        successes = old.get("recoveries", 0) + int(probe)
        if successes < 2:
            return {**old, "recoveries": successes}
    return {"failures": 0, "recoveries": 0, "until": None}


def assert_health(state, probe=False):
    until = state.get("until")
    if until and (not probe or datetime.now(UTC) < datetime.fromisoformat(until)):
        raise adapter.Unavailable("paused")


def aggregate(jobs):
    if len(jobs) < 5 or len({j.project_id for j in jobs}) < 2:
        return None
    keys = ("queue_ms", "identity_ms", "generation_ms", "validation_ms", "total_ms")
    return {
        "samples": len(jobs),
        "failures": sum(j.status == "fallback" for j in jobs),
        "average_ms": {
            key: round(sum(j.metrics.get(key, 0) for j in jobs) / len(jobs))
            for key in keys
        },
    }


def evaluate(rows, measure):
    """Fixed-denominator replay. An unavailable mandatory answer is counted as missed."""
    missed = extra = critical = failed = elapsed = 0
    for text, expected, hard in rows:
        began = monotonic()
        try:
            observed = validate(measure([text]), 1)
        except adapter.Unavailable:
            failed += 1
            observed = set()
        missed += len(expected - observed)
        extra += len(observed - expected)
        critical += len(hard - observed)
        elapsed += monotonic() - began
    return {
        "samples": len(rows),
        "missed": missed,
        "false_positive": extra,
        "hard_missed": critical,
        "unavailable": failed,
        "elapsed_ms": round(elapsed * 1000),
    }
