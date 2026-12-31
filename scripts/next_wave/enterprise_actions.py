"""Cross-project reading, per-project decisions. State is never written to another project."""

import math
import re
from collections import Counter
from copy import deepcopy
from datetime import timedelta

from enterprise_library import clean
from forecast_io import ensure, instant
from guarded import digest

READS = {"handover", "history"}
LABELS = {
    "sourcing": "订阅雷达",
    "pursuit": "商机资格",
    "strategy": "竞标策略",
    "response": "应标签收",
    "fulfil": "履约复盘",
    "success": "客户成功",
    "library": "经验发布",
}
NEW_STAGES = {
    "fieldcheck": "同题检验",
    "calibration": "反馈学习",
    "practicum": "新人试用",
    "vocabulary": "项目术语",
    "finder": "找经验",
    "trace": "项目查证",
    "briefing": "岗位交接",
    "scope": "需求变更",
    "estimate": "变更报价",
    "signoff": "变更验收",
    "variance": "变更复盘",
    "mutual": "客户计划",
    "pilot": "售前验证",
    "rollout": "分批上线",
    "outlook": "经营预测",
}
PHASES = {
    "new": "待认领",
    "returned": "待改派",
    "active": "办理中",
    "submitted": "待复核",
    "closed": "已验收",
    "stale": "需重建",
}
SCHEMA = {
    "delegate": "stage stamp title owner due",
    "claim": "",
    "return_work": "reason",
    "move": "owner due reason",
    "delay": "due reason",
    "settle": "approve note",
    "escalate": "reason",
    "submit_work": "result proof",
    "inspect": "approve note proof",
    "rebase": "owner due reason title stamp",
    "history": "",
    "handover": "",
}


def bind(c):
    return digest([c["space"], c["region"], c["project"]])


def version(c, stage):
    return c["_milestones"][stage]["stamp"]


def current(c, t):
    return (
        t["stage"] in c["_milestones"]
        and version(c, t["stage"]) == t["source"]
        and t["basis"] == c["basis"]
        and t["reviewer"] in c["admins"]
        and t["owner"] not in c["admins"]
        and all(
            who in c["editors"] and pin and c["_tickets"].get(who) == pin
            for who, pin in t["grants"].items()
        )
    )


def person(c, who):
    ensure(who in c["editors"] and c["_tickets"].get(who))
    return c["_tickets"][who]


def date(c, due):
    ensure(type(due) is str and len(due) <= 40)
    t = instant(due)
    ensure(instant(c["now"]) < t <= instant(c["now"]) + timedelta(days=366))
    return t.isoformat()


def due_state(now, due):
    minutes = math.ceil((instant(due) - instant(now)).total_seconds() / 60)
    return (
        "已逾期" if minutes <= 0 else "24 小时内" if minutes <= 1440 else "计划中"
    ), minutes


def priority(t):
    return (
        {
            "已逾期": 0,
            "24 小时内": 1,
            "待改派": 2,
            "待复核": 3,
            "需重建": 4,
            "计划中": 5,
            "已验收": 6,
        }[t["priority"]],
        t["minutes"] if t["minutes"] is not None else 0,
        t["id"],
    )


