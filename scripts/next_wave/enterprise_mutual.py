"""Customer outcome, joint workback dates and evidence for internal pilot review.

Dates are inclusive local business dates. Recording an excerpt is not a client
signature, a forecast override or an instruction to contact anyone.
"""

from copy import deepcopy
from datetime import timedelta
from unicodedata import normalize
from zoneinfo import ZoneInfo

from enterprise_response import code, live, number, observer, strip, text
from forecast_io import day, ensure, instant
from guarded import digest

ZONES = ("Asia/Shanghai", "Asia/Singapore", "Europe/London", "America/New_York", "UTC")
ROLES = ("决策人", "业务负责人", "技术负责人", "采购负责人", "验收负责人")
COMMANDS = {
    "start": "title due",
    "import_pursuit": "stamp",
    "demo": "",
    "outcome": "objective metric target monthly",
    "baseline": "from_date to_date samples minutes reference",
    "discard_sample": "sample reason",
    "buyer": "role title",
    "calendar": "start zone holidays due",
    "step": "step title owner role output duration",
    "dependencies": "step needs",
    "drop": "step reason",
    "scenario": "step wait",
    "delay": "step wait reason",
    "block": "step reason",
    "resolve": "step note",
    "confirm": "stamp reference excerpt expires",
    "submit": "stamp",
    "review": "stamp verdict note",
    "withdraw": "reason",
    "complete": "step reference note",
    "handoff": "stamp",
    "archive": "reason",
}
READS = {"scenario", "handoff"}


def _scope(ctx):
    return digest(["mutual.1", ctx["space"], ctx["project"], ctx["region"]])


def _label(s, limit=120):
    ensure(text(s, limit) == s.strip() and s.isprintable())
    return s


def _key(s):
    return "".join(normalize("NFKC", s).casefold().split())


def _day(ctx, zone):
    return instant(ctx["now"]).astimezone(ZoneInfo(zone)).date()


def _due(s):
    return instant(s["due"]).astimezone(ZoneInfo(s["zone"])).date()


def _link(ctx):
    p = ctx.get("_pursuit")
    if p and not p["expired"] and instant(p["due"]) > instant(ctx["now"]):
        return {k: p[k] for k in ("id", "title", "stamp", "owner", "due")}
    return None


def _active(ctx, s):
    return (
        s.get("_scope") == _scope(ctx)
        and s["_basis"] == ctx["basis"]
        and live(ctx, s["_leader"])
        and s["owner"] == s["_leader"]["by"]
        and instant(s["_leader"]["at"]) <= instant(ctx["now"])
        and (
            not s.get("events") or instant(s["events"][-1]["at"]) <= instant(ctx["now"])
        )
        and (not s["lead"] or _link(ctx) == s["lead"])
    )


def _calendar(ctx, s, c):
    zone = c["zone"]
    ensure(zone in ZONES)
    first = day(c["start"])
    now = instant(ctx["now"])
    due = instant(c["due"])
    ensure(now < due <= now + timedelta(days=731))
    if s["lead"]:
        ensure(due <= instant(s["lead"]["due"]))
    last = due.astimezone(ZoneInfo(zone)).date()
    ensure(_day(ctx, zone) <= first <= last)
    holidays = c["holidays"]
    ensure(
        type(holidays) is list
        and len(holidays) <= 100
        and len(set(holidays)) == len(holidays)
    )
    ensure(all(first <= day(h) <= last for h in holidays))
    s.update(start=c["start"], due=c["due"], zone=zone, holidays=sorted(holidays))


