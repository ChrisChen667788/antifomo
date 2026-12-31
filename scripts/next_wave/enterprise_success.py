"""Project-specific customer outcomes, renewal readiness and internal business reviews."""

from copy import deepcopy
from datetime import timedelta

from enterprise_response import number, receipt, text
from enterprise_success_metrics import (
    calendar,
    customer_record,
    diagnostic,
    duration,
    expansion,
    scenarios,
    today,
)
from forecast_io import day, ensure
from guarded import digest

PLAN = "title start end notice seats currency"
OBS = "cohort start end cases minutes proof"
FIELDS = {
    "open": PLAN,
    "adopt": PLAN + " stamp",
    "assign": "owner reviewer",
    "target": "objective adoption usage saving quality proof",
    "baseline": OBS,
    "observe": OBS,
    "correct": OBS + " reason",
    "active": "count proof",
    "core": "count proof",
    "quality": "passed critical proof",
    "milestone": "step proof",
    "issue": "risk owner due remedy",
    "evidence": "id proof result",
    "inspect": "id proof passed reason",
    "expand": "demand price proof",
    "forecast": "option seats due next_step proof",
    "submit": "",
    "judge": "stamp approved note proof",
    "export": "stamp",
    "retract": "stamp reason",
    "renew": PLAN + " stamp proof",
    "archive": "reason",
}
READS = {"export"}
CURRENCIES = {"CNY", "USD", "EUR", "SGD", "GBP"}


def _scope(ctx):
    return digest(["success.1", ctx["space"], ctx["region"], ctx["project"]])


def _ticket(ctx, who):
    ensure(type(who) is str and who in ctx["editors"] and ctx["_tickets"].get(who))
    return ctx["_tickets"][who]


def _eligible(ctx, s):
    return bool(
        s.get("plan")
        and s["_scope"] == _scope(ctx)
        and s["_basis"] == ctx["basis"]
        and ctx["actor"] in ctx["editors"]
        and ctx["_tickets"].get(ctx["actor"])
        and all(
            who in ctx["editors"] and ctx["_tickets"].get(who) == pin
            for who, pin in s["_pins"].items()
        )
        and (
            not s["_anchor"]
            or (ctx.get("_fulfil") and ctx["_fulfil"]["stamp"] == s["_anchor"])
        )
    )


def _stamp(s):
    return digest(
        {k: v for k, v in s.items() if k not in {"review", "events", "_receipts"}}
    )


def _fresh(ctx, s):
    decision = s.get("decision")
    if not decision:
        return False
    report = diagnostic(ctx, s)
    return bool(
        not report["gaps"]
        and today(ctx) <= day(decision["due"])
        and report["risk"] == decision["risk"]
        and (
            decision["option"] != "expand" or (s.get("proposal") and report["eligible"])
        )
    )


def _current(ctx, s):
    review = s.get("review")
    return bool(
        _eligible(ctx, s)
        and review
        and review["state"] != "returned"
        and _fresh(ctx, s)
        and review["stamp"] == digest([_stamp(s), review["brief"]])
        and review["brief"] == customer_record(ctx, s)
        and review["by"] == s["roles"]["owner"]
    )


def bridge(ctx, state):
    """Return only an independently approved, current customer review."""
    if not _current(ctx, state):
        return None
    review = state["review"]
    if (
        review["state"] != "approved"
        or review["judge"] != state["roles"]["reviewer"]
        or review["judge"] == review["by"]
    ):
        return None
    return {
        "id": f"Q{state['cycle']}",
        "title": state["plan"]["title"],
        "owner": review["by"],
        "stamp": digest([review, state["_pins"]]),
        "health": review["brief"]["health"],
    }


MAX_SEATS = 10**6


def _plan(c):
    ensure(2000 <= day(c["start"]).year <= 2199 and day(c["end"]).year <= 2200)
    span = duration(c)
    ensure(
        30 <= span <= 1830
        and number(c["notice"], 0, 365) < span
        and c["currency"] in CURRENCIES
    )
    text(c["title"], 80)
    number(c["seats"], 1, MAX_SEATS)
    return {k: c[k] for k in PLAN.split()}


