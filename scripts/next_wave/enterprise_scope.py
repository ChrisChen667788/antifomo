"""Project change control. Evidence is a local attestation, never a signature or order."""

from collections import Counter
from copy import deepcopy
from datetime import timedelta
from unicodedata import normalize

from enterprise_library import clean
from enterprise_response import live, number, observer, strip
from forecast_io import ensure, instant
from guarded import digest

READS = {"handoff"}
KINDS = ("新增", "置换", "范围内")
LINE = "title kind before after reason test owner needs"
COMMANDS = {
    "start": "title reviewer due",
    "import_rollout": "stamp reviewer due",
    "demo": "reviewer",
    "baseline": "locator text",
    "request": "locator text",
    "add": LINE,
    "revise": "id " + LINE,
    "drop": "id reason",
    "impact": "id hours days risk",
    "ask": "id question",
    "answer": "id answer proof",
    "extend": "due reason",
    "confirm": "stamp proof excerpt expires",
    "submit": "stamp",
    "review": "stamp approve note",
    "withdraw": "reason",
    "handoff": "stamp",
    "archive": "reason",
}


def _fold(x):
    return "".join(c for c in normalize("NFKC", x).casefold() if c.isalnum())


def _partition(c):
    return digest(["scope.1", c["region"], c["space"], c["project"]])


def _source(c):
    r = c.get("_rollout")
    if r:
        # A malformed legacy receipt must never break an unrelated standalone case.
        try:
            stamp = r["stamp"]
            ensure(
                isinstance(stamp, str)
                and stamp.isprintable()
                and 1 <= len(stamp.strip()) <= 128
            )
            return {
                "stamp": stamp,
                "title": clean(r["title"], 512),
                "units": number(r["units"], 1, 100000),
                "batches": number(r["batches"], 1, r["units"]),
            }
        except (KeyError, ValueError, TypeError):
            return None
    return None


def _actors(s):
    yield s["leader"]
    yield s["reviewer"]
    for row in s["lines"].values():
        yield row["_owner"]
        if "impact" in row:
            yield row["impact"]
    for key in ("confirmation", "submitted", "approval"):
        if key in s:
            yield s[key]


def _live(c, s):
    return bool(
        s.get("leader")
        and s["_partition"] == _partition(c)
        and s["basis"] == c["basis"]
        and c["actor"] in c["editors"]
        and c["_tickets"].get(c["actor"])
        and s["leader"]["by"] in c["admins"]
        and s["reviewer"]["by"] != s["leader"]["by"]
        and (not s["source"] or s["source"] == _source(c))
        and instant(s["audit"][-1]["at"]) <= instant(c["now"])
        and all(
            live(c, x) and instant(x["at"]) <= instant(c["now"]) for x in _actors(s)
        )
    )


def _content(s):
    return digest(
        [
            s["_partition"],
            s["basis"],
            s["cycle"],
            s["revision"],
            s["source"],
            s["leader"],
            s["reviewer"],
            s["title"],
            s["due"],
            s.get("baseline"),
            s.get("request"),
            s["lines"],
        ]
    )


def _submission(s):
    return digest([_content(s), s["confirmation"], s["submitted"]])


def _phase(c, s):
    if not s.get("leader"):
        return "empty"
    if not _live(c, s):
        return "stale"
    now = instant(c["now"])
    if "approval" not in s and instant(s["due"]) <= now:
        return "overdue"
    confirmation = s.get("confirmation")
    if not confirmation:
        return "draft"
    if instant(confirmation["expires"]) <= now:
        return "expired"
    if "approval" in s:
        return "approved" if _changes(s) else "included"
    return "review" if "submitted" in s else "confirmed"


def _changes(s):
    return [
        {"id": k, "title": row["title"]}
        for k, row in sorted(s["lines"].items(), key=lambda x: int(x[0].split("-")[1]))
        if row["kind"] != "范围内"
    ]


def bridge(ctx, state):
    if _phase(ctx, state) != "approved":
        return None
    s = state
    doc, submission, approval = s["confirmation"], s["submitted"], s["approval"]
    if not (
        doc["stamp"] == _content(s)
        and approval["stamp"] == _submission(s)
        and approval["by"] == s["reviewer"]["by"]
        and doc["by"] == submission["by"] == s["leader"]["by"]
        and instant(doc["at"])
        <= instant(submission["at"])
        <= instant(approval["at"])
        < instant(s["due"])
        and not _issues(s)
    ):
        return None
    return {
        "stamp": digest(approval),
        "title": s["title"],
        "expires": doc["expires"],
        "items": _changes(s),
    }