def project(c, s):
    ensure(not s or s["scope"] == bind(c))
    person(c, c["actor"])
    items = []
    for tid, t in s.get("tasks", {}).items():
        if t["stage"] not in c["_milestones"]:
            continue
        valid = current(c, t)
        phase = t["phase"] if valid or t["phase"] == "closed" else "stale"
        participant = valid and c["actor"] in (t["owner"], t["reviewer"])
        reviewer = (
            t["reviewer"]
            if t["reviewer"] in c["admins"]
            else next(iter(c["admins"]), None)
        )
        assigned = (
            reviewer
            if phase in {"submitted", "returned", "stale"} or t.get("delay")
            else (t["owner"] if valid else None)
        )
        due = t["due"] if valid else None
        urgency, mins = due_state(c["now"], due) if due else ("需重建", None)
        if phase == "closed":
            urgency = "已验收"
            mins = None
        elif urgency == "计划中" and (
            phase in ("submitted", "returned") or t.get("delay")
        ):
            urgency = "待改派" if phase == "returned" else "待复核"
        items.append(
            {
                "id": tid,
                "title": t["title"] if valid else "项目依据或成员权限发生变化",
                "phase": phase,
                "status": "待复核" if valid and t.get("delay") else PHASES[phase],
                "stage": t["stage"],
                "module": c["_milestones"][t["stage"]]["label"],
                "owner": t["owner"] if valid else None,
                "reviewer": reviewer,
                "assigned": assigned,
                "name": c["names"].get(assigned, "待确认"),
                "mine": c["actor"] == assigned,
                "due": due,
                "priority": urgency,
                "minutes": mins,
                "version": t["version"],
                "escalated": valid and bool(t.get("escalated")),
                "delay": t.get("delay")
                if participant
                else ({"pending": True} if valid and t.get("delay") else None),
                "message": t["events"][-1].get("message") if participant else None,
                # Escalation may be newer than the submission under review.
                "result": next(
                    (
                        event["message"]
                        for event in reversed(t["events"])
                        if event["cycle"] == t["cycle"]
                        and event["action"] == "submit_work"
                        and event.get("proof") == t["receipt"]
                    ),
                    None,
                )
                if participant and phase == "submitted"
                else None,
                "receipt": t.get("receipt")
                if participant and phase == "submitted"
                else None,
            }
        )
    return sorted(items, key=priority)


def summary(c, s):
    minimal = []
    for row in project(c, s):
        if row["phase"] != "closed":
            minimal.append(
                {
                    k: row[k]
                    for k in (
                        "id",
                        "mine",
                        "title",
                        "stage",
                        "module",
                        "status",
                        "priority",
                        "name",
                        "due",
                        "minutes",
                    )
                }
            )
    return {
        "project": c["project"],
        "title": c["_source"]["title"],
        "tasks": minimal,
        "home": False,
    }


def workload(tasks):
    counts = {}
    for row in tasks:
        if row["phase"] == "closed":
            continue
        slot = counts.setdefault(
            row["assigned"], {"name": row["name"], "total": 0, "late": 0, "review": 0}
        )
        slot["total"] += 1
        slot["late"] += int(row["priority"] == "已逾期")
        slot["review"] += int(row["phase"] == "submitted" or bool(row["delay"]))
    return sorted(counts.values(), key=lambda x: (-x["late"], -x["total"], x["name"]))


def visible(c, s):
    items = project(c, s)
    portfolio = c.get("_portfolio", {"projects": [], "limited": False})
    here = summary(c, s)
    queue = []
    for p in [here, *portfolio["projects"]]:
        for task in p["tasks"]:
            queue.append(
                {
                    **task,
                    "project": p["project"],
                    "project_title": p["title"],
                    "here": p is here,
                }
            )
    queue.sort(key=priority)
    return {
        "items": items,
        "queue": queue,
        "limited": portfolio["limited"],
        "projects": 1 + len(portfolio["projects"]),
        "load": workload(items),
        "stages": list(c["_milestones"].values()),
        "counts": dict(Counter(row["priority"] for row in queue)),
    }


