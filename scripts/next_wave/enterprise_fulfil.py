"""Versioned internal handover and service cases. No document is issued or sent."""

import re
from copy import deepcopy
from datetime import timedelta

from enterprise_fulfil_clock import (
    PLANS,
    advance,
    checked_calendar,
    deadlines,
    elapsed,
    wait_end,
)
from forecast_io import day, ensure, instant
from guarded import digest

ROLES = {"owner": "商务", "delivery": "交付", "service": "服务"}
LESSONS = {
    "verify": "现场修复后由另一人复验。客户确认记录齐全后才结单。",
    "return": "交接时先按承诺核对材料。退件只要求原责任人补交所缺范围。",
    "pause": "客户补件等待须有请求记录和上限。暂停只扣除实际服务时段。",
    "rework": "验收异议按原承诺单独返修。复验应能回溯上次未通过的依据。",
    "shift": "换班前复述影响、承诺和下次更新时间。未接班前仍由原班次负责。",
    "reopen": "同案复发重新计时，保留原服务单及历次客户确认。",
    "breach": "逾期仍需保留首次超时和升级记录，不能通过暂停抹去已发生的超时。",
}
# Validate before processing. No command accepts identity, elapsed time or status.
FIELDS = {
    "open": "title commitments",
    "take": "stamp",
    "assign": "delivery service",
    "send": "lines",
    "return": "issues",
    "resend": "lines",
    "accept": "",
    "evidence": "item proof",
    "inspect": "item decision proof",
    "change": "item scope due delta_fen",
    "vote": "stamp approve proof",
    "verify": "proof",
    "calendar": "zone weekdays start_hour end_hour holidays",
    "case": "item priority impact",
    "respond": "case proof",
    "pause": "case proof minutes",
    "resume": "case proof",
    "escalate": "case reason",
    "offer": "case to promise update",
    "receive": "case impact promise update",
    "cancel_offer": "case",
    "repair": "case proof",
    "retest": "case passed proof",
    "close": "case proof",
    "reopen": "case impact proof",
    "retrospect": "",
    "draft": "role pattern",
    "review": "days proof",
    "withdraw": "",
    "archive": "stamp",
}
LIMIT = 40


def _text(value, limit=160):
    ensure(
        type(value) is str
        and 0 < len(value.strip()) <= limit
        and value == value.strip()
        and all(c.isprintable() or c in "\n\t" for c in value)
    )
    return value


def _hex(value):
    ensure(type(value) is str and re.fullmatch("[a-f0-9]{64}", value))
    return value


def _ref(s, v):
    _hex(v)
    ensure(v not in s["_proofs"])
    s["_proofs"].append(v)
    return v


def _scope(ctx):
    return digest([ctx["space"], ctx["project"], ctx["region"]])


def _grant(ctx, who):
    if type(who) is not str or who not in ctx["editors"]:
        return None
    ticket = ctx["_tickets"].get(who)
    return digest([_scope(ctx), who, ticket]) if ticket else None


def _bind(ctx, s, who):
    grant = _grant(ctx, who)
    ensure(grant and s["_pins"].get(who, grant) == grant)
    s["_pins"][who] = grant


def _available(ctx, s):
    if not s or s.get("_scope") != _scope(ctx) or not _grant(ctx, ctx["actor"]):
        return False
    if s.get("_source"):
        incoming = ctx.get("_response")
        if not incoming or digest(incoming) != s["_source"]:
            return False
    return bool(s["_pins"]) and all(
        pin and pin == _grant(ctx, who) for who, pin in s["_pins"].items()
    )