def _dates(s):
    """Compute inclusive start/end slots and total float on a DAG, also for parallel paths."""
    tasks = s["steps"]
    first = day(s["start"])
    last = _due(s)
    holiday = set(s["holidays"])
    slots = {}
    children = {k: [] for k in tasks}
    todo = set(tasks)
    # A ready set can contain several independent milestones.
    while todo:
        ready = sorted(k for k in todo if set(tasks[k]["needs"]).issubset(slots))
        ensure(ready)
        for k in ready:
            row = tasks[k]
            for parent in row["needs"]:
                children[parent].append(k)
            begin = (
                max((slots[p]["end"] for p in row["needs"]), default=0) + row["wait"]
            )
            slots[k] = {"begin": begin, "end": begin + row["duration"]}
            todo.remove(k)
    span = max((v["end"] for v in slots.values()), default=0)
    cursor = first
    dates = []
    while cursor <= last or len(dates) < span:
        if cursor.weekday() < 5 and cursor.isoformat() not in holiday:
            dates.append(cursor.isoformat())
        cursor += timedelta(days=1)
    capacity = sum(d <= last.isoformat() for d in dates)
    margin = capacity - span
    conflicts = []
    for k in reversed(slots):
        slot = slots[k]
        limit = min(
            (slots[c]["latest"] - tasks[c]["wait"] for c in children[k]),
            default=capacity,
        )
        slot["latest"] = limit - tasks[k]["duration"]
        slot["slack"] = slot["latest"] - slot["begin"]
        slot.update(
            start=dates[slot["begin"]],
            finish=dates[slot["end"] - 1],
            latest_start=dates[slot["latest"]] if slot["latest"] >= 0 else None,
            critical=slot["slack"] == margin,
        )
        for other, interval in slots.items():
            if k < other and tasks[other]["owner"] == tasks[k]["owner"]:
                lo = max(interval["begin"], slot["begin"])
                hi = min(interval["end"], slot["end"])
                if lo < hi:
                    conflicts.append(
                        {
                            "steps": [k, other],
                            "owner": tasks[k]["owner"],
                            "days": hi - lo,
                            "start": dates[lo],
                            "finish": dates[hi - 1],
                        }
                    )
    return {
        "slots": slots,
        "conflicts": conflicts,
        "span": span,
        "capacity": capacity,
        "margin": margin,
        "finish": dates[span - 1] if span else None,
        "critical": [k for k, v in slots.items() if v["critical"]],
    }


def _value(s):
    count = sum(x["samples"] for x in s["samples"].values())
    minutes = sum(x["minutes"] for x in s["samples"].values())
    if not count:
        return None
    # Display the weighted mean, but multiply the exact numerator for projections.
    result = {
        "baseline": round(minutes / count, 3),
        "samples": count,
        "minutes": minutes,
    }
    if goal := s["goal"]:
        delta = minutes - goal["target"] * count
        result.update(
            annual_hours=round(delta * goal["monthly"] * 12 / (count * 60), 2),
            improves=delta > 0 and result["baseline"] > goal["target"],
        )
    return result


def _stamp(s):
    return digest(
        [
            s[k]
            for k in (
                "_scope",
                "_basis",
                "_leader",
                "round",
                "revision",
                "title",
                "lead",
                "goal",
                "samples",
                "buyers",
                "start",
                "zone",
                "holidays",
                "due",
                "steps",
            )
        ]
    )


def _problems(ctx, s, dates):
    issues = []
    if not s["goal"]:
        issues.append("先写清客户要改善什么、用什么指标验收")
    value = _value(s)
    if not value:
        issues.append("补一段已核对的实际耗时样本")
    elif s["goal"] and not value["improves"]:
        issues.append("目标耗时须低于样本均值")
    if "决策人" not in s["buyers"] or len(s["buyers"]) < 2:
        issues.append("补齐决策岗位及至少一个协作岗位")
    if not s.get("approval") and day(s["start"]) < _day(ctx, s["zone"]):
        issues.append("计划开始日已过去，请更新工作日历")
    if not s["steps"]:
        issues.append("添加双方都能检查的里程碑")
    elif not any(row["role"] == "决策人" for row in s["steps"].values()):
        issues.append("至少一步需要客户决策人参与")
    if any(not live(ctx, t["_owner"]) for t in s["steps"].values()):
        issues.append("成员授权变动，请重新指定负责人")
    if any(t.get("block") for t in s["steps"].values()):
        issues.append("先解决未清障碍")
    if dates["margin"] < 0:
        issues.append("排期超出决策窗口，请调整计划")
    if dates["conflicts"]:
        issues.append("同一负责人在并行阶段有冲突，请改派或串行")
    if instant(s["due"]) <= instant(ctx["now"]):
        issues.append("目标时刻已过，请重排")
    return issues


