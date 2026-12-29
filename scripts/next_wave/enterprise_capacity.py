"""Accountable capacity, renewal and cost decisions inside one enterprise project.

The boundary authenticates the actor and commits the updated dictionary by revision.
No employee calendar, customer contact or accounting system is written here.
"""

from copy import deepcopy
from datetime import timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import enterprise_value
from capacity import Snapshot, review, sample
from capacity_schedule import Booking, Code, Person, Request, Row, Stage, minute
from capacity_value import (
    Change,
    Evidence,
    Expense,
    Money,
    Role,
    Study,
    StudyRow,
    matched,
)
from forecast_io import day, ensure, instant
from guarded import digest
from pydantic import Field


class Calendar(Row):
    people: list[Person] = Field(min_length=1, max_length=30)
    bookings: list[Booking] = Field(max_length=200)
    requests: list[Request] = Field(max_length=60)
    stages: list[Stage] = Field(max_length=100)


class Rates(Row):
    hourly_low_minor: Money
    hourly_high_minor: Money
    missing_upper_seconds: int = Field(gt=0, le=604800)


class Opening(Row):
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    zone: str = Field(min_length=1, max_length=64)
    original_minor: Money
    expires: str = Field(max_length=10)
    day_minutes: int = Field(ge=60, le=1440)
    calendar: Calendar
    rates: Rates


class PairSide(Row):
    id: Code
    scale: Code
    job: Code
    seniority: Code
    work: Code
    tooling_minor: Money


class Pair(Row):
    pair: Code
    native: PairSide
    local: PairSide


class Observe(Row):
    id: Code
    seconds: int = Field(ge=0, le=604800)


class Assignment(Row):
    role: Role
    owner: Code


class Reference(Row):
    id: Code


class Attestation(Reference):
    receipt: Code
    outcome: Literal["signed", "declined"]


class Completion(Row):
    role: Role
    receipt: Code


def _clock(ctx):
    now = instant(ctx["now"])
    return now.replace(second=0, microsecond=0)


def _one(items, key, value):
    for row in items:
        if row[key] == value:
            return row
    raise ValueError("unknown_item")


def _only(values, *fields):
    ensure(set(values) == set(fields))


def _demo(ctx):
    """Rebase the offline fixture onto this authenticated team and server clock."""
    now = _clock(ctx)
    base = sample()
    first = ctx["actor"]
    second = next((x for x in ctx["editors"] if x != first), first)
    start = now + timedelta(hours=1)

    def at(offset):
        return (start + timedelta(minutes=offset)).isoformat()

    current = ctx["project"]
    plan = {
        "people": [
            {
                "id": key,
                "skills": ["ai", "ocr"] if key == first else ["ai"],
                "shifts": [{"start": at(0), "end": at(600)}],
            }
            for key in dict.fromkeys([first, second])
        ],
        "bookings": [
            {
                "id": "brief",
                "person": second,
                "share": 70,
                "start": at(0),
                "end": at(180),
                "project": current,
            },
            {
                "id": "busy",
                "person": second,
                "share": 40,
                "start": at(150),
                "end": at(240),
                "project": "busy-1",
            },
        ],
        "requests": [
            dict(
                base["requests"][0],
                project=current,
                earliest=at(0),
                respond_by=now.isoformat(),
                due=at(360),
                escalation_owner=second,
            )
        ],
        "stages": [
            dict(
                row,
                project=current,
                earliest=at(0),
                due=at(420),
                baseline=second,
                proposed=first if i == 0 else second,
            )
            for i, row in enumerate(base["stages"])
        ],
    }
    p = base["projects"][0]
    p.update(
        id=current,
        expires=(now.date() + timedelta(days=65)).isoformat(),
        owners={"service": first, "delivery": second, "commercial": first},
    )
    for i, line in enumerate(p["expenses"]):
        line["incurred"] = (
            now.date() - timedelta(days=30 if i == 0 else 1)
        ).isoformat()
        if "person" in line:
            line["person"] = first
    # Only the authorised fixtures survive import. No unverified body or text.
    p["evidence"] = [
        dict(e, observed_at=at(-90)) for e in p["evidence"] if e["authorized"]
    ]
    return {
        "kind": "synthetic",
        "calendar": plan,
        "job": p,
        "study": base["study"],
        "zone": "UTC",
        "currency": "CNY",
        "day_minutes": 480,
    }


