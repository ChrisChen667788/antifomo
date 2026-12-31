"""Project-bound bid response, local handover only. Never submits or signs a bid."""

import re
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256

from forecast_io import ensure, instant
from guarded import digest

# Reject extra fields rather than accepting claimed identities, approvals or clocks.
COMMANDS = {
    "start": "title due",
    "import_pursuit": "stamp",
    "renew": "stamp",
    "qualify": "qualified fit independent proof note",
    "lot": "lot title due currency limit",
    "adjust_deadline": "stamp due reason receipt",
    "adjust_lot": "lot stamp due reason receipt",
    "retire_lot": "lot stamp reason receipt",
    "page": "lot doc number text",
    "requirement": "lot clause title kind doc number excerpt evidence_required",
    "matrix": "",
    "assign": "lot clause writer reviewer",
    "proof": "proof title valid_from expires lots receipt",
    "attach": "lot clause proof",
    "ask": "lot clause question responder",
    "clarify": "lot clause reply receipt",
    "amend": "lot clause prior doc number excerpt receipt",
    "answer": "lot clause prior text commitment alternative",
    "verify": "lot clause reference receipt",
    "review": "lot clause version decision note",
    "exception": "lot clause version reference receipt",
    "promise": "lot clause version text owner service_due",
    "authorize": "lot clause reference receipt",
    "quote": "lot prior currency lines",
    "approve_price": "lot reference receipt",
    "calendar": "",
    "freeze": "recipient",
    "release": "stamp receipt",
    "manifest": "stamp",
    "accept": "stamp receipt",
    "withdraw": "stamp reason",
}
READS = {"matrix", "calendar", "manifest"}
CURRENCIES = {"CNY", "USD", "GBP", "EUR", "SGD"}


def text(value, limit=300):
    ensure(isinstance(value, str) and value.strip() and len(value) <= limit)
    ensure(all(c.isprintable() or c in "\n\t" for c in value))
    return value


def code(value):
    ensure(
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,47}", value)
    )
    ensure(value not in ("constructor", "prototype"))
    return value


def number(value, minimum=1, maximum=10**12):
    ensure(type(value) is int and minimum <= value <= maximum)
    return value


def receipt(value):
    ensure(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value))
    return value


def observer(ctx, user=None):
    actor = ctx["actor"] if user is None else user
    ensure(actor in ctx["editors"] and ctx["_tickets"].get(actor))
    return {"by": actor, "_grant": ctx["_tickets"][actor], "at": ctx["now"]}


def live(ctx, row):
    return bool(
        row
        and row.get("_grant")
        and row["by"] in ctx["editors"]
        and row["_grant"] == ctx["_tickets"].get(row["by"])
    )


def scope(ctx):
    return digest(["response.1", ctx["region"], ctx["space"], ctx["project"]])


def upstream(ctx):
    p = ctx.get("_pursuit")
    if not p or p["owner"] not in ctx["editors"]:
        return None
    return {k: p[k] for k in ("id", "title", "due", "stamp", "owner")}


def current(ctx, s):
    if not s or s["scope"] != scope(ctx) or not live(ctx, s["leader"]):
        return False
    if s["linked"]:
        return upstream(ctx) == s["source"]
    return s["source"]["stamp"] == ctx["basis"]


def admitted(ctx, s):
    q = s.get("qualification")
    return bool(
        current(ctx, s)
        and live(ctx, q)
        and q["passed"]
        and q["by"] != s["leader"]["by"]
    )


def citation(lot, c):
    key = code(c["doc"]) + "/" + str(number(c["number"], maximum=100000))
    page = lot["pages"][key]
    quote = text(c["excerpt"], 2000)
    start = page["text"].find(quote)
    ensure(start >= 0 and page["text"].find(quote, start + 1) < 0)
    return {
        "page": key,
        "hash": page["hash"],
        "start": start,
        "end": start + len(quote),
        "excerpt": quote,
    }


def assigned(ctx, clause):
    return live(ctx, clause.get("writer")) and live(ctx, clause.get("reviewer"))


def valid_proof(ctx, s, lot_id, item):
    if not item.get("proof"):
        return not item["evidence_required"]
    p = s["proofs"].get(item["proof"])
    return bool(
        p
        and lot_id in p["lots"]
        and live(ctx, p)
        and instant(p["valid_from"])
        <= min(instant(ctx["now"]), instant(s["lots"][lot_id]["due"]))
        <= instant(s["lots"][lot_id]["due"])
        <= instant(p["expires"])
    )


def revision(x):
    return len(x["responses"])


def last(x):
    return (
        x["responses"][-1]
        if x["responses"] and x["responses"][-1]["edition"] == x["edition"]
        else None
    )


def reference(s, x):
    return digest([s["round"], x["citation"], s["proofs"].get(x.get("proof")), last(x)])


