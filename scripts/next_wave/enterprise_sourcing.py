"""Project-local subscriptions for published notices; no network or automatic qualification."""

import re
from copy import deepcopy

import enterprise_pursuit as pursuit
import enterprise_sourcing_fetch as feed
from enterprise_pursuit_feed import check_fields, issuer, live, norm, scope, text
from forecast_io import ensure, instant
from guarded import digest

READS = {"sample", "trace", "quality", "replay"}
DEFAULT = {
    "topics": {
        "artificial intelligence": 60,
        "software": 20,
        "人工智能": 50,
        "知识库": 40,
        "data platform": 40,
    },
    "cpv": ["72", "48"],
    "areas": [],
    "sources": ["UK", "TED", "LAB"],
    "exclude": ["物业保洁"],
    "minimum": 25,
}


def policy(raw):
    ensure(type(raw) is dict and set(raw) == set(DEFAULT))
    ensure(type(raw["topics"]) is dict and len(raw["topics"]) <= 24)
    ensure(type(raw["minimum"]) is int and 1 <= raw["minimum"] <= 100)

    def terms(values):
        ensure(type(values) is list and len(values) <= 24)
        result = [norm(text(v, 60)) for v in values]
        ensure(len(set(result)) == len(values))
        return result

    topics = terms(list(raw["topics"]))
    ensure(all(type(i) is int and 1 <= i <= 100 for i in raw["topics"].values()))
    keys = terms(raw["exclude"])
    ensure(not set(topics).intersection(keys))
    for k, rx in (
        ("cpv", "[0-9]{2,8}"),
        ("areas", "[A-Z]{3}"),
        ("sources", "UK|TED|LAB"),
    ):
        terms(raw[k])
        ensure(all(re.fullmatch(rx, v) for v in raw[k]))
    ensure(raw["sources"] and (topics or raw["cpv"]))
    return {
        **deepcopy(raw),
        "topics": dict(zip(topics, raw["topics"].values(), strict=True)),
        "exclude": keys,
    }


def match(query, word):
    if word.isascii():
        return bool(
            re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", query)
        )
    return word in query


def rank(p, r):
    q = norm(r["title"] + " " + r["body"])
    matches = {t: w for t, w in p["topics"].items() if match(q, t)}
    categories = sorted(
        {x for x in r["codes"] if any(x.startswith(prefix) for prefix in p["cpv"])}
    )
    blocked = [t for t in p["exclude"] if match(q, t)]
    if r["source"] not in p["sources"]:
        blocked.append("渠道不符")
    if p["areas"] and r["area"] not in p["areas"]:
        blocked.append("地区不符")
    score = min(100, sum(matches.values()) + (25 if categories else 0))
    return {
        "topics": matches,
        "categories": categories,
        "score": score,
        "blocked": blocked,
        "picked": score >= p["minimum"] and not blocked,
    }


def initialize(ctx):
    return {
        "scope": scope(ctx),
        "profile": policy(DEFAULT),
        "policy_rev": 1,
        "active": True,
        "entries": {},
        "batches": {},
        "closures": {},
        "journal": [],
    }


