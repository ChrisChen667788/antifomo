"""Current-authority project review for kickoff, retest and service renewal.

No records, decisions or assignments are written. All user-entered planning data
is local to this request. A user must read the current scope before simulating.
"""

from uuid import UUID

from fastapi import HTTPException
from pydantic import Field

from app.schemas.commercial_business import EvidenceRef
from app.services import commercial_business as business
from app.services import commercial_delivery as delivery
from app.services import commercial_delivery_delta as delta
from app.services import commercial_people as people
from app.services import commercial_service_queue as queue
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest
from app.services.commercial_wave_delivery_plan import Input, Schedule, network
from app.services.commercial_wave_delivery_support import (
    Complaint,
    export_preview,
    summarize,
)


class Options(Input):
    snapshot: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    acceptor: str | None = Field(default=None, max_length=36)
    checked: list[str] = Field(default_factory=list, max_length=200)
    schedule: Schedule | None = None
    complaints: list[Complaint] = Field(default_factory=list, max_length=200)
    share: list[str] = Field(default_factory=list, max_length=200)
    confirm: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


def current_evidence(db, actor, opp, ref):
    try:
        business.validate_ref(db, actor, opp.space_id, EvidenceRef.model_validate(ref))
    except HTTPException as exc:
        if exc.status_code in (403, 404, 409, 410, 422):
            return False
        raise
    return True


def card(db, actor, opp, item, record, latest):
    """A hidden newest test must never make an earlier pass actionable again."""
    revision = item["revision"]
    step = delta.outstanding(item, record)
    visible = [t for t in record["tests"] if t["item_revision"] == revision]
    candidate = visible[-1] if visible and visible[-1]["id"] == latest else None
    condition = digest(
        [item["acceptance_criteria"], item.get("measurement"), item["source"]]
    )
    version = digest([str(opp.space_id), str(opp.id), item["id"], revision, condition])
    info = None
    if candidate and current_evidence(db, actor, opp, candidate["evidence"]):
        info = {
            "environment": candidate["environment"],
            "result": candidate["outcome"],
            "at": candidate["at"],
            "version": digest([version, candidate]),
        }
    if not info and step != "scope":
        step = "measure"
    return {
        "criteria": item["acceptance_criteria"],
        "basis": version,
        "test": info,
        "next": step,
        "retest": step == "measure",
    }


def changes(data):
    rows = []
    for row in data["changes"]:
        if row["status"] not in ("pending", "approved"):
            continue
        days = row.get("effort_days")
        rows.append(
            {
                "item": row["item_id"],
                "field": row["field"],
                "status": row["status"],
                "effort_days": days if days and days > 0 else None,
                "delay_days": row.get("delay_days"),
                "next": "confirm" if row["status"] == "approved" else "review",
            }
        )
    return rows


def scope(db, actor, opp, users):
    """Use exactly the native visible items. Do not count or identify redacted items."""
    handoffs = records.documents(db, actor, opp.space_id, delivery.KIND, opp.id)
    reader = delivery.frozen_basis_reader(db, actor, opp)
    tasks, extras, pins = [], [], []
    for record in handoffs:
        raw = record["data"]
        view = delivery.readable(db, actor, opp, raw, read_basis=reader)
        owner = view["delivery_owner_id"]
        if not view["items"]:
            continue
        pins.append([record["id"], record["revision"]])
        extras.extend(changes(view))
        for item in view["items"]:
            key = item["id"]
            last = next(
                (
                    t["id"]
                    for t in reversed(raw["acceptance"][key]["tests"])
                    if t["item_revision"] == item["revision"]
                ),
                None,
            )
            tasks.append(
                {
                    "id": key,
                    "title": item["title"],
                    "revision": item["revision"],
                    "project": record["id"],
                    "lead": owner if owner in users else None,
                    "owner": item["owner_id"] if item["owner_id"] in users else None,
                    "prerequisites": item.get("prerequisites", "").strip(),
                    "status": item["status"],
                    **card(db, actor, opp, item, view["acceptance"][key], last),
                }
            )
    return tasks, extras, pins