def _begin(ctx, s, c):
    plan = _plan(c)
    who = ctx["actor"]
    anchor = None
    cycle = s.get("cycle", 0) + 1
    log = s.get("history", [])
    ensure(cycle <= 100)
    if c["action"] == "renew":
        review = s["review"]
        ensure(review["state"] == "approved" and review["stamp"] == c["stamp"])
        ensure(review["stamp"] == digest([_stamp(s), review["brief"]]))
        ensure(
            today(ctx) >= day(s["plan"]["end"])
            and day(plan["start"]) > day(s["plan"]["end"])
        )
        ensure(
            s["decision"]["option"] != "exit"
            and s["decision"]["seats"] == plan["seats"]
        )
        ensure(s["plan"]["currency"] == plan["currency"])
        log.append(
            {
                "cycle": s["cycle"],
                "stamp": c["stamp"],
                "at": ctx["now"],
                "reason": "renewed",
                "contract": receipt(c["proof"]),
                "record": deepcopy(review["brief"]),
                "signed_at": review["checked"],
                "reference": digest([review, s["_pins"]]),
                "_pins": deepcopy(s["_pins"]),
                "_basis": s["_basis"],
                "_anchor": s["_anchor"],
            }
        )
    else:
        ensure(not s.get("plan"))
        if c["action"] == "adopt":
            ref = ctx.get("_fulfil")
            ensure(
                ref
                and c["stamp"] == ref["stamp"]
                and (who in ctx["admins"] or who == ref["owner"])
            )
            anchor = ref["stamp"]
        else:
            ensure(who in ctx["admins"])
    reserved = s.get("_receipts", [])
    s.clear()
    s.update(
        _receipts=reserved,
        revision=0,
        plan=plan,
        cycle=cycle,
        history=log,
        _scope=_scope(ctx),
        _basis=ctx["basis"],
        _anchor=anchor,
        creator=who,
        _pins={who: _ticket(ctx, who)},
        observations=[],
        milestones={},
        actions=[],
        roles={},
        events=[],
    )


def _measurement(ctx, s, c):
    row = {k: c[k] for k in OBS.split()}
    text(row["cohort"], 80)
    number(row["cases"], 1, 10**7)
    number(row["minutes"], 1, 10**10)
    ensure(1 <= duration(row) <= 366 and day(row["end"]) <= today(ctx))
    if c["action"] == "baseline":
        ensure(not s["observations"] and day(row["end"]) < day(s["plan"]["start"]))
        # Once the first observation arrives, a baseline is fixed. Reject
        # baselines for which a comparable observation can never be recorded.
        ensure(
            7 <= duration(row) <= min(90, duration(s["plan"])) and row["cases"] >= 30
        )
        s["base"] = row
    else:
        observations = s["observations"]
        ensure(
            s.get("base")
            and len(observations) < 72
            and day(s["plan"]["start"]) <= day(row["start"])
            and day(row["end"]) <= day(s["plan"]["end"])
        )
        if observations:
            ensure(day(observations[-1]["end"]) < day(row["start"]))
        observations.append(row)


def _activity(s, c):
    row = s["observations"][-1]
    name = c["action"]
    if name == "active":
        row["active"] = number(c["count"], 0, s["plan"]["seats"])
        # A corrected headcount invalidates the dependent measure, even if unchanged.
        row.pop("core", None)
        row.pop("core_proof", None)
    elif name == "core":
        row["core"] = number(c["count"], 0, row["active"])
    else:
        row["passed"] = number(c["passed"], 0, row["cases"])
        row["critical"] = number(c["critical"], 0, 10**6)
    row[name + "_proof"] = c["proof"]