def store(s, key, r, package, ctx):
    row = s["entries"].get(key)
    signature = digest(r)
    old = []
    if row:
        if signature == row["version"] or any(
            signature == c["version"] for c in row.get("conflicts", [])
        ):
            return "duplicate"
        previous = row["row"]
        if instant(previous["published"]) > instant(r["published"]):
            return "historical"
        if (
            instant(previous["published"]) == instant(r["published"])
            and r["stage"] != "closed"
        ):
            # No fabricated ordering for conflicting TED records published on the same day.
            # Keep both page receipts for a later human comparison. Never expose
            # an old approval as an actionable stamp once a conflict is known.
            conflicts = row.setdefault("conflicts", [])
            ensure(len(conflicts) < 40)
            conflicts.append(
                {
                    "version": signature,
                    "number": r["number"],
                    "published": r["published"],
                    "evidence": package["evidence"],
                    "title": r["title"],
                }
            )
            row["collision"] = True
            if row.get("approval"):
                row["suspended_stamp"] = row["approval"]["stamp"]
            row["approval"] = None
            return "ambiguous"
        prior_stamp = (row.get("approval") or {}).get("stamp") or row.get(
            "suspended_stamp"
        )
        old = [
            *row["history"],
            {
                "version": row["version"],
                "number": previous["number"],
                "published": previous["published"],
                "evidence": row["evidence"],
                "prior_release": bool(prior_stamp),
                "prior_stamp": prior_stamp,
                "conflicts": row.get("conflicts", []),
            },
        ]
    ensure(len(old) < 40 and (row or len(s["entries"]) < 240))
    s["entries"][key] = {
        "id": key,
        "version": signature,
        "row": deepcopy(r),
        "evidence": package["evidence"],
        "history": old,
        "batch": package["seal"],
        "source_admin": issuer(ctx, ctx["actor"]),
        "cycle": 0,
    }
    return "revised" if row else "new"


def process_key(r):
    return digest([r["source"], r["process"]])


def issue_key(r):
    return digest([process_key(r), r["lot"], r["whole"]])[:24]


def ingest(ctx, s, package):
    key = package["seal"]
    if key in s["batches"]:
        return {"replayed": True, "seal": key}
    ensure(s["active"] and len(s["batches"]) < 160)
    counters = {
        k: 0
        for k in ("new", "revised", "historical", "ambiguous", "duplicate", "closed")
    }
    for r in sorted(
        package["rows"], key=lambda x: (instant(x["published"]), x["stage"] == "closed")
    ):
        when = instant(r["published"])
        ensure(when <= instant(ctx["now"]))
        if r["stage"] == "closed" and r["whole"]:
            oid = process_key(r)
            stop = s["closures"].get(oid)
            if not stop or instant(stop) < when:
                s["closures"][oid] = r["published"]
                counters["closed"] += 1
        outcome = store(s, issue_key(r), r, package, ctx)
        counters[outcome] += 1
    s["batches"][key] = {
        **counters,
        "loaded": ctx["now"],
        "received": package["received"],
        "bad": package["quarantined"],
        "source": package["profile"]["source"],
        "page": package["page"],
        "more": package["more"],
        "evidence": package["evidence"],
    }
    return {"seal": key, **deepcopy(s["batches"][key])}


def demo(ctx):
    template = pursuit._row(ctx)
    row = {
        k: v
        for k, v in template.items()
        if k in ("title", "body", "lot", "buyer", "published", "due")
    }
    row.update(
        source="LAB",
        area="CHN",
        codes=["72000000"],
        number="DEMO-A",
        process=template["tender"],
        stage="invitation",
        whole=False,
    )
    other = {
        **row,
        "number": "DEMO-B",
        "title": "园区物业保洁",
        "lot": "B",
        "codes": ["90910000"],
        "body": "园区物业与保洁",
    }
    data = {
        "schema": "af.intake.lab",
        "profile": {"source": "LAB"},
        "rows": [row, other],
        "page": 1,
        "more": False,
        "received": 2,
        "quarantined": [],
        "evidence": digest([row, other]),
    }
    return {**data, "seal": digest(data)}


def eligible(ctx, s, item, *, ignore_due=False):
    r = item["row"]
    if not live(ctx, item["source_admin"], admin=True):
        return "来源授权已变"
    stop = s.get("closures", {}).get(process_key(r))
    if r["stage"] == "closed" or (stop and instant(stop) >= instant(r["published"])):
        return "已取消或结束"
    if item.get("collision"):
        return "同日版本冲突"
    if (
        not r["due"]
        or r["stage"] == "verify"
        or instant(r["due"]) <= instant(r["published"])
    ):
        return "需核对原公告"
    if not ignore_due and instant(r["due"]) <= instant(ctx["now"]):
        return "已截止"
    return ""


def reviewed(ctx, item):
    mark = item.get("label")
    return mark if mark and live(ctx, mark) and mark["basis"] == ctx["basis"] else None


