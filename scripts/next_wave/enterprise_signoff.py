"""Internal verification of signed change items. No customer or accounting writes."""

import re
from copy import deepcopy
from unicodedata import normalize

from enterprise_response import CURRENCIES, code, live, number, observer, strip, text
from forecast_io import ensure, instant
from guarded import digest

MAX = 10**12
READS = {"progress", "scenario", "receipt"}
# Each decision and every line action binds the complete previous revision, including
# the approved estimation and both grants. Only the server supplies actors and clocks.
SCHEMA = {
    "import_estimate": "stamp owner",
    "criterion": "item metric unit direction target",
    "baseline": "item value proof",
    "sample": "item population quantity allowed",
    "submit_plan": "",
    "review_plan": "approve note",
    "deliver": "item version location proof",
    "measure": "item lines proof",
    "report": "item reason proof",
    "dispute": "item reason proof",
    "resolve": "item repair note proof",
    "fix": "item version location cause remedy proof",
    "costs": "item labor external proof",
    "customer": "item role location excerpt proof",
    "amend": "item reason",
    "submit": "item",
    "review": "item approve note",
    "reopen": "item reason",
    "progress": "",
    "scenario": "extra",
    "explain": "cause allocation remedy",
    "close": "note proof",
    "decide": "approve note",
    "receipt": "",
    "withdraw": "reason",
}


def _scope(c):
    return digest(["signoff.1", c["region"], c["space"], c["project"]])


def _line(value, limit=160):
    ensure(text(value, limit) == value.strip() and value.isprintable())
    return value


def _key(value):
    return "".join(normalize("NFKC", value).casefold().split())


def _quote(c):
    try:
        return _normalized(c)
    except (KeyError, TypeError, ValueError, IndexError, OverflowError, AttributeError):
        return None


def _normalized(c):
    q = c.get("_estimate")
    if not q or instant(q["expires"]) <= instant(c["now"]):
        return None
    ensure(
        q["currency"] in CURRENCIES
        and isinstance(q["items"], list)
        and 1 <= len(q["items"]) <= 20
    )
    number(q["cost"])
    number(q["total"], 0)
    text(q["title"], 1024)
    text(q["stamp"], 256)
    items = [{"id": code(r["id"]), "title": text(r["title"], 1024)} for r in q["items"]]
    ensure(len({_key(r["id"]) for r in items}) == len(items))
    return {
        **{k: q[k] for k in ("stamp", "title", "currency", "total", "cost", "expires")},
        "items": items,
    }


def _active(c, s):
    return bool(
        s.get("phase")
        and s["_scope"] == _scope(c)
        and s["_basis"] == c["basis"]
        and c["actor"] in c["editors"]
        and c["_tickets"].get(c["actor"])
        and live(c, s["_owner"])
        and live(c, s["_reviewer"])
        and s["_owner"]["by"] not in c["admins"]
        and s["_reviewer"]["by"] in c["admins"]
        and instant(s["_at"]) <= instant(c["now"])
        and _quote(c) == s["quote"]
        and s.get("_seal") == _seal(s)
    )


def _seal(s):
    return digest({k: v for k, v in s.items() if k != "_seal"})


def _draw(seed, population, quantity):
    # Floyd's sampling algorithm uses O(sample size), including very large lists.
    selected = set()
    for j in range(population - quantity + 1, population + 1):
        x = int(digest([seed, j]), 16) % j + 1
        selected.add(j if x in selected else x)
    return sorted(selected)


def _planned(row):
    return all(k in row for k in ("criterion", "baseline", "sample"))


def _plan(row, cmd):
    a = cmd["action"]
    if a == "criterion":
        ensure(cmd["direction"] in ("至少", "至多"))
        row["criterion"] = {
            "metric": _line(cmd["metric"], 96),
            "unit": _line(cmd["unit"], 24),
            "direction": cmd["direction"],
            "target": number(cmd["target"], 0),
        }
        row.pop("baseline", None)
    elif a == "baseline":
        ensure(row.get("criterion"))
        row["baseline"] = {"value": number(cmd["value"], 0), "proof": cmd["proof"]}
    else:
        n = number(cmd["population"], 1, 10**8)
        k = number(cmd["quantity"], 1, min(n, 100))
        row["sample"] = {
            "population": n,
            "quantity": k,
            "allowed": number(cmd["allowed"], 0, k - 1),
        }


