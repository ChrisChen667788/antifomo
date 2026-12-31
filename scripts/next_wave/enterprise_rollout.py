"""Project-local rollout ledger. Records attestations only. No live deploy or revert."""

from copy import deepcopy
from datetime import timedelta
from unicodedata import normalize

from enterprise_response import live, number, observer, strip, text
from forecast_io import ensure, instant
from guarded import digest

READS = {"receipt"}
COMMANDS = {
    "start": "title reviewer units",
    "import_pilot": "stamp reviewer units",
    "batch": "name count owner",
    "undo_batch": "batch reason",
    "reassign": "batch owner reason",
    "blackout": "start end reason",
    "unblock": "index reason",
    "schedule": "batch start end",
    "plan": "batch version fallback procedure rto",
    "check": "batch item passed proof",
    "training": "batch expected qualified proof",
    "threshold": "batch seconds minimum error_bps p95_ms",
    "drill": "batch success elapsed proof",
    "submit": "batch",
    "review": "batch stamp approve note",
    "begin": "batch proof",
    "observe": "batch requests failures latency proof",
    "stop": "batch reason",
    "rollback": "batch version elapsed proof",
    "recheck": "batch stamp approve note proof",
    "restart": "batch remedy",
    "accept": "batch stamp approve note proof",
    "handoff": "duty outstanding",
    "receive": "stamp approve note proof",
    "receipt": "stamp",
    "withdraw": "reason",
}
CHECKS = ("环境", "监测", "备份")
RUNNING = {"observing", "measured"}


def _scope(ctx):
    return digest(["rollout.1", ctx["space"], ctx["region"], ctx["project"]])


def _source(ctx):
    ref = ctx.get("_pilot")
    if ref and ("expires" not in ref or instant(ctx["now"]) < instant(ref["expires"])):
        return {k: ref[k] for k in ("stamp", "title")}


def _line(value, limit=120):
    ensure(text(value, limit) == value.strip() and value.isprintable())
    return value


def _fold(s):
    return "".join(normalize("NFKC", s).casefold().split())


def _not_future(ctx, s):
    return not s.get("audit") or instant(s["audit"][-1]["at"]) <= instant(ctx["now"])


def _active(ctx, s):
    return bool(
        s.get("leader")
        and ctx["actor"] in ctx["editors"]
        and ctx["_tickets"].get(ctx["actor"])
        and _not_future(ctx, s)
        and s["scope"] == _scope(ctx)
        and s["basis"] == ctx["basis"]
        and s["leader"]["by"] in ctx["admins"]
        and live(ctx, s["leader"])
        and live(ctx, s["reviewer"])
        and (not s["source"] or s["source"] == _source(ctx))
        and all(live(ctx, b["operator"]) for b in s["batches"])
    )


def bridge(ctx, state):
    if not _active(ctx, state) or state["phase"] != "accepted":
        return None
    return {
        "title": state["title"],
        "stamp": digest(state),
        "batches": len(state["batches"]),
        "units": state["units"],
    }


def _stamp(s, b):
    # Couple the attestation to this batch, its explicit scope and this attempt.
    # Updating a later cohort cannot invalidate the receipt of an earlier one.
    return digest([s["scope"], s["cycle"], s["basis"], s["source"], s["reviewer"], b])


def _phase(now, b):
    if b["phase"] in RUNNING and now >= instant(b["window"]["end"]):
        return "timeout"
    return b["phase"]


def _range(start, end):
    a, z = instant(start), instant(end)
    ensure(a < z)
    return a, z


def _overlaps(w, a, z):
    return instant(w["start"]) < z and a < instant(w["end"])


def _has_room(now, b):
    w = b.get("window")
    return bool(
        w
        and max(now, instant(w["start"]))
        + timedelta(seconds=b.get("threshold", {}).get("seconds", 0))
        < instant(w["end"])
    )


def _remaining(s):
    return s["units"] - sum(b["count"] for b in s["batches"])


def _blockers(now, s, b):
    out = []
    if _remaining(s):
        out.append("站点尚未分配完")
    if not _has_room(now, b):
        out.append("需设置足够长的有效窗口")
    if not b.get("threshold"):
        out.append("缺少灰度标准")
    if not b.get("plan"):
        out.append("缺少回滚预案")
    for name in CHECKS:
        if not b["checks"].get(name, {}).get("passed"):
            out.append(f"{name}未就绪")
    if not b.get("training"):
        out.append("未登记培训")
    elif b["training"]["missing"]:
        out.append(f"还有 {b['training']['missing']} 人未通过实操")
    if not b.get("drill", {}).get("passed"):
        out.append("恢复演练未通过")
    return out