def _start(ctx, s, c):
    ensure(
        not s
        or set(s) - {"_proofs"} == {"archive", "_scope"}
        and _scope(ctx) == s["_scope"]
    )
    actor = ctx["actor"]
    if c["action"] == "take":
        source = ctx.get("_response")
        ensure(
            source and source["owner"] == actor and source["stamp"] == _hex(c["stamp"])
        )
        _text(source["id"], 200)
    else:
        ensure(actor in ctx["admins"])
        source = c
    entries = source["commitments"]
    ensure(type(entries) is list and 1 <= len(entries) <= LIMIT)
    ensure(len({_text(v, 1200) for v in entries}) == len(entries))
    s.update(
        _scope=_scope(ctx),
        _pins={},
        _proofs=s.get("_proofs", []),
        _source=digest(source) if c["action"] == "take" else None,
        title=_text(source["title"], 300),
        origin="response" if c["action"] == "take" else "independent",
        roles={"owner": actor},
        phase="intake",
        packets=[],
        changes=[],
        cases=[],
        events=[],
        withdrawals=[],
        items={
            "C" + str(i + 1): {"scope": v, "checks": []} for i, v in enumerate(entries)
        },
    )
    _bind(ctx, s, actor)


def _today(ctx):
    return instant(ctx["now"]).date()


def _pack(ctx, s, c):
    a = c["action"]
    actor = ctx["actor"]
    phase = s["phase"]
    if a == "assign":
        ensure(
            phase == "intake"
            and actor == s["roles"]["owner"]
            and actor != c["delivery"]
        )
        for role in ("delivery", "service"):
            _bind(ctx, s, c[role])
            s["roles"][role] = c[role]
        s["phase"] = "packing"
        return
    if a in ("send", "resend"):
        ensure(
            actor == s["roles"]["owner"]
            and phase == ("packing" if a == "send" else "returned")
        )
        ensure(len(s["packets"]) < 30)
        prev = s["packets"][-1] if s["packets"] else None
        current = deepcopy(prev["lines"]) if prev else {}
        wanted = set(prev["issues"]) if prev else set(s["items"])
        lines = c["lines"]
        ensure(type(lines) is list and len(lines) == len(wanted))
        for row in lines:
            ensure(
                type(row) is dict
                and set(row) == {"item", "due", "proof"}
                and row["item"] in wanted
            )
            item = row["item"]
            wanted.remove(item)
            ensure(day(row["due"]) >= _today(ctx))
            if prev or row["proof"] != "":
                _ref(s, row["proof"])
            current[item] = {"due": row["due"], "proof": row["proof"]}
        s["packets"].append({"lines": current, "at": ctx["now"]})
        s["phase"] = "sent"
        return
    ensure(actor == s["roles"]["delivery"] and phase == "sent")
    packet = s["packets"][-1]
    gaps = {
        i
        for i, r in packet["lines"].items()
        if not r["proof"] or day(r["due"]) < _today(ctx)
    }
    if a == "return":
        reasons = c["issues"]
        ensure(type(reasons) is list and 0 < len(reasons) <= len(s["items"]))
        pending = {}
        for row in reasons:
            ensure(
                type(row) is dict
                and set(row) == {"item", "reason"}
                and row["item"] in s["items"]
                and row["item"] not in pending
            )
            pending[row["item"]] = _text(row["reason"], 160)
        ensure(gaps <= pending.keys())
        packet.update(
            issues=pending, returned=ctx["now"], responsible=s["roles"]["owner"]
        )
        s["phase"] = "returned"
        return
    ensure(a == "accept" and not gaps)
    for number, line in packet["lines"].items():
        s["items"][number].update(line, status="pending")
    s["baseline"] = digest(packet)
    s["phase"] = "delivery"