def _open(ctx, fields):
    x = Opening.model_validate(fields)
    ensure(day(x.expires).year >= 2000)
    return {
        "kind": "anonymized",
        "calendar": x.calendar.model_dump(),
        "job": {
            "id": ctx["project"],
            "original_minor": x.original_minor,
            "expires": x.expires,
            "expenses": [],
            "changes": [],
            "evidence": [],
            "owners": {},
        },
        "study": dict(x.rates.model_dump(), rows=[]),
        "zone": x.zone,
        "currency": x.currency,
        "day_minutes": x.day_minutes,
    }


def _calendar(ctx, raw):
    plan = Calendar.model_validate(raw)
    team = set(ctx["editors"])
    ensure(all(person.id in team for person in plan.people))
    ensure(all(x.project == ctx["project"] for x in plan.stages + plan.requests))
    ensure(all(x.escalation_owner in team for x in plan.requests))
    # Busy aliases are opaque slot references, never a cross-project read.
    for booking in plan.bookings:
        ensure(
            booking.project == ctx["project"]
            or (booking.project.startswith("busy-") and booking.project[5:].isdigit())
        )
    return plan


def _stamp(ctx, actor):
    """A renewed membership is a different authorization, even for the same user."""
    ticket = ctx.get("_tickets", {}).get(actor)
    if actor not in ctx["editors"] or not isinstance(ticket, str) or not ticket:
        return None
    return digest([ctx["space"], ctx["project"], ctx.get("region"), actor, ticket])


def _pin(ctx, actor):
    stamp = _stamp(ctx, actor)
    ensure(stamp)
    return stamp


def _live(ctx, actor, pin):
    return bool(pin and pin == _stamp(ctx, actor))


def _expired(ctx, s):
    return instant(ctx["now"]).astimezone(ZoneInfo(s["zone"])).date() > day(
        s["job"]["expires"]
    )


