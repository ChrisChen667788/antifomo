"""Project operations. Exports are candidate-only and never replace live data."""

import base64
import json
import os
import re
import sqlite3
from contextlib import closing
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from time import perf_counter_ns
from uuid import uuid4

from forecast_io import ensure, identifier, instant
from guarded import digest

_LOCK = RLock()
MODULES = ("crm", "commerce", "capacity", "ops", "tools")
EXTENDED = (*MODULES, "region", "desk")
BID = (*EXTENDED, "pursuit", "response")
FIELD = (*BID, "fulfil", "library")
GROWTH = (*FIELD, "sourcing", "strategy")
OPERATIONS = (*GROWTH, "success", "actions")
EVALUATION = (*OPERATIONS, "mutual", "pilot")
ASSURANCE = (*EVALUATION, "rollout", "outlook")
PRICING = (*ASSURANCE, "scope", "estimate")
RESOLUTION = (*PRICING, "signoff", "variance")
RETRIEVAL = (*RESOLUTION, "vocabulary", "finder")
BRIEFING = (*RETRIEVAL, "trace", "briefing")
SEMANTIC = (*BRIEFING, "fieldcheck")
LEARNING = (*SEMANTIC, "calibration")
SCHEMAS = {
    "af.partition.1": MODULES,
    "af.partition.2": EXTENDED,
    "af.partition.3": BID,
    "af.partition.4": FIELD,
    "af.partition.5": GROWTH,
    "af.partition.6": OPERATIONS,
    "af.partition.7": EVALUATION,
    "af.partition.8": ASSURANCE,
    "af.partition.9": PRICING,
    "af.partition.10": RESOLUTION,
    "af.partition.11": RETRIEVAL,
    "af.partition.12": BRIEFING,
    "af.partition.13": SEMANTIC,
    "af.partition.14": LEARNING,
}
MAX_JOBS = 200
MAX_ATTEMPTS = 6
MAX_PACKAGE = 32 * 1024**2
MAX_ATTACHMENT = 256 * 1024
MAX_WORKSPACE = 2 * 1024**2
LEVELS = {"urgent": 60, "normal": 300, "batch": 1800}
EVENTS = frozenset(
    {
        "document",
        "enqueue",
        "lease",
        "retry",
        "finish",
        "maintenance",
        "revoked",
        "changed",
        "exhausted",
    }
)