def kickoff(items, extra, opt):
    all_keys = {x["id"] for x in items}
    if len(all_keys) != len(items) or len(opt.checked) != len(set(opt.checked)):
        raise ValueError("ambiguous_items")
    if not set(opt.checked) <= {x["id"] for x in items if x["prerequisites"]}:
        raise HTTPException(409)
    schedule = network(opt.schedule, all_keys)
    blocks = []
    if not items:
        blocks.append("scope")
    if not opt.acceptor:
        blocks.append("acceptor")
    if any(opt.acceptor and opt.acceptor == x["lead"] for x in items):
        blocks.append("independent")
    if any(not x["lead"] or not x["owner"] for x in items):
        blocks.append("owner")
    if any(x["status"] not in {"accepted", "signed"} for x in items):
        blocks.append("receive")
    if any(not x["prerequisites"] or x["id"] not in opt.checked for x in items):
        blocks.append("prerequisites")
    if extra:
        blocks.append("change")
    if schedule and schedule["blocked"]:
        blocks.append("schedule")
    return {"blocked_by": blocks, "network": schedule, "automatic_acceptance": False}


def read_state(db, actor, opp):
    users = people.directory(db, actor, opp.space_id)
    admin = people.admin(db, actor, opp.space_id)
    tasks, extra, pins = scope(db, actor, opp, users)
    result = queue.page(db, actor, opp.space_id, oid=opp.id, limit=200)
    if result["next_cursor"] or len(tasks) > 200:
        raise HTTPException(409)
    tickets = result["items"]
    signature = digest(
        [
            "af.review.delivery.1",
            str(opp.space_id),
            str(opp.id),
            opp.revision,
            str(actor.user_id),
            admin,
            sorted((uid, m["pin"]) for uid, m in users.items()),
            pins,
            [
                (t["id"], t["basis"], t["next"], (t["test"] or {}).get("version"))
                for t in tasks
            ],
            [
                [
                    r["id"],
                    r["revision"],
                    r["baseline"]["digest"],
                    r["clocks"]["pending_review"],
                    r["clocks"]["overdue"],
                    r.get("next_visit_status"),
                    r["clocks"]["events_digest"],
                    r["clocks"]["terms_digest"],
                    [x["id"] for x in r["data"]["reviews"]],
                ]
                for r in tickets
            ],
        ]
    )
    return users, admin, tasks, extra, tickets, signature


def review(db, actor, oid, payload):
    opp = business._opportunity(db, actor, oid, "reviewer")
    opt = Options.model_validate(payload)
    if not opt.snapshot and opt.model_fields_set:
        raise HTTPException(409)
    users, admin, tasks, extra, tickets, signature = read_state(db, actor, opp)
    if opt.snapshot and signature != opt.snapshot:
        raise HTTPException(409)
    if opt.acceptor is not None:
        if opt.acceptor not in users:
            raise HTTPException(409)
        business._owner(db, actor, opp.space_id, UUID(opt.acceptor))
    service = summarize(tickets, opt.complaints, set(users), admin)
    customer = export_preview(service, opt.share, opt.confirm, signature, admin)
    checks = kickoff(tasks, extra, opt)
    if opt.confirm:
        # Check changes to verification, ACLs and sources over the export window.
        db.expire_all()
        again = business._opportunity(db, actor, oid, "owner")
        if read_state(db, actor, again)[-1] != signature:
            raise HTTPException(409)
    require_role(db, opp.space_id, actor, "owner" if customer else "reviewer")
    return {
        "snapshot": signature,
        "items": tasks,
        "exceptions": extra,
        "kickoff": checks,
        "cases": service,
        "customer": customer,
        "can_export": admin,
        "read_only": True,
        "renewal_blockers": sum(bool(row["reasons"]) for row in service),
    }
