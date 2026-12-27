"""A deal plan is internal. No automatic stage, external communication or release."""

from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy import select

from app.models.commercial_work_record import WorkRecord
from app.models.commercial_work_record import WorkRecordRevision as Rev
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_business as business
from app.services import commercial_intelligence as intel
from app.services import commercial_playbook as tasks
from app.services import commercial_promises as promises
from app.services import commercial_r7_sales as sales
from app.services import commercial_v3_deals as decisions
from app.services import commercial_work_record as records
from app.services.commercial_list_scope import project_list
from app.services.commercial_runtime import digest

KIND = "r22_deals"
Seat = Literal["sponsor", "economic", "technical", "security", "procurement", "legal"]
SEATS = ("sponsor", "economic", "technical", "security", "procurement", "legal")
Text = Annotated[str, Field(min_length=2, max_length=300)]
Metric = Annotated[int, Field(ge=0, le=10**9, strict=True)]
Reason = Literal[
    "budget", "timing", "value", "fit", "sponsor", "competition", "terms", "other"
]


class Base(StrictModel):
    expected_revision: int = Field(ge=0, strict=True)
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")
    source_revision: UUID
    opportunity_revision: int = Field(ge=1, strict=True)
    note: Text


class Evidence(Base):
    span_id: UUID


class Decision(Evidence):
    action: Literal["decision"]
    change: decisions.Change


class Contact(Evidence):
    action: Literal["seat"]
    seat: Seat
    alias: str = Field(min_length=1, max_length=60)
    stance: Literal["backing", "unknown", "concern", "veto"]
    via: Seat | None = None


class Target(Evidence):
    action: Literal["target"]
    unit: Literal["minutes", "defects", "hours", "cases"]
    current: Metric
    goal: Metric
    sample: int = Field(gt=0, le=10**7, strict=True)


class Plan(Evidence):
    action: Literal["step"]
    seat: Seat
    due: AwareDatetime
    customer_task: Text
    depends: UUID | None = None


class Receipt(Evidence):
    action: Literal["done", "block"]
    item: UUID


class Reschedule(Base):
    action: Literal["reschedule"]
    item: UUID
    due: AwareDatetime
    reason: Reason


class Compare(Evidence):
    action: Literal["compare"]
    alternative: Literal["status_quo", "internal", "supplier"]
    ours: Metric
    theirs: Metric
    limitation: Text


class Review(Base):
    action: Literal["check_trial", "check_forecast", "check_outcome"]
    decision: Literal["accept", "return"]


class Forecast(Evidence):
    action: Literal["forecast"]
    category: Literal["pipeline", "best_case", "commit"]
    closes: AwareDatetime
    promise_revision: int = Field(ge=0, strict=True)


class Outcome(Evidence):
    action: Literal["outcome"]
    reason: Reason
    correction: Text


class Rebase(Base):
    action: Literal["rebase"]


Command = Annotated[
    Decision
    | Contact
    | Target
    | Plan
    | Receipt
    | Reschedule
    | Compare
    | Review
    | Forecast
    | Outcome
    | Rebase,
    Field(discriminator="action"),
]


def check(ok, code, status=409):
    if not ok:
        raise HTTPException(status, {"code": "deal_" + code})


def now():
    return datetime.now(UTC)


def stamp(when):
    return when.astimezone(UTC).isoformat()


def load(db, actor, opp):
    entries = records.documents(
        db, actor, opp.space_id, KIND, opp.id, object_key=str(opp.id)
    )
    return entries[0] if entries else {"revision": 0, "data": {}}


def outcome_basis(opp, signal):
    return digest([str(opp.id), str(opp.account_id), opp.stage, opp.revision, signal])


def signed(row, auth):
    return bool(row and row["pin"]) and auth.pin(row["by"], row["job"]) == row["pin"]


def accepted(row, auth):
    review = row.get("review") if row else None
    return bool(
        signed(row, auth)
        and signed(review, auth)
        and review["decision"] == "accept"
        and review["by"] != row["by"]
    )


