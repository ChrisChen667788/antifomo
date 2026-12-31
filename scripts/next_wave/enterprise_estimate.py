"""Versioned, project-bound change estimates. Records evidence, never sends an offer."""

from copy import deepcopy
from datetime import timedelta
from unicodedata import normalize

from enterprise_response import CURRENCIES, code, live, number, observer, text
from forecast_io import ensure, instant
from guarded import digest

READS = {"compare", "preview", "brief"}
FIELDS = {
    "start": "stamp currency expires reviewer",
    "price": "item role quarters rate cost_rate fee expense discount justification",
    "remove": "item",
    "terms": "payment requires excludes",
    "assign": "reviewer",
    "compare": "extra_discount overrun",
    "submit": "",
    "approve": "stamp note reference",
    "return": "stamp item note",
    "preview": "",
    "deliver": "stamp reference",
    "dispute": "stamp reference note",
    "accept": "stamp reference currency total",
    "brief": "",
    "withdraw": "reason",
}
MAX_MONEY = 10**12
MAX_RATE = 10**9
MAX_QUARTERS = 40000
MAX_DAYS = 90
POLICY = {"discount": 1000, "margin": 2000, "value": 50_000_000}
INVALID = (KeyError, IndexError, TypeError, ValueError, OverflowError, AttributeError)


def _scope(ctx):
    return digest(["estimate.1", ctx["region"], ctx["space"], ctx["project"]])


def _clean(value, limit=240):
    value = text(value, limit).strip()
    ensure(value.isprintable())
    return value


def _key(value):
    key = "".join(ch for ch in normalize("NFKC", value).casefold() if ch.isalnum())
    ensure(key)
    return key


def _upstream(ctx):
    u = ctx.get("_scope")
    if not u:
        return None
    try:
        if instant(u["expires"]) <= instant(ctx["now"]):
            return None
        ensure(isinstance(u["items"], list) and 1 <= len(u["items"]) <= 20)
        items = [
            {"id": code(v["id"]), "title": _clean(v["title"], 300)} for v in u["items"]
        ]
        ensure(len({v["id"].casefold() for v in items}) == len(items))
        return {
            "stamp": _clean(u["stamp"]),
            "title": _clean(u["title"], 512),
            "expires": u["expires"],
            "items": items,
        }
    except INVALID:
        return None


def _seal(s):
    return digest({k: v for k, v in s.items() if k != "_seal"})


def _fresh(ctx, s):
    return bool(
        s.get("phase")
        and s["scope"] == _scope(ctx)
        and s.get("_seal") == _seal(s)
        and s["basis"] == ctx["basis"]
        and s["source"] == _upstream(ctx)
        and instant(s["updated"]) <= instant(ctx["now"]) < instant(s["expires"])
        and live(ctx, s["owner"])
        and live(ctx, s["reviewer"])
        and s["owner"]["by"] != s["reviewer"]["by"]
        and (
            s["phase"] == "draft"
            or not s["approval_required"]
            or s["reviewer"]["by"] in ctx["admins"]
        )
    )


def _reviewer(ctx, user):
    ensure(isinstance(user, str) and user != ctx["actor"])
    return observer(ctx, user)


def _new(ctx, s, cmd):
    source = _upstream(ctx)
    ensure(not s.get("phase") and source and source["stamp"] == cmd["stamp"])
    ensure(cmd["currency"] in CURRENCIES)
    expiry, now = instant(cmd["expires"]), instant(ctx["now"])
    ensure(
        now < expiry <= min(instant(source["expires"]), now + timedelta(days=MAX_DAYS))
    )
    s.update(
        scope=_scope(ctx),
        source=source,
        basis=ctx["basis"],
        phase="draft",
        edition=s.get("edition", 0) + 1,
        currency=cmd["currency"],
        expires=expiry.isoformat(),
        owner=observer(ctx),
        reviewer=_reviewer(ctx, cmd["reviewer"]),
        lines={},
        terms={},
        revisions=[],
        approval_required=False,
    )


def _price(c):
    discount = number(c["discount"], 0, 10000)
    note = _clean(c["justification"]) if discount or c["justification"] != "" else ""
    if discount:
        _key(note)
    return {
        "role": _clean(c["role"], 60),
        "quarters": number(c["quarters"], 1, MAX_QUARTERS),
        "rate": number(c["rate"], 1, MAX_RATE),
        "cost_rate": number(c["cost_rate"], 1, MAX_RATE),
        "fee": number(c["fee"], 0, MAX_MONEY),
        "expense": number(c["expense"], 0, MAX_MONEY),
        "discount": discount,
        "justification": note,
    }