def _confirmed(ctx, s):
    proof = s.get("confirmation")
    return bool(
        proof
        and live(ctx, proof)
        and proof["by"] == s["owner"]
        and proof["stamp"] == _stamp(s)
        and instant(proof["at"]) <= instant(ctx["now"]) < instant(proof["expires"])
    )


def _seal(s):
    return digest([_stamp(s), s["confirmation"], s["submitted"]])


def bridge(ctx, state):
    """A handoff contains the agreed target only. No buyer identities or evidence text."""
    s = state
    if (
        not s.get("approval")
        or ctx["actor"] not in ctx["editors"]
        or not ctx["_tickets"].get(ctx["actor"])
        or not _active(ctx, s)
        or not _confirmed(ctx, s)
        or instant(ctx["now"]) >= instant(s["due"])
        or not live(ctx, s["submitted"])
        or not live(ctx, s["approval"])
        or s["submitted"]["by"] != s["owner"]
        or not instant(s["confirmation"]["at"])
        <= instant(s["submitted"]["at"])
        <= instant(s["approval"]["at"])
        <= instant(ctx["now"])
        or s["approval"]["by"] == s["owner"]
        or s["approval"]["stamp"] != _seal(s)
        or not all(live(ctx, x["_owner"]) for x in s["steps"].values())
    ):
        return None
    stamp = digest([s["approval"], _seal(s)])
    return {
        "id": stamp[:20],
        "stamp": stamp,
        "title": s["title"],
        "owner": s["owner"],
        "due": s["due"],
        "expires": s["confirmation"]["expires"],
        "objective": s["goal"]["objective"],
        "metric": s["goal"]["metric"],
        "baseline": _value(s)["baseline"],
        "target": s["goal"]["target"],
        "unit": "分钟/件",
    }


def _reset(s, reason):
    if s.get("confirmation") or s.get("approval") or s.get("submitted"):
        s["reviews"].append(
            {
                "reason": reason,
                "confirmation": s.pop("confirmation", None),
                "submitted": s.pop("submitted", None),
                "approval": s.pop("approval", None),
            }
        )
    s["revision"] += 1


def _new(ctx, s, c):
    ensure("owner" not in s)
    ensure(ctx["actor"] in ctx["admins"] or c["action"] == "import_pursuit")
    lead = None
    if c["action"] == "import_pursuit":
        lead = _link(ctx)
        ensure(lead and lead["owner"] == ctx["actor"] and lead["stamp"] == c["stamp"])
        title, due = lead["title"], lead["due"]
    elif c["action"] == "demo":
        title = "门店巡检 · 合成演练"
        due = (instant(ctx["now"]) + timedelta(days=24)).isoformat()
    else:
        title, due = _label(c["title"], 160), c["due"]
    s.update(
        _scope=_scope(ctx),
        _basis=ctx["basis"],
        _leader=observer(ctx),
        lead=lead,
        title=title,
        owner=ctx["actor"],
        round=len(s.get("history", [])) + 1,
        revision=1,
        samples={},
        buyers={},
        goal=None,
        steps={},
        reviews=[],
        done={},
        demo=c["action"] == "demo",
        used=s.get("used", []),
        last_note="",
    )
    _calendar(
        ctx,
        s,
        {
            "start": _day(ctx, ZONES[0]).isoformat(),
            "zone": ZONES[0],
            "due": due,
            "holidays": [],
        },
    )
    if s["demo"]:
        for cmd in training(ctx["now"], ctx["actor"]):
            _edit(ctx, s, cmd)