def _previous(s, b):
    return all(x["phase"] == "accepted" for x in s["batches"][: b["id"] - 1])


def _reset_batch(b):
    b.update(phase="draft", checks={}, observations=[], changes=[])


def _schedule(now, s, b, cmd):
    ensure(b["phase"] in {"draft", "submitted", "approved"})
    w = {k: cmd[k] for k in ("start", "end")}
    start, end = _range(**w)
    ensure(now < end <= now + timedelta(days=3650) and w != b.get("window"))
    ensure(not any(_overlaps(row, start, end) for row in s["blackouts"]))
    for other in s["batches"]:
        if other["id"] == b["id"] or not other.get("window"):
            continue
        if other["id"] < b["id"]:
            ensure(instant(other["window"]["end"]) <= start)
        else:
            ensure(end <= instant(other["window"]["start"]))
    if "window" in b:
        b["changes"].append({"previous": b["window"], "status": b["phase"]})
    b.update(window=w, phase="draft")


def _start(ctx, s, c, actor):
    ensure(ctx["actor"] in ctx["admins"] and not s.get("leader"))
    ensure(isinstance(c["reviewer"], str) and c["reviewer"] != ctx["actor"])
    ref = None
    if c["action"] == "import_pilot":
        ref = _source(ctx)
        ensure(ref and ref["stamp"] == c["stamp"])
        title = text(ref["title"], 512)
    else:
        title = _line(c["title"])
    s.update(
        title=title,
        units=number(c["units"], 1, 100000),
        cycle=len(s.get("archive", [])) + 1,
        phase="active",
        leader=actor,
        reviewer=observer(ctx, c["reviewer"]),
        scope=_scope(ctx),
        basis=ctx["basis"],
        source=ref,
        batches=[],
        blackouts=[],
        audit=[],
        handoffs=[],
    )


def _add_batch(ctx, s, c):
    count = number(c["count"], 1, _remaining(s))
    name = _line(c["name"], 80)
    ensure(
        isinstance(c["owner"], str)
        and c["owner"] != s["reviewer"]["by"]
        and len(s["batches"]) < 50
    )
    # The last slot must consume the remainder so a full plan remains submittable.
    ensure(len(s["batches"]) < 49 or count == _remaining(s))
    ensure(all(_fold(name) != _fold(item["name"]) for item in s["batches"]))
    row = {
        "id": len(s["batches"]) + 1,
        "name": name,
        "operator": observer(ctx, c["owner"]),
        "first": s["units"] - _remaining(s) + 1,
        "count": count,
        "history": [],
    }
    _reset_batch(row)
    s["batches"].append(row)


def _blackout(s, now, c):
    _line(c["reason"], 300)
    if c["action"] == "unblock":
        i = number(c["index"], 1, len(s["blackouts"]))
        s["blackouts"].pop(i - 1)
        return
    a, z = _range(c["start"], c["end"])
    ensure(z > now and len(s["blackouts"]) < 50)
    ensure(not any(_overlaps(w, a, z) for w in s["blackouts"]))
    ensure(
        not any("window" in b and _overlaps(b["window"], a, z) for b in s["batches"])
    )
    s["blackouts"].append({k: c[k] for k in ("start", "end", "reason")})