def run(c, s, cmd):
    ensure(
        type(cmd) is dict
        and cmd.get("action") in SCHEMA
        and (not s or bind(c) == s["scope"])
    )
    who = c["actor"]
    person(c, who)
    a = cmd["action"]
    fields = set(SCHEMA[a].split()) | {"action"}
    if a not in ("delegate", "handover"):
        fields.update(("id", "version"))
    ensure(fields == set(cmd))
    if a == "handover":
        rows = [t for t in summary(c, s)["tasks"] if t["mine"]]
        return {
            "handover": {
                "generated": c["now"],
                "project": c["_source"]["title"],
                "open": rows,
                "digest": digest(rows),
                "internal_only": True,
            }
        }
    staging = deepcopy(s) or {"scope": bind(c), "tasks": {}}
    tasks = staging["tasks"]
    admin = who in c["admins"]
    note = (
        clean(cmd["reason"])
        if "reason" in cmd
        else clean(cmd["note"])
        if "note" in cmd
        else ""
    )
    if a == "delegate":
        stage = cmd["stage"]
        ensure(stage in c["_milestones"])
        stamp = version(c, stage)
        ensure(admin and stamp == cmd["stamp"] and len(tasks) < 150)
        title = clean(cmd["title"], 120)
        key = digest([bind(c), stage, title.casefold(), stamp])[:20]
        ensure(
            key not in tasks
            and not any(
                x["stage"] == stage
                and x["source"] == stamp
                and x["title"].casefold() == title.casefold()
                for x in tasks.values()
            )
        )
        t = tasks[key] = {"stage": stage, "title": title, "version": 0, "events": []}
    else:
        key = cmd["id"]
        ensure(key in tasks)
        t = tasks[key]
        ensure(type(cmd["version"]) is int and cmd["version"] == t["version"])
        fresh = current(c, t)
        ensure(t["stage"] in c["_milestones"])
        phase = t["phase"]
        if a == "history":
            ensure(fresh and who in (t["owner"], t["reviewer"]))
            return {
                "history": [
                    {k: v for k, v in e.items() if k != "proof"}
                    for e in t["events"]
                    if e["cycle"] == t["cycle"]
                ]
            }
        ensure((not fresh) == (a == "rebase") and phase != "closed")
        if a == "rebase":
            ensure(cmd["stamp"] == version(c, t["stage"]))
            t["title"] = clean(cmd["title"], 120)
            ensure(
                not any(
                    x is not t
                    and x["stage"] == t["stage"]
                    and x["source"] == cmd["stamp"]
                    and x["title"].casefold() == t["title"].casefold()
                    for x in tasks.values()
                )
            )
        owner = t["owner"] == who
        reviewer = t["reviewer"] == who and admin
    if a in ("delegate", "move", "rebase"):
        ensure(admin and (a != "move" or phase in {"new", "returned", "active"}))
        new = cmd["owner"]
        ensure(new != who and new not in c["admins"])
        if a == "move":
            ensure(reviewer and (phase == "returned" or new != t["owner"]))
        for field in ("receipt", "delay", "escalated"):
            t.pop(field, None)
        t.update(
            owner=new,
            reviewer=who,
            grants={who: person(c, who), new: person(c, new)},
            phase="new",
            due=date(c, cmd["due"]),
            basis=c["basis"],
            source=version(c, t["stage"]),
            cycle=t.get("cycle", 0) + 1,
        )
    elif a in {"claim", "return_work"}:
        ensure(owner and phase == "new")
        t["phase"] = "active" if a == "claim" else "returned"
    elif a == "delay":
        ensure(owner and phase == "active" and not t.get("delay"))
        requested = date(c, cmd["due"])
        ensure(instant(requested) > instant(t["due"]))
        t["delay"] = {"due": requested, "reason": note}
    elif a == "settle":
        ensure(
            reviewer
            and phase == "active"
            and t.get("delay")
            and type(cmd["approve"]) is bool
        )
        delayed = t.pop("delay")
        if cmd["approve"]:
            t["due"] = date(c, delayed["due"])
            t.pop("escalated", None)
    elif a == "escalate":
        ensure(
            (owner or reviewer)
            and phase in ("new", "active", "submitted")
            and not t.get("escalated")
            and instant(c["now"]) >= instant(t["due"])
        )
        t["escalated"] = c["now"]
    elif a in ("submit_work", "inspect"):
        proof = cmd["proof"]
        ensure(type(proof) is str and re.fullmatch("[a-f0-9]{64}", proof))
        ensure(
            not any(
                e.get("proof") == proof for row in tasks.values() for e in row["events"]
            )
        )
        if a == "submit_work":
            ensure(owner and phase == "active" and not t.get("delay"))
            note = clean(cmd["result"])
            t["phase"] = "submitted"
            t["receipt"] = proof
        else:
            ensure(reviewer and phase == "submitted" and type(cmd["approve"]) is bool)
            t["phase"] = "closed" if cmd["approve"] else "active"
            t.pop("receipt")
    else:
        raise ValueError("unknown_action")
    ensure(len(t["events"]) < 100)
    t["version"] += 1
    t["events"].append(
        dict(
            action=a,
            actor=who,
            when=c["now"],
            phase=t["phase"],
            message=note,
            due=t["due"],
            cycle=t["cycle"],
            **{k: cmd[k] for k in ("proof", "approve") if k in cmd},
        )
    )
    s.update(staging)
    return {"id": key, "version": t["version"], "status": t["phase"]}