def _measure(r, cmd):
    """One observation for each frozen 1-based sample index. No inferred zeros."""
    values = {}
    for line in text(cmd["lines"].replace("\r\n", "\n"), 5000).strip().splitlines():
        match = re.fullmatch(r"([1-9][0-9]{0,8}) *[,，\t] *([0-9]{1,13})", line.strip())
        ensure(match)
        index, value = map(int, match.groups())
        ensure(index not in values)
        values[index] = number(value, 0)
    indices = r["sample"]["indices"]
    ensure(sorted(values) == indices)
    threshold = r["criterion"]["target"]
    above = r["criterion"]["direction"] == "至少"
    results = [values[i] for i in indices]
    misses = [
        i
        for i in indices
        if (values[i] < threshold if above else values[i] > threshold)
    ]
    before = set(r["runs"][-2]["test"]["misses"]) if len(r["runs"]) > 1 else set()
    total = sum(results)
    delta = total - r["baseline"]["value"] * len(indices)
    return {
        "proof": cmd["proof"],
        "values": results,
        "misses": misses,
        "improvement": round((delta if above else -delta) / len(indices), 3),
        "mean": round(total / len(indices), 3),
        "worst": (min if above else max)(results),
        "resolved": sorted(before - set(misses)),
        "regressed": sorted(set(misses) - before) if len(r["runs"]) > 1 else [],
        "passed": len(misses) <= r["sample"]["allowed"],
    }


def _progress(s):
    rows = s["rows"]
    passed = [r for r in rows if r["state"] == "accepted" and "hold" not in r]
    return {
        "accepted": [r["id"] for r in passed],
        "pending": [r["id"] for r in rows if r["state"] != "accepted" or "hold" in r],
        "currency": s["quote"]["currency"],
        "accepted_cost": sum(r["cost"]["actual"] for r in passed),
    }


def _margin(s, extra=0):
    q = s["quote"]
    recorded = [r["cost"]["actual"] for r in s["rows"] if "cost" in r]
    missing = len(s["rows"]) - len(recorded)
    actual = sum(recorded) + number(extra, 0)
    profit = q["total"] - actual
    return {
        "actual": actual,
        "missing": missing,
        "delta": actual - q["cost"],
        "overrun": max(actual - q["cost"], 0),
        "loss": max(-profit, 0),
        "profit": None if missing else profit,
        "rate": round(profit * 100 / q["total"], 2)
        if not missing and q["total"]
        else None,
        "requires_reason": actual > q["cost"] or profit < 0,
    }


def bridge(ctx, state):
    s = state
    if s.get("phase") != "accepted" or not _active(ctx, s):
        return None
    if _progress(s)["pending"] or not s["reviews"][-1].get("approve"):
        return None
    return {
        **deepcopy(s["quote"]),
        "stamp": s["_seal"],
        "actual": _margin(s)["actual"],
    }


def _start(c, s, cmd):
    quote = _quote(c)
    ensure(not s.get("phase") and quote and cmd["stamp"] == quote["stamp"])
    owner = cmd["owner"]
    ensure(
        type(owner) is str and owner not in c["admins"] and c["actor"] in c["admins"]
    )
    reviewer = c["actor"]
    s.update(
        _scope=_scope(c),
        _basis=c["basis"],
        _owner=observer(c, owner),
        _reviewer=observer(c, reviewer),
        quote=quote,
        phase="draft",
        cycle=len(s.get("archive", [])) + 1,
        reviews=[],
        rows=[
            {**line, "state": "planned", "runs": [], "events": []}
            for line in quote["items"]
        ],
    )


def _file(r, cmd):
    a = cmd["action"]
    version = _line(cmd["version"], 100)
    ensure(all(_key(version) != _key(v["version"]) for v in r["runs"]))
    run = {
        "version": version,
        "location": _line(cmd["location"]),
        "proof": cmd["proof"],
    }
    if a == "fix":
        run.update(cause=text(cmd["cause"]), remedy=text(cmd["remedy"]))
    r["runs"].append(run)
    r["state"] = "testing"