def _refresh(ctx, s):
    job = s["job"]
    team = set(ctx["editors"])
    # Re-evaluate provenance before every actionable decision. Unavailable grants
    # must be explicitly re-submitted, never restored by re-adding the account.
    for item in job["evidence"][:]:
        att = s["sources"].get(item["id"])
        if not att:
            # Only the canned synthetic fixtures have no submitting account.
            if s["kind"] != "synthetic":
                _forget(s, item)
            continue
        if (
            not _live(ctx, att["by"], att.get("_author"))
            or (
                item["verified"]
                and not _live(ctx, att.get("reviewer"), att.get("_reviewer"))
            )
            or (
                "valid_until" in att
                and instant(ctx["now"]) >= instant(att["valid_until"])
            )
        ):
            _forget(s, item)
    assignments = s.setdefault("_assignments", {})
    for role, who in list(job["owners"].items()):
        if not _live(ctx, who, assignments.get(role)):
            del job["owners"][role]
            assignments.pop(role, None)
    for role, row in list(s["done"].items()):
        if (
            _expired(ctx, s)
            or job["owners"].get(role) != row["by"]
            or not _live(ctx, row["by"], row.get("_author"))
        ):
            del s["done"][role]
    plan = Calendar.model_validate(s["calendar"])
    # A former employee can retain historical bookings but cannot receive work.
    active = {p.id for p in plan.people if p.id in team}
    for person in plan.people:
        if person.id not in active:
            person.skills = ["retired"]
    jobs = [*plan.requests, *plan.stages]
    if any(t.skill == "retired" for t in jobs) or any(
        "retired" in p.skills for p in plan.people if p.id in team
    ):
        raise ValueError("reserved_skill")
    local = Snapshot(
        schema_version="capacity/1",
        kind=s["kind"],
        as_of=_clock(ctx).isoformat(),
        organization=ctx["space"],
        zone=s["zone"],
        currency=s["currency"],
        day_minutes=s["day_minutes"],
        projects=[job],
        study=s["study"],
        **plan.model_dump(),
    )
    # The scheduling engine requires a known project for every occupied slot.
    busy = {b.project for b in plan.bookings if b.project != ctx["project"]}
    for alias in sorted(busy):
        local.projects.append(
            local.projects[0].model_copy(
                update={
                    "id": alias,
                    "original_minor": 0,
                    "owners": {},
                    "expenses": [],
                    "changes": [],
                    "evidence": [],
                }
            )
        )
    result = review(local)
    del result["projects"][1:]
    result.pop("write_allowed")
    # Retain the first overdue time while a request remains open.
    pending = {item["request"] for item in result["support"]}
    s["alerts"] = {k: v for k, v in s["alerts"].items() if k in pending}
    for item in result["support"]:
        target = item["escalate_to"]
        if target or item["request"] in s["alerts"]:
            target = _one(s["calendar"]["requests"], "id", item["request"])[
                "escalation_owner"
            ]
            alert = s["alerts"].setdefault(item["request"], {"since": ctx["now"]})
            alert["owner"] = target if target in team else None
            item["escalate_to"] = alert["owner"]
    visible = {g["basis"] for g in result["projects"][0]["expansion_candidates"]}
    s["nominations"] = {
        k: v
        for k, v in s["nominations"].items()
        if k in visible and _live(ctx, v["by"], v.get("_author"))
    }
    # Restrict monetary aggregates to integers a browser can represent exactly.
    _safe_numbers(result)
    s["report"] = result


def _safe_numbers(value):
    if type(value) is int:
        ensure(abs(value) < 2**53)
    elif isinstance(value, list):
        for x in value:
            _safe_numbers(x)
    elif isinstance(value, dict):
        for x in value.values():
            _safe_numbers(x)


def _forget(s, item):
    s["job"]["evidence"].remove(item)
    s["sources"].pop(item["id"], None)
    s["withdrawn"].append(item["id"])
    s["done"].clear()