def signed(ctx, s, item):
    m = reviewed(ctx, item)
    ack = item.get("approval")
    return bool(
        ack
        and m
        and m["accept"]
        and live(ctx, ack, admin=True)
        and ack["user"] != m["user"]
        and not eligible(ctx, s, item, ignore_due=True)
        and ack["source"] == item["version"]
        and ack["review"] == digest(m)
        and ack["stamp"]
        == digest(
            [
                s["scope"],
                item["batch"],
                item["version"],
                item["cycle"],
                m,
                {k: v for k, v in ack.items() if k != "stamp"},
            ]
        )
    )


def bridge(ctx, state, lead_id=None):
    if (
        not state
        or state.get("scope") != scope(ctx)
        or ctx["actor"] not in ctx["editors"]
        or not ctx["_tickets"].get(ctx["actor"])
    ):
        return None
    item = state["entries"].get(lead_id or state.get("selected"))
    if not item or not signed(ctx, state, item):
        return None
    r = item["row"]
    notice = {
        k: r[k] for k in ("title", "buyer", "body", "area", "lot", "published", "due")
    }
    notice.update(
        tender=r["process"],
        url=feed.address(r),
        industry="CPV " + r["codes"][0] if r["codes"] else "其他",
    )
    return {
        "id": item["id"],
        "stamp": item["approval"]["stamp"],
        "host": feed.HOSTS[r["source"]],
        "evidence": item["evidence"],
        "buyer_code": "ORG-" + digest(norm(r["buyer"]))[:16],
        "notice": notice,
        "expired": instant(r["due"]) <= instant(ctx["now"]),
    }


def estimate(ctx, s, cmd):
    check_fields(cmd, "review_seconds", "skip_seconds", "hourly_minor")
    seconds = cmd["review_seconds"]
    skip = cmd["skip_seconds"]
    rate = cmd["hourly_minor"]
    ensure(
        all(type(x) is int for x in (seconds, skip, rate))
        and 0 <= skip <= seconds <= 3600
        and seconds
        and 1 <= rate <= 10**8
    )
    measures = {"tp": 0, "tn": 0, "fp": 0, "fn": 0, "unmarked": 0, "blocked": 0}
    for item in s["entries"].values():
        if eligible(ctx, s, item):
            measures["blocked"] += 1
            continue
        m = reviewed(ctx, item)
        if not m:
            measures["unmarked"] += 1
            continue
        hit = rank(s["profile"], item["row"])["picked"]
        measures[("t" if m["accept"] == hit else "f") + ("p" if hit else "n")] += 1
    positives = measures["tp"] + measures["fp"]
    negatives = measures["tn"] + measures["fn"]
    n = positives + negatives
    delta = negatives * (seconds - skip)
    return {
        **measures,
        "reviewed": n,
        "precision": round(measures["tp"] / positives, 4) if positives else None,
        "recall": round(measures["tp"] / (measures["tp"] + measures["fn"]), 4)
        if measures["tp"] + measures["fn"]
        else None,
        "before_seconds": n * seconds,
        "after_seconds": n * seconds - delta,
        "saving_minor": (delta * rate + 1800) // 3600,
        "estimated": True,
    }