def _network(lines):
    """DAG schedule estimates, not a commitment. Parallel work is not added twice."""
    pending, path, finish = set(lines), {}, {}
    descendants = {k: [] for k in lines}
    while pending:
        ready = sorted(k for k in pending if pending.isdisjoint(lines[k]["needs"]))
        ensure(ready)
        for k in ready:
            needs = lines[k]["needs"]
            parent = max(needs, key=finish.get, default=None)
            path[k] = (path[parent] if parent else []) + [k]
            finish[k] = finish.get(parent, 0) + lines[k].get("impact", {}).get(
                "days", 0
            )
            for other, targets in descendants.items():
                if other in needs or any(p in targets for p in needs):
                    targets.append(k)
        pending.difference_update(ready)
    complete = bool(lines) and all("impact" in row for row in lines.values())
    end = max(finish, key=finish.get, default=None)
    return {
        "days": finish[end] if complete else None,
        "critical": path[end] if complete else [],
        "downstream": descendants,
    }


def _summary(s):
    result = _network(s["lines"])
    workload, added, included = Counter(), 0, 0
    for row in s["lines"].values():
        if "impact" in row:
            hours = row["impact"]["hours"]
            workload[row["owner"]] += hours
            if row["kind"] == "范围内":
                included += hours
            else:
                added += hours
    return dict(
        result,
        workload=dict(workload),
        added=added,
        included=included,
        count=len(_changes(s)),
    )


def _issues(s):
    items = []
    if "baseline" not in s:
        items.append("补充交付基线")
    if "request" not in s:
        items.append("登记客户请求")
    if not s["lines"]:
        items.append("至少拆分一项需求")
    for row in s["lines"].values():
        if _unresolved(row):
            items.append(row["title"] + " · 需客户澄清")
        if "impact" not in row:
            items.append(row["title"] + " · 待影响测算")
    return items


def _unresolved(row):
    return (row["kind"] == "置换" or "question" in row) and "answer" not in row


def _due(c, due):
    now = instant(c["now"])
    ensure(now < instant(due) <= now + timedelta(days=365))
    return due


def _start(c, s, cmd):
    ensure(not s.get("leader") and c["actor"] in c["admins"])
    ensure(cmd["reviewer"] in c["editors"] and cmd["reviewer"] != c["actor"])
    source = None
    if cmd["action"] == "import_rollout":
        source = _source(c)
        ensure(source and source["stamp"] == cmd["stamp"])
    demo = cmd["action"] == "demo"
    title = (
        "门店网络 · 追加站点演练"
        if demo
        else source["title"]
        if source
        else clean(cmd["title"], 120)
    )
    due = (
        (instant(c["now"]) + timedelta(days=14)).isoformat()
        if demo
        else _due(c, cmd["due"])
    )
    s.update(
        _partition=_partition(c),
        basis=c["basis"],
        source=source,
        title=title,
        demo=demo,
        cycle=len(s.get("history", [])) + 1,
        revision=1,
        next_id=1,
        due=due,
        leader=observer(c),
        reviewer=observer(c, cmd["reviewer"]),
        lines={},
        reviews=[],
    )
    if demo:
        for step in training(c["actor"], s["cycle"]):
            _edit(c, s, step)


def training(owner, cycle=1):
    """Illustrative scope only. Always leave confirmation and approval to people."""
    return [
        {
            "action": "baseline",
            "locator": "交付基线 A 版 第 4 页",
            "text": "原范围为一处门店。提供每周运行报告。原门店享有工作日支持。",
        },
        {
            "action": "request",
            "locator": "需求纪要 第 2 页",
            "text": "增加两处门店。将周报改成日报。保留原门店工作日支持。",
        },
        {
            "action": "add",
            "title": "追加两处门店",
            "kind": "新增",
            "before": "原范围为一处门店",
            "after": "增加两处门店",
            "owner": owner,
            "reason": "超出原站点数",
            "test": "新增两处接入并复测",
            "needs": [],
        },
        {
            "action": "add",
            "title": "周报切换为日报",
            "kind": "置换",
            "before": "提供每周运行报告",
            "after": "将周报改成日报",
            "owner": owner,
            "reason": "报告频率变化",
            "test": "连续两天按时出报",
            "needs": ["line-1"],
        },
        {
            "action": "add",
            "title": "保留原工作日支持",
            "kind": "范围内",
            "before": "原门店享有工作日支持",
            "after": "保留原门店工作日支持",
            "owner": owner,
            "reason": "原约定已涵盖",
            "test": "原工单通路保持可用",
            "needs": [],
        },
        {"action": "ask", "id": "line-2", "question": "启用日报后原周报是否停止？"},
        {
            "action": "answer",
            "id": "line-2",
            "answer": "启用后停止周报",
            "proof": f"合成澄清回执 {cycle}",
        },
        {
            "action": "impact",
            "id": "line-1",
            "hours": 12,
            "days": 2,
            "risk": "核对网络窗口",
        },
        {
            "action": "impact",
            "id": "line-2",
            "hours": 4,
            "days": 1,
            "risk": "复核切换时点",
        },
        {
            "action": "impact",
            "id": "line-3",
            "hours": 2,
            "days": 0,
            "risk": "排班保持不变",
        },
    ]


