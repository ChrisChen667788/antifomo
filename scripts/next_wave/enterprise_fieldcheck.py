"""A project-scoped evaluation window. Never record queries, answers or sample ids."""

from copy import deepcopy

from enterprise_library import clean
from enterprise_response import live, observer
from enterprise_variance import CAUSES, ROLES
from forecast_io import ensure, instant
from guarded import digest

READS = {"compare"}
KINDS = ("合成演练", "已获授权的脱敏样本")
FIELDS = {
    "open": "kind reviewer hours",
    "confirm": "stamp consent",
    "close": "stamp",
    "compare": "stamp role question expected redacted",
}


def bind(c):
    return digest(["fieldcheck.1", c["space"], c["project"], c["region"]])


def phase(c, s):
    if not s:
        return "empty"
    ensure(s["binding"] == bind(c))
    if s.get("closed"):
        return "closed"
    age = (instant(c["now"]) - instant(s["at"])).total_seconds()
    if not (
        0 <= age < s["hours"] * 3600
        and s["basis"] == c["basis"]
        and live(c, s["lead"])
        and s["lead"]["by"] in c["admins"]
        and live(c, s["peer"])
    ):
        return "stale"
    if s.get("agreed") and instant(s["agreed"]) > instant(c["now"]):
        return "stale"
    return "open" if s.get("agreed") else "pending"


def bridge(c, s):
    # Validation is never a substitute for an operational handoff.
    return None


def visible(c, s):
    observer(c)
    current = phase(c, s)
    generation = c.get("_generation", 18)
    admin = c["actor"] in c["admins"]
    participating = current in {"pending", "open"} and c["actor"] in (
        s["peer"]["by"],
        s["lead"]["by"],
    )
    stamp = digest([generation, s]) if generation == 20 else digest(s)
    return {
        "baseline": {19: "V18", 20: "V19"}.get(generation, "V16"),
        "candidate": f"V{generation}",
        "phase": current
        if participating or admin or current in {"empty", "closed"}
        else "restricted",
        "stamp": stamp if participating or admin else "",
        "kind": s["kind"] if participating else "",
        "hours": s["hours"] if participating else 0,
        "cycle": s.get("cycle", 0),
        "can_open": admin
        and current in ("closed", "empty", "stale")
        and not c.get("readonly"),
        "can_close": (admin or participating)
        and current in ("pending", "open", "stale")
        and not c.get("readonly"),
        "can_confirm": participating
        and current == "pending"
        and c["actor"] == s["peer"]["by"]
        and not c.get("readonly"),
        "can_compare": participating and current == "open",
        "causes": {k: v[0] for k, v in CAUSES.items()},
        "roles": list(ROLES),
        "kinds": list(KINDS),
    }


def run(c, s, cmd):
    action = cmd.get("action")
    ensure(
        type(action) is str
        and action in FIELDS
        and set(cmd) == {"action", *FIELDS[action].split()}
    )
    v = visible(c, s)
    if action != "open":
        ensure(v["stamp"] and cmd["stamp"] == v["stamp"])
    ensure(v["can_" + action])
    if action == "compare":
        ensure(
            cmd["redacted"] is True
            and type(cmd["role"]) is str
            and cmd["role"] in ROLES
        )
        labels = cmd["expected"]
        ensure(
            type(labels) is list
            and len(labels) <= len(CAUSES)
            and all(type(k) is str and k in CAUSES for k in labels)
            and len(set(labels)) == len(labels)
        )
        text = clean(cmd["question"], 160)
        out = {}
        for arm in ("baseline", "candidate"):
            answer = c["_practice_search"](arm, text, cmd["role"])
            guess = sorted(answer["routes"])
            out[arm] = {
                "guess": guess,
                "exact": sorted(labels) == guess,
                "extra": sorted(set(guess) - set(labels)),
                "missed": sorted(set(labels) - set(guess)),
                "model": answer["model"],
            }
        return {
            "comparison": out,
            "versions": {name: v[name] for name in out},
            "expected": sorted(labels),
            "role": cmd["role"],
            "kind": s["kind"],
        }
    work = deepcopy(s)
    if action == "open":
        ensure(
            cmd["kind"] in KINDS
            and type(cmd["hours"]) is int
            and 1 <= cmd["hours"] <= 48
            and type(cmd["reviewer"]) is str
            and cmd["reviewer"] != c["actor"]
        )
        work = {
            "lead": observer(c),
            "peer": observer(c, cmd["reviewer"]),
            "at": c["now"],
            "hours": cmd["hours"],
            "kind": cmd["kind"],
            "basis": c["basis"],
            "cycle": s.get("cycle", 0) + 1,
            "binding": bind(c),
        }
    elif action == "confirm":
        ensure(cmd["consent"] is True)
        work["agreed"] = c["now"]
    else:
        work = {"closed": True, "binding": bind(c), "cycle": s["cycle"]}
    s.clear()
    s.update(work)
    return {"phase": phase(c, s)}


def examples(c, v):
    out = []

    def add(label, action, **extra):
        out.append({"label": label, "cmd": {"action": action, **extra}})

    peer = next((x for x in c["editors"] if x != c["actor"]), None)
    if v["can_open"] and peer:
        add("发起检验", "open", reviewer=peer, kind=KINDS[0], hours=4)
    if v["can_confirm"]:
        add("确认检验范围", "confirm", stamp=v["stamp"], consent=False)
    if v["can_compare"]:
        add(
            "同题对照",
            "compare",
            stamp=v["stamp"],
            role="售前",
            question="",
            expected=[],
            redacted=False,
        )
    if v["can_close"]:
        add("结束检验", "close", stamp=v["stamp"])
    return out