def _delivery(ctx, s, c):
    ensure(s["phase"] == "delivery")
    a = c["action"]
    actor = ctx["actor"]
    sponsor = s["roles"]["owner"]
    if a == "vote":
        change = s["changes"][-1]
        ensure(
            actor in (sponsor, s["roles"]["delivery"])
            and type(c["approve"]) is bool
            and change["status"] == "pending"
            and c["stamp"] == change["stamp"]
            and actor not in change["votes"]
        )
        ensure(not c["approve"] or day(change["after"]["due"]) >= _today(ctx))
        change["votes"][actor] = {
            "proof": _ref(s, c["proof"]),
            "approve": c["approve"],
            "at": ctx["now"],
        }
        if not c["approve"]:
            change["status"] = "declined"
        elif len(change["votes"]) == 2:
            item = s["items"][change["item"]]
            item.update(change["after"], status="pending")
            change["status"] = "applied"
            s["baseline"] = digest([s["baseline"], change["stamp"], change["votes"]])
        return
    ensure(not s["changes"] or s["changes"][-1]["status"] != "pending")
    if a == "verify":
        ensure(
            actor == sponsor
            and all(x["status"] == "accepted" for x in s["items"].values())
        )
        s.update(
            phase="service",
            acceptance={
                "proof": _ref(s, c["proof"]),
                "at": ctx["now"],
                "basis": s["baseline"],
            },
        )
        return
    item = s["items"][c["item"]]
    if a == "evidence":
        ensure(
            actor == s["roles"]["delivery"] and item["status"] in ("pending", "repair")
        )
        ensure(len(item["checks"]) < 30)
        item["checks"].append(
            {
                "proof": _ref(s, c["proof"]),
                "at": ctx["now"],
                "basis": s["baseline"],
                "late": day(item["due"]) < _today(ctx),
            }
        )
        item["status"] = "submitted"
    elif a == "inspect":
        ensure(
            actor == sponsor
            and item["status"] == "submitted"
            and c["decision"] in ("repair", "accept")
        )
        item["checks"][-1].update(
            decision=c["decision"], reviewed=ctx["now"], receipt=_ref(s, c["proof"])
        )
        item["status"] = "accepted" if c["decision"] == "accept" else "repair"
    else:
        ensure(a == "change" and actor == sponsor and len(s["changes"]) < 100)
        ensure(
            item["status"] != "submitted"
            and type(c["delta_fen"]) is int
            and abs(c["delta_fen"]) <= 10**12
        )
        ensure(day(c["due"]) >= _today(ctx))
        before = {"scope": item["scope"], "due": item["due"]}
        after = {"scope": _text(c["scope"], 1200), "due": c["due"]}
        ensure(before != after or c["delta_fen"] != 0)
        ensure(
            all(
                i == c["item"] or row["scope"] != after["scope"]
                for i, row in s["items"].items()
            )
        )
        change = {
            "item": c["item"],
            "before": before,
            "after": after,
            "delta_fen": c["delta_fen"],
            "at": ctx["now"],
            "basis": s["baseline"],
        }
        s["changes"].append(
            {
                **change,
                "stamp": digest([change, len(s["changes"])]),
                "status": "pending",
                "votes": {},
            }
        )


def _invalidate(s, reason, now):
    if s.get("lesson"):
        s["withdrawals"].append(
            {"reason": reason, "at": now, "lesson": s.pop("lesson")}
        )
    s.pop("summary", None)


def _case(ctx, s, number, priority, impact, prior=None):
    ensure(number in s["items"] and priority in PLANS and len(s["cases"]) < 100)
    cal = s["calendar"]
    actor = ctx["actor"]
    ensure(actor == s["roles"]["service"])
    now = instant(ctx["now"])
    reply, restore, _ = PLANS[priority]
    row = {
        "id": "S" + str(1 + len(s["cases"])),
        "item": number,
        "priority": priority,
        "impact": _text(impact, 300),
        "at": ctx["now"],
        "owner": actor,
        "calendar": deepcopy(cal),
        "status": "open",
        "first_due": advance(now, timedelta(minutes=reply), cal).isoformat(),
        "restore_base": advance(now, timedelta(minutes=restore), cal).isoformat(),
        "credit_us": 0,
        "waits": [],
        "repairs": [],
        "shifts": [],
        "escalations": {},
        "parent": prior and prior["id"],
    }
    if prior:
        prior["child"] = row["id"]
    s["cases"].append(row)
    _invalidate(s, "reopened" if prior else "new_case", ctx["now"])