def _draft(s, b, c, actor):
    action = c["action"]
    ensure(b["phase"] == "draft")
    if action == "plan":
        ensure(_fold(_line(c["version"])) != _fold(_line(c["fallback"])))
        if b.get("plan") and b["plan"]["version"] != c["version"]:
            b["checks"] = {}
            b.pop("training", None)
        b["plan"] = {
            "version": c["version"],
            "fallback": c["fallback"],
            "procedure": text(c["procedure"], 800),
            "rto": number(c["rto"], 1, 86400),
        }
        b.pop("drill", None)
    elif action == "threshold":
        b["threshold"] = {
            "minimum": number(c["minimum"], 1, 10**9),
            "error_bps": number(c["error_bps"], 0, 9999),
            "seconds": number(c["seconds"], 1, 30 * 86400),
            "p95_ms": number(c["p95_ms"], 1, 3600000),
        }
    elif action == "check":
        ensure(c["item"] in CHECKS and type(c["passed"]) is bool)
        b["checks"][c["item"]] = {**actor, "passed": c["passed"], "proof": c["proof"]}
    elif action == "training":
        expected = number(c["expected"], 1, 10**6)
        qualified = number(c["qualified"], 0, expected)
        b["training"] = {
            **actor,
            "expected": expected,
            "qualified": qualified,
            "missing": expected - qualified,
            "proof": c["proof"],
        }
    elif action == "drill":
        ensure(type(c["success"]) is bool)
        elapsed = number(c["elapsed"], 1, 7 * 86400)
        b["drill"] = {
            **actor,
            "proof": c["proof"],
            "elapsed": elapsed,
            "passed": c["success"] and elapsed <= b["plan"]["rto"],
        }
    else:
        ensure(action == "submit" and not _blockers(instant(actor["at"]), s, b))
        b.update(phase="submitted", submitted=actor)


def _observe(now, b, c):
    rules = b["threshold"]
    requests = number(c["requests"], 0, 10**9)
    failures = number(c["failures"], 0, requests)
    p95 = number(c["latency"], 0 if requests == 0 else 1, 3600000 if requests else 0)
    failures_list = []
    if failures * 10000 > rules["error_bps"] * requests:
        failures_list.append("失败率超限")
    if p95 > rules["p95_ms"]:
        failures_list.append("P95 延迟超限")
    waiting = []
    if requests < rules["minimum"]:
        waiting.append("使用量不足")
    if now < instant(b["until"]):
        waiting.append("未满观察期")
    row = {
        "at": now.isoformat(),
        "requests": requests,
        "failures": failures,
        "latency": p95,
        "proof": c["proof"],
        "reasons": failures_list or waiting,
    }
    b["observations"].append(row)
    if failures_list:
        b.update(phase="halted", incident="、".join(failures_list))
    else:
        b["phase"] = "observing" if waiting else "measured"


def _restart(b, reason):
    previous = b.pop("history")
    previous.append(dict(b))
    keep = {k: b[k] for k in ("id", "first", "count", "name", "operator")}
    b.clear()
    b.update(**keep, history=previous, remedy=text(reason, 500))
    _reset_batch(b)


def _can_undo(s):
    return all(
        b["phase"] == "draft" and not b["history"] and not b.get("submitted")
        for b in s["batches"]
    )


def _batch_action(ctx, s, b, c, actor):
    now = instant(actor["at"])
    uid, a = actor["by"], c["action"]
    owner = uid == b["operator"]["by"]
    lead = uid == s["leader"]["by"]
    review = uid == s["reviewer"]["by"]
    phase = _phase(now, b)
    if a in ("review", "accept", "recheck"):
        ensure(review and c["stamp"] == _stamp(s, b))
        ensure(type(c["approve"]) is bool)
        note = {
            **actor,
            "note": text(c["note"], 500),
            "approve": c["approve"],
            "action": a,
            "stamp": c["stamp"],
        }
        if "proof" in c:
            note["proof"] = c["proof"]
        if a == "review":
            ensure(
                phase == "submitted" and (not c["approve"] or not _blockers(now, s, b))
            )
            b["phase"] = "approved" if c["approve"] else "draft"
        elif a == "accept":
            ensure(phase == "measured")
            b["phase"] = "accepted" if c["approve"] else "observing"
        else:
            ensure(phase == "recovering")
            b["phase"] = "recovered" if c["approve"] else "halted"
        b["changes"].append(note)
    elif a == "undo_batch":
        ensure(lead and b is s["batches"][-1] and _can_undo(s))
        s.setdefault("removed", []).append(
            {
                "stamp": _stamp(s, b),
                "reason": text(c["reason"], 300),
                **actor,
            }
        )
        s["batches"].pop()
    elif a == "reassign":
        ensure(lead and phase in {"draft", "submitted", "approved"})
        ensure(
            isinstance(c["owner"], str)
            and c["owner"] not in {b["operator"]["by"], s["reviewer"]["by"]}
        )
        b["changes"].append(
            {
                "action": "reassign",
                "note": text(c["reason"], 300),
                "former": b["operator"]["by"],
                "next": c["owner"],
                **actor,
            }
        )
        b.update(operator=observer(ctx, c["owner"]), phase="draft", checks={})
        for field in ("training", "drill", "submitted"):
            b.pop(field, None)
    elif a == "schedule":
        ensure(lead)
        if s.get("source") and (expires := ctx["_pilot"].get("expires")):
            ensure(instant(c["end"]) <= instant(expires))
        _schedule(now, s, b, c)
    elif a == "begin":
        ensure(owner and phase == "approved" and _previous(s, b))
        ensure(not _blockers(now, s, b) and instant(b["window"]["start"]) <= now)
        until = (now + timedelta(seconds=b["threshold"]["seconds"])).isoformat()
        b.update(phase="observing", began=actor, launch=c["proof"], until=until)
    elif a == "observe":
        ensure(owner and phase in RUNNING)
        _observe(now, b, c)
    elif a == "stop":
        ensure((owner or lead or review) and phase in RUNNING)
        b.update(phase="halted", incident=text(c["reason"], 500))
    elif a == "rollback":
        ensure(owner and phase in {"halted", "timeout"})
        ensure(c["version"] == b["plan"]["fallback"])
        if phase == "timeout":
            b["incident"] = "已超出变更窗口"
        elapsed = number(c["elapsed"], 1, 30 * 86400)
        b.setdefault("restores", []).append(
            {
                **actor,
                "elapsed": elapsed,
                "proof": c["proof"],
                "version": c["version"],
                "overdue": elapsed > b["plan"]["rto"],
            }
        )
        b["phase"] = "recovering"
    elif a == "restart":
        ensure(lead and phase == "recovered")
        _restart(b, c["remedy"])
    else:
        ensure(lead if a in {"plan", "threshold"} else owner)
        _draft(s, b, c, actor)


