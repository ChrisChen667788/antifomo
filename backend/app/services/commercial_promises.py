"""Opportunity-scoped exceptions. Approval is derived from current evidence and named reviewers."""

from copy import deepcopy
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_intelligence import IntelligenceSignal
from app.models.commercial_work_record import WorkRecord
from app.services import commercial_business as business
from app.services import commercial_intelligence as intel
from app.services import commercial_knowledge as knowledge
from app.services import commercial_local_inference as local
from app.services import commercial_people as people
from app.services import commercial_playbook as tasks
from app.services import commercial_promises_delivery as delivery
from app.services import commercial_r7_sales as sales
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_list_scope import project_list
from app.services.commercial_review_plan import review_plan
from app.services.commercial_runtime import digest

KIND = "r21_promises"
IMPACT = {
    "legal": ("clause", "exclusions", "acceptance", "customer_tasks", "contract"),
    "finance": ("currency", "amount", "payment", "contract"),
    "delivery": ("schedule", "objective", "exclusions", "acceptance", "customer_tasks", "risk", "contract"),
}
COMMON = (
    "signal_id",
    "signal_revision",
    "span_id",
    "quote",
    "quote_ref",
    "scope",
    "expiry",
    "author",
    "account_id",
)


def clock():
    return datetime.now(UTC)


def check(condition, code, status=409):
    if not condition:
        raise HTTPException(status, {"code": "promise_" + code})


def authorized(roles, *required):
    check(not roles.isdisjoint(required), "role", 403)


def fingerprint(proposal, department):
    return digest({key: proposal[key] for key in COMMON + IMPACT[department]})


def proof(proposal):
    return {
        "signal_id": proposal["signal_id"],
        "revision_id": proposal["signal_revision"],
        "span_id": proposal["span_id"],
        "quote": proposal["quote"],
    }


def contracts(db, actor, opp):
    return [
        {
            "id": r["id"],
            "revision": r["revision"],
            "ref": r["data"]["contract_ref"],
            "calendar": r["data"]["calendar"],
            "minutes": r["data"]["sla_minutes"],
        }
        for r in records.documents(db, actor, opp.space_id, "service_contract", opp.id)
        if r["data"].get("account_id", str(opp.account_id)) == str(opp.account_id)
    ]


def valid_contract(proposal, available):
    pin = proposal["contract"]
    return not pin or any(
        row["id"] == pin["id"] and row["revision"] == pin["revision"] for row in available
    )


class Authority:
    """Per-request role snapshot. Re-granting a job cannot revive prior signatures."""

    def __init__(self, db, actor, opp):
        self.users, self.org, projects = people.scoped_personnel(db, actor, opp.space_id, opp.id)
        self.project = projects.get(opp.id, {})
        self.jobs = people.effective(self.users, self.org, self.project, people.clock())
        self.roles = self.jobs.get(str(actor.user_id), set())

    def pin(self, ident, job):
        if job not in self.jobs.get(ident, set()):
            return None
        layers = (self.org, self.project)
        person = self.users[ident]
        issuers = {ident}
        for layer in layers:
            entry = layer.get("roles", {}).get(ident, {}).get(job, {})
            if entry.get("from_id"):
                issuers.add(entry["from_id"])
        return digest(
            [
                person["pin"],
                person["persona"],
                job,
                job in self.project.get("members_only", []),
                [
                    (uid, people.assignment_epoch(self.org, self.project, uid, job))
                    for uid in sorted(issuers)
                ],
            ]
        )

    def valid(self, entry, job):
        return bool(entry["authority"]) and self.pin(entry["actor"], job) == entry["authority"]