def _resume(row, end, proof=None):
    wait = row.pop("waiting")
    start = instant(wait["at"])
    work = elapsed(start, end, row["calendar"])
    row["credit_us"] += work // timedelta(microseconds=1)
    row["waits"].append(
        {
            **wait,
            "end": end.isoformat(),
            "reply": proof,
            "credited_seconds": int(work.total_seconds()),
        }
    )
    row["status"] = "active"


def _advance(ctx, s, now):
    for r in s["cases"]:
        if r.get("waiting") and now >= instant(r["waiting"]["until"]):
            _resume(r, instant(r["waiting"]["until"]))
        offer = r.get("offer")
        if offer:
            expired = now >= instant(offer["update"])
            if expired or offer["pin"] != _grant(ctx, offer["to"]):
                outcome = "expired" if expired else "revoked"
                r["shifts"].append({**r.pop("offer"), "outcome": outcome})
        times = deadlines(r, now)
        r.update(times)
        r["needs"] = [
            name
            for name in ("first_late", "restore_late")
            if times[name] and name not in r["escalations"] and r["status"] != "closed"
        ]


def _work(ctx, s, c):
    ensure(s["phase"] == "service")
    a = c["action"]
    actor = ctx["actor"]
    now = instant(ctx["now"])
    if a == "calendar":
        ensure(actor == s["roles"]["owner"])
        s["calendar"] = checked_calendar({k: v for k, v in c.items() if k != "action"})
        return
    if a == "case":
        _case(ctx, s, c["item"], c["priority"], c["impact"])
        return
    row = next(x for x in s["cases"] if x["id"] == c["case"])
    handler = row["owner"]
    stage = row["status"]
    if a == "reopen":
        ensure(stage == "closed" and not row.get("child"))
        row["reopened"] = _ref(s, c["proof"])
        _case(ctx, s, row["item"], row["priority"], c["impact"], row)
        return
    ensure(stage != "closed")
    if a == "escalate":
        reason = c["reason"]
        ensure(reason in row["needs"] and actor in {handler, *s["roles"].values()})
        first = s["roles"]["owner"]
        target = first if first != handler else s["roles"]["delivery"]
        level = 1 if reason == "first_late" else 2
        if level == 2:
            target = next((v for v in ctx["admins"] if v != handler), target)
        row["escalations"][reason] = {
            "at": ctx["now"],
            "to": target,
            "by": actor,
            "level": level,
        }
        return
    if a == "receive":
        offer = row["offer"]
        ensure(offer["to"] == actor and offer["pin"] == _grant(ctx, actor))
        ensure(
            c["impact"] == row["impact"]
            and c["promise"] == offer["promise"]
            and c["update"] == offer["update"]
        )
        _bind(ctx, s, actor)
        row["owner"] = actor
        row["shifts"].append(
            {**row.pop("offer"), "outcome": "accepted", "received": ctx["now"]}
        )
        return
    if a == "cancel_offer":
        ensure(actor == handler and "offer" in row)
        row["shifts"].append({**row.pop("offer"), "outcome": "cancelled"})
        return
    ensure("offer" not in row)
    if a == "retest":
        ensure(
            stage == "retesting"
            and actor != handler
            and actor in s["roles"].values()
            and type(c["passed"]) is bool
        )
        fix = row["repairs"][-1]
        fix.update(
            passed=c["passed"],
            reviewer=actor,
            reviewed=ctx["now"],
            receipt=_ref(s, c["proof"]),
        )
        if c["passed"]:
            row.update(status="verified", restored=ctx["now"])
        else:
            row.update(status="active")
        return
    if a == "close":
        ensure(
            stage == "verified" and actor != handler and actor in s["roles"].values()
        )
        row.update(status="closed", confirmation=_ref(s, c["proof"]), closed=ctx["now"])
        return
    ensure(actor == handler)
    if a == "respond":
        ensure(stage == "open")
        row.update(
            status="active", response={"proof": _ref(s, c["proof"]), "at": ctx["now"]}
        )
    elif a == "pause":
        ensure(stage == "active" and not row["restore_late"] and len(row["waits"]) < 16)
        duration = c["minutes"]
        used = sum(w["minutes"] for w in row["waits"])
        ensure(
            type(duration) is int and 0 < duration <= PLANS[row["priority"]][2] - used
        )
        row.update(
            status="waiting",
            waiting={
                "at": ctx["now"],
                "until": (now + timedelta(minutes=duration)).isoformat(),
                "proof": _ref(s, c["proof"]),
                "minutes": duration,
            },
        )
    elif a == "resume":
        ensure(stage == "waiting")
        _resume(row, wait_end(row, now), _ref(s, c["proof"]))
    elif a == "offer":
        ensure(
            stage == "active"
            and len(row["shifts"]) < 30
            and c["to"] != actor
            and _grant(ctx, c["to"])
        )
        ensure(now < instant(c["update"]) <= now + timedelta(days=1))
        row["offer"] = {
            "to": c["to"],
            "from": actor,
            "at": ctx["now"],
            "promise": _text(c["promise"], 300),
            "pin": _grant(ctx, c["to"]),
            "update": c["update"],
        }
    elif a == "repair":
        ensure(stage == "active" and len(row["repairs"]) < 30)
        row["repairs"].append(
            {"proof": _ref(s, c["proof"]), "at": ctx["now"], "by": actor}
        )
        row["status"] = "retesting"
    else:
        raise ValueError("unsupported_action")