def _dispatch(ctx, s, c, actor):
    action = c["action"]
    if action in ("start", "import_pilot"):
        return _start(ctx, s, c, actor)
    if action == "withdraw":
        ensure(actor["by"] in ctx["admins"] and s.get("leader"))
        old = {
            "digest": digest(s),
            "cycle": s["cycle"],
            "at": actor["at"],
            "by": actor["by"],
            "reason": text(c["reason"], 300),
        }
        carry = {k: s.get(k, []) for k in ("archive", "used")}
        carry["archive"].append(old)
        s.clear()
        s.update(scope=_scope(ctx), **carry)
        return
    ensure(_active(ctx, s))
    if action == "receipt":
        reference = bridge(ctx, s)
        ensure(reference and reference["stamp"] == c["stamp"])
        return {
            "receipt": {
                **reference,
                "cycle": s["cycle"],
                "accepted": s["received"]["at"],
                "waves": [
                    {
                        "batch": b["id"],
                        "first": b["first"],
                        "count": b["count"],
                        "version": b["plan"]["version"],
                        "attempt": len(b["history"]) + 1,
                        "measured": {
                            k: b["observations"][-1][k]
                            for k in ("requests", "failures", "latency", "at")
                        },
                    }
                    for b in s["batches"]
                ],
            }
        }
    if action == "receive":
        ensure(s["phase"] == "handoff" and s["reviewer"]["by"] == actor["by"])
        ensure(c["stamp"] == digest(s) and type(c["approve"]) is bool)
        note = {
            **actor,
            "proof": c["proof"],
            "note": text(c["note"], 500),
            "approved": c["approve"],
            "stamp": c["stamp"],
        }
        s["handoffs"][-1]["review"] = note
        if c["approve"]:
            s.update(phase="accepted", received=note)
        else:
            s["phase"] = "active"
        return
    ensure(s["phase"] == "active")
    if "batch" in c:
        b = s["batches"][number(c["batch"], 1, len(s["batches"])) - 1]
        return _batch_action(ctx, s, b, c, actor)
    ensure(actor["by"] == s["leader"]["by"])
    if action == "batch":
        _add_batch(ctx, s, c)
    elif action in ("blackout", "unblock"):
        _blackout(s, instant(actor["at"]), c)
    else:
        ensure(action == "handoff" and not _remaining(s))
        ensure(all(b["phase"] == "accepted" for b in s["batches"]))
        s["handoffs"].append(
            {
                **actor,
                "duty": text(c["duty"], 500),
                "outstanding": text(c["outstanding"], 500),
            }
        )
        s["phase"] = "handoff"


