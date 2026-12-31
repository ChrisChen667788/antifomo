"""Bounded public snapshots and deterministic rules. No network or auto-approval."""

import re
import unicodedata
from copy import deepcopy
from hashlib import sha256
from urllib.parse import urlsplit

from forecast_io import ensure, instant
from guarded import digest
from radar_quality import evaluate

EMPTY_RULES = {
    "industries": [],
    "areas": [],
    "must": [],
    "exclude": [],
    "weights": {},
    "minimum": 1,
}
CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,30}")
NOTICE_FIELDS = {
    "buyer",
    "tender",
    "lot",
    "title",
    "body",
    "industry",
    "area",
    "url",
    "published",
    "due",
}


def check_fields(cmd, *keys):
    ensure(set(cmd) == {"action", *keys})


def text(raw, n=300, *, multiline=False):
    ensure(
        type(raw) is str
        and 0 < len(raw) <= n
        and raw == raw.strip()
        and any(unicodedata.category(c)[0] in "LNS" for c in raw)
        and all(
            (multiline and c in "\n\t") or not unicodedata.category(c).startswith("C")
            for c in raw
        )
    )
    return raw


def norm(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def phrases(values, limit=40):
    ensure(type(values) is list and len(values) <= limit)
    out = {norm(text(v, 80)) for v in values}
    ensure(len(out) == len(values))
    return out


def scope(ctx):
    return digest([ctx["space"], ctx["region"], ctx["project"]])


def issuer(ctx, user):
    ensure(user in ctx["editors"] and ctx["_tickets"].get(user))
    return {"user": user, "_grant": ctx["_tickets"][user]}


def live(ctx, ref, *, admin=False):
    return bool(
        ref
        and ref.get("user") in ctx["editors"]
        and ref.get("_grant")
        and ctx["_tickets"].get(ref["user"]) == ref["_grant"]
        and (not admin or ref["user"] in ctx["admins"])
    )


def authorize_source(ctx, s, cmd):
    check_fields(cmd, "host", "enabled", "evidence")
    host = cmd["host"]
    ensure(HOST.fullmatch(host) and len(host) <= 200 and type(cmd["enabled"]) is bool)
    ensure(re.fullmatch(r"[0-9a-f]{64}", cmd["evidence"]))
    hosts = s["sources"]
    prior = hosts.get(host, {})
    ensure(host in hosts or (len(hosts) < 50 and cmd["enabled"]))
    ensure(
        not (
            prior.get("enabled") == cmd["enabled"]
            and prior.get("evidence") == cmd["evidence"]
            and live(ctx, prior, admin=True)
        )
    )
    hosts[host] = {
        **issuer(ctx, ctx["actor"]),
        "epoch": prior.get("epoch", 0) + 1,
        "enabled": cmd["enabled"],
        "evidence": cmd["evidence"],
        "at": ctx["now"],
    }
    return {"host": host, "epoch": hosts[host]["epoch"], "enabled": cmd["enabled"]}


def register_buyer(s, cmd):
    check_fields(cmd, "code", "name", "aliases")
    code = cmd["code"]
    ensure(CODE.fullmatch(code))
    buyers = s["buyers"]
    prior = buyers.get(code)
    ensure(prior or len(buyers) < 100)
    ensure(type(cmd["aliases"]) is list)
    labels = [cmd["name"], *cmd["aliases"]]
    names = phrases(labels)
    if prior:
        # Mappings are additive. Older notices must remain addressable.
        ensure(cmd["name"] == prior[0] and set(map(norm, prior)) < names)
    for other, listed in buyers.items():
        if other != code:
            ensure(names.isdisjoint(map(norm, listed)))
    buyers[code] = labels
    return {"code": code, "aliases": len(labels) - 1}


def publication(ctx, s, data):
    ensure(type(data) is dict and set(data) == NOTICE_FIELDS)
    for k in ("tender", "lot"):
        ensure(CODE.fullmatch(data[k]))
    for k in ("industry", "area", "buyer"):
        text(data[k], 80)
    text(data["title"], 180)
    text(data["body"], 20000, multiline=True)
    name = norm(data["buyer"])
    choices = [code for code, names in s["buyers"].items() if name in map(norm, names)]
    ensure(len(choices) == 1)
    who = choices[0]
    address = text(data["url"], 1400)
    link = urlsplit(address)
    # Public notice snapshots, never fetch a URL. Avoid retaining query credentials.
    ensure(
        link.scheme == "https"
        and link.hostname
        and link.netloc == link.hostname
        and link.path not in ("", "/")
        and not link.query
        and not link.fragment
        and not any(c.isspace() or c in "?#\\" for c in address)
    )
    source = s["sources"].get(link.hostname)
    ensure(live(ctx, source, admin=True) and source["enabled"])
    now = instant(ctx["now"])
    published = instant(data["published"])
    ensure(published <= now and instant(data["due"]) > published)
    key = digest([scope(ctx), who, norm(data["tender"]), norm(data["lot"])])[:20]
    snapshot = {
        "data": deepcopy(data),
        "host": link.hostname,
        "epoch": source["epoch"],
        "buyer_code": who,
        "body_hash": sha256(data["body"].encode()).hexdigest(),
        "at": ctx["now"],
        "added_by": ctx["actor"],
    }
    snapshot["stamp"] = digest([key, data, snapshot["epoch"]])
    return key, snapshot


def new_lot(key, entry):
    return {
        "id": key,
        "revisions": [entry],
        "copies": [],
        "anchors": {},
        "history": [],
        "work": {},
        "labels": [],
    }


def current(row):
    return row["revisions"][-1]


def valid_source(ctx, s, row):
    origin = row.get("source_link")
    if (
        origin is not None
        and ctx.get("_origin_pins", {}).get(origin["id"]) != origin["stamp"]
    ):
        return False
    entry = current(row)
    host = s["sources"].get(entry["host"])
    return bool(
        live(ctx, host, admin=True)
        and host["enabled"]
        and entry["epoch"] == host["epoch"]
    )


def _content(row):
    # Ignore only original address, spelling of a known buyer and publication time.
    return {
        k: v for k, v in row["data"].items() if k not in ("url", "buyer", "published")
    }


def ingest(ctx, s, cmd):
    check_fields(cmd, "batch", "rows")
    batch = cmd["batch"]
    data = cmd["rows"]
    ensure(CODE.fullmatch(batch) and type(data) is list and 1 <= len(data) <= 50)
    mark = digest(data)
    if batch in s["batches"]:
        stored = s["batches"][batch]
        ensure(mark == stored["digest"])
        return {"replayed": True, "ids": stored["ids"]}
    ensure(len(s["batches"]) < 200)
    ids = []
    added = 0
    copies = 0
    for entry in data:
        key, record = publication(ctx, s, entry)
        ids.append(key)
        if key not in s["items"]:
            ensure(len(s["items"]) < 150)
            s["items"][key] = new_lot(key, record)
            added += 1
            continue
        row = s["items"][key]
        ensure("source_link" not in row)
        latest = current(row)
        ensure("withdrawn" not in row and _content(latest) == _content(record))
        if record["stamp"] == latest["stamp"] or any(
            c["stamp"] == record["stamp"] for c in row["copies"]
        ):
            continue
        ensure(entry["url"] != latest["data"]["url"] and len(row["copies"]) < 50)
        row["copies"].append(
            {
                "url": entry["url"],
                "published": entry["published"],
                "revision": latest["stamp"],
                "stamp": record["stamp"],
            }
        )
        copies += 1
    s["batches"][batch] = {"digest": mark, "ids": ids, "at": ctx["now"]}
    s["focus"][ctx["actor"]] = ids[0]
    return {"added": added, "linked": copies, "ids": ids, "replayed": False}


def reset_work(ctx, s, row, why):
    if row["work"]:
        ensure(len(row["history"]) < 50)
        row["history"].append(
            {
                "at": ctx["now"],
                "reason": why,
                "actor": ctx["actor"],
                "stamp": current(row)["stamp"],
                "work": row["work"],
            }
        )
        row["work"] = {}
    if s.get("selected") == row["id"]:
        s.pop("selected")


def amend(ctx, s, row, cmd, *, renewal=False):
    check_fields(cmd, "id", "stamp", "notice", "reason")
    prior = current(row)
    ensure(
        len(row["revisions"]) < 25
        and "withdrawn" not in row
        and cmd["stamp"] == prior["stamp"]
    )
    key, entry = publication(ctx, s, cmd["notice"])
    ensure(key == row["id"] and entry["host"] == prior["host"])
    # The same published copy may return after an explicit revocation and fresh
    # two-person sign-off. Never revive any of its prior assignments or labels.
    ensure(
        instant(entry["data"]["published"]) > instant(prior["data"]["published"])
        or (
            (renewal or entry["epoch"] != prior["epoch"])
            and entry["data"] == prior["data"]
        )
    )
    delta = sorted(k for k in NOTICE_FIELDS if prior["data"][k] != entry["data"][k])
    entry.update(reason=text(cmd["reason"]), changed=delta, anchors={})
    reset_work(ctx, s, row, "amended")
    prior["anchors"] = row["anchors"]
    row["anchors"] = {}
    row["revisions"].append(entry)
    return {"changed": delta, "revision": len(row["revisions"])}


def cite(ctx, row, cmd):
    check_fields(cmd, "id", "stamp", "spans")
    spans = cmd["spans"]
    ensure(type(spans) is list and 0 < len(spans) <= 30)
    entry = current(row)
    ensure(cmd["stamp"] == entry["stamp"])
    for line in spans:
        ensure(set(line) == {"key", "start", "end", "text"})
        key = line["key"]
        ensure(
            CODE.fullmatch(key)
            and key not in row["anchors"]
            and len(row["anchors"]) < 100
        )
        a, b = line["start"], line["end"]
        body = entry["data"]["body"]
        ensure(
            type(a) is int
            and type(b) is int
            and 0 <= a < b <= len(body)
            and b - a <= 1500
            and line["text"].strip()
            and body[a:b] == line["text"]
            and all((v["start"], v["end"]) != (a, b) for v in row["anchors"].values())
        )
        row["anchors"][key] = {
            **deepcopy(line),
            "revision": entry["stamp"],
            "by": ctx["actor"],
        }
    return {"keys": [v["key"] for v in spans]}


def policy(config):
    ensure(type(config) is dict and set(config) == set(EMPTY_RULES))
    phrases(config["industries"])
    phrases(config["areas"])
    must = phrases(config["must"])
    exclude = phrases(config["exclude"])
    weights = config["weights"]
    ensure(isinstance(weights, dict) and 0 < len(weights) <= 40)
    scored = phrases(list(weights))
    ensure(not exclude.intersection(must | scored))
    ensure(all(type(n) is int and 1 <= n <= 100 for n in weights.values()))
    ensure(
        type(config["minimum"]) is int
        and 1 <= config["minimum"] <= sum(weights.values())
    )
    return deepcopy(config)


def explain(item, config):
    data = current(item)["data"]
    title = norm(data["title"])
    body = norm(data["body"])

    def locate(term):
        needle = norm(term)
        # English acronyms must not score inside unrelated words such as "retail".
        # Limit boundaries to ASCII to still match Chinese mixed-script labels like AI平台.
        left = r"(?<![a-z0-9])" if re.match(r"[a-z0-9]", needle) else ""
        right = r"(?![a-z0-9])" if re.match(r"[a-z0-9]", needle[-1]) else ""
        token = re.compile(left + re.escape(needle) + right)
        return (
            "title" if token.search(title) else "body" if token.search(body) else None
        )

    blockers = []
    for key, target in (("industries", "industry"), ("areas", "area")):
        if config[key] and norm(data[target]) not in map(norm, config[key]):
            blockers.append(target)
    missing = [word for word in config["must"] if not locate(word)]
    negative = [word for word in config["exclude"] if locate(word)]
    reasons = [
        {"word": w, "points": v, "field": locate(w)}
        for w, v in config["weights"].items()
    ]
    total = sum(reason["points"] for reason in reasons if reason["field"])
    if missing:
        blockers.append("required")
    if negative:
        blockers.append("excluded")
    if total < config["minimum"]:
        blockers.append("score")
    return {
        "points": total,
        "minimum": config["minimum"],
        "blocked": blockers,
        "picked": not blockers,
        "missing": missing,
        "excluded": negative,
        "reasons": reasons,
    }


def decision(ctx, row):
    if not row["labels"]:
        return None
    last = row["labels"][-1]
    if last["stamp"] != current(row)["stamp"]:
        return None
    if not live(ctx, last["reporter"]) or not live(ctx, last.get("reviewer")):
        return "pending"
    return last["valid"]


def label(ctx, s, row, cmd):
    if cmd["action"] == "report":
        check_fields(cmd, "id", "stamp", "anchor", "valid", "reason")
        ensure(
            type(cmd["valid"]) is bool
            and cmd["stamp"] == current(row)["stamp"]
            and cmd["anchor"] in row["anchors"]
        )
        ensure(len(row["labels"]) < 60)
        last = row["labels"][-1] if row["labels"] else {}
        if (
            last.get("stamp") == cmd["stamp"]
            and live(ctx, last.get("reporter"))
            and not last.get("reviewer")
        ):
            ensure(last["reporter"]["user"] == ctx["actor"])
        entry = {
            "reporter": issuer(ctx, ctx["actor"]),
            "stamp": cmd["stamp"],
            "at": ctx["now"],
            "proposed": cmd["valid"],
            "anchor": cmd["anchor"],
            "reason": text(cmd["reason"]),
        }
        row["labels"].append(entry)
        reset_work(ctx, s, row, "pending_review")
        return {"pending": True}
    check_fields(cmd, "id", "stamp", "valid", "reason")
    entry = row["labels"][-1]
    ensure(cmd["stamp"] == entry["stamp"] == current(row)["stamp"])
    ensure(
        live(ctx, entry["reporter"])
        and entry["reporter"]["user"] != ctx["actor"]
        and not entry.get("reviewer")
    )
    ensure(type(cmd["valid"]) is bool)
    entry.update(
        reviewer=issuer(ctx, ctx["actor"]),
        valid=cmd["valid"],
        verdict=text(cmd["reason"]),
        reviewed_at=ctx["now"],
    )
    return {"pending": False, "valid": cmd["valid"]}


def evaluate_pair(ctx, s, cmd):
    check_fields(cmd, "candidate", "seconds", "rate_fen", "cost_fen")
    newer = policy(cmd["candidate"])
    fixed = []
    examples = []
    for k, row in sorted(s["items"].items()):
        label = decision(ctx, row)
        if (
            not isinstance(label, bool)
            or row.get("withdrawn")
            or not valid_source(ctx, s, row)
            or instant(current(row)["data"]["due"]) <= instant(ctx["now"])
        ):
            continue
        fixed.append([k, current(row)["stamp"], label])
        examples.append(
            {
                "verdict": "valid" if label else "invalid",
                "first": explain(row, s["rules"])["picked"],
                "priority": explain(row, newer)["picked"],
            }
        )
    ensure(bool(fixed))
    return {
        "cohort": digest(fixed),
        "ids": [r[0] for r in fixed],
        "synthetic": bool(s.get("demo")),
        "before": evaluate(
            examples, "first", cmd["seconds"], cmd["rate_fen"], cmd["cost_fen"]
        ),
        "after": evaluate(
            examples, "priority", cmd["seconds"], cmd["rate_fen"], cmd["cost_fen"]
        ),
        "assumptions": {k: cmd[k] for k in ("seconds", "rate_fen", "cost_fen")},
    }