def _invalidate(s, key):
    lines = s["lines"]
    for k in [key, *_network(lines)["downstream"][key]]:
        lines[k].pop("impact", None)


def _item(c, s, cmd):
    rows = s["lines"]
    new = cmd["action"] == "add"
    key = f"line-{s['next_id']}" if new else cmd["id"]
    ensure("request" in s and (len(rows) < 20 if new else key in rows))
    kind = cmd["kind"]
    ensure(kind in KINDS)
    title = clean(cmd["title"], 90)
    before, after = (clean(cmd[k], 300, lines=True) for k in ("before", "after"))
    ensure(before in s["baseline"]["text"] and after in s["request"]["text"])
    ensure(kind == "范围内" or _fold(before) != _fold(after))
    for k, row in rows.items():
        if k == key:
            continue
        ensure(
            _fold(title) != _fold(row["title"]) and _fold(after) != _fold(row["after"])
        )
        if kind == row["kind"] == "置换":
            a, b = _fold(before), _fold(row["before"])
            ensure(a not in b and b not in a)
    needs = cmd["needs"]
    ensure(type(needs) is list and len(needs) <= 19 and len(set(needs)) == len(needs))
    ensure(all(x in rows and x != key for x in needs))
    owner = cmd["owner"]
    ensure(owner in c["editors"] and owner != s["reviewer"]["by"])
    item = {
        "title": title,
        "kind": kind,
        "before": before,
        "after": after,
        "reason": clean(cmd["reason"]),
        "test": clean(cmd["test"]),
        "needs": sorted(needs),
        "owner": owner,
        "_owner": observer(c, owner),
    }
    if new:
        s["next_id"] += 1
    else:
        ensure(any(item[k] != rows[key][k] for k in item if k != "_owner"))
    rows[key] = item
    _invalidate(s, key)


def _proof(s, value):
    key = digest(_fold(clean(value, 140)))
    used = s.setdefault("used", [])
    ensure(key not in used)
    ensure(all(_fold(s[k]["locator"]) != _fold(value) for k in ("baseline", "request")))
    used.append(key)
    return value


def _edit(c, s, cmd):
    op = cmd["action"]
    rows = s["lines"]
    if op == "impact":
        row = rows[cmd["id"]]
        ensure(c["actor"] == row["owner"] and not _unresolved(row))
        ensure(all("impact" in rows[k] for k in row["needs"]))
        _invalidate(s, cmd["id"])
        row["impact"] = dict(
            observer(c),
            hours=number(cmd["hours"], 0, 100000),
            days=number(cmd["days"], 0, 730),
            risk=clean(cmd["risk"]),
        )
    else:
        ensure(c["actor"] == s["leader"]["by"])
        if op in ("baseline", "request"):
            ensure(not rows and (op == "baseline" or "baseline" in s))
            locator = clean(cmd["locator"], 140)
            other = s.get("request" if op == "baseline" else "baseline")
            ensure(not other or _fold(locator) != _fold(other["locator"]))
            ensure(digest(_fold(locator)) not in s.get("used", []))
            s[op] = {"text": clean(cmd["text"], 4000, lines=True), "locator": locator}
        elif op in ("add", "revise"):
            _item(c, s, cmd)
        elif op == "drop":
            key = cmd["id"]
            ensure(not _network(rows)["downstream"][key])
            clean(cmd["reason"])
            del rows[key]
        elif op == "ask":
            row = rows[cmd["id"]]
            ensure(not _unresolved(row) or "question" not in row)
            _invalidate(s, cmd["id"])
            row["question"] = clean(cmd["question"])
            row.pop("answer", None)
        elif op == "answer":
            row = rows[cmd["id"]]
            ensure("question" in row and _unresolved(row))
            row["answer"] = {
                "text": clean(cmd["answer"]),
                "proof": _proof(s, cmd["proof"]),
            }
        else:
            ensure(False)
    s["revision"] += 1