def handle(ctx, s, cmd):
    a = cmd["action"]
    actor = ctx["actor"]
    admin = actor in ctx["admins"]
    if a == "demo":
        check_fields(cmd)
        ensure(admin and not s["entries"])
        return ingest(ctx, s, demo(ctx))
    if a == "intake":
        check_fields(cmd, "package", "pin")
        ensure(admin)
        feed.verify(cmd["package"])
        ensure(cmd["pin"] == cmd["package"]["seal"])
        return ingest(ctx, s, cmd["package"])
    if a == "policy":
        check_fields(cmd, "version", "profile", "active")
        ensure(
            admin
            and type(cmd["version"]) is int
            and cmd["version"] == s["policy_rev"]
            and type(cmd["active"]) is bool
        )
        profile = policy(cmd["profile"])
        ensure(profile != s["profile"] or cmd["active"] != s["active"])
        s["policy_history"] = [
            *s.get("policy_history", [])[-59:],
            {
                "version": s["policy_rev"],
                "profile": s["profile"],
                "active": s["active"],
                "until": ctx["now"],
            },
        ]
        s.update(profile=profile, active=cmd["active"], policy_rev=s["policy_rev"] + 1)
        return {"version": s["policy_rev"]}
    if a == "quality":
        return estimate(ctx, s, cmd)
    if a == "sample":
        check_fields(cmd, "size")
        n = cmd["size"]
        ensure(type(n) is int and 1 <= n <= 20)
        areas = [[], []]
        for k, item in s["entries"].items():
            if not eligible(ctx, s, item) and not reviewed(ctx, item):
                areas[int(rank(s["profile"], item["row"])["picked"])].append(k)
        result = []
        for values in areas:
            values.sort(key=lambda k: digest([s["policy_rev"], k]))
        while len(result) < n and any(areas):
            for values in areas:
                if values and len(result) < n:
                    result.append(values.pop())
        return {"sample": result}
    if a == "replay":
        check_fields(cmd, "stamp")
        ready = bridge(ctx, s)
        ensure(ready and cmd["stamp"] == ready["stamp"])
        return {"handoff": ready}
    key = cmd["id"]
    item = s["entries"][key]
    ensure(item["version"] == cmd["version"])
    if a == "trace":
        check_fields(cmd, "id", "version", "quote", "start")
        quote = text(cmd["quote"], 1200, multiline=True)
        start = cmd["start"]
        ensure(
            type(start) is int
            and start >= 0
            and item["row"]["body"][start : start + len(quote)] == quote
        )
        return {
            "trace": {
                "quote": quote,
                "start": start,
                "end": start + len(quote),
                "page_hash": item["evidence"],
                "version": item["version"],
                "url": feed.address(item["row"]),
            }
        }
    if a == "renew":
        check_fields(cmd, "id", "version", "evidence", "note")
        ensure(
            admin
            and not live(ctx, item["source_admin"], admin=True)
            and cmd["evidence"] == item["evidence"]
        )
        text(cmd["note"])
        item["source_admin"] = issuer(ctx, actor)
        item["approval"] = None
        item.pop("label", None)
    elif a == "label":
        check_fields(cmd, "id", "version", "accept", "note")
        ensure(
            type(cmd["accept"]) is bool
            and not eligible(ctx, s, item)
            and not signed(ctx, s, item)
        )
        item["label"] = {
            **issuer(ctx, actor),
            "basis": ctx["basis"],
            "at": ctx["now"],
            "note": text(cmd["note"]),
            "accept": cmd["accept"],
        }
        item["approval"] = None
    elif a == "approve":
        check_fields(cmd, "id", "version", "label", "note")
        m = reviewed(ctx, item)
        ensure(
            admin
            and m
            and m["accept"]
            and actor != m["user"]
            and cmd["label"] == digest(m)
            and not eligible(ctx, s, item)
            and not signed(ctx, s, item)
        )
        item["cycle"] += 1
        proof = {
            **issuer(ctx, actor),
            "at": ctx["now"],
            "review": digest(m),
            "source": item["version"],
            "note": text(cmd["note"]),
        }
        proof["stamp"] = digest(
            [s["scope"], item["batch"], item["version"], item["cycle"], m, proof]
        )
        item["approval"] = proof
        s["selected"] = key
    elif a == "revoke":
        check_fields(cmd, "id", "version", "stamp", "note")
        ensure(
            admin and item.get("approval") and item["approval"]["stamp"] == cmd["stamp"]
        )
        item["approval"] = None
        item.pop("label", None)
        text(cmd["note"])
    elif a == "select":
        check_fields(cmd, "id", "version", "stamp")
        ensure(
            admin and signed(ctx, s, item) and item["approval"]["stamp"] == cmd["stamp"]
        )
        s["selected"] = key
    else:
        raise ValueError("action")
    ensure(len(s["journal"]) < 1200)
    s["journal"].append(
        {
            "action": a,
            "key": key,
            "user": actor,
            "when": ctx["now"],
            "version": item["version"],
            "note": cmd.get("note"),
            "stamp": cmd.get("stamp") or (item.get("approval") or {}).get("stamp"),
        }
    )
    return {
        "event": a,
        "id": key,
        "handoff": bridge(ctx, s) if a in ("approve", "select") else None,
    }