def _act(ctx, s, action, fields):
    actor = ctx["actor"]
    job = s["job"]
    plan = s["calendar"]
    admin = actor in ctx["admins"]
    if action == "refresh":
        _only(fields)
    elif action in ("request", "busy", "stage"):
        # Record a single operation without exposing other projects’ calendars.
        if action == "request":
            ensure("project" not in fields)
            item = Request.model_validate({**fields, "project": ctx["project"]})
            ensure(item.id not in s["accepted"])
            plan["requests"].append(item.model_dump())
        elif action == "busy":
            ensure("person" not in fields)
            item = Booking.model_validate({**fields, "person": actor})
            ensure(item.id not in s["accepted"])
            plan["bookings"].append(item.model_dump())
        else:
            ensure("project" not in fields and (admin or actor == s["planner"]))
            item = Stage.model_validate({**fields, "project": ctx["project"]})
            ensure(item.id not in s["accepted"])
            plan["stages"].append(item.model_dump())
        _calendar(ctx, plan)
    elif action == "calendar":
        _only(fields, "calendar")
        ensure(admin or actor == s["planner"])
        # Past reservations remain in the approval trail. Only future or
        # in-progress accepted time must be carried across to the new calendar.
        updated = _calendar(ctx, fields["calendar"]).model_dump()
        for key, accepted in s["accepted"].items():
            slot = accepted["slot"]
            if minute(slot["end"]) > _clock(ctx):
                ensure(slot in updated["bookings"])
            ensure(
                not any(row["id"] == key and row != slot for row in updated["bookings"])
            )
        ensure(
            not any(
                r["id"] in s["accepted"]
                for r in updated["requests"] + updated["stages"]
            )
        )
        s["calendar"] = updated
    elif action == "accept":
        _only(fields, "slot")
        slot = Booking.model_validate(fields["slot"])
        proposal = _one(s["report"]["support"], "request", slot.id)
        ensure(slot.person == actor and proposal["proposal"] == slot.model_dump())
        request = _one(plan["requests"], "id", slot.id)
        plan["requests"].remove(request)
        plan["bookings"].append(slot.model_dump())
        s["accepted"][slot.id] = {
            "at": ctx["now"],
            "by": actor,
            "alert": s["alerts"].pop(slot.id, None),
            "request": request,
            "slot": slot.model_dump(),
        }
    elif action == "release":
        key = Reference.model_validate(fields).id
        past = s["accepted"][key]
        ensure(admin or actor in (past["by"], s["planner"]))
        previous = _one(plan["bookings"], "id", key)
        ensure(minute(previous["start"]) > _clock(ctx))
        plan["bookings"].remove(previous)
        plan["requests"].append(past["request"])
        if past["alert"]:
            s["alerts"][key] = past["alert"]
        s["released"].append(
            {
                "by": actor,
                "at": ctx["now"],
                "slot": previous,
                "accepted": s["accepted"].pop(key),
            }
        )
    elif action == "expense":
        _only(fields, "line")
        line = Expense.model_validate(fields["line"])
        if line.category == "labour":
            ensure(line.person == actor)
        job["expenses"].append(line.model_dump(exclude_none=True))
        s["cost_authors"][line.id] = {"by": actor, "at": ctx["now"]}
    elif action == "propose":
        _only(fields, "change")
        item = Change.model_validate(fields["change"])
        ensure(item.status == "pending")
        job["changes"].append(item.model_dump())
        s["changes"][item.id] = {"by": actor, "at": ctx["now"]}
    elif action == "attest":
        att = Attestation.model_validate(fields)
        line = _one(job["changes"], "id", att.id)
        author = s["changes"][att.id]
        ensure(line["status"] == "pending" and actor != author["by"])
        ensure(all(att.receipt != v.get("receipt") for v in s["changes"].values()))
        author.update(reviewer=actor, receipt=att.receipt, reviewed=ctx["now"])
        line["status"] = att.outcome
    elif action == "signal":
        _only(fields, "signal")
        raw = fields["signal"]
        ensure(type(raw) is dict)
        signal = Evidence.model_validate(
            {k: v for k, v in raw.items() if k != "valid_until"}
        )
        ensure(signal.authorized and not signal.verified)
        ensure(minute(signal.observed_at) <= _clock(ctx))
        ensure(
            signal.id not in s["withdrawn"]
            and all(e["id"] != signal.id for e in job["evidence"])
        )
        ensure(signal.gap is None or signal.kind == "feedback")
        source = {"by": actor, "at": ctx["now"], "_author": _pin(ctx, actor)}
        if "valid_until" in raw:
            ensure(instant(raw["valid_until"]) > instant(ctx["now"]))
            source["valid_until"] = raw["valid_until"]
        s["sources"][signal.id] = source
        job["evidence"].append(signal.model_dump(exclude_none=True))
    elif action in ("verify", "withdraw", "nominate"):
        key = Reference.model_validate(fields).id
        row = _one(job["evidence"], "id", key)
        source = s["sources"].get(key)
        if action == "verify":
            ensure(source and source["by"] != actor and not row["verified"])
            row["verified"] = True
            source.update(
                reviewer=actor, reviewed=ctx["now"], _reviewer=_pin(ctx, actor)
            )
            s["done"].clear()
        elif action == "withdraw":
            ensure(
                admin
                or source
                and actor in (source["by"], source.get("reviewer"))
                or not source
                and s["kind"] == "synthetic"
            )
            _forget(s, row)
        else:
            _one(s["report"]["projects"][0]["expansion_candidates"], "basis", key)
            ensure(key not in s["nominations"])
            s["nominations"][key] = {
                "by": actor,
                "at": ctx["now"],
                "_author": _pin(ctx, actor),
            }
    elif action == "assign":
        ensure(admin or actor == s["planner"])
        assignment = Assignment.model_validate(fields)
        ensure(assignment.owner in ctx["editors"])
        ensure(job["owners"].get(assignment.role) != assignment.owner)
        job["owners"][assignment.role] = assignment.owner
        s["_assignments"][assignment.role] = _pin(ctx, assignment.owner)
        s["done"].pop(assignment.role, None)
    elif action == "complete":
        sign = Completion.model_validate(fields)
        ensure(job["owners"].get(sign.role) == actor and sign.role not in s["done"])
        ensure(not _expired(ctx, s))
        s["done"][sign.role] = {
            "receipt": sign.receipt,
            "by": actor,
            "at": ctx["now"],
            "_author": _pin(ctx, actor),
        }
    elif action == "register":
        pair = Pair.model_validate(fields)
        rows = s["study"]["rows"]
        ensure(not any(r["pair"] == pair.pair for r in rows))
        for arm in ("native", "local"):
            row = getattr(pair, arm)
            rows.append(
                StudyRow(
                    **row.model_dump(), pair=pair.pair, arm=arm, seconds=None
                ).model_dump()
            )
        s["registry"][pair.pair] = {"by": actor, "at": ctx["now"]}
    elif action == "observe":
        measured = Observe.model_validate(fields)
        row = _one(s["study"]["rows"], "id", measured.id)
        ensure(row["seconds"] is None and row["pair"] in s["registry"])
        row["seconds"] = measured.seconds
        s["measurements"][row["id"]] = {"by": actor, "at": ctx["now"]}
    else:
        raise ValueError("unknown_action")