def _intervene(ctx, s, c):
    name = c["action"]
    who = ctx["actor"]
    if name == "issue":
        ensure(who == s["roles"]["owner"] and len(s["actions"]) < 100)
        risks = diagnostic(ctx, s)
        ensure(
            c["risk"] in risks["risk"] + risks["gaps"]
            and c["risk"] not in {"干预已逾期", "干预尚未复验"}
            and c["owner"] != s["roles"]["reviewer"]
        )
        ensure(
            not any(
                x["risk"] == c["risk"] and x["state"] != "closed" for x in s["actions"]
            )
        )
        ensure(today(ctx) <= day(c["due"]) <= today(ctx) + timedelta(days=90))
        s["_pins"][c["owner"]] = _ticket(ctx, c["owner"])
        item = {
            "id": "I" + str(len(s["actions"]) + 1),
            "state": "open",
            "risk": c["risk"],
            "owner": c["owner"],
            "remedy": text(c["remedy"]),
            "due": c["due"],
            "attempts": [],
        }
        s["actions"].append(item)
        return
    item = next(x for x in s["actions"] if x["id"] == c["id"])
    if name == "evidence":
        ensure(
            who == item["owner"]
            and item["state"] in {"open", "repair"}
            and len(item["attempts"]) < 12
        )
        item["attempts"].append(
            {"proof": c["proof"], "result": text(c["result"]), "at": ctx["now"]}
        )
        item["state"] = "inspect"
    else:
        ensure(
            who == s["roles"]["reviewer"]
            and item["state"] == "inspect"
            and item["owner"] != who
        )
        ensure(type(c["passed"]) is bool)
        item["attempts"][-1].update(
            by=who, reason=text(c["reason"]), passed=c["passed"], checked=c["proof"]
        )
        item["state"] = "closed" if c["passed"] else "repair"


def _outlook(ctx, s, c):
    report = diagnostic(ctx, s)
    ensure(not report["gaps"])
    ensure(all(x["state"] == "closed" for x in s["actions"]))
    ensure(today(ctx) <= day(c["due"]) <= day(s["plan"]["end"]))
    seats = number(c["seats"], 0, MAX_SEATS)
    existing = s["plan"]["seats"]
    mode = c["option"]
    if mode == "expand":
        ensure(
            report["eligible"]
            and s.get("proposal")
            and s["proposal"]["total"] == seats > existing
        )
    elif mode == "retain":
        ensure(seats == existing)
    elif mode == "reduce":
        ensure(0 < seats < existing)
    else:
        ensure(mode == "exit" and not seats)
    s["decision"] = {
        "option": mode,
        "seats": seats,
        "due": c["due"],
        "next_step": text(c["next_step"]),
        "proof": c["proof"],
        "risk": report["risk"],
    }


def _review(ctx, s, c):
    name = c["action"]
    who = ctx["actor"]
    roles = s["roles"]
    record = s.get("review")
    if name == "submit":
        ensure(
            who == roles["owner"]
            and _fresh(ctx, s)
            and (not record or record["state"] == "returned")
        )
        s["revision"] += 1
        brief = customer_record(ctx, s)
        s["review"] = {
            "by": who,
            "brief": brief,
            "stamp": digest([_stamp(s), brief]),
            "state": "pending",
            "at": ctx["now"],
        }
        return {"stamp": s["review"]["stamp"]}
    ensure(record and c["stamp"] == record["stamp"])
    if name == "export":
        anchor = bridge(ctx, s)
        ensure(anchor)
        return {
            "brief": {
                **record["brief"],
                "approved_at": record["checked"],
                "reference": anchor["stamp"],
                "sent": False,
            }
        }
    if name == "retract":
        ensure(who in roles.values() and text(c["reason"]))
        del s["review"]
        s.pop("decision", None)
        return {"withdrawn": True}
    ensure(
        name == "judge"
        and _current(ctx, s)
        and who == roles["reviewer"]
        and record["state"] == "pending"
    )
    ensure(type(c["approved"]) is bool)
    record.update(
        state="approved" if c["approved"] else "returned",
        judge=who,
        checked=ctx["now"],
        note=text(c["note"]),
        proof=c["proof"],
    )
    return {"approved": c["approved"]}


