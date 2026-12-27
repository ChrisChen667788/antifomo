"""Decision rehearsal in a live project. No free text leaves its source project."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.models.commercial_work_record import WorkRecord
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_business as business
from app.services import commercial_lessons as lessons
from app.services import commercial_playbook as tasks
from app.services import commercial_promises as promises
from app.services import commercial_r7_sales as sales
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

KIND = "r22_practice"
FOCUS = "r22_personal_focus"
Role = Literal["sales", "sa", "legal", "finance", "delivery", "service", "manager"]
Decision = Literal[
    "verify", "correct", "review", "handover", "respond", "collect", "retire"
]
# Failure reasons double as correction prompts, never as a numeric score.
Reason = Literal["evidence", "scope", "responsibility", "timing"]


class Selection(StrictModel):
    projects: list[UUID] = Field(min_length=1, max_length=12)


class Base(StrictModel):
    expected_revision: int = Field(ge=0, strict=True)
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")
    basis: str = Field(pattern="^[a-f0-9]{64}$")


class Focus(Base):
    action: Literal["pin", "later", "resume"]


class Attempt(Base):
    action: Literal["attempt"]
    job: Role
    decision: Decision
    span_id: str = Field(min_length=1, max_length=120)
    quote: str = Field(min_length=4, max_length=400)
    rationale: str = Field(min_length=10, max_length=400)
    correction: UUID | None = None


class Entry(Base):
    entry: UUID


class Coach(Entry):
    action: Literal["approve", "return"]
    reason: Reason | None = None
    advice: str = Field(min_length=6, max_length=300)


class Withdraw(Entry):
    action: Literal["withdraw"]


class Verify(Entry):
    action: Literal["followup"]
    outcome: Literal["applied", "not_used", "inconclusive"]


Command = Annotated[
    Focus | Attempt | Coach | Withdraw | Verify, Field(discriminator="action")
]


def clock():
    return datetime.now(UTC)


def check(ok, code, status=409):
    if not ok:
        raise HTTPException(status, {"code": "practice_" + code})


def intent(s):
    if s["stage"] == "lost":
        return "retire"
    if s["state"] in ("stale", "blocked"):
        return "correct"
    if s["state"] in ("review", "ready"):
        return "review"
    if s["state"] != "issued":
        return "verify"
    if (s.get("handoff") or {}).get("status") != "accepted":
        return "handover"
    if s["stage"] != "won":
        return "verify"
    if (s.get("ticket") and s["ticket"]["state"] != "closed") or any(
        c["state"] != "closed" for c in s["linked_cases"]
    ):
        return "respond"
    return "collect" if not s["signed"] or not s["paid"] else "retire"


def progress(opp, summary):
    # Never retain a copy of a quote, price, contract or project name in the queue.
    return {
        "stage": opp.stage,
        "state": summary["state"],
        "reviews": sorted(summary["reviews"]),
        "handoff": (summary["handoff"] or {}).get("status", "none"),
        "signed": summary["signed"],
        "paid": summary["paid"],
        "service": (summary["ticket"] or {}).get("state", "none"),
        "active_cases": sum(c["state"] != "closed" for c in summary["linked_cases"]),
    }


def anchor(opp, s):
    return digest(
        [
            str(opp.id),
            str(opp.account_id),
            str(opp.signal_id),
            s["signal"]["revision_id"],
        ]
    )


def context(db, actor, oid):
    opp = business._opportunity(db, actor, oid, "reviewer")
    summary = promises.read(db, actor, oid)
    auth = promises.Authority(db, actor, opp)
    who = str(actor.user_id)
    check(set(summary["roles"]) == auth.roles, "authority", 403)
    basis = digest(
        [
            anchor(opp, summary),
            opp.revision,
            summary["revision"],
            progress(opp, summary),
            {job: auth.pin(who, job) for job in summary["roles"]},
        ]
    )
    return opp, summary, auth, basis


def get(db, actor, opp, kind, key):
    docs = records.documents(db, actor, opp.space_id, kind, opp.id, object_key=key)
    return (docs[0]["revision"], docs[0]["data"]) if docs else (0, {})


def valid(row, opp, s, auth):
    if row["status"] == "withdrawn" or anchor(opp, s) != row["anchor"]:
        return False
    if auth.pin(row["author"], row["job"]) != row["author_pin"]:
        return False
    if row.get("coach") and auth.pin(row["coach"], "manager") != row["coach_pin"]:
        return False
    # Reviewed attempts can be compared to later milestones. Do not review a moving target.
    return row["status"] == "approved" or (
        row["terms"] == s["revision"] and row["before"] == progress(opp, s)
    )


def inspect(db, actor, opp, s, auth, *, as_of=None):
    rev, book = get(db, actor, opp, KIND, str(opp.id))
    who = str(actor.user_id)
    manager = "manager" in auth.roles
    now = as_of or clock()
    items = []
    for row in reversed(book.get("attempts", [])):
        mine = row["author"] == who
        if not mine and not manager:
            continue
        if not valid(row, opp, s, auth):
            continue
        entry = {
            k: row[k]
            for k in (
                "id",
                "at",
                "job",
                "status",
                "decision",
                "quote",
                "rationale",
                "before",
                "round",
            )
        }
        entry.update(
            mine=mine,
            can_review=not mine and manager and row["status"] == "waiting",
            author=auth.users[row["author"]]["name"],
            expected=row["expected"],
            reason=row.get("reason"),
            advice=row.get("advice"),
            correction=row.get("correction"),
            followup=row.get("followup"),
            due=row.get("due"),
            reviewed_at=row.get("reviewed_at"),
        )
        entry["reminder"] = bool(
            row.get("due")
            and not row.get("followup")
            and datetime.fromisoformat(row["due"]) <= now
        )
        items.append(entry)
    return rev, items


def read(db, actor, oid):
    opp, s, auth, basis = context(db, actor, oid)
    rev, items = inspect(db, actor, opp, s, auth)
    roles = auth.roles.intersection(lessons.CHECKS)
    patterns = lessons.suggestions(db, actor, opp, roles)
    check(basis == context(db, actor, oid)[3], "refresh")
    return {
        "revision": rev,
        "basis": basis,
        "jobs": sorted(roles),
        "items": items,
        "signal_version": s["signal"]["version"],
        "spans": s["signal"]["spans"],
        "progress": progress(opp, s),
        "patterns": patterns,
        "server_time": clock().isoformat(),
    }


def submit(db, actor, opp, s, auth, cmd, rows, now):
    who = str(actor.user_id)
    check(cmd.job in auth.roles, "job", 403)
    check(
        any(
            span["id"] == cmd.span_id and cmd.quote in span["text"]
            for span in s["signal"]["spans"]
        ),
        "quote",
        422,
    )
    active = [
        r
        for r in rows
        if r["author"] == who and r["job"] == cmd.job and valid(r, opp, s, auth)
    ]
    pending = next(
        (
            r
            for r in reversed(active)
            if r["status"] in ("waiting", "returned", "revise")
        ),
        None,
    )
    if pending:
        check(
            pending["status"] != "waiting" and pending["id"] == str(cmd.correction),
            "correction",
        )
        check(pending["rationale"] != cmd.rationale, "rewrite")
        pending["status"] = "replaced"
    else:
        check(not cmd.correction, "correction")
        check(
            not any(
                r["status"] == "approved" and not r.get("followup") for r in active
            ),
            "followup",
        )
    target = intent(s)
    rows.append(
        {
            "id": str(uuid4()),
            "author": who,
            "author_pin": auth.pin(who, cmd.job),
            "job": cmd.job,
            "at": now.isoformat(),
            "decision": cmd.decision,
            "expected": target,
            "quote": cmd.quote,
            "span_id": cmd.span_id,
            "rationale": cmd.rationale,
            "before": progress(opp, s),
            "anchor": anchor(opp, s),
            "terms": s["revision"],
            "correction": str(cmd.correction) if cmd.correction else None,
            "round": (pending["round"] + 1 if pending else 1),
            "status": "waiting" if target == cmd.decision else "revise",
        }
    )


def adjudicate(actor, opp, s, auth, cmd, rows, now):
    who = str(actor.user_id)
    row = next((r for r in rows if r["id"] == str(cmd.entry)), None)
    check(row and valid(row, opp, s, auth), "entry")
    mine = row["author"] == who
    if cmd.action == "withdraw":
        check(mine or "manager" in auth.roles, "role", 403)
        row.update(status="withdrawn", withdrawn_at=now.isoformat())
    elif cmd.action == "followup":
        check(mine, "role", 403)
        check(row["status"] == "approved" and not row.get("followup"), "followup")
        after = progress(opp, s)
        check(cmd.outcome != "applied" or row["before"] != after, "no_change")
        check(
            row["before"] != after or datetime.fromisoformat(row["due"]) <= now,
            "not_due",
        )
        row["followup"] = {
            "at": now.isoformat(),
            "outcome": cmd.outcome,
            "after": after,
            "changed": [k for k in after if row["before"][k] != after[k]],
        }
    else:
        check(not mine and "manager" in auth.roles, "separation", 403)
        check(row["status"] == "waiting", "state")
        check((cmd.action == "return") == bool(cmd.reason), "reason", 422)
        row.update(
            status="approved" if cmd.action == "approve" else "returned",
            reason=cmd.reason,
            advice=cmd.advice,
            coach=who,
            coach_pin=auth.pin(who, "manager"),
            reviewed_at=now.isoformat(),
        )
        if cmd.action == "approve":
            # Repeated corrections get a shorter interval. This schedules an in-product check, not email.
            hours = 24 if row["round"] > 1 else 72
            row["due"] = (now + timedelta(hours=hours)).isoformat()


def write(db, actor, oid, cmd):
    opp = tasks.locked_opp(db, actor, oid)
    sales.require_open_space(db, opp.space_id)
    who = str(actor.user_id)
    personal = isinstance(cmd, Focus)
    kind, key = (FOCUS, f"{oid}/{who}") if personal else (KIND, str(oid))

    def apply(_id, old):
        _, s, auth, basis = context(db, actor, oid)
        check(cmd.basis == basis, "stale")
        now = clock()
        if personal:
            if cmd.action == "later":
                check(priority(db, actor, oid, opp.space_id)["can_delay"], "urgent")
            return {
                "action": cmd.action,
                "basis": basis,
                "until": (now + timedelta(hours=4)).isoformat()
                if cmd.action == "later"
                else None,
            }
        rows = deepcopy(old.get("attempts", []))
        if isinstance(cmd, Attempt):
            submit(db, actor, opp, s, auth, cmd, rows, now)
        else:
            adjudicate(actor, opp, s, auth, cmd, rows, now)
        return {"attempts": rows}

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=kind,
        object_key=key,
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )
    if personal:
        return priority(db, actor, oid, opp.space_id)
    return read(db, actor, oid)


def critical(opp, s, now):
    if s["stage"] == "lost":
        return []
    flags = []
    if any(c["overdue"] and c["state"] != "closed" for c in s["linked_cases"]) or (
        s["ticket"]
        and s["ticket"]["state"] != "closed"
        and s["ticket"]["clocks"]["overdue"]
    ):
        flags.append("sla")
    if s["state"] in ("stale", "blocked"):
        flags.append(s["state"])
    if opp.deadline and business._utc(opp.deadline) <= now:
        flags.append("overdue")
    if (
        s["proposal"]
        and s["state"] not in ("stale", "empty")
        and not s["handoff"]
        and datetime.fromisoformat(s["proposal"]["expiry"]) <= now + timedelta(hours=24)
    ):
        flags.append("expires")
    return flags


def other_tasks(db, actor, opp, auth):
    """Return only actionable codes from the native, authorised selectors."""
    from app.services import commercial_bidroom as bids
    from app.services import commercial_dealroom as deals
    from app.services import commercial_fulfilment as service

    kinds = set(
        db.scalars(
            select(WorkRecord.kind)
            .where(
                WorkRecord.space_id == opp.space_id,
                WorkRecord.opportunity_id == opp.id,
                WorkRecord.kind.in_([bids.KIND, deals.KIND, service.KIND]),
            )
            .distinct()
        )
    )
    defects, todo = [], []
    if (
        bids.KIND in kinds
        and auth.roles & bids.MEMBERS
        and opp.stage not in ("won", "lost")
    ):
        books = bids.read(db, actor, opp.id)["books"]
        for b in books:
            if b["decision_live"] and not b.get("packet"):
                continue
            if b["block"] or any(
                b["counts"].get(k)
                for k in ("expired", "overdue", "noncompliant", "returned")
            ):
                defects.append("lot_risk")
            elif not b["decision_live"]:
                todo.append("lot_decide" if b["ready"] else "lot_fill")
            elif not b.get("receipt"):
                todo.append("lot_check")
    if deals.KIND in kinds and auth.roles & {"manager", "sa", "sales"}:
        sales_view = deals.read(db, actor, opp.id)
        ledger = sales_view["ledger"]
        if sales_view["changed"]:
            defects.append("customer_source")
        elif not sales_view["closed"]:
            if any(
                step["state"] in ("block", "late", "recheck")
                for step in ledger.get("steps", [])
            ):
                defects.append("customer_delay")
            if "single" in sales_view["blockers"]:
                todo.append("single")
        for name in ("trial", "forecast", "outcome"):
            if (ledger.get(name) or {}).get("may_review"):
                todo.append("customer_review")
    if service.KIND in kinds and auth.roles & {
        "service",
        "delivery",
        "sales",
        "manager",
    }:
        for case in service.read(db, actor, opp.id)["cases"]:
            if case["prevention_late"] or case["escalation"] == "pending":
                defects.append("escalation")
            if "receive" in case["actions"]:
                todo.append("renew")
    return list(dict.fromkeys(defects)), list(dict.fromkeys(todo))


def priority(db, actor, oid, sid, *, as_of=None):
    opp, s, auth, basis = context(db, actor, oid)
    check(opp.space_id == sid, "space", 404)
    now = as_of or clock()
    who = str(actor.user_id)
    focus_rev, personal = get(db, actor, opp, FOCUS, f"{oid}/{who}")
    _, items = inspect(db, actor, opp, s, auth, as_of=now)
    flags = critical(opp, s, now)
    defects, other = other_tasks(db, actor, opp, auth)
    flags.extend(defects)
    urgent = bool(flags)
    attention = {
        "approve": sum(e["can_review"] for e in items),
        "rewrite": sum(
            e["mine"] and e["status"] in ("returned", "revise") for e in items
        ),
        "revisit": sum(e["mine"] and e["reminder"] for e in items),
    }
    flags.extend(k for k, count in attention.items() if count)
    independent = (
        s["proposal"]
        and who != s["proposal"]["author"]
        and all(who != entry["actor"] for entry in s["reviews"].values())
    )
    if independent and s["state"] == "ready" and "manager" in auth.roles:
        flags.append("release")
    if (
        independent
        and s["state"] == "review"
        and any(
            job in auth.roles and job not in s["reviews"] for job in promises.IMPACT
        )
    ):
        flags.append("opinion")
    if (
        s["usable"]
        and (s["handoff"] or {}).get("status") == "offered"
        and "delivery" in auth.roles
        and s["proposal"]["author"] != who
    ):
        flags.append("receive")
    if (
        opp.deadline
        and now < business._utc(opp.deadline) <= now + timedelta(hours=24)
        and opp.stage != "lost"
    ):
        flags.append("today")
    flags.extend(other)
    mode = (
        personal.get("action", "resume") if personal.get("basis") == basis else "resume"
    )
    if mode == "later" and (
        urgent
        or any(attention.values())
        or now >= datetime.fromisoformat(personal["until"])
    ):
        mode = "resume"
    rank = (
        0
        if urgent
        else 1
        if any(attention.values())
        else 2
        if mode == "pin"
        else 5
        if mode == "later"
        else 3
        if flags
        else 4
    )
    routes = {
        "sla": "fulfilment"
        if any(c["overdue"] and c["state"] != "closed" for c in s["linked_cases"])
        else "terms",
        "lot_risk": "bidroom",
        "lot_check": "bidroom",
        "lot_decide": "bidroom",
        "lot_fill": "bidroom",
        "customer_source": "dealroom",
        "single": "dealroom",
        "customer_delay": "dealroom",
        "customer_review": "dealroom",
        "escalation": "fulfilment",
        "renew": "fulfilment",
        "overdue": "work",
        "approve": "practice",
        "rewrite": "practice",
        "revisit": "practice",
        "today": "work",
    }
    # The alert filter can point to a different workflow from the top risk.
    alert_tools = {code: routes.get(code, "terms") for code in flags}
    personal_rows = [e for e in items if e["mine"]]
    check(basis == context(db, actor, oid)[3], "refresh")
    return {
        "id": str(oid),
        "owner": who == str(opp.owner_id),
        "focus": mode,
        "rank": rank,
        "flags": flags,
        "until": personal.get("until") if mode == "later" else None,
        "can_delay": not urgent and not any(attention.values()),
        "tool": alert_tools[flags[0]] if flags else "work",
        "alert_tools": alert_tools,
        "revision": focus_rev,
        "basis": basis,
        "deadline": business._utc(opp.deadline).isoformat() if opp.deadline else None,
        "counts": {
            "review": sum(e["can_review"] for e in items),
            "corrected": sum(
                e["status"] == "approved" and e["round"] > 1 for e in personal_rows
            ),
            "approved": sum(e["status"] == "approved" for e in personal_rows),
            "checked": sum(bool(e["followup"]) for e in personal_rows),
            "changed": sum(
                bool(e["followup"] and e["followup"]["changed"]) for e in personal_rows
            ),
        },
    }


def priorities(db, actor, sid, cmd):
    from app.services import commercial_worklist as worklist

    require_role(db, sid, actor, "reviewer")
    pins = worklist._page_pins(db, actor, sid, set(cmd.projects))
    rows = []
    for oid in dict.fromkeys(cmd.projects):
        try:
            rows.append(priority(db, actor, oid, sid))
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409, 410, 422):
                raise
    worklist.verify_page(db, actor, sid, pins, rows)
    rows.sort(key=lambda r: (r["rank"], r["deadline"] or "z", r["id"]))
    return {"rows": rows, "server_time": clock().isoformat()}