def run(ctx, state, cmd):
    """A rejected command, including a reused receipt, must leave no partial edits."""
    try:
        actor = observer(ctx)
        action = cmd["action"]
        ensure(not state or state["scope"] == _scope(ctx))
        ensure(action in COMMANDS and set(cmd) == {"action", *COMMANDS[action].split()})
        ensure(action in READS or not ctx.get("readonly"))
        ensure(_not_future(ctx, state))
        if "proof" in cmd:
            fp = digest(_fold(_line(cmd["proof"])))
            ensure(fp not in state.get("used", []))
        work = deepcopy(state)
        out = _dispatch(ctx, work, cmd, actor) or {}
        if action not in READS:
            if "proof" in cmd:
                work.setdefault("used", []).append(fp)
            work.setdefault("audit", []).append(
                {
                    "by": actor["by"],
                    "at": actor["at"],
                    "action": action,
                    "batch": cmd.get("batch"),
                    "digest": digest(cmd),
                }
            )
            state.clear()
            state.update(work)
        return {"action": action, "executed": False, **out}
    except (
        KeyError,
        TypeError,
        ValueError,
        IndexError,
        OverflowError,
        AttributeError,
        RecursionError,
    ):
        raise ValueError("invalid_rollout_operation") from None


def _pilot_summary(ctx):
    lead = ctx.get("_pilot")
    if not _source(ctx):
        return {}
    return {"pilot": {k: lead[k] for k in ("title", "limits", "expires") if k in lead}}


def visible(ctx, state):
    observer(ctx)
    ensure(not state or state["scope"] == _scope(ctx))
    if not state.get("leader"):
        preview = _pilot_summary(ctx)
        if state.get("archive"):
            preview["archived"] = len(state["archive"])
        return preview
    if not _active(ctx, state):
        return {"phase": "stale"}
    now = instant(ctx["now"])
    batches = []
    completed = risk = restoring = 0
    for b in state["batches"]:
        item = strip({k: v for k, v in b.items() if k != "history"})
        item.update(
            phase=_phase(now, b),
            stamp=_stamp(state, b),
            attempt=len(b["history"]) + 1,
            history=[
                {
                    "incident": h["incident"],
                    "window": h["window"],
                    "version": h["plan"]["version"],
                    "restore": strip(h["restores"][-1]),
                }
                for h in b["history"]
            ],
        )
        if item["phase"] in {"draft", "submitted", "approved"}:
            item["blockers"] = _blockers(now, state, b)
            item["wait"] = []
            if not _previous(state, b):
                item["wait"].append("前批尚未验收")
            if b.get("window") and now < instant(b["window"]["start"]):
                item["wait"].append("尚未到变更窗口")
        if item["phase"] == "accepted":
            completed += b["count"]
        if item["phase"] in RUNNING | {"halted", "timeout", "recovering"}:
            risk += b["count"]
        if item["phase"] == "recovering":
            restoring += b["count"]
        batches.append(item)
    return {
        "title": state["title"],
        "phase": state["phase"],
        "cycle": state["cycle"],
        "source": state["source"]["title"] if state["source"] else None,
        **(_pilot_summary(ctx) if state["source"] else {}),
        "units": state["units"],
        "remaining": _remaining(state),
        "batches": batches,
        "owner": state["leader"]["by"],
        "reviewer": state["reviewer"]["by"],
        "completed": completed,
        "risk": risk,
        "awaiting_restore_check": restoring,
        "blackouts": strip(state["blackouts"]),
        "handoffs": strip(state["handoffs"]),
        "stamp": digest(state),
    }