def training(now, owner):
    """Synthetic draft only. Never manufacture an acknowledgement or review."""
    yesterday = instant(now).date() - timedelta(days=1)
    return [
        {
            "action": "outcome",
            "objective": "减少门店巡检报告的人工整理时间",
            "metric": "单店巡检报告平均整理耗时",
            "target": 12,
            "monthly": 240,
        },
        {
            "action": "baseline",
            "from_date": (yesterday - timedelta(days=6)).isoformat(),
            "to_date": yesterday.isoformat(),
            "samples": 40,
            "minutes": 960,
            "reference": "合成样本 · 上周巡检台账",
        },
        {"action": "buyer", "role": "业务负责人", "title": "门店运营经理"},
        {"action": "buyer", "role": "决策人", "title": "区域运营总监"},
        {
            "action": "step",
            "step": "M1",
            "title": "核对样本",
            "owner": owner,
            "role": "业务负责人",
            "output": "双方核对 40 份脱敏记录",
            "duration": 1,
        },
        {
            "action": "step",
            "step": "M2",
            "title": "约定试点",
            "owner": owner,
            "role": "决策人",
            "output": "确定试点门店和复测口径",
            "duration": 1,
        },
        {"action": "dependencies", "step": "M2", "needs": ["M1"]},
    ]


def _edit(ctx, s, c):
    a = c["action"]
    tasks = s["steps"]
    if a == "outcome":
        ensure(not s["samples"] or not s["goal"] or s["goal"]["metric"] == c["metric"])
        s["goal"] = {
            "objective": _label(c["objective"], 240),
            "metric": _label(c["metric"]),
            "target": number(c["target"], 1, 1440),
            "monthly": number(c["monthly"], 1, 10**7),
        }
    elif a == "baseline":
        ensure(s["goal"])
        lo, hi = day(c["from_date"]), day(c["to_date"])
        ensure(lo <= hi <= _day(ctx, s["zone"]) and len(s["samples"]) < 120)
        ref = _label(c["reference"])
        ensure(
            all(
                (c["from_date"] > r["to_date"] or c["to_date"] < r["from_date"])
                and _key(r["reference"]) != _key(ref)
                for r in s["samples"].values()
            )
        )
        n = number(c["samples"], 1, 10**7)
        s["samples"][str(s["revision"])] = {
            "from_date": c["from_date"],
            "to_date": c["to_date"],
            "samples": n,
            "minutes": number(c["minutes"], 1, n * 1440),
            "reference": ref,
        }
    elif a == "discard_sample":
        del s["samples"][code(c["sample"])]
    elif a == "buyer":
        role = c["role"]
        ensure(role in ROLES)
        title = _label(c["title"], 70)
        ensure(
            not any(
                k != role and _key(t) == _key(title) for k, t in s["buyers"].items()
            )
        )
        s["buyers"][role] = title
    elif a == "calendar":
        _calendar(ctx, s, c)
        ensure(
            all(
                day(r["to_date"]) <= _day(ctx, s["zone"]) for r in s["samples"].values()
            )
        )
    elif a == "step":
        k = code(c["step"])
        ensure(k in tasks or len(tasks) < 50)
        ensure(c["role"] in s["buyers"])
        ensure(c["owner"] in ctx["editors"])
        title = _label(c["title"], 90)
        ensure(
            not any(
                k != key and _key(t["title"]) == _key(title) for key, t in tasks.items()
            )
        )
        old = tasks.get(k, {})
        tasks[k] = {
            "title": title,
            "owner": c["owner"],
            "_owner": observer(ctx, c["owner"]),
            "role": c["role"],
            "output": _label(c["output"], 200),
            "duration": number(c["duration"], 1, 30),
            "wait": old.get("wait", 0),
            "needs": old.get("needs", []),
            "block": old.get("block"),
        }
    else:
        k = code(c["step"])
        row = tasks[k]
        if a == "dependencies":
            needs = c["needs"]
            ensure(
                type(needs) is list
                and len(set(needs)) == len(needs)
                and all(code(x) in tasks and x != k for x in needs)
            )
            row["needs"] = sorted(needs)
            _dates(s)
        elif a == "drop":
            ensure(not any(k in other["needs"] for other in tasks.values()))
            del tasks[k]
        elif a == "delay":
            row["wait"] = number(c["wait"], 0, 40)
            row["reschedule"] = {"reason": c["reason"], **observer(ctx)}
        elif a == "block":
            ensure(not row["block"])
            row["block"] = {"reason": c["reason"], **observer(ctx)}
        elif a == "resolve":
            ensure(row["block"])
            row["resolution"] = dict(
                block=row["block"], note=_label(c["note"]), **observer(ctx)
            )
            row["block"] = None
        else:
            raise ValueError("invalid_edit")
    _reset(s, c.get("reason", "计划已修订，请重新确认"))