def _reset(s, reason, actor):
    s["reviews"].append(
        {
            "revision": s["revision"],
            "reason": clean(reason),
            "actor": actor,
            **{
                k: s.pop(k) for k in ("confirmation", "submitted", "approval") if k in s
            },
        }
    )
    s["revision"] += 1


def _dispatch(c, s, cmd, actor):
    op = cmd["action"]
    if op in ("start", "import_rollout", "demo"):
        return _start(c, s, cmd)
    ensure(s.get("leader"))
    if op == "archive":
        ensure(c["actor"] in c["admins"])
        entry = {
            "cycle": s["cycle"],
            "title": s["title"],
            "by": c["actor"],
            "at": c["now"],
            "phase": _phase(c, s),
            "reason": clean(cmd["reason"]),
            "count": len(s["lines"]),
            "version": _content(s),
        }
        history = [*s.get("history", []), entry]
        audit, used = s["audit"], s.get("used", [])
        s.clear()
        s.update(_partition=_partition(c), history=history, audit=audit, used=used)
        return
    ensure(_live(c, s))
    phase = _phase(c, s)
    leader = c["actor"] == s["leader"]["by"]
    if op == "handoff":
        ref = bridge(c, s)
        ensure(ref and ref["stamp"] == cmd["stamp"])
        return {"handoff": ref}
    if op == "withdraw":
        ensure(leader and "confirmation" in s)
        return _reset(s, cmd["reason"], actor)
    if op == "extend":
        ensure(
            leader
            and "confirmation" not in s
            and instant(cmd["due"]) > instant(s["due"])
        )
        clean(cmd["reason"])
        s["due"] = _due(c, cmd["due"])
        s["revision"] += 1
        return
    if op == "review":
        ensure(phase == "review" and c["actor"] == s["reviewer"]["by"])
        ensure(cmd["stamp"] == _submission(s) and type(cmd["approve"]) is bool)
        note = clean(cmd["note"])
        if not cmd["approve"]:
            return _reset(s, note, actor)
        s["approval"] = dict(actor, stamp=cmd["stamp"], note=note)
        return
    if op == "submit":
        ensure(
            leader
            and phase == "confirmed"
            and cmd["stamp"] == digest(s["confirmation"])
        )
        ensure(not _issues(s) and s["confirmation"]["stamp"] == _content(s))
        s["submitted"] = actor
        return
    ensure(phase == "draft")
    if op == "confirm":
        ensure(leader and not _issues(s) and cmd["stamp"] == _content(s))
        s["confirmation"] = dict(
            actor,
            stamp=cmd["stamp"],
            expires=_due(c, cmd["expires"]),
            proof=_proof(s, cmd["proof"]),
            excerpt=clean(cmd["excerpt"], 500, lines=True),
        )
        return
    _edit(c, s, cmd)


def run(ctx, state, cmd):
    """Validate on a private copy so a rejected edit cannot clear downstream decisions."""
    try:
        a = cmd["action"]
        actor = observer(ctx)
        ensure(a in COMMANDS and set(cmd) == {"action", *COMMANDS[a].split()})
        ensure(not state or state["_partition"] == _partition(ctx))
        ensure(a in READS or not ctx.get("readonly"))
        ensure(not state or instant(state["audit"][-1]["at"]) <= instant(ctx["now"]))
        work = deepcopy(state)
        result = _dispatch(ctx, work, cmd, actor)
        if a not in READS:
            work.setdefault("audit", []).append(
                {
                    "by": actor["by"],
                    "at": ctx["now"],
                    "action": a,
                    "id": cmd.get("id"),
                    "reason": cmd.get("reason", ""),
                    "stamp": digest(cmd),
                }
            )
            state.clear()
            state.update(work)
        return {"action": a, **(result or {})}
    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        IndexError,
        OverflowError,
        RecursionError,
    ):
        raise ValueError("invalid_scope_operation") from None


