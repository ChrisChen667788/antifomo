"""Project-scoped customer decisions. All inferences are internal, never customer consent."""

from collections import defaultdict
from datetime import UTC, datetime
from graphlib import CycleError, TopologicalSorter
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import AwareDatetime, Field, StrictBool

from app.schemas.commercial_workspace import StrictModel
from app.services.commercial_runtime import digest

Seat = Literal["sponsor", "economic", "technical", "security", "procurement", "legal"]
Job = Literal["sa", "sales", "manager"]
Name = Annotated[str, Field(min_length=1, max_length=64)]
Seats = Annotated[list[Seat], Field(max_length=6)]
Number = Annotated[int, Field(gt=0, le=10**9, strict=True)]
Reading = Annotated[float, Field(ge=0, le=10**12, allow_inf_nan=False, strict=True)]
Opinion = Literal["yes", "no", "unknown"]


class Person(StrictModel):
    kind: Literal["person"]
    alias: Name
    org: Name
    seats: Seats
    direct: StrictBool


class Relation(StrictModel):
    kind: Literal["relation"]
    relation: Literal["parent", "introduces", "procures_for"]
    origin: Name
    target: Name
    until: AwareDatetime


class Matter(StrictModel):
    kind: Literal["matter"]
    org: Name
    lot: Name
    topic: Name


class Grant(StrictModel):
    kind: Literal["grant"]
    matter: Name
    person: Name
    right: Literal["speak", "recommend", "veto", "decide"]
    until: AwareDatetime
    transferable: StrictBool = False


class Delegate(StrictModel):
    kind: Literal["delegate"]
    authority: Name
    person: Name
    starts: AwareDatetime
    until: AwareDatetime
    transferable: StrictBool = False


class Panel(StrictModel):
    kind: Literal["panel"]
    matter: Name
    minimum: Number
    required: Seats
    members: list[Name] = Field(min_length=1, max_length=32)
    # Explicit written rule, including single-person decisions.
    clause: Annotated[str, Field(min_length=2, max_length=300)]


class Observation(StrictModel):
    kind: Literal["observe"]
    matter: Name
    person: Name
    opinion: Opinion


class Resolve(StrictModel):
    kind: Literal["resolve"]
    matter: Name
    person: Name
    selected: Name


class Task(StrictModel):
    kind: Literal["task"]
    authority: Name
    customer_task: Annotated[str, Field(min_length=2, max_length=180)]
    due: AwareDatetime
    depends: list[Name] = Field(max_length=20)
    gate: Literal["all", "any"]
    assignee: UUID
    role: Job


class Reconnect(StrictModel):
    kind: Literal["reconnect"]
    item: Name
    authority: Name
    assignee: UUID
    role: Job


class Shift(StrictModel):
    item: Name
    due: AwareDatetime


class Move(StrictModel):
    kind: Literal["move"]
    items: list[Shift] = Field(min_length=1, max_length=60)


class Detail(StrictModel):
    item: Name
    person: Name
    matter: Name
    quote: Annotated[str, Field(min_length=2, max_length=300)]
    # Unicode code points within the current authorized source span.
    offset: int | None = Field(default=None, ge=0, le=10**8, strict=True)
    opinion: Opinion


class Minutes(StrictModel):
    kind: Literal["minutes"]
    items: list[Detail] = Field(min_length=1, max_length=30)


class Retract(StrictModel):
    kind: Literal["retract"]
    receipt: Name


class Environment(StrictModel):
    hardware: Name
    concurrency: Number
    batch: Name
    duration_seconds: Number
    error_method: Name


class Metric(StrictModel):
    label: Name
    unit: Name
    value: Reading
    threshold: Reading
    error: Reading
    tolerance: Reading
    direction: Literal["min", "max"]


class Trial(StrictModel):
    kind: Literal["trial"]
    matter: Name
    target: Name
    tested: Environment
    required: Environment
    metrics: list[Metric] = Field(min_length=1, max_length=20)
    follows: Name | None = None