def _clear_customer(r):
    r.pop("customer", None)
    r["state"] = "qualified"


def _operate(r, a, cmd, owner):
    state = r["state"]
    if a == "resolve":
        ensure(not owner and "hold" in r and type(cmd["repair"]) is bool)
        text(cmd["note"])
        del r["hold"]
        if cmd["repair"]:
            _defect(r)
        return
    ensure("hold" not in r)
    if a == "dispute":
        ensure(owner and state in ("defect", "qualified", "submitted", "accepted"))
        r["hold"] = {"reason": text(cmd["reason"]), "proof": cmd["proof"]}
    elif a == "report":
        ensure(state in ("qualified", "submitted", "accepted"))
        text(cmd["reason"])
        _defect(r)
    elif a == "reopen":
        ensure(not owner and state == "accepted")
        text(cmd["reason"])
        _clear_customer(r)
    elif a == "review":
        ensure(not owner and state == "submitted" and type(cmd["approve"]) is bool)
        text(cmd["note"])
        if cmd["approve"]:
            r["state"] = "accepted"
        else:
            _clear_customer(r)
    else:
        ensure(owner)
        if a in ("deliver", "fix"):
            ensure(state == ("planned" if a == "deliver" else "defect"))
            _file(r, cmd)
        elif a == "measure":
            ensure(state == "testing")
            measurement = _measure(r, cmd)
            r["runs"][-1]["test"] = measurement
            r["state"] = "qualified" if measurement["passed"] else "defect"
        elif a == "costs":
            ensure(state == "qualified" and "customer" not in r)
            labor = number(cmd["labor"], 0)
            external = number(cmd["external"], 0)
            r["cost"] = {
                "labor": labor,
                "external": external,
                "actual": number(labor + external),
                "proof": cmd["proof"],
            }
        elif a == "amend":
            ensure(state == "qualified" and "customer" in r)
            text(cmd["reason"])
            _clear_customer(r)
        elif a == "customer":
            ensure(state == "qualified" and "cost" in r and "customer" not in r)
            r["customer"] = {
                "role": _line(cmd["role"], 80),
                "location": _line(cmd["location"]),
                "excerpt": text(cmd["excerpt"]),
                "proof": cmd["proof"],
            }
        else:
            ensure(
                a == "submit"
                and state == "qualified"
                and r.get("cost")
                and r.get("customer")
            )
            r["state"] = "submitted"


def _defect(r):
    _clear_customer(r)
    r.pop("cost", None)
    r["state"] = "defect"


def _item(s, cmd, owner, actor):
    a = cmd["action"]
    r = next((x for x in s["rows"] if x["id"] == cmd["item"]), None)
    ensure(r)
    if a in ("criterion", "baseline", "sample"):
        ensure(owner and s["phase"] == "draft")
        _plan(r, cmd)
    else:
        ensure(s["phase"] == "work")
        _operate(r, a, cmd, owner)
        ensure(_margin(s)["actual"] <= MAX)
        s.pop("explanation", None)
    details = {k: v for k, v in cmd.items() if k not in ("item", "stamp", "lines")}
    r["events"].append({**actor, **details, "run": len(r["runs"])})


def _record(s, cmd, actor, owner):
    phase, a = s["phase"], cmd["action"]
    if a == "submit_plan":
        ensure(owner and phase == "draft" and all(map(_planned, s["rows"])))
        s["phase"] = "plan_review"
    elif a == "review_plan":
        ensure(not owner and phase == "plan_review" and type(cmd["approve"]) is bool)
        s["phase"] = "work" if cmd["approve"] else "draft"
        if cmd["approve"]:
            for r in s["rows"]:
                sample = r["sample"]
                seed = [s["quote"]["stamp"], r["id"], sample["population"]]
                sample["indices"] = _draw(
                    seed, sample["population"], sample["quantity"]
                )
    else:
        if a == "decide":
            ensure(not owner and phase == "closing" and type(cmd["approve"]) is bool)
            s["phase"] = "accepted" if cmd["approve"] else "work"
        else:
            ensure(owner and phase == "work" and not _progress(s)["pending"])
            m = _margin(s)
            if a == "explain":
                ensure(m["requires_reason"])
                s["explanation"] = {
                    k: text(cmd[k]) for k in ("cause", "allocation", "remedy")
                }
            else:
                ensure(
                    a == "close" and (not m["requires_reason"] or s.get("explanation"))
                )
                s["phase"] = "closing"
    if "note" in cmd:
        text(cmd["note"])
    s["reviews"].append({**actor, **cmd})