def patterns(db, actor, opp):
    """Count only closed projects with active authors and independent review. No text or IDs."""
    counts = Counter()
    rows = db.scalars(
        select(WorkRecord.opportunity_id)
        .join(
            Rev,
            (Rev.record_id == WorkRecord.id) & (Rev.revision == WorkRecord.revision),
        )
        .where(
            WorkRecord.space_id == opp.space_id,
            WorkRecord.kind == KIND,
            WorkRecord.opportunity_id != opp.id,
        )
        .order_by(Rev.created_at.desc(), WorkRecord.id.desc())
        .limit(30)
    ).all()
    for oid in rows:
        try:
            with project_list(db, actor, oid) as window:
                other = business._opportunity(db, actor, oid, "reviewer")
                if other.space_id != opp.space_id or other.stage not in {"won", "lost"}:
                    continue
                auth = promises.Authority(db, actor, other)
                if auth.roles.isdisjoint({"sales", "manager", "sa"}):
                    continue
                row = load(db, actor, other)
                if not row["revision"]:
                    continue
                window.watch(row["id"], row["revision"])
                result = row["data"].get("outcome")
                signal = intel.get_signal(db, actor, other.signal_id)["revision_id"]
                if not accepted(result, auth) or result["basis"] != outcome_basis(
                    other, signal
                ):
                    continue
                fresh = promises.Authority(db, actor, other)
                if fresh.roles != auth.roles or not accepted(result, fresh):
                    continue
                key = (other.stage, result["reason"])
            counts[key] += 1
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409, 410, 422):
                raise
    return [
        {"stage": stage, "reason": reason, "count": n}
        for (stage, reason), n in sorted(counts.items())
    ]


def trace(seats, key, auth):
    """A referral can be used only while every link is authorised and has no veto."""
    chain = []
    while key:
        check(key not in chain, "cycle", 422)
        chain.append(key)
        node = seats.get(key)
        if not signed(node, auth) or node["stance"] == "veto":
            return []
        key = node["via"]
    return chain[::-1]


def receipt_basis(data, step, paths):
    customer = [data["seats"][k] for k in paths[step["seat"]]]
    parent = next(
        (s.get("receipt") for s in data["steps"] if s["id"] == step["depends"]), None
    )
    return digest([customer, parent])


def confidence(data, auth, summary, at, stage):
    seats = data.get("seats", {})
    paths = {k: trace(seats, k, auth) for k in SEATS}
    roots = {seats[path[0]]["alias"].casefold() for path in paths.values() if path}
    blockers = []
    if not paths["sponsor"] or seats["sponsor"]["stance"] != "backing":
        blockers.append("sponsor")
    if not paths["economic"] or seats["economic"]["stance"] != "backing":
        blockers.append("economic")
    if len(roots) < 2:
        blockers.append("single")
    if any(not signed(s, auth) or s["stance"] == "veto" for s in seats.values()):
        blockers.append("veto")
    if not signed(data.get("target"), auth):
        blockers.append("target")
    steps = data.get("steps", [])
    states = {}
    for step in steps:
        receipt = step.get("receipt")
        if (
            not signed(step, auth)
            or not paths[step["seat"]]
            or (step["depends"] and states[step["depends"]] != "done")
        ):
            state = "waiting"
        elif receipt and (
            not signed(receipt, auth)
            or receipt["basis"] != receipt_basis(data, step, paths)
        ):
            state = "recheck"
        elif receipt:
            state = receipt["action"]
        elif datetime.fromisoformat(step["due"]) <= at:
            state = "late"
        else:
            state = "open"
        states[step["id"]] = state
    if not steps or any(
        s in ("late", "block", "waiting", "recheck") for s in states.values()
    ):
        blockers.append("plan")
    trial = data.get("trial")
    if trial and (
        not accepted(trial, auth) or trial["basis"] != digest(data.get("target"))
    ):
        blockers.append("trial")
    elif trial and not trial["met"]:
        blockers.append("shortfall")
    if stage not in ("qualified", "solution", "proposal"):
        blockers.append("stage")
    if not summary["usable"]:
        blockers.append("terms")
    return paths, states, blockers


def frozen_basis(data, summary, opp):
    basis = [data.get(key) for key in ("seats", "target", "steps", "trial")] + [
        summary["revision"],
        summary["usable"],
        opp.revision,
    ]
    evidence = [
        r for r in data.get("decisions", []) if r["kind"] not in ("transfer", "ack")
    ]
    if evidence:
        basis.append(evidence)
    return digest(basis)


def permits(category, blockers):
    if category == "pipeline":
        return True
    if category == "best_case":
        return not set(blockers).intersection({"sponsor", "veto", "target", "plan"})
    return not blockers