def _apply(ctx, s, c):
    name = c["action"]
    who = ctx["actor"]
    _ticket(ctx, who)
    ensure(not ctx.get("readonly") or name in READS)
    if s:
        ensure(s["_scope"] == _scope(ctx))
    if name in {"open", "adopt"}:
        _begin(ctx, s, c)
        return
    if name == "archive":
        ensure(
            who in ctx["admins"]
            and s.get("plan")
            and (not _eligible(ctx, s) or today(ctx) > day(s["plan"]["end"]))
        )
        s["history"].append(
            {
                "cycle": s["cycle"],
                "stamp": _stamp(s),
                "at": ctx["now"],
                "reason": "expired",
                "why": text(c["reason"]),
            }
        )
        for field in list(s):
            if field not in {"history", "cycle", "_scope", "_receipts"}:
                del s[field]
        return {"archived": True}
    ensure(_eligible(ctx, s))
    if name == "assign":
        ensure(who == s["creator"] and not s["roles"] and c["owner"] != c["reviewer"])
        for role in ("owner", "reviewer"):
            member = c[role]
            s["_pins"][member] = _ticket(ctx, member)
            s["roles"][role] = member
        return
    ensure(s["roles"])
    if name in {"submit", "judge", "export", "retract"}:
        return _review(ctx, s, c)
    if name == "renew":
        ensure(who == s["roles"]["owner"])
        _begin(ctx, s, c)
        return
    previous = s.get("review")
    ensure(not previous or previous["state"] == "returned")
    if previous:
        s.pop("review")
    if name in {"issue", "evidence", "inspect"}:
        _intervene(ctx, s, c)
    else:
        ensure(who == s["roles"]["owner"])
        if name == "target":
            ensure(not s["observations"] and not s.get("base"))
            text(c["objective"])
            for k in ("adoption", "usage", "saving", "quality"):
                number(c[k], 1, 100)
            ensure(c["usage"] <= c["adoption"])
            s["target"] = {k: v for k, v in c.items() if k != "action"}
        elif name in {"baseline", "observe", "correct"}:
            ensure(s.get("target"))
            if name == "correct":
                text(c["reason"])
                s["observations"].pop()
            _measurement(ctx, s, c)
        elif name in {"active", "core", "quality"}:
            _activity(s, c)
        elif name == "milestone":
            step = next(
                row
                for row in calendar(ctx, s)["steps"]
                if row["status"] in {"today", "open", "overdue"}
            )
            ensure(c["step"] == step["key"] and today(ctx) >= day(s["plan"]["start"]))
            s["milestones"][step["key"]] = {"proof": c["proof"], "at": ctx["now"]}
        elif name == "expand":
            s["proposal"] = {
                **expansion(
                    ctx, s, number(c["demand"], 1, 10**6), number(c["price"], 1, 10**8)
                ),
                "proof": c["proof"],
            }
            ensure(
                s["proposal"]["annual_minor"] <= 10**12
                and s["proposal"]["total"] <= MAX_SEATS
            )
        elif name == "forecast":
            _outlook(ctx, s, c)
        else:
            ensure(False)
    if name != "forecast":
        s.pop("decision", None)
    if name not in {"expand", "forecast"}:
        s.pop("proposal", None)


def run(ctx, state, cmd):
    try:
        ensure(type(cmd) is dict)
        action = cmd["action"]
        ensure(
            type(action) is str
            and action in FIELDS
            and set(cmd) == {"action", *FIELDS[action].split()}
        )
        staged = deepcopy(state)
        if "proof" in cmd:
            proof = receipt(cmd["proof"])
            ensure(proof not in staged.get("_receipts", []))
        result = _apply(ctx, staged, cmd)
        if action not in READS:
            if "proof" in cmd:
                reserved = staged.setdefault("_receipts", [])
                ensure(len(reserved) < 4000)
                reserved.append(cmd["proof"])
            if "events" in staged:
                ensure(len(staged["events"]) < 1000)
                staged["events"].append(
                    {
                        "action": action,
                        "by": ctx["actor"],
                        "at": ctx["now"],
                        "record": digest(cmd),
                    }
                )
            state.clear()
            state.update(staged)
        return deepcopy(result or {"saved": True})
    except (
        KeyError,
        TypeError,
        IndexError,
        StopIteration,
        OverflowError,
        AttributeError,
    ) as exc:
        raise ValueError("invalid_or_out_of_scope") from exc