class Transfer(StrictModel):
    kind: Literal["transfer"]
    recipient: UUID
    role: Job


class Accept(StrictModel):
    kind: Literal["ack"]
    transfer: Name
    snapshot: Annotated[str, Field(min_length=64, max_length=64)]


Change = Annotated[
    Person
    | Relation
    | Matter
    | Grant
    | Delegate
    | Panel
    | Observation
    | Resolve
    | Task
    | Reconnect
    | Move
    | Minutes
    | Retract
    | Trial
    | Transfer
    | Accept,
    Field(discriminator="kind"),
]


def verify(test, code="decision", status=422):
    if not test:
        raise HTTPException(status, {"code": "deal_" + code})


def dt(value):
    return datetime.fromisoformat(value)


def signed(row, auth):
    return bool(
        row and row.get("pin") and auth.pin(row["by"], row["job"]) == row["pin"]
    )


def unique(items):
    return len(items) == len(set(items))


def locate_quote(text, item):
    if item.offset is not None:
        verify(text.startswith(item.quote, item.offset), "evidence")
        return item.offset
    start = text.find(item.quote)
    verify(start >= 0 and text.find(item.quote, start + 1) < 0, "evidence")
    return start


def ordered(edges):
    try:
        return list(TopologicalSorter(edges).static_order())
    except CycleError:
        verify(False, "cycle")


def legacy(data):
    # Identity includes the exact incumbent. Replacing a legacy seat cannot inherit authority.
    return [
        {
            **row,
            "id": "seat-" + digest([role, row])[:24],
            "seats": [role],
            "org": None,
            "direct": not row["via"],
            "legacy": True,
        }
        for role, row in data.get("seats", {}).items()
    ]


def route_summary(people, links, excluded=None):
    """Bounded simple paths. A truncated search cannot prove independent access."""
    active = {r["id"]: r for r in people if r["active"] and r["id"] != excluded}
    edges = defaultdict(set)
    for r in links:
        if r["active"] and r["relation"] == "introduces" and r["target"] in active:
            edges[r["origin"]].add(r["target"])
    found = defaultdict(list)
    queue = [[pid] for pid, r in active.items() if r["direct"]]
    cut = len(active) > 64
    index = 0
    while index < len(queue) and not cut:
        path = queue[index]
        index += 1
        end = path[-1]
        found[end].append(path)
        for node in sorted(edges[end] - set(path)):
            if len(path) >= 7 or len(queue) >= 512:
                cut = True
                break
            queue.append(path + [node])
    result = {}
    for pid, paths in found.items():
        # Need two distinct approaches. Do not count the shared destination.
        common = set(paths[0][:-1])
        pair = None
        for i, path in enumerate(paths):
            common.intersection_update(path[:-1])
            if not pair:
                other = next(
                    (p for p in paths[:i] if set(p[:-1]).isdisjoint(path[:-1])), None
                )
                if other:
                    pair = [other, path]
        result[pid] = {
            "paths": pair or paths[:2],
            "shared": sorted(common),
            "independent": 2 if pair else 1,
        }
    return result, cut


def differences(old, new):
    return [group for group in new if old.get(group) != new[group]]


def assessment(row):
    differences = [
        field for field, val in row["required"].items() if val != row["tested"][field]
    ]
    for metric in row["metrics"]:
        # Only a worst-case bound that still meets the goal is reusable.
        delta = metric["value"] - metric["threshold"]
        margin = delta if metric["direction"] == "min" else -delta
        if metric["error"] > metric["tolerance"] or margin < metric["error"]:
            differences.append(metric["label"])
    return differences