def _amount(numerator, denominator):
    # Round non-negative amounts half up at each line, never in binary floats.
    return (numerator + denominator // 2) // denominator


def _amounts(total, cost):
    return {
        "total": total,
        "cost": cost,
        "profit": total - cost,
        "margin_tenths": (total - cost) * 1000 // total if total else None,
    }


def _row(v, extra_discount=0, overrun=0):
    labor = _amount(v["quarters"] * v["rate"], 4)
    labor_cost = _amount(v["quarters"] * v["cost_rate"] * (10000 + overrun), 40000)
    gross = labor + v["fee"]
    cost = labor_cost + v["expense"]
    number(gross)
    number(cost)
    discount = _amount(gross * v["discount"], 10000)
    # Tiny fractional amounts must not silently turn into free work.
    ensure(v["discount"] == 10000 or discount < gross)
    extra = _amount((gross - discount) * extra_discount, 10000)
    return dict(
        labor=labor,
        labor_cost=labor_cost,
        gross=gross,
        discount_value=discount,
        extra=extra,
        **_amounts(gross - discount - extra, cost),
    )


def _summary(s, extra_discount=0, overrun=0):
    rows = {i: _row(v, extra_discount, overrun) for i, v in s["lines"].items()}
    sums = {
        k: sum(v[k] for v in rows.values())
        for k in ("gross", "discount_value", "extra", "total", "cost")
    }
    number(sums["gross"], 0, MAX_MONEY)
    if not overrun:
        number(sums["cost"], 0, MAX_MONEY)
    risks = []
    if sums["gross"] >= POLICY["value"]:
        risks.append("折前总额达到授权线")
    for key, row in rows.items():
        if not row["total"]:
            risks.append(key + " 免费让步")
        elif row["profit"] * 10000 < row["total"] * POLICY["margin"]:
            risks.append(key + " 毛利不足")
        if s["lines"][key]["discount"] > POLICY["discount"] or (
            extra_discount
            and (row["discount_value"] + row["extra"]) * 10000
            > row["gross"] * POLICY["discount"]
        ):
            risks.append(key + " 折扣超限")
    return dict(
        rows=rows,
        risks=risks,
        losses=[k for k, v in rows.items() if v["profit"] < 0],
        **{**sums, **_amounts(sums["total"], sums["cost"])},
    )


def _ids(s):
    return [x["id"] for x in s["source"]["items"]]


def _diff(s):
    if not s["revisions"]:
        return None
    last = s["revisions"][-1]
    changed = [i for i in _ids(s) if last["_items"][i] != digest(s["lines"].get(i))]
    now = _summary(s)
    return {
        "changed": changed,
        "terms_changed": last["_terms"] != digest(s["terms"]),
        "price_delta": now["total"] - last["total"],
        "cost_delta": now["cost"] - last["cost"],
    }


def _missing(ctx, s):
    gaps = [v["title"] for v in s["source"]["items"] if v["id"] not in s["lines"]]
    if not s["terms"]:
        gaps.append("付款、前提和排除事项")
    if _summary(s)["risks"] and s["reviewer"]["by"] not in ctx["admins"]:
        gaps.append("须由另一位管理员复核")
    diff = _diff(s)
    if diff:
        last = s["revisions"][-1]
        if last.get("item") and last["item"] not in diff["changed"]:
            gaps.append("请修订被退回的条目 " + last["item"])
        elif not diff["changed"] and not diff["terms_changed"]:
            gaps.append("请按上次反馈修订")
    return gaps


def _draft(ctx, s, c):
    action = c["action"]
    if action in ("price", "remove"):
        item = c["item"]
        ensure(item in _ids(s))
        if action == "remove":
            del s["lines"][item]
        else:
            s["lines"][item] = _price(c)
            _summary(s)
    elif action == "terms":
        terms = {key: _clean(c[key]) for key in ("payment", "requires", "excludes")}
        ensure(_key(terms["requires"]) != _key(terms["excludes"]))
        s["terms"] = terms
    elif action == "assign":
        ensure(c["reviewer"] != s["reviewer"]["by"])
        s["reviewer"] = _reviewer(ctx, c["reviewer"])
    else:
        ensure(action == "submit" and not _missing(ctx, s))
        s["approval_required"] = bool(_summary(s)["risks"])
        s["stamp"] = digest([s["_seal"], ctx["now"], "estimate.submit"])
        s["phase"] = "review"


def _proof(ctx, s, c):
    ref = _clean(c["reference"], 120)
    key = digest(_key(ref))
    used = s.setdefault("_used", [])
    ensure(key not in used)
    used.append(key)
    return {**observer(ctx), "reference": ref}


def _reopen(s, record):
    values = _summary(s)
    s["revisions"].append(
        {
            **record,
            "total": values["total"],
            "cost": values["cost"],
            "_items": {k: digest(v) for k, v in s["lines"].items()},
            "_terms": digest(s["terms"]),
            "stamp": s.pop("stamp"),
        }
    )
    s.pop("approval", None)
    s.pop("delivery", None)
    s.update(phase="draft", approval_required=False)


def _advance(ctx, s, c):
    a = c["action"]
    ensure(c["stamp"] == s["stamp"])
    if a in ("return", "approve"):
        ensure(s["phase"] == "review" and ctx["actor"] == s["reviewer"]["by"])
        note = _clean(c["note"])
        if a == "return":
            ensure(c["item"] in ["", *_ids(s)])
            _reopen(
                s,
                {**observer(ctx), "item": c["item"], "kind": "内部退回", "note": note},
            )
        else:
            s["approval"] = {**_proof(ctx, s, c), "note": note}
            s["phase"] = "approved"
        return
    ensure(ctx["actor"] == s["owner"]["by"])
    if a == "deliver":
        ensure(s["phase"] == "approved")
        s["delivery"] = _proof(ctx, s, c)
        s["phase"] = "delivered"
        return
    ensure(s["phase"] == "delivered")
    if a == "dispute":
        _reopen(s, {**_proof(ctx, s, c), "kind": "客户异议", "note": _clean(c["note"])})
    else:
        ensure(a == "accept" and c["currency"] == s["currency"])
        ensure(number(c["total"], 0, MAX_MONEY) == _summary(s)["total"])
        s["acceptance"] = _proof(ctx, s, c)
        s["phase"] = "accepted"


def _withdraw(ctx, s, c):
    ensure(
        s.get("phase")
        and (
            ctx["actor"] in ctx["admins"]
            or (ctx["actor"] == s["owner"]["by"] and live(ctx, s["owner"]))
        )
    )
    history = s.get("history", []) + [
        {
            "at": ctx["now"],
            "edition": s["edition"],
            "phase": s["phase"],
            "reason": _clean(c["reason"]),
            "digest": s["_seal"],
        }
    ]
    prior = {k: s[k] for k in ("scope", "edition", "_used") if k in s}
    s.clear()
    s.update(prior, history=history)


def bridge(ctx, s):
    """Internal projection. The user-facing download has no cost data."""
    try:
        if not s or s.get("phase") != "accepted" or not _fresh(ctx, s):
            return None
        observer(ctx)
        if not all(live(ctx, s[k]) for k in ("approval", "delivery", "acceptance")):
            return None
        values = _summary(s)
        return {
            "stamp": s["_seal"],
            "title": s["source"]["title"],
            "expires": s["expires"],
            "items": deepcopy(s["source"]["items"]),
            "currency": s["currency"],
            "total": values["total"],
            "cost": values["cost"],
        }
    except INVALID:
        return None


def _read(ctx, s, c):
    action = c["action"]
    if action == "brief":
        result = bridge(ctx, s)
        ensure(result)
        result.pop("cost")
        return result
    ensure(ctx["actor"] in (s["owner"]["by"], s["reviewer"]["by"]))
    if action == "preview":
        ensure(s["phase"] in ("approved", "delivered", "accepted"))
        values = _summary(s)
        return {
            "title": s["source"]["title"],
            "stamp": s["stamp"],
            "currency": s["currency"],
            "expires": s["expires"],
            "total": values["total"],
            "terms": dict(s["terms"]),
            "items": [
                {**v, "total": values["rows"][v["id"]]["total"]}
                for v in s["source"]["items"]
            ],
        }
    ensure(len(s["lines"]) == len(_ids(s)))
    d = number(c["extra_discount"], 0, 10000)
    o = number(c["overrun"], 0, 10000)
    base, scenario = _summary(s), _summary(s, d, o)
    return {
        "extra_discount": d,
        "overrun": o,
        "scenario": scenario,
        "profit_delta": scenario["profit"] - base["profit"],
        "cost_delta": scenario["cost"] - base["cost"],
    }


def run(ctx, state, cmd):
    try:
        observer(ctx)
        action = cmd["action"]
        ensure(set(cmd) == {"action", *FIELDS[action].split()})
        if state:
            ensure(state["scope"] == _scope(ctx) and state["_seal"] == _seal(state))
            ensure(instant(ctx["now"]) >= instant(state["updated"]))
        if action in READS:
            ensure(_fresh(ctx, state))
            return {
                "action": action,
                action: _read(ctx, state, cmd),
                "submitted": False,
            }
        ensure(not ctx.get("readonly"))
        work = deepcopy(state)
        if action == "start":
            _new(ctx, work, cmd)
        elif action == "withdraw":
            _withdraw(ctx, work, cmd)
        else:
            ensure(_fresh(ctx, work))
            if work["phase"] == "draft":
                ensure(ctx["actor"] == work["owner"]["by"])
                _draft(ctx, work, cmd)
            else:
                _advance(ctx, work, cmd)
        work["updated"] = ctx["now"]
        work["_seal"] = _seal(work)
        state.clear()
        state.update(work)
        return {"action": action, "submitted": False}
    except INVALID:
        raise ValueError("invalid_estimate_operation") from None


def visible(ctx, s):
    observer(ctx)
    actor = ctx["actor"]
    if s:
        ensure(s["scope"] == _scope(ctx))
    if not s.get("phase"):
        source = _upstream(ctx)
        return {
            "source": source,
            "history": deepcopy(s.get("history", [])) if actor in ctx["admins"] else [],
        }
    own = actor == s["owner"]["by"] and live(ctx, s["owner"])
    allowed = own or actor in ctx["admins"]
    if not _fresh(ctx, s):
        return {"phase": "stale", "can_withdraw": allowed}
    status = {
        "phase": s["phase"],
        "can_withdraw": allowed,
        "title": s["source"]["title"],
        "edition": s["edition"],
        "expires": s["expires"],
    }
    if not own and actor != s["reviewer"]["by"]:
        return {**status, "restricted": True}
    view = {
        **status,
        "is_owner": own,
        "reviewer": s["reviewer"]["by"],
        "owner": s["owner"]["by"],
        "currency": s["currency"],
        "items": deepcopy(s["source"]["items"]),
        "lines": deepcopy(s["lines"]),
        "terms": dict(s["terms"]),
        "summary": _summary(s),
        "policy": dict(POLICY),
        "missing": _missing(ctx, s) if s["phase"] == "draft" else [],
        "revisions": [
            {
                k: v
                for k, v in r.items()
                if k in ("kind", "total", "cost", "note", "item", "at")
            }
            for r in s["revisions"]
        ],
        "difference": _diff(s),
        "stamp": s.get("stamp"),
    }
    for name in ("approval", "delivery", "acceptance"):
        if name in s:
            view[name] = {
                k: v
                for k, v in s[name].items()
                if k in ("by", "at", "reference", "note")
            }
    return view


def examples(ctx, s):
    menu = []

    def add(label, action, **values):
        if not ctx.get("readonly") or action in READS:
            menu.append({"label": label, "cmd": {"action": action, **values}})

    others = [
        user
        for user in ctx["editors"]
        if user != ctx["actor"] and ctx["_tickets"].get(user)
    ]
    phase = s.get("phase")
    if not phase:
        source = s.get("source")
        if source and others:
            default = min(
                instant(ctx["now"]) + timedelta(days=14), instant(source["expires"])
            )
            add(
                "承接变更范围",
                "start",
                stamp=source["stamp"],
                currency="CNY",
                expires=default.isoformat(),
                reviewer=next((u for u in others if u in ctx["admins"]), others[0]),
            )
        return menu
    if phase == "accepted":
        add("生成交接清单", "brief")
    if phase != "stale" and not s.get("restricted"):
        mine = s["is_owner"]
        stamp = s["stamp"]
        if phase in ("approved", "delivered", "accepted"):
            add("生成报价预览", "preview")
        if phase == "draft" and mine:
            pending = next(
                (v for v in s["items"] if v["id"] not in s["lines"]), s["items"][0]
            )
            add(
                "保存分项估价",
                "price",
                item=pending["id"],
                role="",
                quarters=4,
                rate=0,
                cost_rate=0,
                fee=0,
                expense=0,
                discount=0,
                justification="",
            )
            if s["lines"]:
                add("清除分项估价", "remove", item=next(iter(s["lines"])))
            add(
                "保存报价条款",
                "terms",
                **(s["terms"] or {"payment": "", "requires": "", "excludes": ""}),
            )
            options = [u for u in others if u != s["reviewer"]]
            if options:
                add("改派复核人", "assign", reviewer=options[0])
            if not s["missing"]:
                add("提交报价复核", "submit")
        if phase == "review" and not mine:
            add("核准报价", "approve", stamp=stamp, note="", reference="")
            add("退回报价", "return", stamp=stamp, item="", note="")
        if phase == "approved" and mine:
            add("登记已送达", "deliver", stamp=stamp, reference="")
        if phase == "delivered" and mine:
            add(
                "登记客户接受",
                "accept",
                stamp=stamp,
                reference="",
                currency=s["currency"],
                total=None,
            )
            add("登记客户异议", "dispute", stamp=stamp, reference="", note="")
        if len(s["lines"]) == len(s["items"]):
            add("比较议价与超支", "compare", extra_discount=500, overrun=1000)
    if s.get("can_withdraw"):
        add("撤销报价", "withdraw", reason="")
    return menu