def visible(ctx, state):
    _ticket(ctx, ctx["actor"])
    if state:
        ensure(state["_scope"] == _scope(ctx))
    static = {
        "history": [
            {k: r[k] for k in ("cycle", "reason", "at", "stamp")}
            for r in state.get("history", [])
        ],
        "cycle": state.get("cycle", 0),
        "approved": False,
    }
    if not state.get("plan"):
        return {**static, "stage": "empty"}
    if not _eligible(ctx, state):
        return {**static, "stage": "expired"}
    for entry, row in zip(static["history"], state["history"], strict=True):
        if row.get("record") and _eligible(
            ctx, {**row, "plan": True, "_scope": state["_scope"]}
        ):
            entry["record"] = {
                **deepcopy(row["record"]),
                "approved_at": row["signed_at"],
                "reference": row["reference"],
            }
    analysis = diagnostic(ctx, state)
    review = state.get("review")
    approved = bridge(ctx, state)
    stage = (
        "approved"
        if approved
        else (
            "returned"
            if review["state"] == "returned"
            else ("pending" if _current(ctx, state) else "stale")
        )
        if review
        else "active"
    )
    data = deepcopy(
        {
            k: state[k]
            for k in (
                "plan",
                "creator",
                "roles",
                "observations",
                "actions",
                "target",
                "base",
                "milestones",
                "decision",
            )
            if k in state
        }
    )
    if review:
        data["review"] = {k: v for k, v in review.items() if k != "brief"}
        if stage in ("pending", "approved"):
            data["review"]["brief"] = deepcopy(review["brief"])
            if approved:
                data["review"]["brief"].update(
                    approved_at=review["checked"],
                    reference=approved["stamp"],
                    sent=False,
                )
    if state.get("proposal") and analysis["eligible"]:
        data["proposal"] = deepcopy(state["proposal"])
    return {
        **static,
        **data,
        "stage": stage,
        "approved": stage == "approved",
        "linked": bool(state["_anchor"]),
        "analysis": analysis,
        "alternatives": scenarios(state, analysis),
        "calendar": calendar(ctx, state),
        "ready": _fresh(ctx, state),
        "revision": state["revision"],
    }