def raw(data):
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def document(label, source, encoded):
    ensure(
        isinstance(label, str)
        and label.strip() == label
        and 0 < len(label) <= 100
        and label.isprintable()
        and label not in {"__proto__", "constructor", "prototype"}
    )
    ensure(isinstance(source, str) and source.strip() and len(source) <= 32000)
    ensure(
        isinstance(encoded, str) and 0 < len(encoded) <= ((MAX_ATTACHMENT + 2) // 3) * 4
    )
    attachment = base64.b64decode(encoded, validate=True)
    ensure(
        0 < len(attachment) <= MAX_ATTACHMENT
        and base64.b64encode(attachment).decode() == encoded
    )
    return {
        "label": label,
        "source": source,
        "attachment": encoded,
        "source_hash": sha256(source.encode()).hexdigest(),
        "attachment_hash": sha256(attachment).hexdigest(),
    }


def snapshot(ctx, items):
    try:
        return _snapshot(ctx, items)
    except (KeyError, TypeError, ValueError, RecursionError, OverflowError):
        raise ValueError("invalid_or_out_of_scope") from None


def _snapshot(ctx, items):
    rows = []
    items = list(items)
    ensure(items)
    schema = next((k for k, v in SCHEMAS.items() if set(items[0][2]) == set(v)), None)
    ensure(schema)
    # HTTP callers pin the reader generation. A homogeneous but incomplete
    # projection is still lossy, even when its module set matches an earlier schema.
    if "_generation" in ctx:
        generation = ctx["_generation"]
        ensure(
            type(generation) is int and generation == 5 + list(SCHEMAS).index(schema)
        )
    for project, fields, records in sorted(items, key=lambda x: x[0]):
        ensure(set(records) == set(SCHEMAS[schema]))
        modules = {
            k: {
                "revision": rev,
                "data": data,
                "digest": digest([project, k, rev, data]),
            }
            for k, (rev, data) in records.items()
        }
        rows.append(
            {
                "project": project,
                "source": fields,
                "source_hash": digest(fields),
                "modules": modules,
            }
        )
    body = {
        "schema": schema,
        "region": ctx["region"],
        "space": ctx["space"],
        "projects": rows,
        "created": ctx["now"],
    }
    package = {**body, "digest": digest(body)}
    _check(package, ctx["region"], ctx["space"], package["digest"])
    return deepcopy(package)


def _validate_ops(data):
    ensure(set(data) <= {"documents", "jobs", "readonly", "events", "scope"})
    ensure(type(data.get("readonly", False)) is bool)
    events = data.get("events", {})
    ensure(isinstance(events, dict) and set(events) <= EVENTS)
    ensure(all(type(v) is int and v >= 0 for v in events.values()))
    docs = data.get("documents", {})
    ensure(isinstance(docs, dict) and len(docs) <= 100)
    for label, doc in docs.items():
        ensure(
            isinstance(doc, dict)
            and doc == document(label, doc["source"], doc["attachment"])
        )
    jobs = data.get("jobs", {})
    ensure(isinstance(jobs, dict) and len(jobs) <= MAX_JOBS)
    for key, job in jobs.items():
        ensure(job["id"] == key and job["label"] in docs and job["priority"] in LEVELS)
        ensure(type(job["attempt"]) is int and 0 <= job["attempt"] <= MAX_ATTEMPTS)
        ensure(
            job["status"]
            in ("queued", "running", "done", "revoked", "changed", "exhausted")
        )
        allowed = {
            "id",
            "label",
            "by",
            "basis",
            "authorization",
            "priority",
            "created",
            "attempt",
            "status",
            "document",
        }
        ensure(re.fullmatch("[a-f0-9]{32}", key))
        identifier(job["by"])
        created = instant(job["created"])
        for name in ("basis", "authorization"):
            ensure(re.fullmatch("[a-f0-9]{64}", job[name]))
        ensure(job["document"] == digest(docs[job["label"]]))
        if job["attempt"]:
            allowed.update(("worker", "ticket", "until"))
            ensure(job["status"] != "queued")
            identifier(job["worker"])
            ensure(re.fullmatch("[a-f0-9]{64}", job["ticket"]))
            until = instant(job["until"])
            ensure(until >= created + timedelta(seconds=60))
            if job["status"] == "exhausted":
                ensure(job["attempt"] == MAX_ATTEMPTS)
            if job["status"] == "done":
                allowed.update(("result", "committed"))
                ensure(
                    until - timedelta(seconds=60) <= instant(job["committed"]) < until
                )
                ensure(job["result"] == job["document"])
        else:
            ensure(job["status"] in ("queued", "revoked", "changed"))
        ensure(set(job) == allowed)
    return len(docs)


def _check(package, region, space, expected):
    """Validate every object before creating a file, including the comparison set."""
    ensure(
        isinstance(package, dict)
        and set(package)
        == {"schema", "region", "space", "projects", "created", "digest"}
    )
    ensure(
        package["schema"] in SCHEMAS
        and package["region"] == region
        and package["space"] == space
    )
    ensure(isinstance(region, str) and re.fullmatch("[A-Z][A-Z0-9_-]{1,15}", region))
    identifier(space)
    instant(package["created"])
    rows = package["projects"]
    ensure(isinstance(rows, list) and 0 < len(rows) <= 500)
    ensure(len(raw(package)) <= MAX_PACKAGE)
    body = {k: v for k, v in package.items() if k != "digest"}
    ensure(package["digest"] == expected == digest(body))
    seen = set()
    snapshots = {}
    documents = 0
    for row in rows:
        ensure(
            isinstance(row, dict)
            and set(row) == {"project", "source", "source_hash", "modules"}
        )
        project = identifier(row["project"])
        ensure(project not in seen)
        seen.add(project)
        modules = row["modules"]
        ensure(
            isinstance(modules, dict)
            and set(modules) == set(SCHEMAS[package["schema"]])
        )
        source = row["source"]
        ensure(
            isinstance(source, dict)
            and set(source) == {"title", "stage", "next_action", "revision"}
        )
        ensure(
            all(isinstance(source[k], str) for k in ("title", "stage", "next_action"))
        )
        ensure(type(source["revision"]) is int and 0 < source["revision"] < 2**31)
        ensure(row["source_hash"] == digest(source))
        snapshots[project, "source"] = (source["revision"], row["source_hash"])
        for name, item in modules.items():
            ensure(
                isinstance(item, dict) and set(item) == {"revision", "data", "digest"}
            )
            data = item["data"]
            rev = item["revision"]
            ensure(isinstance(data, dict) and len(raw(data)) <= MAX_WORKSPACE)
            ensure(type(rev) is int and 0 <= rev < 2**31 and (rev > 0 or not data))
            ensure(item["digest"] == digest([project, name, rev, data]))
            if name == "ops":
                if data:
                    ensure(data["scope"] == digest([region, space, project]))
                documents += _validate_ops(data)
            snapshots[project, name] = (rev, digest(data))
    return snapshots, documents


def _database(package, expected, output):
    with closing(sqlite3.connect(str(output))) as db, db:
        db.execute(
            "create table manifest(schema text,region text,space text,created text,digest text)"
        )
        meta = tuple(
            package[k] for k in ("schema", "region", "space", "created", "digest")
        )
        db.execute("insert into manifest values(?,?,?,?,?)", meta)
        db.execute(
            "create table objects(project text,kind text,revision integer,payload blob,primary key(project,kind))"
        )
        for row in package["projects"]:
            for name, obj in {
                **row["modules"],
                "source": {
                    "revision": row["source"]["revision"],
                    "data": row["source"],
                },
            }.items():
                db.execute(
                    "insert into objects values(?,?,?,?)",
                    (row["project"], name, obj["revision"], raw(obj["data"])),
                )
        db.commit()
        ensure(db.execute("pragma integrity_check").fetchone() == ("ok",))
        ensure(db.execute("select * from manifest").fetchall() == [meta])
        recovered = {
            (p, k): (v, digest(json.loads(payload)))
            for p, k, v, payload in db.execute("select * from objects")
        }
        ensure(expected == recovered)


def restore(package, *, region, space, expected, current=None, path=":memory:"):
    """Rehydrate into a fresh SQLite audit copy only, compare per object and revision."""
    start = perf_counter_ns()
    try:
        snapshots, documents = _check(package, region, space, expected)
        gaps = None
        if current is not None:
            right, _ = _check(current, region, space, current["digest"])
            gaps = [
                {
                    "project": p,
                    "module": k,
                    "backup": snapshots.get((p, k), (None,))[0],
                    "live": right.get((p, k), (None,))[0],
                }
                for p, k in sorted(right.keys() | snapshots.keys())
                if right.get((p, k)) != snapshots.get((p, k))
            ]
    except (KeyError, TypeError, ValueError, RecursionError, OverflowError) as exc:
        raise ValueError("invalid_or_out_of_scope") from exc
    if path == ":memory:":
        _database(package, snapshots, path)
    else:
        target = Path(path)
        ensure(target.name and not target.is_symlink())
        # Validate a private sibling first. Linking refuses existing destinations,
        # including a competing restoration, without exposing partial writes.
        with TemporaryDirectory(dir=target.parent, prefix=".af-restore-") as temp:
            staging = Path(temp) / "partition.sqlite"
            staging.touch(mode=0o600, exist_ok=False)
            _database(package, snapshots, staging)
            os.link(staging, target)
    return {
        "projects": len(package["projects"]),
        "objects": len(snapshots),
        "attachments": documents,
        "bytes": len(raw(package)),
        "milliseconds": round((perf_counter_ns() - start) / 1e6, 2),
        "differences": gaps,
        "target": "isolated_sqlite",
    }


def _scope(ctx):
    return digest([ctx["region"], ctx["space"], ctx["project"]])


def _grant(ctx, member):
    ticket = ctx["_tickets"].get(member)
    return (
        ticket
        if member in ctx["editors"] and isinstance(ticket, str) and ticket
        else None
    )


def queue(ctx, state):
    ensure(_grant(ctx, ctx["actor"]) and state.get("scope", _scope(ctx)) == _scope(ctx))
    now = instant(ctx["now"])
    rows = []
    for j in state.get("jobs", {}).values():
        status = j["status"]
        created = instant(j["created"])
        ensure(now >= created)
        waiting = 0
        if status in ("queued", "running"):
            submitter = _grant(ctx, j["by"])
            worker = _grant(ctx, j["worker"]) if status == "running" else None
            if (
                not submitter
                or submitter != j["authorization"]
                or status == "running"
                and (not worker or worker != j["ticket"])
            ):
                status = "revoked"
            elif j["basis"] != ctx["basis"] or j["document"] != digest(
                state["documents"].get(j["label"])
            ):
                status = "changed"
            elif status == "running":
                until = instant(j["until"])
                ensure(now >= until - timedelta(seconds=60))
                if now >= until:
                    status = "exhausted" if j["attempt"] >= MAX_ATTEMPTS else "expired"
                    waiting = int((now - until).total_seconds())
            else:
                waiting = int((now - created).total_seconds())
        end = instant(j["committed"]) if status == "done" else now
        seconds = int((end - created).total_seconds())
        rows.append(
            {
                "id": j["id"],
                "priority": j["priority"],
                "status": status,
                "age": seconds,
                "waiting_seconds": waiting,
                "alert": status in ("expired", "revoked", "changed", "exhausted")
                or (status == "queued" and waiting >= LEVELS[j["priority"]]),
                "attempt": j["attempt"],
                "retries": max(0, j["attempt"] - 1),
            }
        )
    return sorted(
        rows,
        key=lambda j: (
            LEVELS[j["priority"]],
            -j["waiting_seconds"],
            -j["age"],
            j["id"],
        ),
    )


def _priorities(rows):
    report = {}
    for level in LEVELS:
        subset = [x for x in rows if x["priority"] == level]
        pending = [x for x in subset if x["status"] in ("queued", "expired")]
        report[level] = {
            "pending": len(pending),
            "oldest_seconds": max((x["waiting_seconds"] for x in pending), default=0),
            "running": sum(x["status"] == "running" for x in subset),
            "alerts": sum(x["alert"] for x in subset),
            "retries": sum(x["retries"] for x in subset),
        }
    return report


def examples(ctx, state):
    options = []

    def add(title, action, **params):
        options.append({"label": title, "cmd": {"action": action, **params}})

    admin = ctx["actor"] in ctx["admins"]
    if admin:
        add(
            "恢复分区写入" if state.get("readonly") else "切换分区只读",
            "maintenance",
            enabled=not state.get("readonly"),
        )
        add("导出本区获授权的租户记录", "export")
        add("核验当前备份与恢复时长", "drill")
    add("检查队列与等待时长", "queue")
    if state.get("readonly"):
        return options
    docs = state.get("documents", {})
    if len(docs) < 100:
        label = "交付范围"
        if label in docs:
            label = next(
                f"交付范围-{n}" for n in range(2, 102) if f"交付范围-{n}" not in docs
            )
        add(
            "存入来源和附件",
            "document",
            label=label,
            source="演练 · 由双方复核交付范围",
            attachment="YXR0YWNobWVudA==",
        )
    jobs = state.get("jobs", {})
    active = {
        job["label"] for job in jobs.values() if job["status"] in ("queued", "running")
    }
    if len(jobs) < MAX_JOBS:
        for label in list(docs)[-10:]:
            if label not in active:
                add(
                    "提交附件复核 · " + label, "enqueue", label=label, priority="normal"
                )
    # The HTTP view supplies computed queue rows before stripping grant fingerprints.
    for item in state["queue"] if "queue" in state else queue(ctx, state):
        j = jobs[item["id"]]
        if j["status"] not in ("queued", "running"):
            continue
        if item["status"] in ("queued", "expired", "revoked", "changed", "exhausted"):
            add("领取或核验 · " + j["id"][:8], "lease", job=j["id"])
        elif item["status"] == "running" and j["worker"] == ctx["actor"]:
            add(
                "执行并提交校验 · " + j["id"][:8],
                "finish",
                job=j["id"],
                attempt=j["attempt"],
            )
    return options


def _dispatch(ctx, state, cmd):
    action = cmd["action"]
    actor = ctx["actor"]
    ticket = _grant(ctx, actor)
    ensure(ticket and state.get("scope", _scope(ctx)) == _scope(ctx))
    now = instant(ctx["now"])
    if action == "maintenance":
        ensure(
            actor in ctx["admins"]
            and set(cmd) == {"action", "enabled"}
            and type(cmd["enabled"]) is bool
            and cmd["enabled"] != state.get("readonly", False)
        )
        state["readonly"] = cmd["enabled"]
        return {"readonly": cmd["enabled"]}
    if action == "queue":
        ensure(len(cmd) == 1)
        rows = queue(ctx, state)
        counts = state.get("events", {})
        return {
            "queue": rows,
            "priorities": _priorities(rows),
            "events": {
                k: v
                for k, v in counts.items()
                if k in EVENTS and type(v) is int and v > 0
            },
        }
    ensure(not state.get("readonly"))
    if action == "document":
        ensure(set(cmd) == {"action", "label", "source", "attachment"})
        entry = document(cmd["label"], cmd["source"], cmd["attachment"])
        docs = state.setdefault("documents", {})
        ensure(entry["label"] not in docs and len(docs) < 100)
        docs[entry["label"]] = entry
        return {"stored": entry["attachment_hash"]}
    jobs = state.setdefault("jobs", {})
    if action == "enqueue":
        ensure(
            set(cmd) == {"action", "label", "priority"} and cmd["priority"] in LEVELS
        )
        label = cmd["label"]
        ensure(len(jobs) < MAX_JOBS and label in state["documents"])
        ensure(
            not any(
                x["label"] == label and x["status"] in ("queued", "running")
                for x in jobs.values()
            )
        )
        key = uuid4().hex
        jobs[key] = {
            "id": key,
            "label": label,
            "by": actor,
            "basis": ctx["basis"],
            "authorization": ticket,
            "document": digest(state["documents"][label]),
            "priority": cmd["priority"],
            "created": ctx["now"],
            "attempt": 0,
            "status": "queued",
        }
        return {"job": key}
    ensure(
        action in ("lease", "finish")
        and set(cmd)
        == ({"action", "job"} if action == "lease" else {"action", "job", "attempt"})
    )
    j = jobs[cmd["job"]]
    ensure(j["status"] in ("queued", "running"))
    if action == "finish":
        ensure(
            type(cmd["attempt"]) is int
            and j["attempt"] == cmd["attempt"]
            and j.get("worker") == actor
        )
    status = next(x["status"] for x in queue(ctx, state) if x["id"] == j["id"])
    if status in ("revoked", "changed", "exhausted"):
        j["status"] = status
        return {"stopped": status}
    if action == "lease":
        ensure(status in ("queued", "expired") and j["attempt"] < MAX_ATTEMPTS)
        until = now + timedelta(seconds=60)
        j.update(
            worker=actor,
            ticket=ticket,
            status="running",
            attempt=j["attempt"] + 1,
            until=until.isoformat(),
        )
        return {"attempt": j["attempt"], "until": j["until"]}
    ensure(status == "running" and j["ticket"] == ticket)
    entry = state["documents"][j["label"]]
    ensure(entry == document(j["label"], entry["source"], entry["attachment"]))
    j.update(status="done", committed=ctx["now"], result=digest(entry))
    return {"verified": j["result"]}


def run(ctx, state, cmd):
    # The service serialized writes by project revision; the private copy also
    # keeps failed validation atomic for CLI callers.
    with _LOCK:
        staged = deepcopy(state)
        try:
            result = _dispatch(ctx, staged, cmd)
            if cmd["action"] == "queue":
                return result
            staged["scope"] = _scope(ctx)
            code = result.get("stopped", cmd["action"])
            if code == "lease" and result["attempt"] > 1:
                code = "retry"
            ensure(code in EVENTS)
            counts = staged.setdefault("events", {})
            counts[code] = counts.get(code, 0) + 1
            ensure(len(raw(staged)) <= MAX_WORKSPACE)
        except (KeyError, TypeError, StopIteration, ValueError, OverflowError):
            raise ValueError("invalid_or_out_of_scope") from None
        state.update(staged)
        return result