def project(data, auth, at, states, who, excluded=None):
    log = data.get("decisions", [])
    groups = defaultdict(list)
    for row in log:
        groups[row["kind"]].append(row)
    people = {
        r["id"]: {**r, "active": signed(r, auth) and r.get("stance") != "veto"}
        for r in legacy(data) + groups["person"]
    }
    available = {p for p, row in people.items() if row["active"]}
    previous = {r["seats"][0]: r["id"] for r in people.values() if r.get("legacy")}
    links = [
        {
            **r,
            "active": signed(r, auth)
            and at < dt(r["until"])
            and (
                r["relation"] != "introduces" or {r["origin"], r["target"]} <= available
            ),
        }
        for r in groups["relation"]
    ]
    for r in people.values():
        if r.get("via") in previous:
            links.append(
                {
                    "id": "via-" + r["id"],
                    "active": r["active"],
                    "origin": previous[r["via"]],
                    "target": r["id"],
                    "relation": "introduces",
                }
            )
    routes, cut = route_summary(list(people.values()), links, excluded)
    matters = {r["id"]: {**r, "active": signed(r, auth)} for r in groups["matter"]}
    grants = {}
    for row in log:
        if row["kind"] not in ("grant", "delegate"):
            continue
        parent = grants.get(row.get("authority"))
        active = bool(
            signed(row, auth)
            and row["person"] in available
            and matters[row["matter"]]["active"]
            and dt(row["starts"]) <= at < dt(row["until"])
            and (not parent or parent["active"])
        )
        if active and parent:
            parent["active"] = False
        grants[row["id"]] = {**row, "active": active}
    opinions = defaultdict(list)
    for row in groups["observe"]:
        opinions[(row["matter"], row["person"])].append(row)
    rulings = {(r["matter"], r["person"]): r for r in groups["resolve"]}
    assessed = []
    for (mid, pid), items in opinions.items():
        live = [r for r in items if signed(r, auth) and pid in available]
        ruling = rulings.get((mid, pid))
        choice = next(
            (
                r
                for r in live
                if ruling
                and r["id"] == ruling["selected"]
                and signed(ruling, auth)
                and ruling["basis"] == digest(live)
            ),
            None,
        )
        values = {r["opinion"] for r in live} - {"unknown"}
        conflict = len(values) > 1 and not choice
        assessed.append(
            {
                "matter": mid,
                "person": pid,
                "observations": items,
                "conflict": conflict,
                "ruling": ruling if choice else None,
                "opinion": choice["opinion"]
                if choice
                else next(iter(values))
                if len(values) == 1
                else "unknown",
                "present": bool(live),
            }
        )
    panels = {r["matter"]: r for r in groups["panel"]}
    blockers = []

    def issue(reason, item):
        blockers.append({"reason": reason, "item": item})

    if any(r["kind"] not in ("transfer", "ack") for r in log) and not matters:
        issue("scope", "people")
    if cut:
        issue("limit", "people")
    for mid, matter in matters.items():
        here = [r for r in grants.values() if r["active"] and r["matter"] == mid]
        votes = {r["person"]: r for r in assessed if r["matter"] == mid}
        deciders = {r["person"] for r in here if r["right"] == "decide"}
        voters = {r["person"] for r in here if r["right"] in ("recommend", "decide")}
        panel = panels.get(mid)
        members = set(panel["members"]) if signed(panel, auth) else set()
        present = {
            p
            for p, r in votes.items()
            if r["present"] and p in members and any(g["person"] == p for g in here)
        }
        yes = {p for p in present & voters if votes[p]["opinion"] == "yes"}
        required = set(panel["required"]) if members else set()
        missing = required - {seat for p in present for seat in people[p]["seats"]}
        veto = any(
            r["right"] == "veto" and votes.get(r["person"], {}).get("opinion") == "no"
            for r in here
        )
        if not deciders.intersection(members):
            issue("authority", mid)
        elif not deciders.intersection(routes, members):
            issue("path", mid)
        if any(v["conflict"] for v in votes.values()):
            issue("conflict", mid)
        if veto:
            issue("veto", mid)
        if not members or len(yes) < panel["minimum"] or missing:
            issue("quorum", mid)
        matter.update(
            panel=panel,
            missing=sorted(missing),
            present=sorted(present),
            yes=sorted(yes),
            veto=veto,
            deciders=sorted(deciders),
        )
    tasks = {}
    for s in data.get("steps", []):
        tasks[s["id"]] = {
            **s,
            "legacy": True,
            "state": states[s["id"]],
            "depends": [s["depends"]] if s["depends"] else [],
            "gate": "all",
            "basis": digest(s),
        }
    receipts = [
        {**r, "withdrawn": any(t["receipt"] == r["id"] for t in groups["retract"])}
        for r in groups["minutes"]
    ]
    # Do not infer which version a receipt proves from timestamps. It stays
    # pinned to one specific handover even if an old authority later returns.
    moves = {}
    connections = defaultdict(list)
    for event in log:
        if event["kind"] == "move":
            for change in event["items"]:
                moves[change["item"]] = (event, change["due"])
        elif event["kind"] == "reconnect":
            moves.pop(event["item"], None)
            connections[event["item"]].append(event)
    current = {}
    for receipt in receipts:
        changes = connections.get(receipt["item"])
        if changes and receipt.get("connection") != changes[-1]["id"]:
            receipt["historical"] = True
        else:
            # Superseded interpretations remain visible but never become
            # current again, even when the latest interpretation is revoked.
            if past := current.get(receipt["item"]):
                past["historical"] = True
            current[receipt["item"]] = receipt
    for task in groups["task"]:
        tid = task["id"]
        if changes := connections.get(tid):
            latest = changes[-1]
            task = {
                **task,
                **latest,
                "kind": "task",
                "id": tid,
                "connection": latest["id"],
                "changes": changes,
            }
        moved, due = moves.get(tid, (None, task["due"]))
        g = grants[task["authority"]]
        completed = {
            k: tasks[k]["basis"] for k in task["depends"] if tasks[k]["state"] == "done"
        }
        enough = not task["depends"] or (
            bool(completed)
            if task["gate"] == "any"
            else len(completed) == len(task["depends"])
        )
        receipt = current.get(tid)
        if receipt and receipt["withdrawn"]:
            receipt = None
        supported = bool(
            g["active"]
            and signed(task, auth)
            and (not moved or signed(moved, auth))
            and auth.pin(task["assignee"], task["role"]) == task["assignment"]
        )
        if not supported or not enough:
            state = "waiting"
        elif receipt and (
            not signed(receipt, auth)
            or any(completed.get(k) != v for k, v in receipt["parents"].items())
        ):
            state = "recheck"
        elif receipt:
            state = {"yes": "done", "no": "block", "unknown": "pending"}[
                receipt["opinion"]
            ]
        else:
            state = "late" if dt(due) <= at else "open"
        if state != "done":
            issue("action", tid)
        tasks[tid] = {
            **task,
            "due": due,
            "state": state,
            "supported": supported,
            "basis": digest([task, moved, receipt]),
            "parents": completed,
            "can_edit": who == task["assignee"] or "manager" in auth.roles,
        }
    trials = {(r["matter"], r["target"]): r for r in groups["trial"]}
    results = []
    for row in trials.values():
        gaps = (
            assessment(row)
            if signed(row, auth) and row["basis"] == digest(data.get("trial"))
            else ["review"]
        )
        results.append({**row, "gaps": gaps, "retest": bool(gaps)})
        if gaps:
            issue("retest", row["id"])
    if matters and not groups["task"]:
        issue("action", "tasks")
    if matters and data.get("trial") and not results:
        issue("retest", "trial")
    snapshot = {
        "people": digest([people, links, routes, cut]),
        "authority": digest(grants),
        "quorum": digest([matters, assessed]),
        "action": digest(
            [
                [
                    {k: v for k, v in task.items() if k != "can_edit"}
                    for task in tasks.values()
                ],
                receipts,
            ]
        ),
        "retest": digest(results),
    }
    for task in tasks.values():
        if task.get("legacy") or task["supported"]:
            continue
        task["can_reconnect"] = "manager" in auth.roles or (
            task["assignee"] == who
            and signed(task, auth)
            and auth.pin(who, task["role"]) == task["assignment"]
        )
    changes = (
        differences(data.get("forecast", {}).get("snapshot", {}), snapshot)
        if data.get("forecast")
        else []
    )
    handoffs = []
    for h in groups["transfer"]:
        if who not in (h["by"], h["recipient"]) and "manager" not in auth.roles:
            continue
        if (
            not signed(h, auth)
            or auth.pin(h["recipient"], h["role"]) != h["assignment"]
        ):
            continue
        ack = next(
            (
                r
                for r in reversed(groups["ack"])
                if r["transfer"] == h["id"] and signed(r, auth)
            ),
            None,
        )
        handoffs.append(
            {
                **h,
                "changes": differences(h["snapshot"], snapshot),
                "can_ack": who == h["recipient"],
                "confirmed": bool(ack and ack["snapshot"] == digest(snapshot)),
            }
        )
    users = [
        {
            "id": uid,
            "name": auth.users[uid]["name"],
            "roles": sorted(jobs & {"sales", "sa", "manager"}),
            "self": uid == who,
        }
        for uid, jobs in auth.jobs.items()
        if not jobs.isdisjoint({"sales", "sa", "manager"})
    ]
    due = min(
        (task["due"] for task in tasks.values() if task["state"] != "done"),
        default=None,
        key=dt,
    )
    ordered_issues = sorted(
        blockers,
        key=lambda b: (
            0 if "sa" in auth.roles and b["reason"] in ("retest", "action") else 1
        ),
    )
    return {
        "people": list(people.values()),
        "links": links,
        "routes": routes,
        "limited": cut,
        "matters": list(matters.values()),
        "grants": list(grants.values()),
        "opinions": assessed,
        "tasks": list(tasks.values()),
        "receipts": receipts,
        "trials": results,
        "blockers": blockers,
        "changes": changes,
        "snapshot": snapshot,
        "fingerprint": digest(snapshot),
        "handoffs": handoffs,
        "priorities": ordered_issues[:3],
        "next_due": due,
        "users": users,
    }