def examples(ctx, s):
    actor = ctx["actor"]
    menu = []
    now = today(ctx)

    def add(label, action, **data):
        if not ctx.get("readonly") or action in READS:
            menu.append({"label": label, "cmd": {"action": action, **data}})

    if s["stage"] == "expired":
        if actor in ctx["admins"]:
            add("归档失效计划", "archive", reason="")
        return menu
    if s["stage"] == "empty":
        plan = {
            "title": "知识服务采纳与续约",
            "start": str(now - timedelta(days=60)),
            "end": str(now + timedelta(days=120)),
            "seats": 100,
            "notice": 30,
            "currency": "CNY",
        }
        origin = ctx.get("_fulfil")
        if origin and (actor in ctx["admins"] or actor == origin["owner"]):
            add("从履约复盘承接", "adopt", stamp=origin["stamp"], **plan)
        if actor in ctx["admins"]:
            add("建立客户成功计划", "open", **plan)
        return menu
    plan = s["plan"]
    start = day(plan["start"])
    end = day(plan["end"])
    if now > end and actor in ctx["admins"]:
        add("归档到期计划", "archive", reason="")
    if not s["roles"]:
        peers = [x for x in ctx["editors"] if x != actor]
        if peers and actor == s["creator"]:
            add("指定双岗", "assign", owner=actor, reviewer=peers[0])
        return menu
    owner = actor == s["roles"]["owner"]
    reviewer = actor == s["roles"]["reviewer"]
    if s.get("review"):
        stamp = s["review"]["stamp"]
        if s["stage"] == "approved":
            add("生成回顾文件", "export", stamp=stamp)
        if reviewer and s["stage"] == "pending":
            add("核准业务回顾", "judge", approved=True, stamp=stamp, note="", proof="")
            add("退回业务回顾", "judge", approved=False, stamp=stamp, note="", proof="")
        if (
            owner
            and s["review"]["state"] == "approved"
            and now >= end
            and s["decision"]["option"] != "exit"
        ):
            add(
                "建立下一周期",
                "renew",
                **{
                    **plan,
                    "start": str(end + timedelta(days=1)),
                    "end": str(end + timedelta(days=365)),
                    "seats": s["decision"]["seats"],
                    "stamp": stamp,
                    "notice": min(plan["notice"], 364),
                    "proof": "",
                },
            )
        if owner or reviewer:
            add("撤回回顾", "retract", stamp=stamp, reason="")
        if s["stage"] != "returned":
            return menu
    for x in s["actions"]:
        if actor == x["owner"] and x["state"] in ("open", "repair"):
            add(
                "登记干预结果 · " + x["id"], "evidence", id=x["id"], proof="", result=""
            )
        if reviewer and x["state"] == "inspect":
            add(
                "复验干预 · " + x["id"],
                "inspect",
                id=x["id"],
                proof="",
                passed=True,
                reason="",
            )
    if not owner:
        return menu
    if not s.get("base"):
        add(
            "约定客户目标",
            "target",
            objective="缩短知识服务工单处理时间",
            adoption=80,
            usage=60,
            saving=20,
            quality=95,
            proof="",
        )
    if "target" in s and not s["observations"]:
        base_end = min(now, start - timedelta(days=1))
        add(
            "登记服务前基线",
            "baseline",
            cohort="标准工单",
            start=str(base_end - timedelta(days=29)),
            end=str(base_end),
            cases=120,
            minutes=1200,
            proof="",
        )
    if "base" in s:
        last = s["observations"][-1] if s["observations"] else None
        first = (day(last["end"]) + timedelta(days=1)) if last else start
        finish = min(end, now)
        if first <= finish:
            begin = max(first, finish - timedelta(days=duration(s["base"]) - 1))
            add(
                "登记观察窗口",
                "observe",
                cohort=s["base"]["cohort"],
                start=str(begin),
                end=str(finish),
                cases=150,
                minutes=1050,
                proof="",
            )
        if last:
            add(
                "更正本期并重采指标",
                "correct",
                **{k: last[k] for k in OBS.split() if k != "proof"},
                proof="",
                reason="",
            )
            add("登记活跃席位", "active", count=min(plan["seats"], 92), proof="")
            if "active" in last:
                add("登记核心功能人数", "core", count=min(last["active"], 76), proof="")
            add("登记质量核验", "quality", passed=last["cases"], critical=0, proof="")
    report = s["analysis"]
    todo = next(
        (
            r
            for r in s["calendar"]["steps"]
            if r["status"] in {"today", "open", "overdue"}
        ),
        None,
    )
    if todo and now >= start:
        add("完成节点 · " + todo["title"], "milestone", step=todo["key"], proof="")
    if report["eligible"]:
        add("测算新增需求", "expand", demand=25, price=120000, proof="")
    existing = {x["risk"] for x in s["actions"] if x["state"] != "closed"}
    risks = [
        r
        for r in report["risk"] + report["gaps"]
        if r not in existing and r not in {"干预已逾期", "干预尚未复验"}
    ]
    if risks:
        add(
            "安排干预",
            "issue",
            risk=risks[0],
            owner=actor,
            due=str(now + timedelta(days=7)),
            remedy="",
        )
    if not existing and not report["gaps"] and now <= end:
        add(
            "登记续约情景",
            "forecast",
            option="retain",
            seats=plan["seats"],
            due=str(min(now + timedelta(days=30), end)),
            next_step="安排客户业务回顾",
            proof="",
        )
    if s["ready"]:
        add("提交独立复核", "submit")
    return menu