def visible(ctx, state):
    observer(ctx)
    ensure(not state or state["_partition"] == _partition(ctx))
    phase = _phase(ctx, state)
    obj = {
        "phase": phase,
        "history": state.get("history", []) if ctx["actor"] in ctx["admins"] else [],
        "origin": _source(ctx),
        "kinds": list(KINDS),
        "rollback": bool(
            state and instant(state["audit"][-1]["at"]) > instant(ctx["now"])
        ),
    }
    if phase not in ("empty", "stale"):
        # A project editor may price a released item without reading customer sources.
        if not any(who["by"] == ctx["actor"] for who in _actors(state)):
            return {
                **obj,
                "origin": None,
                "limited": True,
                "title": state["title"],
                "handoff": bridge(ctx, state),
            }
        obj.update(
            {
                k: v
                for k, v in state.items()
                if k not in {"audit", "used", "basis", "next_id", "history"}
            }
        )
        obj.update(
            summary=_summary(state),
            issues=_issues(state),
            stamp=_content(state),
            handoff=bridge(ctx, state),
            events=state["audit"][-15:],
        )
        if phase == "confirmed":
            obj["seal"] = digest(state["confirmation"])
        if phase == "review":
            obj["seal"] = _submission(state)
    return strip(obj)


def examples(ctx, s):
    actor, phase = ctx["actor"], s["phase"]
    admin = actor in ctx["admins"]
    choices = []
    now = instant(ctx["now"])

    def add(label, action, **fields):
        if not ctx.get("readonly") or action in READS:
            choices.append({"label": label, "cmd": {"action": action, **fields}})

    if s.get("rollback"):
        return []
    if phase == "empty":
        peers = [k for k in ctx["editors"] if k != actor]
        if admin and peers:
            args = {"reviewer": peers[0], "due": (now + timedelta(days=14)).isoformat()}
            if s["origin"]:
                add(
                    "承接已签收上线",
                    "import_rollout",
                    stamp=s["origin"]["stamp"],
                    **args,
                )
            add("独立立案", "start", title="", **args)
            add("载入追加站点演练", "demo", reviewer=peers[0])
        return choices
    if s.get("limited"):
        if s["handoff"]:
            add("查看计价清单", "handoff", stamp=s["handoff"]["stamp"])
        return choices
    if admin:
        add("归档本轮", "archive", reason="")
    if phase == "stale":
        return choices
    leader = actor == s["leader"]["by"]
    if s.get("handoff"):
        add("查看计价清单", "handoff", stamp=s["handoff"]["stamp"])
    if leader and "confirmation" in s:
        add("撤回并修订", "withdraw", reason="")
    if phase == "review" and actor == s["reviewer"]["by"]:
        for approve, label in ((True, "核准变更"), (False, "退回补正")):
            add(label, "review", stamp=s["seal"], approve=approve, note="")
    if phase == "confirmed" and leader:
        add("提交独立复核", "submit", stamp=s["seal"])
    if phase in ("overdue", "draft") and leader and "confirmation" not in s:
        due = max(instant(s["due"]), now) + timedelta(days=7)
        if due <= now + timedelta(days=365):
            add("延后答复", "extend", due=due.isoformat(), reason="")
    if phase != "draft":
        return choices
    rows = s["lines"]
    if leader:
        if not rows:
            for op, label in (
                ("baseline", "登记交付基线"),
                ("request", "登记客户请求"),
            ):
                if op == "baseline" or "baseline" in s:
                    add(label, op, **s.get(op, {"locator": "", "text": ""}))
        if "request" in s and len(rows) < 20:
            add(
                "拆分变更项",
                "add",
                title="",
                kind=KINDS[0],
                before="",
                after="",
                reason="",
                test="",
                owner=actor,
                needs=[],
            )
        if not s["issues"]:
            add(
                "登记客户确认",
                "confirm",
                stamp=s["stamp"],
                proof="",
                excerpt="",
                expires=(now + timedelta(days=60)).isoformat(),
            )
    for k, row in rows.items():
        if leader:
            add("修订范围", "revise", id=k, **{i: row[i] for i in LINE.split()})
            if not s["summary"]["downstream"][k]:
                add("移除此项", "drop", id=k, reason="")
            if "question" in row and _unresolved(row):
                add("登记澄清答复", "answer", id=k, answer="", proof="")
            else:
                add("提出澄清", "ask", id=k, question="")
        if (
            actor == row["owner"]
            and not _unresolved(row)
            and all("impact" in rows[p] for p in row["needs"])
        ):
            values = row.get("impact", {"hours": 1, "days": 1, "risk": ""})
            add(
                "更新测算" if "impact" in row else "登记影响测算",
                "impact",
                id=k,
                **{f: values[f] for f in ("hours", "days", "risk")},
            )
    return choices