def evaluate(db, actor, opp, data, current, available, now, grants):
    prop = data.get("proposal")
    if not prop:
        return "empty", {}, ""
    fresh = knowledge.authorize_sources(db, actor, opp.space_id, [proof(prop)], allow_historical=True)
    reason = ""
    if not fresh or prop["signal_revision"] != current["revision_id"] or prop["signal_id"] != current["id"]:
        reason = "evidence"
    elif prop["account_id"] != str(opp.account_id) or opp.stage == "lost":
        reason = "project"
    elif datetime.fromisoformat(prop["expiry"]) <= now:
        reason = "expiry"
    elif not valid_contract(prop, available):
        reason = "contract"
    reviews = {}
    for role, entry in data.get("reviews", {}).items():
        if (
            not reason
            and entry["pin"] == fingerprint(prop, role)
            and entry["actor"] != prop["author"]
            and grants.valid(entry, role)
        ):
            reviews[role] = entry
    if reason:
        return "stale", {}, reason
    if data.get("handoff", {}).get("status") == "returned":
        return "blocked", reviews, "returned"
    if any(r["decision"] == "return" for r in reviews.values()):
        return "blocked", reviews, ""
    if len({r["actor"] for r in reviews.values()}) != len(IMPACT):
        return "review", reviews, ""
    release = data.get("release")
    if release and release["pin"] == digest([prop, reviews]) and grants.valid(release, "manager"):
        return "issued", reviews, ""
    return "ready", reviews, ""


def read(db, actor, oid):
    with project_list(db, actor, oid) as window:
        opp = window.opp
        require_role(db, opp.space_id, actor, "reviewer")
        grants = Authority(db, actor, opp)
        roles = grants.roles
        authorized(roles, "sales", "sa", "delivery", "service", "legal", "finance", "manager")
        rows = records.documents(db, actor, opp.space_id, KIND, oid, object_key=str(oid))
        if rows:
            window.watch(rows[0]["id"], rows[0]["revision"])
        data = rows[0]["data"] if rows else {}
        signal = intel.get_signal(db, actor, opp.signal_id)
        available = contracts(db, actor, opp)
        now = clock()
        state, reviews, reason = evaluate(
            db, actor, opp, data, signal, available, now, grants
        )
        runtime_profile = records.documents(
            db, actor, opp.space_id, "v4_clause_runtime", oid, object_key=str(oid)
        )
        output = {
            "local_runner_migrated": bool(
                runtime_profile and runtime_profile[0]["data"].get("active")
            ),
            "server_time": now.isoformat(),
            "local_check_enabled": bool(local.configured()),
            "revision": rows[0]["revision"] if rows else 0,
            "roles": sorted(roles),
            "state": state,
            "reason": reason,
            "usable": state == "issued",
            "external_action_authorized": False,
            "signal": {
                key: signal[key]
                for key in ("id", "title", "version", "revision_id", "spans")
            },
            "proposal": data.get("proposal"),
            "contracts": available,
            "reviews": reviews,
            "review_fields": {job: list(COMMON + keys) for job, keys in IMPACT.items()},
            "review_plan": review_plan(
                grants.jobs, str(actor.user_id), data, state, reviews, IMPACT
            ),
            "release": data.get("release") if state == "issued" else None,
            "events": data.get("events", []),
            **delivery.view(db, actor, opp, data, grants, now, available),
        }

        # A concurrent role change must not reveal a quote to a removed reviewer.
        latest = Authority(db, actor, opp)
        check(roles == latest.roles, "role", 403)
        check(
            grants.jobs == latest.jobs and grants.org == latest.org and grants.project == latest.project,
            "roles_changed",
        )
        return output


