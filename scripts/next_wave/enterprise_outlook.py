"""Internal deal calls. Forecasts are not orders, bank receipts or external commitments."""

from collections import Counter
from copy import deepcopy
from datetime import timedelta
from itertools import pairwise

import enterprise_signals as signals
from enterprise_library import clean
from enterprise_response import CURRENCIES, live, number, observer, strip
from forecast_io import day, ensure, instant
from guarded import digest

SCHEMA = {
    "propose": "currency amount probability close horizon tier evidence quote locator expires pins reason",
    "decide": "stamp approve note",
    "withdraw": "stamp note",
    "record": "stamp won actual on receipt",
    "attest": "stamp approve note",
    "meeting": "currency horizon target",
    "question": "stamp question",
    "compare_signals": "stamp question keys budget",
}
READS = {"meeting", "question", "compare_signals"}
STAGES = ("mutual", "pilot", "rollout")
TIERS = {"管道": 0, "争取": 1, "承诺": 2}
MAX = 10**12


def ratio(n, d):
    return (n + d // 2) // d if d else None


def weighted(amount, probability):
    return ratio(number(amount, 1, MAX) * number(probability, 0, 10000), 10000)


def scope(c):
    return digest(["outlook.1", c["space"], c["project"], c["region"]])


def pins(c):
    return {m: c["_" + m]["stamp"] for m in STAGES if c.get("_" + m)}


def require_pins(c, tier):
    ensure(tier in TIERS)
    available = pins(c)
    required = set(STAGES[: TIERS[tier]])
    if tier == "承诺" and (
        c.get("_rollout")
        or c.get("_milestones", {}).get("rollout", {}).get("started")
        or c.get("_rollout_started")
    ):
        required.add("rollout")
    ensure(required <= available.keys())
    ensure(all(c.get("_linked_stages", {}).get(m) for m in required - {"mutual"}))
    return {k: available[k] for k in sorted(required)}


def current(c, row):
    if not row or row["basis"] != c["basis"] or not live(c, row["author"]):
        return False
    if any(k in row and not live(c, row[k]) for k in ("review", "outcome", "check")):
        return False
    try:
        if require_pins(c, row["tier"]) != row["pins"]:
            return False
    except ValueError:
        return False
    now = instant(c["now"])
    chronology = [
        instant(row[k]["at"])
        for k in ("author", "review", "outcome", "check")
        if k in row
    ]
    return chronology == sorted(chronology) and chronology[-1] <= now < instant(
        row["expires"]
    )


def latest(c, s):
    observer(c)
    ensure(not s or scope(c) == s["scope"])
    return s["rounds"][-1] if s else None


def phase(c, row):
    if not row:
        return "空白"
    if row["phase"] in ("已撤回", "已退修"):
        return row["phase"]
    if not current(c, row):
        return "已结案 · 历史" if row["phase"] == "已结案" else "待重报"
    if row["phase"] == "待复核" and day(row["close"]) < instant(c["now"]).date():
        return "待重报"
    return row["phase"]


def can_propose(c, r):
    return phase(c, r) in ("空白", "已退修", "已撤回", "已复核", "待重报") and (
        not r
        or c["actor"] in c["admins"]
        or (live(c, r["author"]) and c["actor"] == r["author"]["by"])
    )


def period_pending(c, r, status):
    return (
        status in ("已复核", "结果待核")
        and day(r["horizon"]) < instant(c["now"]).date()
    )


def bridge(c, s):
    r = latest(c, s)
    status = phase(c, r)
    if period_pending(c, r, status) or status not in {"已复核", "结果待核", "已结案"}:
        return None
    return {"stamp": digest(r), "title": "经营预测"}


def schedule(row, previous):
    """Reconcile a forecast at the previous cut-off, isolating timing and probability."""
    if not previous:
        return None
    a, b = previous, row
    same_rate = weighted(b["amount"], a["probability"])
    value = b["weighted"] if b["close"] <= a["horizon"] else 0
    return {
        "prior": a["weighted"],
        "cutoff": a["horizon"],
        "amount": same_rate - a["weighted"],
        "probability": b["weighted"] - same_rate,
        "timing": value - b["weighted"],
        "closing": value,
        "days": (day(b["close"]) - day(a["close"])).days,
    }


def trend(rows):
    approved = [
        r for r in rows if r["phase"] != "已撤回" and r.get("review", {}).get("approve")
    ]
    slips = days = 0
    for prev, cur in pairwise(approved):
        drift = (day(cur["close"]) - day(prev["close"])).days
        if drift <= 0:
            slips = days = 0
        else:
            slips += 1
            days += drift
    return {
        "slips": slips,
        "days": days,
        "bridge": schedule(approved[-1], approved[-2]) if len(approved) > 1 else None,
    }


def score(row):
    result = row["outcome"]
    hit = result["won"] and result["on"] <= row["horizon"]
    amount = result["actual"] if hit else 0
    return {
        "actual": amount,
        "variance": amount - row["weighted"],
        "late_win": result["won"] and not hit,
        "hit": hit,
        "squared": (row["probability"] - int(hit) * 10000) ** 2,
    }


def summary(c, s):
    """The portfolio projection cannot carry text, identifiers, tickets or rejected drafts."""
    r = latest(c, s)
    status = phase(c, r)
    if period_pending(c, r, status):
        return {"status": "跨期待核"}
    if status not in ("已复核", "结果待核", "已结案"):
        return {"status": status}
    return {
        **{k: r[k] for k in ("currency", "horizon", "tier", "weighted", "amount")},
        "status": status,
        "score": score(r) if status == "已结案" else None,
    }


def book(c, s, currency, horizon, target):
    number(target, 0, MAX * 30)
    ensure(currency in CURRENCIES)
    day(horizon)
    peers = c.get("_forecasts", {"rows": [], "limited": False})
    excluded = Counter()
    active = []
    closed = []
    for row in [summary(c, s), *peers["rows"]]:
        if "currency" not in row:
            excluded[row["status"]] += 1
        elif row["currency"] != currency:
            excluded["异币种"] += 1
        elif row["horizon"] != horizon:
            excluded["异期间"] += 1
        elif row["score"] is not None:
            closed.append(row["score"])
        else:
            active.append(row)
    actual = sum(x["actual"] for x in closed)
    pipeline = sum(x["weighted"] for x in active)
    projected = pipeline + actual
    largest = max((x["weighted"] for x in active), default=0)
    return {
        "currency": currency,
        "horizon": horizon,
        "limited": peers["limited"],
        "open": len(active),
        "closed": len(closed),
        "excluded": dict(excluded),
        "gross": sum(x["amount"] for x in active),
        "pipeline": pipeline,
        "actual": actual,
        "projected": projected,
        "target": target,
        "shortfall": max(0, target - projected),
        "largest": largest,
        "stress_gap": max(0, target - projected + largest),
        "tier_counts": dict(Counter(r["tier"] for r in active)),
        "brier": sum(x["squared"] for x in closed) / len(closed) / 10**8
        if closed
        else None,
        "wape_bps": ratio(sum(abs(x["variance"]) for x in closed) * 10000, actual),
        "late": sum(x["late_win"] for x in closed),
    }


def propose(c, s, cmd):
    actor = observer(c)
    now = instant(c["now"])
    close = day(cmd["close"])
    horizon = day(cmd["horizon"])
    expires = instant(cmd["expires"])
    ensure(now.date() <= close <= horizon <= now.date() + timedelta(days=730))
    ensure(now < expires <= now + timedelta(days=1095) and close <= expires.date())
    ensure(
        cmd["currency"] in CURRENCIES
        and (not s or s["rounds"][0]["currency"] == cmd["currency"])
    )
    required = require_pins(c, cmd["tier"])
    ensure(cmd["pins"] == required)
    ensure(clean(cmd["quote"], 240) in clean(cmd["evidence"], 1600, lines=True))
    clean(cmd["locator"], 120)
    clean(cmd["reason"])
    amount = weighted(cmd["amount"], cmd["probability"])
    return {
        **{k: v for k, v in cmd.items() if k != "action"},
        "phase": "待复核",
        "basis": c["basis"],
        "author": actor,
        "weighted": amount,
    }


def earliest_expiry(c, row):
    """The forecast's own quote cannot extend an upstream attestation."""
    limits = [row["expires"]]
    for name in row["pins"]:
        ref = c.get("_" + name) or {}
        limits.extend(ref[key] for key in ("due", "expires") if ref.get(key))
    return min(limits, key=instant)


def signal_pack(c, s):
    r = latest(c, s)
    ensure(bridge(c, s))
    return signals.cards(
        {**r, "expires": earliest_expiry(c, r)},
        trend(s["rounds"]),
        instant(c["now"]),
        score(r) if r["phase"] == "已结案" else None,
    )


def same_signals(c, s, stamp):
    return bool(bridge(c, s)) and signal_pack(c, s)["stamp"] == stamp


def run(c, s, cmd):
    who = observer(c)
    action = cmd["action"]
    ensure(
        type(action) is str
        and action in SCHEMA
        and set(cmd) == {"action", *SCHEMA[action].split()}
    )
    r = latest(c, s)
    status = phase(c, r)
    if action == "meeting":
        return {
            "meeting": book(c, s, cmd["currency"], cmd["horizon"], cmd["target"]),
            "at": c["now"],
            "scope": "仅当前授权项目 · 内部预测",
        }
    if action in ("question", "compare_signals"):
        return signals.query(signal_pack(c, s), cmd, c.get("_ranker"))
    if action == "propose":
        ensure(can_propose(c, r))
        ensure(len(s.get("rounds", [])) < 100)
        row = propose(c, s, cmd)
        if not s:
            s.update(scope=scope(c), rounds=[])
        s["rounds"].append(row)
    else:
        ensure(r and cmd["stamp"] == digest(r))
        author = r["author"]["by"] == c["actor"]
        if action == "withdraw":
            ensure(
                status in ("待复核", "已复核", "结果待核")
                and (author or c["actor"] in c["admins"])
            )
            r.update(phase="已撤回", withdrawal={**who, "note": clean(cmd["note"])})
        elif action in ("decide", "attest"):
            ensure(type(cmd["approve"]) is bool)
            decision = {**who, "approve": cmd["approve"], "note": clean(cmd["note"])}
            if action == "decide":
                ensure(
                    status == "待复核"
                    and not author
                    and day(r["close"]) >= instant(c["now"]).date()
                )
                r.update(
                    phase="已复核" if cmd["approve"] else "已退修", review=decision
                )
            else:
                ensure(status == "结果待核" and c["actor"] != r["outcome"]["by"])
                if cmd["approve"]:
                    r.update(phase="已结案", check=decision)
                else:
                    ensure(len(r.get("returns", [])) < 30)
                    r.setdefault("returns", []).append(
                        {"outcome": r.pop("outcome"), "review": decision}
                    )
                    r["phase"] = "已复核"
        elif action == "record":
            ensure(status == "已复核" and author and type(cmd["won"]) is bool)
            ensure(
                instant(r["review"]["at"]).date()
                <= day(cmd["on"])
                <= instant(c["now"]).date()
            )
            actual = number(cmd["actual"], 0, MAX)
            ensure((actual > 0) == cmd["won"])
            receipt = clean(cmd["receipt"], 160)
            ensure(
                not any(
                    all(
                        entry["outcome"][k] == cmd[k]
                        for k in ("actual", "won", "on", "receipt")
                    )
                    for entry in r.get("returns", [])
                )
            )
            r.update(
                phase="结果待核",
                outcome={
                    **who,
                    "actual": actual,
                    "won": cmd["won"],
                    "on": cmd["on"],
                    "receipt": receipt,
                },
            )
    return {"phase": s["rounds"][-1]["phase"]}


def visible(c, s):
    r = latest(c, s)
    status = phase(c, r)
    historical = [
        {
            k: row[k]
            for k in (
                "currency",
                "amount",
                "probability",
                "horizon",
                "close",
                "weighted",
                "tier",
                "phase",
            )
        }
        for row in s.get("rounds", [])
    ]
    try:
        require_pins(c, "承诺")
        can_commit = True
    except ValueError:
        can_commit = False
    info = {
        "can_commit": can_commit,
        "phase": status,
        "pins": pins(c),
        "can_propose": can_propose(c, r) and len(historical) < 100,
        "period_pending": period_pending(c, r, status),
        "history": historical,
        "requires_rollout": bool(c.get("_rollout_started")),
        "trend": trend(s.get("rounds", [])),
    }
    if r:
        info.update(stamp=digest(r), sealed=r["phase"] == "已结案")
        info["current"] = {
            k: r[k]
            for k in ("currency", "close", "horizon", "amount", "probability", "tier")
        }
        if current(c, r):
            info["effective_until"] = earliest_expiry(c, r)
            info["current"] = strip({k: v for k, v in r.items() if k != "basis"})
        if r["phase"] == "已结案":
            info["score"] = score(r)
        if bridge(c, s):
            info["signals"] = signal_pack(c, s)
    return deepcopy(info)


def examples(c, v):
    status = v["phase"]
    now = instant(c["now"])
    today = now.date()
    row = v.get("current", {})
    items = []

    def add(label, action, **kw):
        items.append({"label": label, "cmd": {"action": action, **kw}})

    # Only expose the opaque revision of the full active record for write preconditions.
    stamp = v.get("stamp")
    author = row.get("author", {}).get("by") == c["actor"]
    manager = c["actor"] in c["admins"]
    if v["can_propose"]:
        add(
            "提交预测" if not row else "提交修订",
            "propose",
            currency=row.get("currency", "CNY"),
            amount=row.get("amount", 10000000),
            probability=row.get("probability", 5000),
            tier="管道",
            pins={},
            close=max(row.get("close", ""), (today + timedelta(days=14)).isoformat()),
            horizon=max(
                row.get("horizon", ""), (today + timedelta(days=30)).isoformat()
            ),
            locator="",
            evidence="",
            quote="",
            reason="",
            expires=(now + timedelta(days=90)).isoformat(),
        )
    if status in ("待复核", "结果待核") and not author:
        action = "decide" if status == "待复核" else "attest"
        for ok, label in [
            (True, "核准预测" if action == "decide" else "核实结果"),
            (False, "退回补正"),
        ]:
            add(label, action, stamp=stamp, approve=ok, note="")
    if status == "已复核" and author:
        add(
            "登记结果",
            "record",
            stamp=stamp,
            won=True,
            actual=row["amount"],
            on=today.isoformat(),
            receipt="",
        )
    if stamp and (author or manager) and status in ("待复核", "已复核", "结果待核"):
        add("撤回本次预测", "withdraw", stamp=stamp, note="")
    if "signals" in v:
        add(
            "查本次风险",
            "question",
            stamp=v["signals"]["stamp"],
            question="下次该问什么",
        )
    add(
        "生成例会摘要",
        "meeting",
        currency=row.get("currency", "CNY"),
        horizon=row.get("horizon", (today + timedelta(days=30)).isoformat()),
        target=0,
    )
    return items