def examples(c, s):
    out = []

    def add(label, action, **kw):
        out.append({"label": label, "cmd": dict(action=action, **kw)})

    who = c["actor"]
    admin = who in c["admins"]
    person_id = next((x for x in c["editors"] if x not in c["admins"]), None)
    tomorrow = (instant(c["now"]) + timedelta(hours=8)).isoformat()
    if admin and person_id:
        target = next(
            (x for x in s["stages"] if x["started"] and not x["ready"]), s["stages"][0]
        )
        add(
            "派发行动",
            "delegate",
            stage=target["module"],
            stamp=target["stamp"],
            title=target["hint"],
            owner=person_id,
            due=tomorrow,
        )
    add("生成我的交班清单", "handover")
    for row in s["items"]:
        kw = {"id": row["id"], "version": row["version"]}
        owner = row["owner"] == who
        reviewer = admin and row["reviewer"] == who
        phase = row["phase"]
        if phase == "closed" and not row["owner"]:
            continue
        if phase == "stale":
            if admin and person_id:
                add(
                    "按新依据重建",
                    "rebase",
                    stamp=version(c, row["stage"]),
                    title="",
                    owner=person_id,
                    due=tomorrow,
                    reason="",
                    **kw,
                )
            continue
        if not (owner or reviewer):
            continue
        add("核对办理历史", "history", **kw)
        if owner and phase == "new":
            add("认领行动", "claim", **kw)
            add("说明原因并退回", "return_work", reason="", **kw)
        if (
            reviewer
            and phase in ("new", "returned", "active")
            and (phase == "returned" or len(c["editors"]) > 2)
        ):
            add("重新指派", "move", owner=person_id, due=tomorrow, reason="", **kw)
        if owner and phase == "active" and not row["delay"]:
            add("提交办理结果", "submit_work", result="", proof="", **kw)
            add(
                "申请延期",
                "delay",
                due=(
                    max(instant(row["due"]), instant(c["now"])) + timedelta(days=1)
                ).isoformat(),
                reason="",
                **kw,
            )
        if reviewer and (phase == "submitted" or row["delay"]):
            for approve in (True, False):
                if row["delay"]:
                    if approve and instant(row["delay"]["due"]) <= instant(c["now"]):
                        continue
                    add(
                        "同意延期" if approve else "驳回延期",
                        "settle",
                        approve=approve,
                        note="",
                        **kw,
                    )
                else:
                    add(
                        "验收通过" if approve else "退回重做",
                        "inspect",
                        approve=approve,
                        note="",
                        proof="",
                        **kw,
                    )
        if (
            phase in ("new", "active", "submitted")
            and not row["escalated"]
            and instant(c["now"]) >= instant(row["due"])
        ):
            add("登记逾期升级", "escalate", reason="", **kw)
    return out
