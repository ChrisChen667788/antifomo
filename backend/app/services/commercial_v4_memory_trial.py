"""In-process rehearsal only. No HTTP client and no default connection to MemOS."""

from math import sqrt
from random import Random

from app.services.commercial_runtime import digest

ARMS = ("local", "hybrid", "optional")
FIELDS = {"condition", "question", "stop", "handoff", "verify"}


class Rehearsal:
    def __init__(self):
        self._pending = {}
        self._visible = {}
        self._revoked = set()

    def accept(self, envelope, *, enabled=False, consent=False):
        if not (
            enabled
            and consent
            and envelope.get("scope")
            and envelope.get("version")
            and envelope.get("purpose")
        ):
            raise PermissionError("No authorized recipient")
        if (
            set(envelope)
            != {
                "fields",
                "job",
                "region",
                "stage",
                "purpose",
                "expires",
                "scope",
                "version",
            }
            or set(envelope["fields"]) != FIELDS
        ):
            raise ValueError("Unexpected fields in isolated envelope")
        token = digest(envelope)
        if token in self._revoked:
            raise PermissionError("Recheck a new publication first")
        if token not in self._visible:
            self._pending[token] = (envelope["scope"], digest(envelope["fields"]))
        return token

    def index(self, token, scope, *, current=False):
        if (
            not current
            or token in self._revoked
            or self._pending.get(token, (None,))[0] != scope
        ):
            raise PermissionError("Stale grant")
        self._visible[token] = self._pending.pop(token)

    def status(self, token, scope, expected):
        if token in self._revoked:
            return "stopped"
        if self._visible.get(token) == (scope, expected):
            return "verified_locally"
        if self._pending.get(token) == (scope, expected):
            return "accepted_only"
        return "unverified"

    def stop(self, token):
        self._revoked.add(token)
        self._pending.pop(token, None)
        self._visible.pop(token, None)
        return {"state": "stopped", "local_removed": True, "external": "not_connected"}


def order(seed):
    result = list(ARMS)
    Random(seed).shuffle(result)
    return result


def interval(success, n):
    if not n:
        return None
    z = 1.96
    p = success / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    margin = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [max(0, centre - margin), min(1, centre + margin)]


def compare(rows):
    """Report matched triplets only. Never promote an integration from synthetic observations."""
    groups = {}
    for row in rows:
        if row["arm"] not in ARMS or row["kind"] not in {"synthetic", "human"}:
            raise ValueError("Invalid trial")
        key = tuple(row[k] for k in ("kind", "role", "project", "task"))
        batch = groups.setdefault(key, {})
        if row["arm"] in batch:
            raise ValueError("Duplicate observation")
        batch[row["arm"]] = row
    reports = []
    for kind, role in sorted({key[:2] for key in groups}):
        cases = [v for k, v in groups.items() if k[:2] == (kind, role)]
        matched = [v for v in cases if len(v) == 3]
        arms = {}
        for arm in ARMS:
            attempts = [case[arm] for case in matched]
            success = sum(bool(r["independent"]) for r in attempts)
            arms[arm] = {
                "completed": success,
                "interval95": interval(success, len(matched)),
                **{
                    k: sum(r[k] for r in attempts)
                    for k in ("seconds", "cost_minor", "misses", "obsolete")
                },
            }
        danger = any(
            r["unauthorized"] or not r["can_stop"]
            for case in cases
            for r in case.values()
        )
        reports.append(
            {
                "kind": kind,
                "role": role,
                "matched": len(matched),
                "incomplete": len(cases) - len(matched),
                "arms": arms,
                "decision": "blocked" if danger else "keep_local",
            }
        )
    return reports