def update(data, auth, at, states, base, signal, change):
    who = base["by"]
    view = project(data, auth, at, states, who)
    entries = data.setdefault("decisions", [])
    verify(len(entries) < 800, "limit")
    text = next(s["text"] for s in signal["spans"] if str(s["id"]) == base["span_id"])
    row = {
        **base,
        **change.model_dump(mode="json"),
        "id": str(uuid4()),
        "source_revision": signal["revision_id"],
        "reference": digest([data["binding"], base["span_id"], text]),
    }
    people = {r["id"]: r for r in view["people"] if r["active"]}
    matters = {r["id"]: r for r in view["matters"] if r["active"]}
    authorities = {r["id"]: r for r in view["grants"] if r["active"]}
    tasks = {r["id"]: r for r in view["tasks"]}
    if "person" in row:
        verify(row["person"] in people, "person")
    if "matter" in row:
        verify(row["matter"] in matters, "scope")

    def mark_role(*roles):
        role = next((job for job in roles if job in auth.roles), None)
        verify(role, "role", 403)
        row.update(job=role, pin=auth.pin(who, role))

    def owned(task):
        if task["assignee"] != who:
            mark_role("manager")
        elif "manager" != row["job"]:
            mark_role(task["role"])

    def assign(user):
        pin = auth.pin(str(user), change.role)
        verify(pin, "owner", 403)
        row.update(assignment=pin)

    if isinstance(change, Person):
        verify(change.seats and unique(change.seats) and len(people) < 80, "person")
    elif isinstance(change, Relation):
        endpoints = {change.origin, change.target}
        verify(len(endpoints) == 2 and change.until > at, "relation")
        if change.relation == "introduces":
            verify(endpoints <= people.keys(), "person")
        else:
            orgs = {r["org"] for r in people.values()} | {
                m["org"] for m in matters.values()
            }
            verify(endpoints <= orgs, "relation")
        same = [
            r for r in view["links"] if r["active"] and r["relation"] == change.relation
        ]
        verify(
            not any(
                r["origin"] == change.origin and r["target"] == change.target
                for r in same
            ),
            "relation",
        )
        if change.relation == "parent":
            parents = defaultdict(list)
            for relation in [*same, row]:
                parents[relation["target"]].append(relation["origin"])
            ordered(parents)
    elif isinstance(change, Matter):
        verify(
            not any(
                all(m[k] == row[k] for k in ("org", "lot", "topic"))
                for m in matters.values()
            ),
            "scope",
        )
    elif isinstance(change, Grant):
        verify(change.until > at, "expiry")
        row.update(starts=base["at"])
    elif isinstance(change, Delegate):
        parent = authorities.get(change.authority)
        verify(parent and parent["transferable"], "authority")
        prior = parent.get("chain", []) + [parent["person"]]
        verify(change.person not in prior and len(prior) <= 6, "cycle")
        verify(
            dt(parent["starts"]) <= change.starts < change.until <= dt(parent["until"])
            and change.until > at,
            "expiry",
        )
        verify(
            not any(
                r.get("authority") == change.authority
                and change.starts < dt(r["until"])
                and dt(r["starts"]) < change.until
                for r in view["grants"]
            ),
            "authority",
        )
        row.update(matter=parent["matter"], right=parent["right"], chain=prior)
    elif isinstance(change, Panel):
        verify(change.clause in text, "evidence")
        verify(
            unique(change.members)
            and unique(change.required)
            and set(change.members) <= people.keys()
            and change.minimum <= len(change.members),
            "quorum",
        )
    elif isinstance(change, Resolve):
        mark_role("manager")
        conflict = next(
            (
                r
                for r in view["opinions"]
                if r["matter"] == change.matter
                and r["person"] == change.person
                and r["conflict"]
            ),
            None,
        )
        verify(conflict, "conflict")
        live = [r for r in conflict["observations"] if signed(r, auth)]
        verify(all(r["by"] != who for r in live), "separation", 403)
        verify(
            any(r["id"] == change.selected and r["opinion"] != "unknown" for r in live),
            "conflict",
        )
        row.update(basis=digest(live))
    elif isinstance(change, Task):
        assign(change.assignee)
        grant = authorities.get(change.authority)
        verify(grant and grant["right"] in ("recommend", "decide"), "authority")
        verify(at < change.due < dt(grant["until"]), "due")
        verify(
            len(tasks) < 120
            and unique(change.depends)
            and set(change.depends) <= tasks.keys(),
            "dependency",
        )
        verify(all(dt(tasks[k]["due"]) < change.due for k in change.depends), "due")
        row.update(
            matter=grant["matter"],
            person=grant["person"],
            due=change.due.astimezone(UTC).isoformat(),
        )
    elif isinstance(change, Reconnect):
        task = tasks.get(change.item)
        verify(task and not task.get("legacy") and not task["supported"], "dependency")
        verify(task["can_reconnect"], "owner", 403)
        if task["assignee"] != str(change.assignee) or task["role"] != change.role:
            mark_role("manager")
        else:
            owned(task)
        assign(change.assignee)
        previous = next(g for g in view["grants"] if g["id"] == task["authority"])
        grant = authorities.get(change.authority)
        verify(grant and grant["matter"] == task["matter"], "scope")
        verify(
            grant["right"] == previous["right"]
            and dt(task["due"]) < dt(grant["until"]),
            "authority",
        )
        # Keep the original date, including lateness, and all dependency edges.
        # Re-planning is a different explicit operation, still run against the DAG.
        row.update(
            person=grant["person"],
            matter=grant["matter"],
            due=task["due"],
            previous_person=task["person"],
            previous_authority=task["authority"],
            previous_assignee=task["assignee"],
            previous_role=task["role"],
            previous_source=task.get("span_id"),
            previous_note=task.get("note"),
        )
    elif isinstance(change, Move):
        dates = {k: dt(t["due"]) for k, t in tasks.items()}
        verify(unique([i.item for i in change.items]), "dependency")
        for item in change.items:
            task = tasks.get(item.item)
            verify(task and not task.get("legacy") and task["supported"], "authority")
            owned(task)
            verify(
                not any(
                    r["item"] == item.item
                    and not r["withdrawn"]
                    and not r.get("historical")
                    for r in view["receipts"]
                ),
                "receipt",
                409,
            )
            verify(
                item.due != dates[item.item]
                and at < item.due < dt(authorities[task["authority"]]["until"]),
                "due",
            )
            dates[item.item] = item.due
        verify(
            all(
                dates[parent] < dates[tid]
                for tid, task in tasks.items()
                for parent in task["depends"]
            ),
            "due",
        )
    elif isinstance(change, Minutes):
        verify(len(entries) + len(change.items) <= 800, "limit")
        offsets = [locate_quote(text, item) for item in change.items]
        verify(
            unique([i.item for i in change.items])
            and unique(
                [(pos, i.quote) for pos, i in zip(offsets, change.items, strict=True)]
            ),
            "receipt",
        )
        for offset, item in zip(offsets, change.items, strict=True):
            task = tasks.get(item.item)
            verify(
                task
                and not task.get("legacy")
                and task["state"] not in ("waiting", "done"),
                "dependency",
            )
            verify(
                item.person == task["person"] and item.matter == task["matter"], "scope"
            )
            owned(task)
            parents = task["parents"]
            if task["gate"] == "any" and parents:
                k = next(iter(parents))
                parents = {k: parents[k]}
            entries.append(
                {
                    **{k: v for k, v in row.items() if k != "items"},
                    **item.model_dump(),
                    "batch": row["id"],
                    "id": str(uuid4()),
                    "parents": parents,
                    "offset": offset,
                    "authority": task["authority"],
                    **(
                        {"connection": task["connection"]}
                        if task.get("connection")
                        else {}
                    ),
                }
            )
        return
    elif isinstance(change, Retract):
        receipt = next(
            (
                r
                for r in view["receipts"]
                if r["id"] == change.receipt
                and not r["withdrawn"]
                and not r.get("historical")
            ),
            None,
        )
        verify(receipt, "receipt")
        if receipt["by"] != who:
            mark_role("manager")
    elif isinstance(change, Trial):
        mark_role("sa", "manager")
        verify(unique([metric.label for metric in change.metrics]), "metric")
        prior = next(
            (
                r
                for r in view["trials"]
                if r["matter"] == change.matter and r["target"] == change.target
            ),
            None,
        )
        verify((prior["id"] if prior else None) == change.follows, "metric")
        if prior:
            verify(
                prior["required"] == row["required"]
                and [
                    {
                        k: m[k]
                        for k in (
                            "label",
                            "unit",
                            "threshold",
                            "direction",
                            "tolerance",
                        )
                    }
                    for m in prior["metrics"]
                ]
                == [
                    {
                        k: m[k]
                        for k in (
                            "label",
                            "unit",
                            "threshold",
                            "direction",
                            "tolerance",
                        )
                    }
                    for m in row["metrics"]
                ],
                "metric",
            )
        row.update(basis=digest(data.get("trial")))
    elif isinstance(change, Transfer):
        verify(str(change.recipient) != who, "separation", 403)
        assign(change.recipient)
        row.update(snapshot=view["snapshot"])
    elif isinstance(change, Accept):
        verify(change.snapshot == view["fingerprint"], "version", 409)
        handoff = next(
            (
                h
                for h in view["handoffs"]
                if h["id"] == change.transfer and h["can_ack"] and not h["confirmed"]
            ),
            None,
        )
        verify(handoff, "owner", 403)
        mark_role(handoff["role"])
    entries.append(row)