def _dispatch(ctx, s, c):
    action = c["action"]
    actor = ctx["actor"]
    admin = actor in ctx["admins"]
    if "reason" in c:
        _label(c["reason"])
    if action in {"start", "demo", "import_pursuit"}:
        return _new(ctx, s, c)
    own = actor == s["owner"]
    if action == "archive":
        ensure(
            admin
            or own
            and live(ctx, s["_leader"])
            and s["owner"] == s["_leader"]["by"]
            and instant(s["_leader"]["at"]) <= instant(ctx["now"])
            and (
                not s.get("events")
                or instant(s["events"][-1]["at"]) <= instant(ctx["now"])
            )
        )
        history = s.get("history", [])
        history.append(
            {
                "title": s["title"],
                "round": s["round"],
                "at": ctx["now"],
                "by": actor,
                "reason": c["reason"],
                "result": digest(s.get("approval")),
                "done": len(s["done"]),
            }
        )
        used = s.get("used", [])
        s.clear()
        s.update(_scope=_scope(ctx), history=history, used=used)
        return
    ensure(_active(ctx, s))
    if action == "scenario":
        original = _dates(s)
        s["steps"][code(c["step"])]["wait"] = number(c["wait"], 0, 40)
        trial = _dates(s)
        return {
            "scenario": {
                "margin": trial["margin"],
                "change": original["margin"] - trial["margin"],
                "finish": trial["finish"],
                "conflicts": trial["conflicts"],
                "affected": [
                    k
                    for k in trial["slots"]
                    if original["slots"][k]["finish"] != trial["slots"][k]["finish"]
                ],
            }
        }
    if action == "withdraw":
        ensure((own or admin) and s.get("confirmation"))
        _reset(s, c["reason"])
        s["last_note"] = c["reason"]
        s["reviews"][-1]["done"] = s["done"]
        s["done"] = {}
        return
    if action == "handoff":
        hand = bridge(ctx, s)
        ensure(hand and c["stamp"] == hand["stamp"])
        return {"handoff": hand}
    if action == "complete":
        k = code(c["step"])
        row = s["steps"][k]
        ensure(bridge(ctx, s) and actor == row["owner"] and k not in s["done"])
        ensure(all(p in s["done"] for p in row["needs"]))
        ref = _label(c["reference"])
        ensure(_key(ref) not in s["used"])
        s["used"].append(_key(ref))
        s["done"][k] = dict(reference=ref, note=_label(c["note"]), **observer(ctx))
        return
    if action == "review":
        ensure(actor != s["owner"] and s.get("submitted") and not s.get("approval"))
        ensure(c["stamp"] == _seal(s) and c["verdict"] in ("通过", "退回"))
        note = _label(c["note"])
        if c["verdict"] == "通过":
            ensure(_confirmed(ctx, s) and not _problems(ctx, s, _dates(s)))
            s["approval"] = {**observer(ctx), "stamp": c["stamp"], "note": note}
            return {"handoff": bridge(ctx, s)}
        _reset(s, note)
        s["last_note"] = note
        return
    ensure(own and not s.get("submitted"))
    if action in ("confirm", "submit"):
        ensure(not _problems(ctx, s, _dates(s)) and c["stamp"] == _stamp(s))
        if action == "confirm":
            ensure(not s.get("confirmation"))
            ensure(instant(ctx["now"]) < instant(c["expires"]) <= instant(s["due"]))
            ref = _label(c["reference"])
            ensure(_key(ref) not in s["used"])
            s["used"].append(_key(ref))
            s["confirmation"] = dict(
                reference=ref,
                excerpt=_label(c["excerpt"], 300),
                expires=c["expires"],
                stamp=c["stamp"],
                **observer(ctx),
            )
        else:
            ensure(_confirmed(ctx, s))
            s["submitted"] = observer(ctx)
        return
    _edit(ctx, s, c)