def active(row, data, summary, opp, auth, blockers, at, projection):
    return (
        signed(row, auth)
        and opp.stage not in ("won", "lost")
        and row["basis"] == frozen_basis(data, summary, opp)
        and datetime.fromisoformat(row["closes"]) > at
        and permits(row["category"], blockers)
        and (
            row["category"] != "commit"
            or not data.get("decisions")
            or row.get("snapshot") == projection["snapshot"]
        )
    )


def write(db, actor, oid, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    sales.require_open_space(db, opp.space_id)
    opp = tasks.locked_opp(db, actor, oid)
    who = str(actor.user_id)

    def apply(_key, old):
        summary = promises.read(db, actor, oid)
        auth = promises.Authority(db, actor, opp)
        signal = summary["signal"]
        check(
            str(cmd.source_revision) == signal["revision_id"]
            and cmd.opportunity_revision == opp.revision,
            "version",
        )
        binding = digest([str(opp.account_id), signal["id"], signal["revision_id"]])
        changed = bool(old and old["binding"] != binding)
        check(changed == (cmd.action == "rebase"), "rebase")
        data = (
            deepcopy(old)
            if old and not changed
            else {"binding": binding, "seats": {}, "steps": [], "history": []}
        )
        closed = opp.stage in ("won", "lost")
        check(
            cmd.action == "rebase"
            or closed == (cmd.action in ("outcome", "check_outcome")),
            "stage",
        )
        at = now()

        def mark(*jobs):
            job = next((j for j in jobs if j in auth.roles), None)
            check(job, "role", 403)
            return {
                "by": who,
                "job": job,
                "pin": auth.pin(who, job),
                "at": stamp(at),
                "note": cmd.note,
            }

        base = mark("sales", "sa", "manager")
        if isinstance(cmd, Evidence):
            check(
                any(str(span["id"]) == str(cmd.span_id) for span in signal["spans"]),
                "evidence",
                422,
            )
            base.update(span_id=str(cmd.span_id))
        seats, steps = data["seats"], data["steps"]
        paths, states, blockers = confidence(data, auth, summary, at, opp.stage)
        projection = decisions.project(data, auth, at, states, who)
        if projection["blockers"]:
            blockers.append("decision")
        if isinstance(cmd, Decision):
            decisions.update(data, auth, at, states, base, signal, cmd.change)
        elif isinstance(cmd, Rebase):
            data["reset"] = mark("manager")
        elif isinstance(cmd, Contact):
            check(not cmd.via or paths[cmd.via], "unreachable", 422)
            seats[cmd.seat] = {
                **base,
                "alias": cmd.alias,
                "via": cmd.via,
                "stance": cmd.stance,
            }
            # Validate cycles even if the new stance is veto.
            prev = cmd.via
            while prev:
                check(prev != cmd.seat, "cycle", 422)
                prev = seats[prev]["via"]
        elif isinstance(cmd, Target):
            delta = (cmd.goal - cmd.current) * (1 if cmd.unit == "cases" else -1)
            check(delta > 0, "direction", 422)
            data["target"] = {
                **base,
                "goal": cmd.goal,
                "current": cmd.current,
                "unit": cmd.unit,
                "sample": cmd.sample,
                "delta": delta,
            }
        elif isinstance(cmd, Plan):
            check(paths[cmd.seat] and len(steps) < 60, "step", 422)
            parent = next((s for s in steps if s["id"] == str(cmd.depends)), None)
            check(
                cmd.due > at
                and (
                    not cmd.depends
                    or parent
                    and datetime.fromisoformat(parent["due"]) < cmd.due
                ),
                "due",
                422,
            )
            steps.append(
                {
                    **base,
                    "id": str(uuid4()),
                    "seat": cmd.seat,
                    "due": stamp(cmd.due),
                    "depends": str(cmd.depends) if cmd.depends else None,
                    "customer_task": cmd.customer_task,
                    "moves": [],
                }
            )
        elif isinstance(cmd, (Receipt, Reschedule)):
            item = next((s for s in steps if s["id"] == str(cmd.item)), None)
            check(item and states[item["id"]] != "done", "item")
            check(
                (item["by"] == who and signed(item, auth)) or "manager" in auth.roles,
                "owner",
                403,
            )
            if isinstance(cmd, Receipt):
                check(states[item["id"]] != "waiting", "dependency")
                if item["by"] != who:
                    base.update(mark("manager"))
                item["receipt"] = {
                    **base,
                    "action": cmd.action,
                    "basis": receipt_basis(data, item, paths),
                }
            else:
                check(
                    cmd.due > at
                    and cmd.due != datetime.fromisoformat(item["due"])
                    and len(item["moves"]) < 20,
                    "date",
                    422,
                )
                for sibling in steps:
                    due = datetime.fromisoformat(sibling["due"])
                    if item["id"] == sibling["depends"]:
                        check(cmd.due < due, "move_children", 422)
                    if item["depends"] == sibling["id"]:
                        check(cmd.due > due, "move_parent", 422)
                if item["by"] != who or not signed(item, auth):
                    base = mark("manager")
                item["moves"].append(
                    {**base, "previous": item["due"], "reason": cmd.reason}
                )
                item["due"] = stamp(cmd.due)
                if not signed(item, auth):
                    item.update({k: base[k] for k in ("by", "job", "pin")})
                item.pop("receipt", None)
        elif isinstance(cmd, Compare):
            target = data.get("target")
            check(signed(target, auth), "target")
            direction = 1 if target["unit"] == "cases" else -1
            data["trial"] = {
                **base,
                "alternative": cmd.alternative,
                "ours": cmd.ours,
                "theirs": cmd.theirs,
                "limitation": cmd.limitation,
                "delta": (cmd.ours - cmd.theirs) * direction,
                "met": (cmd.ours - target["goal"]) * direction >= 0,
                "basis": digest(target),
                "goal": target["goal"],
                "unit": target["unit"],
                "sample": target["sample"],
            }
        elif isinstance(cmd, Forecast):
            check("sales" in auth.roles, "sales", 403)
            check(
                summary["revision"] == cmd.promise_revision
                and permits(cmd.category, blockers),
                "confidence",
            )
            check(
                cmd.closes > at
                and (
                    cmd.category == "pipeline"
                    or all(
                        states[s["id"]] == "done"
                        or datetime.fromisoformat(s["due"]) <= cmd.closes
                        for s in steps
                    )
                ),
                "close",
                422,
            )
            if cmd.category == "commit":
                check(
                    cmd.closes <= datetime.fromisoformat(summary["proposal"]["expiry"]),
                    "expiry",
                    422,
                )
            prior = data.get("forecast")
            if prior:
                data["history"] = (
                    data["history"]
                    + [
                        {
                            "category": prior["category"],
                            "closes": prior["closes"],
                            "at": prior["at"],
                            "decision": prior.get("review", {}).get("decision"),
                            "slipped": cmd.closes
                            > datetime.fromisoformat(prior["closes"]),
                        }
                    ]
                )[-20:]
            data["forecast"] = {
                **base,
                "category": cmd.category,
                "closes": stamp(cmd.closes),
                "basis": frozen_basis(data, summary, opp),
                "snapshot": projection["snapshot"],
            }
        elif isinstance(cmd, Outcome):
            check("sales" in auth.roles, "sales", 403)
            data["outcome"] = {
                **base,
                "reason": cmd.reason,
                "correction": cmd.correction,
                "stage": opp.stage,
                "basis": outcome_basis(opp, signal["revision_id"]),
            }
        elif isinstance(cmd, Review):
            name = cmd.action.removeprefix("check_")
            item = data.get(name)
            check(item and item["by"] != who, "separation", 403)
            check(signed(item, auth) and "review" not in item, "superseded")
            if name == "trial":
                check(
                    signed(data.get("target"), auth)
                    and item["basis"] == digest(data["target"]),
                    "metric",
                )
                item["review"] = {**mark("sa", "manager"), "decision": cmd.decision}
            else:
                if name == "forecast":
                    check(
                        active(
                            item, data, summary, opp, auth, blockers, at, projection
                        ),
                        "projection",
                    )
                else:
                    check(
                        item["basis"] == outcome_basis(opp, signal["revision_id"]),
                        "outcome",
                    )
                item["review"] = {**mark("manager"), "decision": cmd.decision}
        return data

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=str(oid),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )
    return read(db, actor, oid)