def _scoped(ctx, state):
    ensure(ctx["actor"] in ctx["editors"])
    if state:
        ensure(state["space"] == ctx["space"] and state["job"]["id"] == ctx["project"])


def visible(ctx, state):
    """Serve a current view without writing during a GET or maintenance."""
    _scoped(ctx, state)
    rendered = deepcopy(state)
    if rendered:
        _refresh(ctx, rendered)
        rendered.pop("_assignments", None)
        for field in ("sources", "done", "nominations"):
            for row in rendered[field].values():
                row.pop("_author", None)
                row.pop("_reviewer", None)
        enterprise_value.project(ctx, rendered)
    return rendered


def run(ctx, state, cmd):
    _scoped(ctx, state)
    ensure(isinstance(cmd, dict))
    action = cmd.get("action")
    data = {k: v for k, v in cmd.items() if k != "action"}
    try:
        if not state:
            if action == "demo":
                _only(data)
                opened = _demo(ctx)
            elif action == "open":
                opened = _open(ctx, data)
            else:
                raise ValueError("uninitialized")
            _calendar(ctx, opened["calendar"])
            s = dict(
                space=ctx["space"],
                planner=ctx["actor"],
                **opened,
                done={},
                accepted={},
                released=[],
                withdrawn=[],
                sources={},
                nominations={},
                registry={},
                measurements={},
                alerts={},
                cost_authors={},
                changes={},
            )
            s["_assignments"] = {
                role: _pin(ctx, owner) for role, owner in s["job"]["owners"].items()
            }
            for item in s["job"]["changes"]:
                s["changes"][item["id"]] = {
                    "by": ctx["actor"],
                    "at": ctx["now"],
                    "synthetic": True,
                }
        else:
            s = deepcopy(state)
            if action in ("replay_radar", "compare_period", "attest_period"):
                return enterprise_value.run(ctx, state, cmd)
            if action == "sensitivity":
                rates = Rates.model_validate(data)
                result = matched(Study(**rates.model_dump(), rows=s["study"]["rows"]))
                _safe_numbers(result)
                return result
            if action in ("accept", "nominate", "verify", "complete", "assign"):
                _refresh(ctx, s)
            _act(ctx, s, action, data)
        _refresh(ctx, s)
        if action in ("open", "demo"):
            s["calendar"] = Calendar.model_validate(s["calendar"]).model_dump()
        state.update(s)
        return {
            "action": action,
            "as_of": s["report"]["as_of"],
            "alerts": len(s["alerts"]),
            "conflicts": len(s["report"]["conflicts"]),
        }
    except (KeyError, TypeError, OverflowError, OSError) as error:
        raise ValueError("invalid_input") from error


