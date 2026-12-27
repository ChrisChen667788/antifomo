"""Internal delivery preflight, acceptance ledger and service transition log.

Internal triage starts only after a win and pins a registered contract. Project
service cases remain separate and retain their own sign-off rules and clocks.
"""

from datetime import datetime
from uuid import uuid4

from app.services import commercial_service_cases as cases
from app.services import commercial_service_shift as shifts
from app.services.commercial_service_clocks import clocks


def view(db, actor, opp, data, grants, now, available):
    d = data.get("ticket")
    ticket = None
    if d:
        latest = next((row["revision"] for row in available if row["id"] == d["contract"]["id"]), None)
        ticket = {**d, "clocks": clocks(d, now), "current_revision": latest}
        ticket.pop("pending_pin", None)
    # Only show service cases the native case reader authorizes against a frozen scope.
    related = []
    if data.get("handoff", {}).get("status") == "accepted":
        contract = (d or data["proposal"])["contract"]
        if contract:
            for case in cases.cases(db, actor, opp.space_id, opp.id):
                c = case["data"]
                if c.get("contract") == contract:
                    related.append(
                        {
                            "id": case["id"],
                            "title": c["title"],
                            "revision": case["revision"],
                            "state": c["state"],
                            "charged_minutes": case["clocks"]["charged_minutes"],
                            "overdue": case["clocks"]["overdue"],
                        }
                    )
    return {
        "handoff": data.get("handoff"),
        "signed": bool(data.get("sign")),
        "paid": bool(data.get("pay")),
        "receipts": {k: data[k] for k in ("sign", "pay") if k in data},
        "ticket": ticket,
        "linked_cases": related,
        "stage": opp.stage,
        "members": [
            {"id": uid, "name": user["name"], "service": "service" in grants.jobs[uid]}
            for uid, user in grants.users.items()
        ],
    }


def transition(db, actor, opp, data, cmd, state, grants, stamp, now):
    from app.services.commercial_promises import authorized, check

    handoff = data.get("handoff")
    prop = data.get("proposal")
    who = stamp["actor"]
    action = cmd.action
    roles = grants.roles
    check(prop and opp.stage != "lost", "closed")
    mark = dict(stamp, note=cmd.note)
    if action == "offer":
        authorized(roles, "sales", "sa")
        check(prop["author"] == who, "author", 403)
        check(state == "issued" and not handoff, "issue")
        data["handoff"] = dict(
            mark, status="offered", owner=who, release_revision=data["release"]["revision"]
        )
        return
    if action in ("recall", "receive", "reject"):
        check(handoff and handoff["status"] in ("offered", "accepted"), "handoff")
        if action == "recall":
            authorized(roles, "manager", "sales", "sa")
            check("manager" in roles or who == prop["author"], "author", 403)
            check(not any(data.get(k) for k in ("ticket", "sign", "pay")), "in_service")
            data.pop("release", None)
            data.pop("handoff", None)
            return
        authorized(roles, "delivery")
        check(who != prop["author"], "self", 403)
        check(handoff["status"] == "offered", "handoff")
        if action == "reject":
            handoff.update(mark, status="returned", field=cmd.field)
            # Leave the offering owner responsible until someone accepts.
            data["reviews"].pop("delivery", None)
            data.pop("release", None)
        else:
            check(state == "issued", "stale")
            handoff.update(mark, status="accepted", owner=who)
        return
    check(handoff and handoff["status"] == "accepted", "handoff")
    check(opp.stage == "won", "win")
    check(handoff["release_revision"] == data["release"]["revision"], "stale")
    if action in ("sign", "pay"):
        authorized(roles, *({"sign": ("delivery", "legal"), "pay": ("finance",)}[action]))
        check(action not in data, "duplicate")
        data[action] = dict(mark, release_revision=handoff["release_revision"])
        return
    if action == "open":
        authorized(roles, "service")
        check(not data.get("ticket"), "duplicate")
        pin = cmd.contract.model_dump(mode="json")
        check(not prop["contract"] or pin == prop["contract"], "contract")
        terms = shifts.terms(db, actor, opp, pin, latest=True)
        check(
            not terms.get("effective_at") or datetime.fromisoformat(terms["effective_at"]) <= now, "future"
        )
        data["ticket"] = {
            "id": str(uuid4()),
            "contract": pin,
            "contract_terms": terms,
            "release_revision": handoff["release_revision"],
            "title": cmd.note,
            "state": "open",
            "owner_id": who,
            "pending": None,
            **{k: terms[k] for k in ("contract_ref", "calendar", "sla_minutes", "pause_while_waiting")},
            "events": [dict(mark, action="open", state="open", owner_id=who)],
        }
        return
    route(data.get("ticket"), cmd, grants, mark)


def route(d, cmd, grants, mark):
    from app.services.commercial_promises import authorized, check

    who = mark["actor"]
    action = cmd.action
    check(d, "ticket")
    authorized(grants.roles, "service")
    owner = d["owner_id"]
    if action in ("return_shift", "accept_shift"):
        check(d["pending"] == who, "assignee", 403)
        if action == "accept_shift":
            check(d.get("pending_pin") == grants.pin(who, "service"), "assignee", 403)
            d["owner_id"] = who
        d["pending"] = None
    elif action in ("shift", "cancel_shift"):
        if who != owner:
            authorized(grants.roles, "manager")
        check(d["state"] != "closed", "closed")
        if action == "cancel_shift":
            check(d["pending"], "assignee")
            d["pending"] = None
        else:
            uid = str(cmd.owner_id)
            check(
                not d["pending"] and uid != owner and "service" in grants.jobs.get(uid, set()), "assignee"
            )
            d["pending"] = uid
            d["pending_pin"] = grants.pin(uid, "service")
    else:
        check(owner == who, "owner", 403)
        if action == "respond":
            check(
                d["state"] == "open"
                and not any(e["action"] in ("respond", "resolve") for e in d["events"]),
                "response",
            )
        else:
            before, after = cases.TRANSITIONS[action]
            check(d["state"] in before, "transition")
            check(action != "verify" or not d["pending"], "assignee")
            d["state"] = after
    if not d["pending"]:
        d.pop("pending_pin", None)
    # Internal waits never stop customer-facing time. Event time is server supplied.
    entry = dict(mark, action=action, state=d["state"], owner_id=d["owner_id"], pending=d["pending"])
    if action == "wait":
        entry["wait_target"] = "internal"
    d["events"].append(entry)