def _facts(s):
    rows = s["cases"]
    ensure(rows and all(x["status"] == "closed" for x in rows))
    stats = {
        "cases": len(rows),
        "first_late": sum(x["first_late"] for x in rows),
        "restore_late": sum(x["restore_late"] for x in rows),
        "reopened": sum(bool(x["parent"]) for x in rows),
        "returns": sum("issues" in r for r in s["packets"]),
        "rework": sum(
            r.get("decision") == "repair"
            for i in s["items"].values()
            for r in i["checks"]
        )
        + sum(not r["passed"] for x in rows for r in x["repairs"]),
        "waiting": sum(len(x["waits"]) for x in rows),
        "paused_seconds": sum(x["excluded_seconds"] for x in rows),
        "shifts": sum(r["outcome"] == "accepted" for x in rows for r in x["shifts"]),
        "escalations": sum(len(x["escalations"]) for x in rows),
        "net_change_fen": sum(
            r["delta_fen"] for r in s["changes"] if r["status"] == "applied"
        ),
    }
    supported = ["verify"]
    for name, metric in {
        "return": "returns",
        "rework": "rework",
        "pause": "waiting",
        "shift": "shifts",
        "reopen": "reopened",
    }.items():
        if stats[metric]:
            supported.append(name)
    if stats["first_late"] or stats["restore_late"]:
        supported.append("breach")
    return {
        "metrics": stats,
        "patterns": supported,
        "stamp": digest(
            [s["_scope"], s["acceptance"], s["items"], s["packets"], s["changes"], rows]
        ),
    }