def run(ctx, state, cmd):
    try:
        observer(ctx)
        ensure(not state or state["_scope"] == _scope(ctx))
        a = cmd["action"]
        ensure(a in COMMANDS and set(cmd) == {"action", *COMMANDS[a].split()})
        ensure(a in READS or not ctx.get("readonly"))
        ensure(
            not state.get("events")
            or instant(state["events"][-1]["at"]) <= instant(ctx["now"])
        )
        shadow = deepcopy(state)
        result = _dispatch(ctx, shadow, cmd)
        if a not in READS:
            shadow.setdefault("events", []).append(
                {
                    "action": a,
                    "at": ctx["now"],
                    "by": ctx["actor"],
                    "reason": cmd.get("reason", ""),
                    "digest": digest(cmd),
                }
            )
            state.clear()
            state.update(shadow)
        return {"action": a, **strip(result or {})}
    except (KeyError, TypeError, AttributeError, ValueError, IndexError, OverflowError):
        raise ValueError("invalid_mutual_operation") from None


def visible(ctx, state):
    observer(ctx)
    if not state:
        return {}
    s = state
    ensure(s["_scope"] == _scope(ctx))
    public = {"history": s.get("history", [])}
    if "owner" not in s:
        return strip(public)
    if not _active(ctx, s):
        return {
            **public,
            "phase": "stale",
            "issues": [
                "项目依据、授权或记录时间不匹配。请先核对系统时间及来源，再决定是否归档重建。"
            ],
        }
    dates = _dates(s)
    issues = _problems(ctx, s, dates)
    hand = bridge(ctx, s)
    confirmed = _confirmed(ctx, s)
    phase = "draft"
    if s.get("confirmation"):
        phase = "confirmed" if confirmed else "invalid"
    if s.get("submitted") and confirmed:
        phase = "review"
    if s.get("approval"):
        phase = "approved" if hand else "invalid"
    if phase == "invalid":
        issues.append("原确认或核准已失效，请撤回旧依据再复核")
    today = _day(ctx, s["zone"]).isoformat()
    overdue = [
        k
        for k, x in dates["slots"].items()
        if k not in s["done"] and today > x["finish"]
    ]
    return strip(
        {
            **public,
            **{k: v for k, v in s.items() if k not in {"used", "events", "lead"}},
            "phase": phase,
            "value": _value(s),
            "dates": dates,
            "issues": issues,
            "overdue": overdue,
            "handoff": hand,
            "stamp": _stamp(s),
            "seal": _seal(s) if s.get("submitted") else None,
            "linked": bool(s["lead"]),
            "roles": list(ROLES),
            "zones": list(ZONES),
        }
    )