def _next(stem, taken):
    j = 1
    while f"{stem}-{j}" in taken:
        j += 1
    return f"{stem}-{j}"


def examples(ctx, state):
    actor = ctx["actor"]
    if not state:
        demo = _demo(ctx)
        plan = demo["calendar"]
        return [
            {"label": "载入合成排期与经营样例", "cmd": {"action": "demo"}},
            {
                "label": "建立项目计划",
                "cmd": {
                    "action": "open",
                    "currency": "CNY",
                    "zone": "UTC",
                    "original_minor": 0,
                    "expires": demo["job"]["expires"],
                    "day_minutes": 480,
                    "calendar": {
                        "people": plan["people"],
                        "bookings": [],
                        "requests": [],
                        "stages": [],
                    },
                    "rates": {
                        "hourly_low_minor": 8000,
                        "hourly_high_minor": 16000,
                        "missing_upper_seconds": 5400,
                    },
                },
            },
        ]
    commands = []

    def add(label, action, **fields):
        commands.append({"label": label, "cmd": {"action": action, **deepcopy(fields)}})

    job = state["job"]
    now = _clock(ctx)
    today = now.astimezone(ZoneInfo(state["zone"])).date().isoformat()
    add(
        "试算工时收益区间",
        "sensitivity",
        hourly_low_minor=5000,
        hourly_high_minor=18000,
        missing_upper_seconds=7200,
    )
    add("重新核验排期与授权", "refresh")
    add(
        "复算历史公告成本",
        "replay_radar",
        rates={"seconds": 90, "hourly_fen": 12000, "capture_fen": 20},
    )
    period = state.get("value_observation")
    add(
        "登记同期对照",
        "compare_period",
        window=period["window"] if period else enterprise_value.sample(),
    )
    if period and period.get("can_attest"):
        add("复核同期凭据", "attest_period", stamp=period["stamp"], receipt="")
    plan = state["calendar"]
    taken = {
        r["id"] for section in ("bookings", "requests", "stages") for r in plan[section]
    } | set(state["accepted"])
    opening = now + timedelta(minutes=30)
    workers = [p for p in plan["people"] if p["id"] in ctx["editors"]]
    if workers and len(workers) == len(plan["people"]):
        sample_work = {
            "skill": workers[0]["skills"][0],
            "minutes": 60,
            "share": 100,
            "earliest": opening.isoformat(),
            "due": (opening + timedelta(hours=8)).isoformat(),
        }
        add(
            "发起售前支援",
            "request",
            id=_next("req", taken),
            **sample_work,
            respond_by=opening.isoformat(),
            escalation_owner=workers[-1]["id"],
        )
        if any(w["id"] == actor for w in workers):
            add(
                "补录本人忙时",
                "busy",
                id=_next("slot", taken),
                project="busy-1",
                start=opening.isoformat(),
                end=(opening + timedelta(minutes=60)).isoformat(),
                share=50,
            )
        if actor in ctx["admins"] or actor == state["planner"]:
            add(
                "推演交付里程碑",
                "stage",
                id=_next("stage", taken),
                **sample_work,
                baseline=workers[0]["id"],
                proposed=workers[-1]["id"],
                after=[],
            )
    for row in state["report"]["support"]:
        if row["proposal"] and row["proposal"]["person"] == actor:
            add("接单 · " + row["request"], "accept", slot=row["proposal"])
    for key, past in state["accepted"].items():
        if (
            actor in ctx["admins"] or actor in (past["by"], state["planner"])
        ) and minute(past["slot"]["start"]) > now:
            add("释放未开始的支援预约", "release", id=key)
            break
    if actor in ctx["admins"] or actor == state["planner"]:
        add("调整排期", "calendar", calendar=state["calendar"])
        for role in ("service", "delivery", "commercial"):
            alternative = next(
                (x for x in ctx["editors"] if x != job["owners"].get(role)), None
            )
            if alternative:
                add("分配续费任务", "assign", owner=alternative, role=role)
                break
    for role in ("service", "delivery", "commercial"):
        if (
            job["owners"].get(role) == actor
            and role not in state["done"]
            and not _expired(ctx, state)
        ):
            add("登记续费任务完成", "complete", role=role, receipt="review-" + role)
            break
    taken = {t["id"] for t in job["expenses"]}
    for kind, line in [
        (
            "人力",
            {
                "category": "labour",
                "minutes": 60,
                "day_rate_minor": 80000,
                "person": actor,
            },
        ),
        ("差旅", {"category": "travel", "fixed_minor": 3200}),
        ("外包", {"category": "outsourcing", "fixed_minor": 10000}),
    ]:
        add(
            "登记" + kind + "成本",
            "expense",
            line=dict(id=_next(line["category"], taken), incurred=today, **line),
        )
    add(
        "提出变更测算",
        "propose",
        change={
            "id": _next("chg", state["changes"]),
            "status": "pending",
            "cost_delta_minor": 3500,
            "revenue_delta_minor": 10000,
        },
    )
    for change in job["changes"]:
        meta = state["changes"][change["id"]]
        if change["status"] == "pending" and actor != meta["by"]:
            add(
                "根据外部凭据复核变更",
                "attest",
                id=change["id"],
                outcome="signed",
                receipt=_next(
                    "receipt", {v.get("receipt") for v in state["changes"].values()}
                ),
            )
            break
    key = _next("ref", {x["id"] for x in job["evidence"]} | set(state["withdrawn"]))
    for label, fields in [
        ("交付验收", {"kind": "acceptance", "outcome": "positive"}),
        ("服务故障", {"kind": "incident", "outcome": "open"}),
        ("客户缺口", {"kind": "feedback", "outcome": "open", "gap": "reporting"}),
    ]:
        add(
            "提交" + label + "依据",
            "signal",
            signal=dict(
                id=key,
                observed_at=now.isoformat(),
                authorized=True,
                verified=False,
                **fields,
            ),
        )
    for key, meta in state["sources"].items():
        if (
            meta["by"] != actor
            and "reviewer" not in meta
            and meta["by"] in ctx["editors"]
        ):
            add("复核依据", "verify", id=key)
            break
    for row in state["report"]["projects"][0]["expansion_candidates"]:
        if row["basis"] not in state["nominations"]:
            add("列入增购复核", "nominate", id=row["basis"])
            break
    for item in reversed(job["evidence"]):
        meta = state["sources"].get(item["id"])
        if (
            actor in ctx["admins"]
            or not meta
            or actor in (meta["by"], meta.get("reviewer"))
        ):
            add("撤回依据并复核关联事项", "withdraw", id=item["id"])
            break
    taken = {x["id"] for x in state["study"]["rows"]}
    pair = _next("pair", {r["pair"] for r in state["study"]["rows"]})
    unit = {"job": "presales", "work": "proof", "scale": "small", "seniority": "new"}
    add(
        "预登记试点与对照",
        "register",
        pair=pair,
        native=dict(unit, id=_next("native", taken), tooling_minor=0),
        local=dict(unit, id=_next("local", taken), tooling_minor=100),
    )
    for row in state["study"]["rows"]:
        if row["seconds"] is None and row["pair"] in state["registry"]:
            add("登记实测时长", "observe", id=row["id"], seconds=3600)
            break
    return commands