def _learn(ctx, s, c):
    a = c["action"]
    who = ctx["actor"]
    roles = s["roles"]
    ensure(who in roles.values() or (a == "withdraw" and who in ctx["admins"]))
    if a == "withdraw":
        ensure(
            s.get("lesson")
            and who
            in {s["lesson"]["owner"], s["lesson"].get("reviewer"), *ctx["admins"]}
        )
        s["withdrawals"].append(
            {"reason": "manual", "at": ctx["now"], "lesson": s.pop("lesson")}
        )
        return
    facts = _facts(s)
    if a == "retrospect":
        ensure(not s.get("lesson"))
        s["summary"] = facts
    elif a == "draft":
        ensure(s["summary"] == facts and not s.get("lesson"))
        role = c["role"]
        ensure(roles[role] == who and c["pattern"] in facts["patterns"])
        s["lesson"] = {
            "id": digest(
                [s["_scope"], facts["stamp"], role, c["pattern"], len(s["withdrawals"])]
            ),
            "status": "proposed",
            "role": role,
            "owner": who,
            "at": ctx["now"],
            "pattern": c["pattern"],
            "lesson": LESSONS[c["pattern"]],
            "origin": facts["stamp"],
        }
    elif a == "review":
        item = s["lesson"]
        ensure(
            item["status"] == "proposed"
            and item["origin"] == facts["stamp"]
            and who != item["owner"]
        )
        ensure(type(c["days"]) is int and 1 <= c["days"] <= 180)
        item.update(
            status="approved",
            reviewer=who,
            receipt=_ref(s, c["proof"]),
            approved=ctx["now"],
            until=(instant(ctx["now"]) + timedelta(days=c["days"])).isoformat(),
        )
    else:
        raise ValueError("unknown_action")


def bridge(ctx, state):
    """Re-check the grant, release, decision, source and expiry on every lookup."""
    if not state.get("lesson") or not _available(ctx, state):
        return None
    x = state["lesson"]
    if x["status"] != "approved" or not (
        instant(x["approved"]) <= instant(ctx["now"]) < instant(x["until"])
    ):
        return None
    if (
        x["owner"] == x["reviewer"]
        or x["owner"] != state["roles"].get(x["role"])
        or x["reviewer"] not in state["roles"].values()
    ):
        return None
    if any(r["status"] != "closed" for r in state["cases"]):
        return None
    facts = _facts(state)
    if (
        facts != state["summary"]
        or x["origin"] != facts["stamp"]
        or x["pattern"] not in facts["patterns"]
        or x["lesson"] != LESSONS[x["pattern"]]
    ):
        return None
    return {
        "id": x["id"],
        "title": ROLES[x["role"]] + "履约复盘",
        "stamp": digest([x, state["_pins"], state["_scope"]]),
        "owner": x["owner"],
        "lesson": x["lesson"],
    }


def _execute(ctx, s, c):
    a = c["action"]
    ensure(a in FIELDS and set(c) == {"action", *FIELDS[a].split()})
    ensure(_grant(ctx, ctx["actor"]))
    now = instant(ctx["now"])
    if a == "archive":
        ensure(
            s.get("phase")
            and s["_scope"] == _scope(ctx)
            and ctx["actor"] in ctx["admins"]
            and not _available(ctx, s)
            and c["stamp"] == digest(s)
        )
        # Keep the deduplication ledger, never the old case content.
        proofs = s["_proofs"]
        s.clear()
        s.update(archive=c["stamp"], _scope=_scope(ctx), _proofs=proofs)
        return {"archived": True}
    if a in ("open", "take"):
        _start(ctx, s, c)
    else:
        ensure(_available(ctx, s))
        ensure(now >= instant(s["events"][-1]["at"]))
        _advance(ctx, s, now)
        if a in ("assign", "send", "return", "resend", "accept"):
            _pack(ctx, s, c)
        elif a in ("evidence", "inspect", "change", "vote", "verify"):
            _delivery(ctx, s, c)
        elif a in ("retrospect", "draft", "review", "withdraw"):
            _learn(ctx, s, c)
        else:
            _work(ctx, s, c)
    ensure(len(s["events"]) < 1200)
    s["events"].append({"at": ctx["now"], "by": ctx["actor"], "action": a})
    _advance(ctx, s, now)
    return {"action": a, "phase": s["phase"], "internal_only": True, "sent": False}