def examples(ctx, s):
    out = []
    actor = ctx["actor"]
    admin = actor in ctx["admins"]

    def add(label, action, **values):
        if ctx.get("readonly") and action not in READS:
            return
        out.append({"label": label, "cmd": {"action": action, **deepcopy(values)}})

    if not s.get("phase"):
        p = _link(ctx)
        if p and p["owner"] == actor:
            add("从已核商机建立计划", "import_pursuit", stamp=p["stamp"])
        if admin:
            add(
                "新建独立计划",
                "start",
                title=ctx["_source"]["title"][:160],
                due=(instant(ctx["now"]) + timedelta(days=30))
                .replace(microsecond=0)
                .isoformat(),
            )
            add("载入协作演练", "demo")
        return out
    phase = s["phase"]
    own = actor == s.get("owner")
    if admin or own:
        add("归档并结束本轮", "archive", reason="")
    if phase == "stale":
        return out
    if (admin or own) and s.get("confirmation"):
        add("撤回客户依据", "withdraw", reason="")
    for k, t in s["steps"].items():
        add(
            "试算等待影响",
            "scenario",
            step=k,
            wait=t["wait"] + 1 if t["wait"] < 40 else 40,
        )
        if (
            s["handoff"]
            and actor == t["owner"]
            and k not in s["done"]
            and all(p in s["done"] for p in t["needs"])
        ):
            add("登记实际交付", "complete", step=k, reference="", note="")
    if s["handoff"]:
        add("查看验证交接单", "handoff", stamp=s["handoff"]["stamp"])
    if not own and phase == "review":
        if not s["issues"]:
            add("核准交接", "review", stamp=s["seal"], verdict="通过", note="")
        add("退回修改", "review", stamp=s["seal"], verdict="退回", note="")
    if not own or s.get("submitted"):
        return out
    if not s["issues"]:
        if phase == "confirmed":
            add("交同事复核", "submit", stamp=s["stamp"])
        if phase == "draft":
            add(
                "登记客户依据",
                "confirm",
                reference="",
                excerpt="",
                expires=s["due"],
                stamp=s["stamp"],
            )
    add(
        "更新业务目标" if s["goal"] else "登记业务目标",
        "outcome",
        **(s["goal"] or {"objective": "", "metric": "", "target": 0, "monthly": 0}),
    )
    end = _day(ctx, s["zone"]) - timedelta(days=1)
    add(
        "添加历史样本",
        "baseline",
        from_date=(end - timedelta(days=6)).isoformat(),
        to_date=end.isoformat(),
        samples=0,
        minutes=0,
        reference="",
    )
    for k in s["samples"]:
        add("移除样本", "discard_sample", sample=k, reason="")
    add(
        "登记或更新客户岗位",
        "buyer",
        role=next((r for r in ROLES if r not in s["buyers"]), ROLES[0]),
        title="",
    )
    add(
        "调整工作日历",
        "calendar",
        start=s["start"],
        zone=s["zone"],
        holidays=s["holidays"],
        due=s["due"],
    )
    if s["buyers"] and len(s["steps"]) < 50:
        ident = next(f"M{i}" for i in range(1, 52) if f"M{i}" not in s["steps"])
        add(
            "添加里程碑",
            "step",
            step=ident,
            title="",
            owner=actor,
            role=min(s["buyers"]),
            output="",
            duration=1,
        )
    for k, t in s["steps"].items():
        add(
            "修改里程碑",
            "step",
            step=k,
            **{a: t[a] for a in ("title", "owner", "role", "output", "duration")},
        )
        if len(s["steps"]) > 1:
            add("调整依赖", "dependencies", step=k, needs=t["needs"])
        add("重排等待时间", "delay", step=k, wait=t["wait"], reason="")
        if t["block"]:
            add("记录解决办法", "resolve", step=k, note="")
        else:
            add("登记障碍", "block", step=k, reason="")
        if not any(k in x["needs"] for x in s["steps"].values()):
            add("删除里程碑", "drop", step=k, reason="")
    return out