def _dispatch(c, s, cmd, actor):
    a = cmd["action"]
    if a == "import_estimate":
        return _start(c, s, cmd)
    owner = s["_owner"]["by"] == c["actor"] and live(c, s["_owner"])
    if a == "withdraw":
        ensure(owner or c["actor"] in c["admins"])
        previous = s.get("archive", [])
        previous.append(
            {
                "cycle": s["cycle"],
                "stamp": digest(s),
                "by": c["actor"],
                "at": c["now"],
                "reason": text(cmd["reason"]),
            }
        )
        used = s.get("_used", [])
        s.clear()
        s.update(_scope=_scope(c), archive=previous, _used=used)
        return
    ensure(_active(c, s) and cmd["stamp"] == digest(s))
    ensure(owner or s["_reviewer"]["by"] == c["actor"])
    if a == "receipt":
        output = bridge(c, s)
        ensure(output)
        return {"receipt": {**output, "approved_at": s["_at"]}}
    if a == "progress":
        ensure(s["phase"] in ("work", "closing", "accepted"))
        return {"progress": {**_progress(s), "at": c["now"]}}
    if a == "scenario":
        ensure(s["phase"] in ("work", "closing"))
        return {"scenario": _margin(s, cmd["extra"]), "extra": cmd["extra"]}
    if "proof" in cmd:
        fp = digest(_key(_line(cmd["proof"])))
        ensure(fp not in s.setdefault("_used", []))
        s["_used"].append(fp)
    if "item" in cmd:
        _item(s, cmd, owner, actor)
    else:
        _record(s, cmd, actor, owner)


def run(ctx, state, cmd):
    try:
        actor = observer(ctx)
        instant(ctx["now"])
        ensure(
            not state
            or state["_scope"] == _scope(ctx)
            and state.get("_seal") == _seal(state)
        )
        ensure(not state or instant(ctx["now"]) >= instant(state["_at"]))
        action = cmd["action"]
        fields = {"action", *SCHEMA[action].split()}
        if action != "withdraw":
            fields.add("stamp")
        ensure(set(cmd) == fields and (action in READS or not ctx.get("readonly")))
        work = deepcopy(state)
        result = _dispatch(ctx, work, cmd, actor) or {}
        if action not in READS:
            work["_at"] = ctx["now"]
            work["_seal"] = _seal(work)
            state.clear()
            state.update(work)
        return {"action": action, **result}
    except (
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
        AttributeError,
        ValueError,
        RecursionError,
    ):
        raise ValueError("invalid_signoff_operation") from None


def visible(ctx, state):
    observer(ctx)
    s = state
    ensure(not s or s["_scope"] == _scope(ctx))
    ensure(not s or s.get("_seal") == _seal(s))
    if s and instant(ctx["now"]) < instant(s["_at"]):
        return {"phase": "future"}
    if not s.get("phase"):
        q = _quote(ctx) if ctx["actor"] in ctx["admins"] else None
        return {
            "archived": len(s.get("archive", [])),
            "quote": q,
        }
    me = ctx["actor"]
    admin = me in ctx["admins"]
    owns = me == s["_owner"]["by"] and live(ctx, s["_owner"])
    if not _active(ctx, s):
        return {"phase": "stale", "can_withdraw": owns or admin}
    if me not in (s["_owner"]["by"], s["_reviewer"]["by"]):
        return {
            "phase": s["phase"],
            "restricted": True,
            "title": s["quote"]["title"],
        }
    return {
        **strip({k: v for k, v in s.items() if k != "archive"}),
        "stamp": digest(s),
        "can_withdraw": owns or admin,
        "owner": s["_owner"]["by"],
        "reviewer": s["_reviewer"]["by"],
        "progress": _progress(s),
        "margin": _margin(s),
    }