def authenticated(ctx, record, ref):
    return bool(live(ctx, record) and record["reference"] == ref)


def reviewable(ctx, s, code_, x):
    ans = last(x)
    blockers = ["returned"] if returned(x) else []
    if not assigned(ctx, x):
        blockers.append("assignment")
    if not valid_proof(ctx, s, code_, x):
        blockers.append("proof")
    if x.get("questions") and "reply" not in x["questions"][-1]:
        blockers.append("clarification")
    if not ans or not live(ctx, ans):
        blockers.append("answer")
    else:
        if not authenticated(ctx, x.get("verification"), reference(s, x)):
            blockers.append("verification")
        if ans["alternative"] and not authenticated(
            ctx, x.get("exception"), reference(s, x)
        ):
            blockers.append("exception")
        if ans["commitment"]:
            promise = x.get("promise")
            if not (
                promise
                and live(ctx, promise)
                and live(ctx, promise["owner"])
                and authenticated(
                    ctx, x.get("approval"), digest([reference(s, x), promise])
                )
            ):
                blockers.append("promise")
    return blockers


def assessment(ctx, s):
    lines = []
    by_lot = {}
    gates = []
    if not current(ctx, s):
        gates.append("source")
    if not admitted(ctx, s):
        gates.append("qualification")
    if not s["lots"]:
        gates.append("lots")
    for lid, lot in s["lots"].items():
        if not lot["items"]:
            gates.append(lid + "/requirements")
        if not (
            live(ctx, lot.get("price"))
            and authenticated(
                ctx, lot.get("payment"), digest([s["round"], lot["price"]])
            )
        ):
            gates.append(lid + "/price")
        complete_in_lot = 0
        for name, x in lot["items"].items():
            blockers = reviewable(ctx, s, lid, x)
            review = x.get("review")
            if "returned" not in blockers and (
                not authenticated(ctx, review, reference(s, x))
                or review["decision"] != "pass"
            ):
                blockers.append("review")
            complete_in_lot += int(not blockers)
            lines.append(
                {
                    "lot": lid,
                    "clause": name,
                    "title": x["title"],
                    "kind": x["kind"],
                    "edition": x["edition"],
                    "version": revision(x),
                    "blockers": blockers,
                    "writer": x.get("writer", {}).get("by"),
                    "reviewer": x.get("reviewer", {}).get("by"),
                }
            )
        n = len(lot["items"])
        by_lot[lid] = {
            "complete": complete_in_lot,
            "total": n,
            "coverage_bp": complete_in_lot * 10000 // n if n else 0,
        }
    complete = sum(not l["blockers"] for l in lines)
    return {
        "lines": lines,
        "by_lot": by_lot,
        "gates": gates,
        "complete": complete,
        "total": len(lines),
        "coverage_bp": complete * 10000 // len(lines) if lines else 0,
        "mandatory_open": sum(
            l["kind"] == "mandatory" and bool(l["blockers"]) for l in lines
        ),
        "ready": not gates and complete == len(lines),
    }