def read(db, actor, oid, excluded=None):
    with project_list(db, actor, oid) as window:
        opp = window.opp
        auth = promises.Authority(db, actor, opp)
        check(not auth.roles.isdisjoint({"sales", "manager", "sa"}), "role", 403)
        summary = promises.read(db, actor, oid)
        signal = summary["signal"]
        at = now()
        who = str(actor.user_id)
        row = load(db, actor, opp)
        if row["revision"]:
            window.watch(row["id"], row["revision"])
        original = row["data"]
        changed = bool(
            original
            and original["binding"]
            != digest([str(opp.account_id), signal["id"], signal["revision_id"]])
        )
        data = {} if changed else original
        paths, states, blockers = confidence(data, auth, summary, at, opp.stage)
        closed = opp.stage in ("won", "lost")

        projection = decisions.project(data, auth, at, states, who)
        if projection["blockers"]:
            blockers.append("decision")
        if excluded:
            check(any(r["id"] == excluded for r in projection["people"]), "person", 422)
            routes, limited = decisions.route_summary(
                projection["people"], projection["links"], excluded
            )
            projection["simulation"] = {
                "routes": routes,
                "limited": limited,
                "excluded": excluded,
            }

        def clean(entry):
            if isinstance(entry, list):
                return [clean(m) for m in entry]
            if isinstance(entry, dict):
                filtered = {
                    k: clean(v)
                    for k, v in entry.items()
                    if k
                    not in (
                        "binding",
                        "pin",
                        "basis",
                        "by",
                        "snapshot",
                        "assignment",
                        "parents",
                        "decisions",
                    )
                }
                if "by" in entry:
                    filtered.update(
                        valid=signed(entry, auth),
                        mine=entry["by"] == who,
                        owner=auth.users.get(entry["by"], {}).get("name"),
                    )
                return filtered
            return entry

        result = clean(data)
        steps = result.get("steps", [])
        for item in steps:
            item["state"] = states[item["id"]]
            item["can_move"] = (
                item["mine"] and item["valid"]
            ) or "manager" in auth.roles
        weights = {
            "block": 0,
            "late": 1,
            "open": 2,
            "recheck": 1,
            "waiting": 3,
            "done": 4,
        }
        steps.sort(key=lambda s: (weights[s["state"]], s["due"]))
        plan_open = next((s for s in steps if s["state"] != "done"), None)
        for name in ("trial", "forecast", "outcome"):
            entry = data.get(name)
            if not entry:
                continue
            if name == "forecast":
                current = active(
                    entry, data, summary, opp, auth, blockers, at, projection
                )
            elif name == "trial":
                current = (
                    signed(data.get("target"), auth)
                    and signed(entry, auth)
                    and entry["basis"] == digest(data["target"])
                )
            else:
                current = (
                    closed
                    and signed(entry, auth)
                    and entry["basis"] == outcome_basis(opp, signal["revision_id"])
                )
            review = entry.get("review")
            current = bool(current and (not review or signed(review, auth)))
            role_ok = "manager" in auth.roles or (
                name == "trial" and "sa" in auth.roles
            )
            result[name].update(
                current=current,
                accepted=bool(current and accepted(entry, auth)),
                may_review=bool(
                    current
                    and role_ok
                    and who != entry["by"]
                    and not review
                    and closed == (name == "outcome")
                ),
            )
        hints = patterns(db, actor, opp)
        latest = promises.Authority(db, actor, opp)
        check(auth.roles == latest.roles, "role", 403)
        check(
            auth.jobs == latest.jobs
            and auth.users == latest.users
            and auth.org == latest.org
            and auth.project == latest.project,
            "permissions",
        )
        return {
            "revision": row["revision"],
            "stage": opp.stage,
            "closed": closed,
            "roles": sorted(auth.roles),
            "source_revision": signal["revision_id"],
            "source_version": signal["version"],
            "spans": [{"id": s["id"], "text": s["text"]} for s in signal["spans"]],
            "opportunity_revision": opp.revision,
            "promise_revision": summary["revision"],
            "expiry": summary["proposal"]["expiry"] if summary["usable"] else None,
            "changed": changed,
            "ledger": result,
            "decision": clean(projection) if not changed and not closed else None,
            "paths": paths,
            "blockers": blockers,
            "categories": [
                c
                for c in ("pipeline", "best_case", "commit")
                if not closed and not changed and permits(c, blockers)
            ],
            "next_id": plan_open["id"] if plan_open else None,
            "patterns": hints,
            "external_action_authorized": False,
        }