def submit(actor, opp, data, cmd, now, signal, available, grants):
    roles = grants.roles
    authorized(roles, "sales", "sa")
    check(opp.stage != "lost", "closed")
    check(not data.get("handoff") or data["handoff"]["status"] == "returned", "in_handoff")
    proposal = cmd.terms.model_dump(mode="json")
    proposal.update(
        signal_revision=str(cmd.signal_revision),
        signal_id=signal["id"],
        account_id=str(opp.account_id),
        author=str(actor.user_id),
    )
    check(cmd.terms.expiry > now, "expiry", 422)
    check(valid_contract(proposal, available), "contract")
    check(
        any(
            span["id"] == proposal["span_id"] and proposal["quote"] in span["text"]
            for span in signal["spans"]
        ),
        "quote",
        422,
    )
    check(proposal != data.get("proposal"), "unchanged")
    if (handoff := data.get("handoff")) and (key := handoff.get("field")):
        check(data["proposal"][key] != proposal[key], "rejected_field")
    data["reviews"] = {
        job: r
        for job, r in data.get("reviews", {}).items()
        if fingerprint(proposal, job) == r["pin"] and grants.valid(r, job)
    }
    data["proposal"] = proposal
    data.pop("handoff", None)
    data.pop("release", None)


def decide(data, cmd, state, valid, roles, stamp):
    prop = data.get("proposal")
    who = stamp["actor"]
    check(not data.get("handoff") or data["handoff"]["status"] == "returned", "in_handoff")
    if cmd.action == "withdraw":
        authorized(roles, "manager", "sales", "sa")
        check(prop and ("manager" in roles or who == prop["author"]), "role", 403)
        data.pop("release", None)
        data["reviews"] = {}
        return
    check(state not in ("empty", "stale", "issued"), "stale")
    check(who != prop["author"], "self", 403)
    used = {r["actor"] for key, r in valid.items() if key != getattr(cmd, "department", None)}
    check(who not in used, "independent", 403)
    if cmd.action == "review":
        job = cmd.department
        authorized(roles, job)
        check(
            job not in valid or valid[job]["decision"] == "approve" and cmd.decision == "return", "revise"
        )
        data["reviews"] = {
            **valid,
            job: dict(stamp, decision=cmd.decision, note=cmd.note, pin=fingerprint(prop, job)),
        }
    else:
        authorized(roles, "manager")
        check(state == "ready", "incomplete")
        data["release"] = dict(stamp, scope=prop["scope"], pin=digest([prop, valid]), note=cmd.note)


def save(db, actor, oid, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    sales.require_open_space(db, opp.space_id)
    opp = tasks.locked_opp(db, actor, oid)

    def apply(_id, old):
        data = deepcopy(old)
        now = clock()
        stamp = {"actor": str(actor.user_id), "at": now.isoformat(), "revision": cmd.expected_revision + 1}
        grants = Authority(db, actor, opp)
        roles = grants.roles
        db.scalar(
            select(IntelligenceSignal.id)
            .where(IntelligenceSignal.id == opp.signal_id)
            .with_for_update(read=True)
        )
        signal = intel.get_signal(db, actor, opp.signal_id)
        check(signal["revision_id"] == str(cmd.signal_revision), "evidence")
        db.execute(
            select(WorkRecord.id)
            .where(WorkRecord.opportunity_id == oid, WorkRecord.kind == "service_contract")
            .with_for_update(read=True)
        ).all()
        available = contracts(db, actor, opp)
        state, valid, _ = evaluate(db, actor, opp, data, signal, available, now, grants)
        if cmd.action == "submit":
            submit(actor, opp, data, cmd, now, signal, available, grants)
        elif cmd.action in ("review", "issue", "withdraw"):
            job = getattr(cmd, "department", "manager")
            decide(data, cmd, state, valid, roles, dict(stamp, authority=grants.pin(stamp["actor"], job)))
        else:
            delivery.transition(db, actor, opp, data, cmd, state, grants, stamp, now)
        entry = {**stamp, "action": cmd.action}
        if hasattr(cmd, "department"):
            entry.update(department=cmd.department, decision=cmd.decision)
        if hasattr(cmd, "note"):
            entry["note"] = cmd.note
        if hasattr(cmd, "field"):
            entry["field"] = cmd.field
        data["events"] = (data.get("events", []) + [entry])[-24:]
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