def schedule(ctx, s):
    now = instant(ctx["now"])
    result = []
    for key, lot in s["lots"].items():
        remaining = (instant(lot["due"]) - now).total_seconds()
        result.append(
            {
                "lot": key,
                "due": lot["due"],
                "remaining_minutes": int(remaining // 60),
                "status": "closed"
                if remaining <= 0
                else "urgent"
                if remaining <= 86400
                else "open",
            }
        )
    return sorted(result, key=lambda r: instant(r["due"]))


def on_time(ctx, s):
    return instant(ctx["now"]) < instant(s["source"]["due"]) and all(
        r["status"] != "closed" for r in schedule(ctx, s)
    )


def seal(s, recipient):
    return digest(
        [
            s[k]
            for k in (
                "scope",
                "source",
                "round",
                "leader",
                "qualification",
                "lots",
                "proofs",
            )
        ]
        + [recipient, len(s["withdrawals"])]
        # Preserve the pre-correction seal format for existing frozen records.
        + ([s["corrections"], s.get("retired", {})] if s.get("corrections") else [])
    )


def intact(ctx, s):
    f = s.get("frozen")
    return bool(
        f
        and f["stamp"] == seal(s, f["recipient"])
        and live(ctx, f["recipient"])
        and assessment(ctx, s)["ready"]
        and all(live(ctx, a) for a in f["signs"])
    )


def released(ctx, s):
    f = s.get("frozen")
    if not f or not intact(ctx, s) or len(f["signs"]) != 2:
        return False
    return (
        f["signs"][0]["by"] == s["leader"]["by"]
        and f["signs"][1]["by"] != s["leader"]["by"]
        and all(
            instant(a["at"]) < instant(lot["due"])
            for a in f["signs"]
            for lot in s["lots"].values()
        )
    )


def manifest(s):
    f = s["frozen"]
    commitments = []
    packages = []
    for lid, lot in s["lots"].items():
        entries = []
        for name, x in lot["items"].items():
            ans = last(x)
            entries.append(
                {
                    "clause": name,
                    "title": x["title"],
                    "version": revision(x),
                    "response": ans["text"],
                    "alternative": ans["alternative"],
                    "source": x["citation"],
                    "proof": s["proofs"][x["proof"]]["receipt"]
                    if x.get("proof")
                    else None,
                    "promise": strip(x.get("promise")) if ans["commitment"] else None,
                }
            )
            if ans["commitment"]:
                commitments.append(f"{lid}/{name} · {x['promise']['text']}")
            if ans["alternative"]:
                commitments.append(f"{lid}/{name} · {ans['alternative']}")
        packages.append(
            {
                "lot": lid,
                "title": lot["title"],
                "due": lot["due"],
                "items": entries,
                "currency": lot["currency"],
                "amount_minor": lot["price"]["amount"],
            }
        )
    return {
        "id": f["stamp"][:20],
        "title": s["source"]["title"],
        "stamp": f["stamp"],
        "owner": f["recipient"]["by"],
        "commitments": commitments,
        "packages": packages,
        "reviews": strip(f["signs"]),
        "internal_only": True,
        "submitted": False,
    }


def bridge(ctx, state):
    """Do not lapse an accepted handover purely because the tender deadline passed."""
    if (
        not state
        or ctx["actor"] not in ctx["editors"]
        or not ctx["_tickets"].get(ctx["actor"])
        or not current(ctx, state)
    ):
        return None
    f = state.get("frozen")
    if not f or not released(ctx, state) or not live(ctx, f.get("accepted")):
        return None
    if f["accepted"]["by"] != f["recipient"]["by"]:
        return None
    data = manifest(state)
    return {k: data[k] for k in ("id", "title", "stamp", "owner", "commitments")}


def strip(value):
    if isinstance(value, dict):
        return {k: strip(v) for k, v in value.items() if not k.startswith("_")}
    if isinstance(value, list):
        return [strip(v) for v in value]
    return value


def reset_review(x):
    for key in ("review", "approval", "verification", "exception", "promise"):
        x.pop(key, None)


def reset_assignment(x):
    x["edition"] += 1
    x.pop("writer", None)
    x.pop("reviewer", None)
    reset_review(x)


def date_stamp(s, lid=None):
    """Compare-and-swap token containing no user grants or data from archived lots."""
    return digest(
        [
            s["scope"],
            s["source"],
            s["round"],
            lid,
            s["lots"][lid]["due"] if lid else None,
            len(s.get("corrections", [])),
        ]
    )


def change_lot(s, lid, due):
    lot = s["lots"][lid]
    prior = {
        "lot": lid,
        "before": lot["due"],
        "after": due,
        "payment": lot.pop("payment", None),
        "items": {},
    }
    lot["due"] = due
    # Keep original responses, prices and review comments in place for comparison.
    lot.pop("price", None)
    for name, x in lot["items"].items():
        prior["items"][name] = {
            k: x[k]
            for k in ("edition", "verification", "exception", "promise", "approval")
            if k in x
        }
        x["edition"] += 1
        reset_review(x)
    return prior


def amend_deadline(ctx, s, c):
    """Corrections may rescue an expired lot but cannot bypass an upstream cutoff."""
    action = c["action"]
    lid = code(c["lot"]) if "lot" in c else None
    ensure(ctx["actor"] == s["leader"]["by"] and not s.get("frozen"))
    ensure(c["stamp"] == date_stamp(s, lid))
    record = {
        **observer(ctx),
        "action": action,
        "reason": text(c["reason"]),
        "receipt": receipt(c["receipt"]),
        "original": s.pop("qualification", None),
        "changes": [],
    }
    if action == "retire_lot":
        lot = s["lots"].pop(lid)
        s.setdefault("retired", {})[lid] = lot
        record["changes"].append({"lot": lid, "before": lot["due"], "after": None})
    else:
        due = instant(c["due"])
        ensure(instant(ctx["now"]) < due and due.year < 9999)
        if action == "adjust_deadline":
            ensure(not s["linked"] and due != instant(s["source"]["due"]))
            record.update(before=s["source"]["due"], after=c["due"])
            s["source"]["due"] = c["due"]
            for key, lot in s["lots"].items():
                if instant(lot["due"]) > due:
                    record["changes"].append(change_lot(s, key, c["due"]))
        else:
            ensure(
                due <= instant(s["source"]["due"])
                and due != instant(s["lots"][lid]["due"])
            )
            record["changes"].append(change_lot(s, lid, c["due"]))
    s.setdefault("corrections", []).append(record)
    return {
        "affected": [r["lot"] for r in record["changes"]],
        "requires_qualification": True,
    }


def authorize(ctx, s, c):
    """Open or deliberately rebind an expired scope; never silently migrate approvals."""
    actor = ctx["actor"]
    if c["action"] == "start" or (s and not s["linked"]):
        src = {
            "id": ctx["project"],
            "title": text(c["title"]) if not s else s["source"]["title"],
            "due": c["due"] if not s else s["source"]["due"],
            "stamp": ctx["basis"],
            "owner": actor,
        }
    else:
        src = upstream(ctx)
        ensure(src and src["owner"] == actor)
    # Restoring a local grant must not silently extend a lapsed deadline.
    if not s or s["linked"]:
        ensure(
            instant(src["due"]) > instant(ctx["now"])
            and instant(src["due"]).year < 9999
        )
    if not s:
        if c["action"] == "import_pursuit":
            ensure(src["stamp"] == c["stamp"])
        s.update(
            scope=scope(ctx),
            linked=c["action"] == "import_pursuit",
            round=1,
            lots={},
            proofs={},
            withdrawals=[],
            events=[],
        )
    else:
        ensure(
            c["action"] == "renew"
            and not current(ctx, s)
            and (actor == s["leader"]["by"] or actor in ctx["admins"] or s["linked"])
            and src["id"] == s["source"]["id"]
            and c["stamp"] == src["stamp"]
        )
        # A new upstream decision invalidates every grant. Keep local cutoffs when it extends the deadline.
        record = {
            **observer(ctx),
            "action": "renew",
            "reason": "重新确认项目依据",
            "receipt": src["stamp"],
            "before": s["source"]["due"],
            "after": src["due"],
            "original": s.pop("qualification", None),
            "changes": [],
        }
        for key, lot in s["lots"].items():
            if instant(lot["due"]) > instant(src["due"]):
                record["changes"].append(change_lot(s, key, src["due"]))
                for x in lot["items"].values():
                    x.pop("writer", None)
                    x.pop("reviewer", None)
            else:
                lot.pop("payment", None)
                for x in lot["items"].values():
                    reset_assignment(x)
        s.setdefault("corrections", []).append(record)
        s["round"] += 1
    s.update(source=src, leader=observer(ctx))


def apply(ctx, s, c):
    action = c["action"]
    actor = ctx["actor"]
    stamp = observer(ctx)
    now = instant(ctx["now"])
    ensure(not s or s["scope"] == scope(ctx))
    if action in READS:
        ensure(s)
        if action == "matrix":
            return assessment(ctx, s)
        if action == "calendar":
            return {"deadlines": schedule(ctx, s)}
        ensure(released(ctx, s) and c["stamp"] == s["frozen"]["stamp"])
        return {"handover": manifest(s)}
    ensure(not ctx.get("readonly"))
    if action in ("start", "import_pursuit", "renew"):
        ensure((action == "renew") == bool(s) and not s.get("frozen"))
        authorize(ctx, s, c)
        return
    lead = s["leader"]["by"] == actor
    if action == "withdraw":
        f = s["frozen"]
        ensure((lead or actor in ctx["admins"]) and c["stamp"] == f["stamp"])
        s["withdrawals"].append(
            {
                "round": s["round"],
                "reason": text(c["reason"]),
                **s.pop("frozen"),
                **stamp,
            }
        )
        return
    ensure(current(ctx, s))
    if action in {"adjust_deadline", "adjust_lot", "retire_lot"}:
        return amend_deadline(ctx, s, c)
    if action == "accept":
        f = s["frozen"]
        ensure(
            released(ctx, s)
            and not f.get("accepted")
            and actor == f["recipient"]["by"]
            and c["stamp"] == f["stamp"]
        )
        proof = receipt(c["receipt"])
        ensure(all(proof != sign["receipt"] for sign in f["signs"]))
        f["accepted"] = {**stamp, "receipt": proof}
        return
    ensure(now < instant(s["source"]["due"]))
    if action == "release":
        f = s["frozen"]
        signs = f["signs"]
        ensure(
            on_time(ctx, s)
            and intact(ctx, s)
            and c["stamp"] == f["stamp"]
            and ((not signs and lead) or (len(signs) == 1 and not lead))
        )
        proof = receipt(c["receipt"])
        ensure(not any(r["receipt"] == proof for r in signs))
        signs.append({**stamp, "receipt": proof})
        return
    ensure(not s.get("frozen"))
    if action == "qualify":
        ensure(
            not lead
            and all(type(c[k]) is bool for k in ("qualified", "fit", "independent"))
        )
        s["qualification"] = {
            **stamp,
            "passed": all(c[k] for k in ("qualified", "fit", "independent")),
            **{k: c[k] for k in ("qualified", "fit", "independent")},
            "proof": receipt(c["proof"]),
            "note": text(c["note"]),
        }
        return
    ensure(admitted(ctx, s))
    if action == "lot":
        lid = code(c["lot"])
        ensure(
            lead
            and lid not in s["lots"]
            and lid not in s.get("retired", {})
            and len(s["lots"]) < 32
            and c["currency"] in CURRENCIES
            and now < instant(c["due"]) <= instant(s["source"]["due"])
        )
        s["lots"][lid] = {
            "title": text(c["title"]),
            "due": c["due"],
            "currency": c["currency"],
            "limit": number(c["limit"]),
            "items": {},
            "pages": {},
            "prices": [],
        }
        return
    if action == "proof":
        pid = code(c["proof"])
        ensure(
            pid not in s["proofs"]
            and len(s["proofs"]) < 500
            and isinstance(c["lots"], list)
            and c["lots"]
            and len(set(c["lots"])) == len(c["lots"])
            and set(c["lots"]) <= s["lots"].keys()
            and now <= instant(c["expires"])
            and instant(c["valid_from"]) <= instant(c["expires"])
        )
        s["proofs"][pid] = {
            **stamp,
            "title": text(c["title"]),
            "lots": c["lots"],
            "valid_from": c["valid_from"],
            "expires": c["expires"],
            "receipt": receipt(c["receipt"]),
        }
        return
    if action == "freeze":
        ensure(
            lead
            and c["recipient"] != actor
            and on_time(ctx, s)
            and assessment(ctx, s)["ready"]
        )
        recipient = observer(ctx, c["recipient"])
        s["frozen"] = {
            "recipient": recipient,
            "stamp": seal(s, recipient),
            "signs": [],
            "at": ctx["now"],
        }
        return
    lid = code(c["lot"])
    lot = s["lots"][lid]
    ensure(now < instant(lot["due"]))
    if action == "page":
        key = code(c["doc"]) + "/" + str(number(c["number"], maximum=100000))
        ensure(lead and key not in lot["pages"] and len(lot["pages"]) < 1500)
        raw = text(c["text"], 32000)
        lot["pages"][key] = {"text": raw, "hash": sha256(raw.encode()).hexdigest()}
        return
    if action == "quote":
        lines = c["lines"]
        ensure(
            number(c["prior"], 0) == len(lot["prices"])
            and c["currency"] == lot["currency"]
            and isinstance(lines, list)
            and 0 < len(lines) <= 100
        )
        amount = 0
        seen = set()
        for item in lines:
            ensure(
                set(item) == {"sku", "quantity", "unit"}
                and code(item["sku"]) not in seen
            )
            seen.add(item["sku"])
            amount += number(item["quantity"], maximum=100000) * number(item["unit"])
        ensure(amount <= lot["limit"])
        price = {
            **stamp,
            "lines": lines,
            "amount": amount,
            "version": len(lot["prices"]) + 1,
        }
        lot["prices"].append(price)
        lot["price"] = price
        lot.pop("payment", None)
        return
    if action == "approve_price":
        price = lot["price"]
        ensure(
            live(ctx, price)
            and price["by"] != actor
            and c["reference"] == digest([s["round"], price])
        )
        lot["payment"] = {
            **stamp,
            "reference": c["reference"],
            "receipt": receipt(c["receipt"]),
        }
        return
    name = code(c["clause"])
    if action == "requirement":
        ensure(
            lead
            and name not in lot["items"]
            and len(lot["items"]) < 600
            and c["kind"] in ("mandatory", "score", "info")
            and type(c["evidence_required"]) is bool
        )
        lot["items"][name] = {
            "title": text(c["title"]),
            "kind": c["kind"],
            "citation": citation(lot, c),
            "evidence_required": c["evidence_required"],
            "edition": 1,
            "responses": [],
            "questions": [],
            "amendments": [],
            "comments": [],
        }
        return
    x = lot["items"][name]
    if action == "assign":
        ensure(lead and c["writer"] != c["reviewer"])
        if x.get("writer"):
            ensure(
                not assigned(ctx, x)
                or (x["writer"]["by"], x["reviewer"]["by"])
                != (c["writer"], c["reviewer"])
            )
            reset_assignment(x)
        x.update(
            writer=observer(ctx, c["writer"]), reviewer=observer(ctx, c["reviewer"])
        )
        return
    if action == "ask":
        ensure(not x["questions"] or "reply" in x["questions"][-1])
        ensure(c["responder"] != actor)
        x["questions"].append(
            {
                **stamp,
                "question": text(c["question"], 600),
                "responder": observer(ctx, c["responder"]),
            }
        )
        x.pop("review", None)
        return
    if action == "clarify":
        q = x["questions"][-1]
        ensure(
            "reply" not in q
            and (
                (q["responder"]["by"] == actor and live(ctx, q["responder"]))
                or (not live(ctx, q["responder"]) and actor != q["by"])
            )
        )
        q.update(
            reply=text(c["reply"], 1000), receipt=receipt(c["receipt"]), answered=stamp
        )
        x.pop("review", None)
        return
    if action == "amend":
        ensure(lead and number(c["prior"]) == x["edition"])
        replacement = citation(lot, c)
        ensure(x["citation"] != replacement)
        x["amendments"].append(
            {
                **stamp,
                "from": x["citation"],
                "to": replacement,
                "receipt": receipt(c["receipt"]),
            }
        )
        x.update(citation=replacement, edition=x["edition"] + 1)
        reset_review(x)
        return {"impact": [[lid, name]], "prior_versions": revision(x)}
    ensure(assigned(ctx, x))
    writer = x["writer"]["by"] == actor
    reviewer = x["reviewer"]["by"] == actor
    if action == "attach":
        pid = code(c["proof"])
        ensure(writer and pid != x.get("proof"))
        x["proof"] = pid
        ensure(valid_proof(ctx, s, lid, x))
        reset_review(x)
        return
    if action == "answer":
        ensure(
            writer
            and number(c["prior"], 0) == revision(x)
            and type(c["commitment"]) is bool
        )
        alternative = c["alternative"]
        ensure(
            alternative == "" or (x["kind"] != "mandatory" and text(alternative, 800))
        )
        if returned(x) and last(x):
            ensure(
                any(last(x)[k] != c[k] for k in ("text", "commitment", "alternative"))
            )
        x["responses"].append(
            {
                **stamp,
                "edition": x["edition"],
                "version": revision(x) + 1,
                "text": text(c["text"], 3000),
                "commitment": c["commitment"],
                "alternative": alternative,
            }
        )
        reset_review(x)
        return
    ans = last(x)
    ensure(live(ctx, ans) and not returned(x))
    ref = reference(s, x)
    if action in ("verify", "exception"):
        ensure(reviewer and c["reference"] == ref and valid_proof(ctx, s, lid, x))
        if action == "exception":
            ensure(ans["alternative"] and number(c["version"]) == revision(x))
        x["verification" if action == "verify" else "exception"] = {
            **stamp,
            "reference": ref,
            "receipt": receipt(c["receipt"]),
        }
        x.pop("review", None)
        return
    if action == "promise":
        ensure(
            writer
            and number(c["version"]) == revision(x)
            and ans["commitment"]
            and instant(c["service_due"]) > instant(lot["due"])
        )
        x["promise"] = {
            **stamp,
            "owner": observer(ctx, c["owner"]),
            "text": text(c["text"], 1000),
            "due": c["service_due"],
        }
        x.pop("approval", None)
        x.pop("review", None)
        return
    if action == "authorize":
        promise = x["promise"]
        ensure(
            reviewer
            and live(ctx, promise["owner"])
            and c["reference"] == digest([ref, promise])
        )
        x["approval"] = {
            **stamp,
            "reference": c["reference"],
            "receipt": receipt(c["receipt"]),
        }
        x.pop("review", None)
        return
    ensure(
        action == "review"
        and reviewer
        and c["decision"] in ("pass", "return")
        and number(c["version"]) == revision(x)
        and not x.get("review")
    )
    if c["decision"] == "pass":
        ensure(not reviewable(ctx, s, lid, x))
    note = {
        **stamp,
        "decision": c["decision"],
        "version": revision(x),
        "reference": ref,
        "note": text(c["note"], 600),
    }
    x["comments"].append(note)
    x["review"] = note


def run(ctx, state, cmd):
    try:
        ensure(isinstance(cmd, dict))
        action = cmd["action"]
        ensure(action in COMMANDS and set(cmd) == {"action", *COMMANDS[action].split()})
        for member in {"writer", "reviewer", "responder", "owner", "recipient"} & set(
            cmd
        ):
            ensure(isinstance(cmd[member], str) and cmd[member] in ctx["editors"])
        work = deepcopy(state)
        result = apply(ctx, work, deepcopy(cmd))
        if action not in READS:
            work["events"].append(
                {
                    "action": action,
                    "by": ctx["actor"],
                    "at": ctx["now"],
                    "record": digest(cmd),
                    "lot": cmd.get("lot"),
                    "clause": cmd.get("clause"),
                }
            )
            state.clear()
            state.update(work)
        selection = {k: cmd[k] for k in ("lot", "clause") if k in cmd}
        if action == "proof":
            selection["lot"] = cmd["lots"][0]
        return {
            "action": action,
            "submitted": False,
            "selection": selection,
            **strip(result or {}),
        }
    except (
        KeyError,
        TypeError,
        ValueError,
        IndexError,
        OverflowError,
        AttributeError,
        RecursionError,
    ):
        raise ValueError("response_review_invalid") from None


def visible(ctx, state):
    observer(ctx)
    if not state:
        return {}
    ensure(scope(ctx) == state["scope"])
    display = strip(state)
    display.update(
        assessment=assessment(ctx, state),
        deadlines=schedule(ctx, state),
        current=current(ctx, state),
        admitted=admitted(ctx, state),
        on_time=on_time(ctx, state),
        released=released(ctx, state),
        accepted=bool(bridge(ctx, state)),
        intact=intact(ctx, state),
    )
    for pid, proof in state["proofs"].items():
        # New attachments require current validity. Existing signed lots keep
        # their historical as-of-cutoff check in valid_proof().
        display["proofs"][pid]["active"] = live(ctx, proof) and instant(
            proof["valid_from"]
        ) <= instant(ctx["now"]) <= instant(proof["expires"])
    for lid, lot in state["lots"].items():
        visible_lot = display["lots"][lid]
        if lot.get("price"):
            visible_lot["price_reference"] = digest([state["round"], lot["price"]])
            visible_lot["price_live"] = live(ctx, lot["price"])
            visible_lot["price_approved"] = authenticated(
                ctx, lot.get("payment"), visible_lot["price_reference"]
            )
        for item, x in lot["items"].items():
            visible_item = visible_lot["items"][item]
            visible_item.update(
                responder_live=bool(
                    x["questions"] and live(ctx, x["questions"][-1]["responder"])
                ),
                assigned=assigned(ctx, x),
                proof_ok=valid_proof(ctx, state, lid, x),
                ref=reference(state, x),
                returned=returned(x),
                owner_live=bool(x.get("promise") and live(ctx, x["promise"]["owner"])),
                promise_ref=digest([reference(state, x), x.get("promise")]),
                current=bool(last(x)),
            )
    return display


def returned(x):
    return bool(
        x["comments"]
        and x["comments"][-1]["decision"] == "return"
        and x["comments"][-1]["version"] == revision(x)
    )


def next_id(keys, prefix):
    return next(
        f"{prefix}{i}" for i in range(1, len(keys) + 2) if f"{prefix}{i}" not in keys
    )


def examples(ctx, s):
    """UI intents are advisory. run rechecks every proof, grant and revision."""
    actor = ctx["actor"]
    now = instant(ctx["now"])
    peer = next((x for x in ctx["editors"] if x != actor), None)
    items = []

    def add(label, action, **kw):
        if ctx.get("readonly") and action not in READS:
            return
        items.append({"label": label, "cmd": {"action": action, **kw}})

    up = upstream(ctx)
    if not s:
        if up and up["owner"] == actor and instant(up["due"]) > now:
            add("从跟进项目转入", "import_pursuit", stamp=up["stamp"])
        add(
            "新建独立应标",
            "start",
            title=ctx["_source"]["title"],
            due=(now + timedelta(days=14)).replace(microsecond=0).isoformat(),
        )
        return items
    lead = s["leader"]["by"] == actor
    add("复核合规矩阵", "matrix")
    add("检查分包截止", "calendar")
    if s.get("frozen"):
        f = s["frozen"]
        if lead or actor in ctx["admins"]:
            add("撤回冻结或放行", "withdraw", stamp=f["stamp"], reason="")
        if s["released"]:
            add("生成内部交接清单", "manifest", stamp=f["stamp"])
            if f["recipient"]["by"] == actor and not f.get("accepted"):
                add("签收交接清单", "accept", stamp=f["stamp"], receipt="")
        elif (
            s["intact"]
            and s["on_time"]
            and ((not f["signs"] and lead) or (len(f["signs"]) == 1 and not lead))
        ):
            add(
                "确认首轮放行" if lead else "独立复核放行",
                "release",
                stamp=f["stamp"],
                receipt="",
            )
        return items
    if not s["current"]:
        if (
            s["linked"]
            and up
            and up["owner"] == actor
            and up["id"] == s["source"]["id"]
            and instant(up["due"]) > now
        ):
            add("重核上游资格", "renew", stamp=up["stamp"])
        elif not s["linked"] and (lead or actor in ctx["admins"]):
            add("重新绑定当前商机", "renew", stamp=ctx["basis"])
        return items
    due = s["source"]["due"]
    if lead:
        if not s["linked"]:
            add(
                "更正项目截止",
                "adjust_deadline",
                stamp=date_stamp(s),
                due=due,
                reason="",
                receipt="",
            )
        for lid, lot in s["lots"].items():
            args = {
                "lot": lid,
                "stamp": date_stamp(s, lid),
                "reason": "",
                "receipt": "",
            }
            if instant(due) > now:
                add(
                    "更正本包截止",
                    "adjust_lot",
                    **args,
                    due=due if instant(lot["due"]) <= now else lot["due"],
                )
            add("放弃本标包", "retire_lot", **args)
    if instant(due) <= now:
        return items
    if not lead:
        add(
            "复核参投资格",
            "qualify",
            qualified=True,
            fit=True,
            independent=True,
            proof="",
            note="需核对主体资质、能力范围与利益冲突",
        )
    if not s["admitted"]:
        return items
    if lead:
        add(
            "新增标包",
            "lot",
            lot=next_id(s["lots"].keys() | s.get("retired", {}).keys(), "L"),
            title="部署与运维服务",
            currency="CNY",
            limit=5000000,
            due=due,
        )
        if peer and s["assessment"]["ready"] and s["on_time"]:
            add("按当前依据冻结组卷", "freeze", recipient=peer)
    if s["lots"]:
        add(
            "登记证明",
            "proof",
            proof=next_id(s["proofs"], "P"),
            title="资质证明",
            valid_from=now.replace(microsecond=0).isoformat(),
            expires=due,
            lots=[next(iter(s["lots"]))],
            receipt="",
        )
    for lid, lot in s["lots"].items():
        if instant(lot["due"]) <= now:
            continue
        args = {"lot": lid}
        if lead:
            add(
                "登记来源页",
                "page",
                **args,
                doc="RFP",
                number=len(lot["pages"]) + 1,
                text="投标人应附有效资质证明。交付时应提供现场技术支持。",
            )
            if lot["pages"]:
                key = next(iter(lot["pages"]))
                doc, num = key.split("/")
                add(
                    "拆分核查条款",
                    "requirement",
                    **args,
                    clause=next_id(lot["items"], "R"),
                    kind="mandatory",
                    title="投标人资格",
                    doc=doc,
                    number=int(num),
                    excerpt=lot["pages"][key]["text"][:2000],
                    evidence_required=True,
                )
        quote = lot.get("price")
        add(
            "分项报价",
            "quote",
            **args,
            prior=len(lot["prices"]),
            currency=lot["currency"],
            lines=quote["lines"]
            if quote
            else [{"sku": "SV1", "quantity": 1, "unit": min(lot["limit"], 2800000)}],
        )
        if (
            quote
            and lot["price_live"]
            and quote["by"] != actor
            and not lot["price_approved"]
        ):
            add(
                "复核分项报价",
                "approve_price",
                **args,
                reference=lot["price_reference"],
                receipt="",
            )
        for cid, x in lot["items"].items():
            part = {"lot": lid, "clause": cid}
            if lead and peer:
                add("分派撰写与复核", "assign", **part, writer=actor, reviewer=peer)
            q = x["questions"][-1] if x["questions"] else None
            if q and not q.get("reply"):
                if q["responder"]["by"] == actor or (
                    not x["responder_live"] and q["by"] != actor
                ):
                    add("记录澄清依据", "clarify", **part, reply="", receipt="")
            elif peer:
                add("提出澄清问题", "ask", **part, question="", responder=peer)
            if lead:
                key = list(lot["pages"])[-1]
                doc, num = key.split("/")
                add(
                    "应用补遗",
                    "amend",
                    **part,
                    prior=x["edition"],
                    doc=doc,
                    number=int(num),
                    excerpt=lot["pages"][key]["text"][:2000],
                    receipt="",
                )
            if not x["assigned"]:
                continue
            writer = x["writer"]["by"] == actor
            reviewer = x["reviewer"]["by"] == actor
            ans = last(x)
            version = revision(x)
            if writer:
                for pid, p in s["proofs"].items():
                    if (
                        pid != x.get("proof")
                        and p["active"]
                        and lid in p["lots"]
                        and instant(p["valid_from"])
                        <= instant(lot["due"])
                        <= instant(p["expires"])
                    ):
                        add("关联证明", "attach", **part, proof=pid)
                        break
                add(
                    "提交答复版本",
                    "answer",
                    **part,
                    prior=version,
                    text=ans["text"] if ans else "我方将按核准范围提供技术支持。",
                    commitment=ans["commitment"] if ans else True,
                    alternative=ans["alternative"] if ans else "",
                )
            if not ans or x["returned"]:
                continue
            if writer and ans["commitment"]:
                add(
                    "登记交付承诺",
                    "promise",
                    **part,
                    version=version,
                    owner=peer or actor,
                    text="提供一次现场安装指导",
                    service_due=(instant(lot["due"]) + timedelta(days=30)).isoformat(),
                )
            if reviewer:
                if x["proof_ok"]:
                    add(
                        "核实引文与证明",
                        "verify",
                        **part,
                        reference=x["ref"],
                        receipt="",
                    )
                    if ans["alternative"]:
                        add(
                            "复核偏离方案",
                            "exception",
                            **part,
                            version=version,
                            reference=x["ref"],
                            receipt="",
                        )
                if x["owner_live"]:
                    add(
                        "授权服务范围",
                        "authorize",
                        **part,
                        reference=x["promise_ref"],
                        receipt="",
                    )
                if not x.get("review"):
                    add(
                        "核对或退回答复",
                        "review",
                        **part,
                        version=version,
                        decision="pass",
                        note="",
                    )
    return items
