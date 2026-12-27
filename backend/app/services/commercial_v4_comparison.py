"""Immutable synthetic-only batch for comparing the supported offline clause runtimes."""

from __future__ import annotations

from datetime import UTC, datetime
from time import monotonic

from app.services import commercial_v4_runtime as rt
from app.services.commercial_runtime import digest

VERSION = "clause-comparison/1"
# id, workflow, fixed sentence, expected topics, must-not-miss topics
CASES = (
    ("S01", "sales", "Payment is due within thirty days.", ("payment",), ("payment",)),
    ("S02", "sales", "This product targets the payments industry.", (), ()),
    (
        "P01",
        "presales",
        "The customer shall provide all test devices.",
        ("scope",),
        ("scope",),
    ),
    (
        "P02",
        "presales",
        "The delivery deadline is 30 June.",
        ("schedule",),
        ("schedule",),
    ),
    (
        "D01",
        "delivery",
        "通过验收后方可支付尾款。",
        ("acceptance", "payment"),
        ("acceptance", "payment"),
    ),
    ("D02", "delivery", "延期须按日赔偿。", ("schedule", "liability"), ("liability",)),
    ("H01", "service", "故障响应时间为两小时。", ("service",), ("service",)),
    ("H02", "service", "Check availability for the demo.", (), ()),
)
MANIFEST = digest([VERSION, CASES])


def score(predictions, elapsed_ms, reason=""):
    rows = []
    for index, (case, stage, _, expected, hard) in enumerate(CASES, 1):
        actual = {topic for i, topic in predictions if i == index}
        rows.append(
            {
                "case": case,
                "stage": stage,
                "actual": sorted(actual),
                "expected": sorted(expected),
                "error": reason,
                "missed": sorted(set(expected) - actual),
                "extra": sorted(actual - set(expected)),
                "critical": sorted(set(hard) - actual),
            }
        )
    return {
        "samples": len(rows),
        "unavailable": sum(bool(r["error"]) for r in rows),
        "elapsed_ms": elapsed_ms,
        "missed": sum(len(r["missed"]) for r in rows),
        "false_positive": sum(len(r["extra"]) for r in rows),
        "hard_missed": sum(len(r["critical"]) for r in rows),
        "rows": rows,
    }


def _time(start):
    return round((monotonic() - start) * 1000)


def _model(spec, lines):
    start = monotonic()
    try:
        key, version = rt.identity(spec)
        minimum = rt.estimate(spec)
        available = rt.guard_memory(minimum)
        pairs, _ = rt.classify(spec, lines)
        result = rt.validate(pairs, len(lines))
        if key != rt.identity(spec)[0]:
            raise rt.adapter.Unavailable("model_changed")
        verified = {
            "identity": key,
            "version": version,
            "at": datetime.now(UTC).isoformat(),
            "required_mib": minimum,
            "available_mib": available,
            "format": "structured",
            "tools": [],
        }
        return score(result, _time(start)), verified
    except rt.adapter.Unavailable as exc:
        return score(
            set(), _time(start), str(exc) if str(exc) in rt.SAFE else "invalid"
        ), None


def compare(current, candidate):
    lines = [row[2] for row in CASES]
    if not rt.budget(lines)["fits"]:
        raise rt.adapter.Unavailable("budget")
    start = monotonic()
    pairs = {
        (i, match["topic"])
        for i, line in enumerate(lines, 1)
        for match in rt.clauses.analyse(line, "rules")["matches"]
    }
    baseline = score(pairs, _time(start))
    active, active_verified = _model(current, lines)
    alternative, verified = _model(candidate, lines)
    failures = []
    if not active_verified or not verified:
        failures.append("unavailable")
    if alternative["hard_missed"] > min(active["hard_missed"], baseline["hard_missed"]):
        failures.append("hard_missed")
    if alternative["missed"] > active["missed"]:
        failures.append("missed")
    if alternative["false_positive"] > active["false_positive"]:
        failures.append("false_positive")
    return {
        "version": VERSION,
        "manifest": MANIFEST,
        "at": datetime.now(UTC).isoformat(),
        "source": "synthetic",
        "rules": baseline,
        "current": active,
        "candidate": alternative,
        "identities": {"current": active_verified, "candidate": verified},
        "configs": {"current": current, "candidate": candidate},
        "blocked": failures,
    }