def run(ctx, state, cmd):
    ensure(ctx["actor"] in ctx["editors"] and ctx["_tickets"].get(ctx["actor"]))
    work = deepcopy(state) if state else initialize(ctx)
    ensure(work["scope"] == scope(ctx))
    try:
        result = handle(ctx, work, cmd)
    except (KeyError, AttributeError, TypeError, IndexError, OverflowError) as exc:
        raise ValueError("invalid_reference") from exc
    if cmd["action"] not in READS:
        state.clear()
        state.update(work)
    return result


def visible(ctx, state):
    s = state or initialize(ctx)
    ensure(
        s["scope"] == scope(ctx)
        and ctx["actor"] in ctx["editors"]
        and ctx["_tickets"].get(ctx["actor"])
    )
    entries = []
    for item in s["entries"].values():
        data = item["row"]
        m = reviewed(ctx, item)
        decision = rank(s["profile"], data)
        entries.append(
            {
                "id": item["id"],
                "version": item["version"],
                "row": data,
                "url": feed.address(data),
                "evidence": item["evidence"],
                "history": item["history"],
                "conflicts": item.get("conflicts", []),
                "suspended_stamp": item.get("suspended_stamp"),
                "needs_renewal": not live(ctx, item["source_admin"], admin=True),
                "status": eligible(ctx, s, item),
                "ranking": decision,
                "valid": signed(ctx, s, item),
                "stamp": (item.get("approval") or {}).get("stamp"),
                "mark": {
                    "reviewer": m["user"],
                    "accept": m["accept"],
                    "note": m["note"],
                    "label": digest(m),
                }
                if m
                else None,
            }
        )
    entries.sort(
        key=lambda x: (
            bool(x["status"]),
            not x["ranking"]["picked"],
            instant(x["row"]["due"] or "9999-12-31T23:59:59Z"),
            -x["ranking"]["score"],
            x["id"],
        )
    )
    return deepcopy(
        {
            "entries": entries,
            "policy": s["profile"],
            "policy_history": s.get("policy_history", []),
            "version": s["policy_rev"],
            "active": s["active"],
            "batches": list(s["batches"].values()),
            "handoff": bridge(ctx, s),
            "recent": s["journal"][-15:],
        }
    )


def examples(ctx, view):
    out = []

    def add(caption, act, **kw):
        out.append({"label": caption, "cmd": {"action": act, **kw}})

    admin = ctx["actor"] in ctx["admins"]
    if admin:
        if not view["entries"] and view["active"]:
            add("载入订阅演练", "demo")
        add(
            "保存订阅",
            "policy",
            profile=view["policy"],
            active=view["active"],
            version=view["version"],
        )
    add("分层抽样", "sample", size=8)
    add(
        "估算复核成本",
        "quality",
        review_seconds=90,
        skip_seconds=15,
        hourly_minor=12000,
    )
    for item in view["entries"]:
        ref = {"id": item["id"], "version": item["version"]}
        if admin and item["needs_renewal"]:
            add("重新核实来源", "renew", **ref, evidence=item["evidence"], note="")
        if not item["status"] and not item["valid"]:
            add("标注线索", "label", **ref, accept=True, note="")
            m = item["mark"]
            if admin and m and m["accept"] and m["reviewer"] != ctx["actor"]:
                add("核准转交", "approve", **ref, label=m["label"], note="")
        if admin and item["stamp"]:
            add("撤销转交", "revoke", **ref, stamp=item["stamp"], note="")
            if item["valid"]:
                add("选为当前交接", "select", **ref, stamp=item["stamp"])
    if view["handoff"]:
        add("核对交接回执", "replay", stamp=view["handoff"]["stamp"])
    return out