def run(ctx, state, cmd):
    s = deepcopy(state)
    try:
        out = _execute(ctx, s, cmd)
    except (KeyError, TypeError, StopIteration, OverflowError, AttributeError) as e:
        raise ValueError("invalid_or_out_of_scope") from e
    state.clear()
    state.update(s)
    return out


def visible(ctx, state):
    actor = ctx["actor"]
    ensure(_grant(ctx, actor))
    if not state.get("phase"):
        upstream = ctx.get("_response")
        if (
            upstream
            and actor == upstream["owner"]
            and not 0 < len(upstream["commitments"]) <= LIMIT
        ):
            return {
                "phase": "new",
                "available": None,
                "notice": f"当前应标移交共 {len(upstream['commitments'])} 项承诺。请先在上游核对范围，每次须完整接管 1 至 {LIMIT} 项。",
            }
        return {
            "phase": "new",
            "available": upstream if upstream and upstream["owner"] == actor else None,
        }
    if not _available(ctx, state):
        return {
            "phase": "frozen",
            "stamp": digest(state)
            if actor in ctx["admins"] and state["_scope"] == _scope(ctx)
            else None,
        }
    s = deepcopy(state)
    _advance(ctx, s, instant(ctx["now"]))
    if "lesson" in s:
        s["lesson"]["reusable"] = bool(bridge(ctx, state))
    for field in ("_scope", "_source", "_pins", "_proofs"):
        del s[field]
    for r in s["cases"]:
        for o in [*r["shifts"], *([r["offer"]] if "offer" in r else [])]:
            pin = o.pop("pin", None)
            if actor != o["from"] and (actor != o["to"] or pin != _grant(ctx, actor)):
                o.pop("promise", None)
    return s


