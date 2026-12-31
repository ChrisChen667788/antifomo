"""Role-specific retrieval of opted-in observations. Only save confirmed filters."""

from copy import deepcopy

from enterprise_finder_language import classify
from enterprise_response import live, observer, strip
from enterprise_variance import CAUSES, ROLE_CHECKS, ROLES
from forecast_io import ensure, instant
from guarded import digest

READS = {"query", "replay"}
FIELDS = {
    "query": "question role selected outcome",
    "save": "role selected outcome",
    "replay": "key",
    "remove": "key",
}
OUTCOMES = ("全部结果", "有改善", "未改善")


def criteria(role, selected, outcome):
    ensure(type(role) is str and role in ROLES and outcome in OUTCOMES)
    ensure(
        type(selected) is list
        and len(selected) <= len(CAUSES)
        and all(type(k) is str and k in CAUSES for k in selected)
        and len(selected) == len(set(selected))
    )
    return {"role": role, "selected": sorted(selected), "outcome": outcome}


def search(c, question, role, selected=None, outcome="全部结果"):
    spec = criteria(role, [] if selected is None else selected, outcome)
    ensure(type(question) is str)
    if spec["selected"]:
        # Never send a discarded text draft to a model.
        ensure(not question)
        result = {
            "routes": dict.fromkeys(spec["selected"], "selected"),
            "model": "not_needed",
            "excluded": [],
            "fallback_blocked": False,
        }
    else:
        entries = (c.get("_vocabulary") or {}).get("entries", [])
        if c.get("_generation", 16) >= 17:
            if c["_generation"] >= 20:
                from enterprise_structured import route
            elif c["_generation"] >= 19:
                from enterprise_reliable import route
            else:
                from enterprise_reasoning import route

            result = route(
                question,
                entries,
                c.get("_finder_model"),
                role=role,
                corrections=(c.get("_calibration") or {}).get("entries", []),
                **(
                    {"peers": c.get("_suggestions", [])}
                    if c["_generation"] >= 19
                    else {}
                ),
            )
        else:
            result = classify(question, entries, c.get("_finder_model"))
    pool = c.get("_lessons", {"projects": [], "limited": False})
    rows = pool["projects"]
    ensure(
        len(rows) <= 30
        and all(
            len(r) == 1 and all(k in CAUSES and type(v) is bool for k, v in r.items())
            for r in rows
        )
    )
    cards = []
    choices = sorted(result["routes"])
    for k in choices:
        votes = [r[k] for r in rows if k in r]
        improved = sum(votes)
        subset = {
            "全部结果": len(votes),
            "有改善": improved,
            "未改善": len(votes) - improved,
        }[outcome]
        if not subset:
            continue
        cards.append(
            {
                "cause": k,
                "label": CAUSES[k][0],
                "projects": len(votes),
                "improved": improved,
                "unchanged": len(votes) - improved,
                "subset": subset,
                "action": ROLES[role] + " · " + ROLE_CHECKS[role][k],
                "check": CAUSES[k][2],
            }
        )
    status = (
        "ok"
        if cards
        else (
            "unknown"
            if not choices
            else (
                "filtered"
                if any(k in row for k in choices for row in rows)
                else "no_evidence"
            )
        )
    )
    return {
        **result,
        "cards": sorted(cards, key=lambda a: (-a["subset"], a["cause"])),
        "limited": pool["limited"],
        "matched": [CAUSES[k][0] for k in choices],
        "status": status,
        "role": role,
        "outcome": outcome,
        "missing": [
            k for k in choices if not any(card["cause"] == k for card in cards)
        ],
    }


def binding(c):
    return digest(["finder.1", c["space"], c["project"], c["region"]])


def available(c, s):
    ensure(not s or s["binding"] == binding(c))
    return [
        p
        for p in s.get("filters", [])
        if p["person"]["by"] == c["actor"]
        and live(c, p["person"])
        and instant(p["person"]["at"]) <= instant(c["now"])
    ]


def bridge(c, s):
    # A saved filter is a shortcut, never evidence for a stage or approval.
    return None


def run(c, s, cmd):
    person = observer(c)
    pins = available(c, s)
    a = cmd["action"]
    ensure(
        type(a) is str and a in FIELDS and set(cmd) == {"action", *FIELDS[a].split()}
    )
    ensure(a in READS or not c.get("readonly"))
    if a == "query":
        return search(c, cmd["question"], cmd["role"], cmd["selected"], cmd["outcome"])
    data = deepcopy(s) or {"binding": binding(c), "filters": [], "seq": 0}
    if a == "save":
        spec = criteria(cmd["role"], cmd["selected"], cmd["outcome"])
        ensure(
            spec["selected"]
            and len(pins) < 8
            and all(p["filter"] != spec for p in pins)
        )
        data["filters"] = [r for r in data["filters"] if live(c, r["person"])]
        ensure(len(data["filters"]) < 500)
        data["seq"] += 1
        key = digest([data["binding"], person, data["seq"], spec])
        data["filters"].append({"person": person, "key": key, "filter": spec})
    else:
        entry = next((p for p in pins if p["key"] == cmd["key"]), None)
        ensure(entry)
        if a == "replay":
            return search(c, "", **entry["filter"])
        data["filters"].remove(entry)
    s.clear()
    s.update(data)
    return {"status": "saved" if a == "save" else "removed"}


def visible(c, s):
    observer(c)
    return {
        "filters": [{"key": p["key"], **strip(p["filter"])} for p in available(c, s)],
        "roles": list(ROLES),
        "causes": {k: v[0] for k, v in CAUSES.items()},
        "outcomes": list(OUTCOMES),
        "semantic": c.get("_generation", 16) >= 17,
        "reliable": c.get("_generation", 16) >= 19,
        "learning": c.get("_generation", 16) >= 18,
        "terms": len((c.get("_vocabulary") or {}).get("entries", [])),
        "enabled": bool(c.get("_finder_enabled")),
        "trace": c.get("_generation", 15) >= 16,
    }


def examples(c, v):
    return [
        {
            "label": "查找经验",
            "cmd": {
                "action": "query",
                "question": "客户想免费多加两家门店",
                "role": "销售",
                "selected": [],
                "outcome": "全部结果",
            },
        }
    ]