def _line_options(add, r, owner, phase):
    def item(label, action, **params):
        add(label, action, item=r["id"], **params)

    if phase == "draft" and owner:
        item(
            "设置验收条件",
            "criterion",
            **r.get(
                "criterion",
                {
                    "metric": "",
                    "direction": "至多",
                    "target": 0,
                    "unit": "",
                },
            ),
        )
        if "criterion" in r:
            item(
                "登记验前基准",
                "baseline",
                value=r.get("baseline", {}).get("value", 0),
                proof="",
            )
        item(
            "设置抽样方案",
            "sample",
            **r.get(
                "sample",
                {
                    "population": 10,
                    "quantity": 3,
                    "allowed": 0,
                },
            ),
        )
    if phase != "work":
        return
    stage = r["state"]
    if r.get("hold"):
        if not owner:
            item("裁定争议", "resolve", repair=True, note="", proof="")
        return
    if owner:
        if stage == "planned":
            item("登记交付", "deliver", version="", location="", proof="")
        if stage == "testing":
            lines = "\n".join(f"{n}," for n in r["sample"]["indices"])
            item(
                "登记同样本复验" if len(r["runs"]) > 1 else "登记实测",
                "measure",
                lines=lines,
                proof="",
            )
        if stage == "defect":
            item(
                "登记修复",
                "fix",
                version="",
                location="",
                cause="",
                remedy="",
                proof="",
            )
        if stage == "qualified":
            if "customer" not in r:
                cost = r.get("cost", {})
                item(
                    "登记累计实耗",
                    "costs",
                    labor=cost.get("labor", 0),
                    external=cost.get("external", 0),
                    proof="",
                )
            if "cost" in r and "customer" not in r:
                item(
                    "记录客户确认",
                    "customer",
                    role="",
                    location="",
                    excerpt="",
                    proof="",
                )
            if "customer" in r:
                item("提交本项验收", "submit")
                item("撤换确认单", "amend", reason="")
        if stage in ("defect", "qualified", "submitted", "accepted"):
            item("发起争议", "dispute", reason="", proof="")
    if not owner:
        if stage == "submitted":
            item("复核本项", "review", approve=False, note="")
        if stage == "accepted":
            item("重开本项", "reopen", reason="")
    if stage in ("qualified", "submitted", "accepted"):
        item("补报现场缺陷", "report", reason="", proof="")


def examples(ctx, s):
    out = []

    def add(label, action, **params):
        if ctx.get("readonly") and action not in READS:
            return
        if action not in ("withdraw", "import_estimate"):
            params["stamp"] = s["stamp"]
        out.append({"label": label, "cmd": {"action": action, **params}})

    phase = s.get("phase")
    who = ctx["actor"]
    if not phase:
        options = [
            u for u in ctx["editors"] if u not in ctx["admins"] and who in ctx["admins"]
        ]
        if options and ctx["admins"] and s["quote"]:
            add(
                "承接已签报价",
                "import_estimate",
                stamp=s["quote"]["stamp"],
                owner=options[0],
            )
        return out
    if phase == "accepted" and s.get("stamp"):
        add("生成签收摘要", "receipt")
    if s.get("restricted"):
        return out
    if s.get("can_withdraw"):
        add("撤销验收单", "withdraw", reason="")
    if phase in ("stale", "future"):
        return out
    owner = who == s["owner"]
    for r in s["rows"]:
        _line_options(add, r, owner, phase)
    if phase == "draft" and owner and all(map(_planned, s["rows"])):
        add("提交验收方案", "submit_plan")
    if phase == "plan_review" and not owner:
        add("复核验收方案", "review_plan", approve=False, note="")
    if phase in ("work", "closing", "accepted"):
        add("生成分项清单", "progress")
    if phase in ("work", "closing"):
        add("试算新增支出", "scenario", extra=0)
    if phase == "work" and owner and not s["progress"]["pending"]:
        if s["margin"]["requires_reason"]:
            add("解释超支或亏损", "explain", cause="", allocation="", remedy="")
        if not s["margin"]["requires_reason"] or s.get("explanation"):
            add("提交全单收口", "close", note="", proof="")
    if phase == "closing" and not owner:
        add("复核全单收口", "decide", approve=False, note="")
    return out