def examples(ctx, s):
    options = []

    def add(label, action, **fields):
        options.append({"label": label, "cmd": {"action": action, **fields}})

    phase = s["phase"]
    actor = ctx["actor"]
    peers = [w for w in ctx["editors"] if w != actor]
    if phase == "new":
        if s["available"]:
            add("接管应标承诺", "take", stamp=s["available"]["stamp"])
        if actor in ctx["admins"]:
            add(
                "建立独立交付",
                "open",
                title=ctx["_source"]["title"],
                commitments=["核对服务范围", "验证交付结果"],
            )
        return options
    if phase == "frozen":
        if s["stamp"]:
            add("归档失效移交并重新建档", "archive", stamp=s["stamp"])
        return options
    roles = s["roles"]
    owner = roles["owner"] == actor
    delivery = roles.get("delivery") == actor
    today = _today(ctx)
    due = (today + timedelta(days=30)).isoformat()
    if phase == "intake" and owner and peers:
        add("指定交付和服务人员", "assign", delivery=peers[0], service=peers[-1])
    if phase == "packing" and owner:
        add(
            "提交交接包",
            "send",
            lines=[{"item": k, "due": due, "proof": ""} for k in s["items"]],
        )
    if phase == "returned" and owner:
        add(
            "补件再送",
            "resend",
            lines=[
                {"item": k, "due": due, "proof": ""} for k in s["packets"][-1]["issues"]
            ],
        )
    if phase == "sent" and delivery:
        lines = s["packets"][-1]["lines"]
        gaps = [k for k, r in lines.items() if not r["proof"] or day(r["due"]) < today]
        if not gaps:
            add("确认接收并锁定基线", "accept")
        add(
            "退回原责任人",
            "return",
            issues=[
                {"item": k, "reason": "请补齐或更新交付凭据"}
                for k in gaps or [next(iter(lines))]
            ],
        )
    if phase == "delivery":
        changes = s["changes"]
        if changes and changes[-1]["status"] == "pending":
            x = changes[-1]
            if (owner or delivery) and actor not in x["votes"]:
                for label, b in (("同意变更", True), ("退回变更", False)):
                    add(label, "vote", approve=b, proof="", stamp=x["stamp"])
            return options
        for k, row in s["items"].items():
            if delivery and row["status"] in ("pending", "repair"):
                add("提交验收凭据 · " + k, "evidence", item=k, proof="")
            if owner and row["status"] == "submitted":
                for label, v in (("通过", "accept"), ("返修", "repair")):
                    add(label + " · " + k, "inspect", item=k, decision=v, proof="")
            if owner and row["status"] != "submitted":
                add(
                    "拟议变更 · " + k,
                    "change",
                    item=k,
                    scope=row["scope"],
                    due=max(row["due"], due),
                    delta_fen=0,
                )
        if owner and all(r["status"] == "accepted" for r in s["items"].values()):
            add("登记客户整体验收", "verify", proof="")
    if phase != "service":
        return options
    if owner:
        add(
            "设置服务日历",
            "calendar",
            **s.get(
                "calendar",
                {
                    "zone": "Asia/Shanghai",
                    "start_hour": 9,
                    "end_hour": 18,
                    "weekdays": [1, 2, 3, 4, 5],
                    "holidays": [],
                },
            ),
        )
    if "calendar" in s and actor == roles["service"]:
        add("开服务单", "case", item=next(iter(s["items"])), priority="P2", impact="")
    for r in reversed(s["cases"]):
        who = actor == r["owner"]
        stage = r["status"]
        k = r["id"]
        for reason in r["needs"]:
            if who or actor in roles.values():
                add(
                    ("首响超时" if reason == "first_late" else "恢复超时")
                    + "升级 · "
                    + k,
                    "escalate",
                    case=k,
                    reason=reason,
                )
        if "offer" in r:
            if who:
                add("取消交班 · " + k, "cancel_offer", case=k)
            if actor == r["offer"]["to"]:
                add(
                    "复述并接班 · " + k,
                    "receive",
                    case=k,
                    impact="",
                    promise="",
                    update="",
                )
            continue
        if who:
            if stage == "open":
                add("登记首响 · " + k, "respond", case=k, proof="")
            if stage == "active":
                add("提交修复 · " + k, "repair", case=k, proof="")
                left = PLANS[r["priority"]][2] - sum(w["minutes"] for w in r["waits"])
                if not r["restore_late"] and left > 0:
                    add(
                        "等待客户 · " + k,
                        "pause",
                        case=k,
                        proof="",
                        minutes=min(30, left),
                    )
                if peers:
                    add(
                        "发起交班 · " + k,
                        "offer",
                        case=k,
                        to=peers[0],
                        promise="",
                        update=(instant(ctx["now"]) + timedelta(hours=1)).isoformat(),
                    )
            if stage == "waiting":
                add("恢复计时 · " + k, "resume", case=k, proof="")
        elif actor in roles.values():
            if stage == "retesting":
                for label, b in (("复验通过", True), ("复验不通过", False)):
                    add(label + " · " + k, "retest", case=k, proof="", passed=b)
            if stage == "verified":
                add("登记客户确认并结单 · " + k, "close", case=k, proof="")
        if stage == "closed" and not r.get("child") and actor == roles["service"]:
            add("同案复发 · " + k, "reopen", case=k, proof="", impact="")
    if (
        s["cases"]
        and all(x["status"] == "closed" for x in s["cases"])
        and actor in roles.values()
    ):
        if not s.get("summary"):
            add("汇总履约与服务复盘", "retrospect")
        elif not s.get("lesson"):
            for name, person in roles.items():
                if actor == person:
                    add(
                        "提炼" + ROLES[name] + "经验",
                        "draft",
                        role=name,
                        pattern=s["summary"]["patterns"][0],
                    )
        elif s["lesson"]["status"] == "proposed" and s["lesson"]["owner"] != actor:
            add("复核岗位经验", "review", days=30, proof="")
    if s.get("lesson") and actor in {
        s["lesson"]["owner"],
        s["lesson"].get("reviewer"),
        *ctx["admins"],
    }:
        add("撤回经验", "withdraw")
    return options