def examples(ctx, s):
    """Represent eligible actions only. Client examples carry no asserted identities."""
    actor = ctx["actor"]
    admin = actor in ctx["admins"]
    out = []

    def add(label, action, **fields):
        if not ctx.get("readonly") or action in READS:
            out.append({"label": label, "cmd": {"action": action, **fields}})

    if not s.get("phase"):
        peers = [u for u in ctx["editors"] if u != actor]
        if admin and peers:
            opts = {"reviewer": peers[0], "units": 1}
            ref = _source(ctx)
            if ref:
                add("承接已核准 PoC", "import_pilot", stamp=ref["stamp"], **opts)
            add("新建上线计划", "start", title=ctx["_source"]["title"][:120], **opts)
        return out
    if admin:
        add("撤回本轮计划", "withdraw", reason="")
    if s["phase"] == "stale":
        return out
    lead, reviewer = actor == s["owner"], actor == s["reviewer"]
    if s["phase"] == "accepted":
        add("生成签收摘要", "receipt", stamp=s["stamp"])
        return out
    if s["phase"] == "handoff":
        if reviewer:
            add(
                "核对交接清单",
                "receive",
                stamp=s["stamp"],
                approve=False,
                note="",
                proof="",
            )
        return out
    if s["completed"] == s["units"]:
        if lead:
            add("提交服务交接", "handoff", duty="", outstanding="")
        return out
    now = instant(ctx["now"]).replace(microsecond=0)
    if lead:
        if s["remaining"]:
            add(
                "划分批次",
                "batch",
                name="",
                count=s["remaining"] if len(s["batches"]) == 49 else 1,
                owner=actor,
            )
        add(
            "登记禁改期",
            "blackout",
            start=(now + timedelta(days=1)).isoformat(),
            end=(now + timedelta(days=2)).isoformat(),
            reason="",
        )
        for i in range(len(s["blackouts"])):
            add("解除禁改期", "unblock", index=i + 1, reason="")
    for b in s["batches"]:
        phase, index = b["phase"], b["id"]
        owner = actor == b["operator"]["by"]
        if lead and phase in {"draft", "submitted", "approved"}:
            if index == len(s["batches"]) and _can_undo(s):
                add("撤销最后一个草稿批次", "undo_batch", batch=index, reason="")
            candidates = [
                u
                for u in ctx["editors"]
                if u not in (s["reviewer"], b["operator"]["by"])
            ]
            if candidates:
                add(
                    "改派执行人",
                    "reassign",
                    batch=index,
                    owner=candidates[0],
                    reason="",
                )
            when = now
            for prior in s["batches"][: index - 1]:
                if "window" in prior:
                    when = max(when, instant(prior["window"]["end"]))
            end = when + timedelta(hours=2)
            if expires := s.get("pilot", {}).get("expires"):
                end = min(end, instant(expires))
            default = {"start": when.isoformat(), "end": end.isoformat()}
            add(
                "调整窗口" if "window" in b else "安排变更窗口",
                "schedule",
                batch=index,
                **b.get("window", default),
            )
        if phase == "draft":
            if lead:
                add(
                    "设置回滚预案",
                    "plan",
                    batch=index,
                    **b.get(
                        "plan",
                        {"version": "", "fallback": "", "procedure": "", "rto": 900},
                    ),
                )
                add(
                    "设置灰度标准",
                    "threshold",
                    batch=index,
                    **b.get(
                        "threshold",
                        {
                            "seconds": 1800,
                            "minimum": 100,
                            "error_bps": 100,
                            "p95_ms": 500,
                        },
                    ),
                )
            if owner:
                for name in CHECKS:
                    add(
                        "核查" + name,
                        "check",
                        batch=index,
                        item=name,
                        passed=False,
                        proof="",
                    )
                add(
                    "登记培训",
                    "training",
                    batch=index,
                    expected=1,
                    qualified=0,
                    proof="",
                )
                if b.get("plan"):
                    add(
                        "登记恢复演练",
                        "drill",
                        batch=index,
                        success=False,
                        elapsed=1,
                        proof="",
                    )
                if not b["blockers"]:
                    add("提交放行复核", "submit", batch=index)
        if reviewer and phase in {"submitted", "recovering", "measured"}:
            label, action = {
                "submitted": ("复核放行", "review"),
                "recovering": ("复验恢复结果", "recheck"),
                "measured": ("验收本批", "accept"),
            }[phase]
            add(
                label,
                action,
                batch=index,
                stamp=b["stamp"],
                approve=False,
                note="",
                **({} if action == "review" else {"proof": ""}),
            )
        if owner and phase == "approved" and not b["blockers"] and not b["wait"]:
            add("登记开始", "begin", batch=index, proof="")
        if phase in RUNNING:
            if owner:
                add(
                    "提交观测",
                    "observe",
                    batch=index,
                    requests=0,
                    failures=0,
                    latency=0,
                    proof="",
                )
            if owner or lead or reviewer:
                add("登记异常并暂停", "stop", batch=index, reason="")
        if owner and phase in {"halted", "timeout"}:
            add(
                "登记回滚结果",
                "rollback",
                batch=index,
                version=b["plan"]["fallback"],
                elapsed=1,
                proof="",
            )
        if lead and phase == "recovered":
            add("登记整改并重启准备", "restart", batch=index, remedy="")
    return out
