"""Internal, isolated contract ledgers under a verified V5 organization and native award.

All amounts are integer minor units. These actions cannot sign contracts or move money.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, Field, ValidationError
from sqlalchemy import select

from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_business as business
from app.services import commercial_promises as promises
from app.services import commercial_v5_org as org
from app.services import commercial_work_record as records
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

KIND = "v5_contract_book"
Name = Annotated[str, Field(min_length=1, max_length=96, pattern=r"^[^\s][^\r\n]*$")]
Note = Annotated[str, Field(min_length=2, max_length=600)]
Money = Annotated[int, Field(strict=True, ge=1, le=10**14)]
Amount = Annotated[int, Field(strict=True, ge=0, le=10**14)]
Currency = Literal["CNY", "SGD", "GBP", "EUR", "USD"]
Hash = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
When = AwareDatetime


def check(ok, code="portfolio_conflict", status=409):
    if not ok:
        raise HTTPException(status, {"code": code})


def at(v):
    return datetime.fromisoformat(v) if isinstance(v, str) else v


def interval(start, end):
    check(at(end) > at(start), "end_before_start", 422)
    return (at(start), at(end))


def union(spans):
    out = []
    for a, b in sorted(spans):
        if b <= a:
            continue
        if not out or out[-1][1] < a:
            out.append((a, b))
        else:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
    return out


def seconds(spans):
    return sum(int((b - a).total_seconds()) for a, b in union(spans))


def independent(entry, who):
    check(entry["by"] != who, "portfolio_independent_review", 403)


def require_name(mapping, key):
    check(key in mapping, "portfolio_missing_item")
    return mapping[key]


def insert(mapping, key, value):
    check(key not in mapping, "portfolio_duplicate")
    mapping[key] = value


def overlap(a, b):
    return at(a["start"]) < at(b["end"]) and at(b["start"]) < at(a["end"])


class Edit(StrictModel):
    expected_revision: int = Field(strict=True, ge=0)
    basis: Hash
    organization: UUID
    action: Name
    contract: Name | None = None
    fields: dict = Field(max_length=30)
    idempotency_key: Name


class Contract(StrictModel):
    lot: Name
    line: Name
    currency: Currency
    amount: Money
    signers: list[Name] = Field(min_length=2, max_length=10)
    end: When
    notice_days: int = Field(strict=True, ge=0, le=730)
    original: Hash


class Schedule(StrictModel):
    amounts: list[Money] = Field(min_length=1, max_length=80)
    tax: Amount
    retained: Amount
    trigger: Note


class Compare(StrictModel):
    document: Hash
    page: int = Field(strict=True, ge=1)
    clause: Name
    field: Literal[
        "amount",
        "schedule",
        "scope",
        "clause",
        "payment",
        "acceptance",
        "customer_tasks",
    ]
    observed: Annotated[str, Field(min_length=1, max_length=600)]


class Sign(StrictModel):
    document: Hash
    signer: Name
    evidence: Name


class Evidence(StrictModel):
    evidence: Name


class Batch(StrictModel):
    batch: Name
    phase: int = Field(strict=True, ge=1)
    owner: Name
    requires: list[Name] = Field(max_length=50)
    customer: Note
    requirement: Note
    due: When


class Confirm(StrictModel):
    batch: Name
    evidence: Name


class Reservation(StrictModel):
    batch: Name
    booking: Name
    member: Name
    skill: Literal["delivery", "sa", "service", "finance", "legal", "manager", "sales"]
    start: When
    end: When
    share: int = Field(strict=True, ge=1, le=100)


class Booking(StrictModel):
    booking: Name
    decision: Literal["confirm", "release"]


class Amendment(StrictModel):
    batch: Name
    due: When
    effective: When
    reason: Note
    reference: Name


class Decide(StrictModel):
    reference: Name
    evidence: Name
    decision: Literal["accept", "reject"]


class Receipt(StrictModel):
    receipt: Name
    currency: Currency
    phase: int = Field(strict=True, ge=1)
    amount: Money
    reverse: Name | None = None


class Reconcile(Receipt):
    bank_reference: Name
    booked: When
    evidence: Hash


class Dispute(StrictModel):
    batch: Name
    reference: Name
    responsibility: Literal["customer", "internal", "unresolved"]
    reason: Note
    due: When


class Renew(StrictModel):
    successor: Name
    amount: Amount
    currency: Currency
    evidence: Name


class Finish(StrictModel):
    evidence: Name


FORMS = {
    "open": ("登记合同与订单行", Contract),
    "schedule": ("分期与保留款", Schedule),
    "compare": ("核对盖章件条款", Compare),
    "signer": ("按顺序登记签约凭据", Sign),
    "verify": ("独立核实回执", Evidence),
    "revoke": ("登记撤回", Evidence),
    "batch": ("建立验收批次", Batch),
    "accept": ("确认批次验收", Confirm),
    "hold": ("暂留资源 30 分钟", Reservation),
    "booking": ("确认或释放预约", Booking),
    "amend": ("提出计划变更", Amendment),
    "dispute": ("登记延期争议", Dispute),
    "decide": ("复核变更或争议", Decide),
    "receipt": ("分期核销或冲正", Receipt),
    "reconcile": ("核对银行流水与到账凭据", Reconcile),
    "close": ("核对结项", Finish),
    "renew": ("核对后续合同", Renew),
}


def balances(c):
    totals = list(c.get("schedule", {}).get("amounts", []))
    for r in c["receipts"].values():
        totals[r["phase"] - 1] -= r["amount"] * (-1 if r["reverse"] else 1)
    return totals


def pending(c):
    return [k for k, v in c["changes"].items() if v.get("decision") is None]


def busy(record, now):
    return (
        not record.get("released")
        and at(record["end"]) > now
        and (record.get("confirmed") or at(record["expires"]) > now)
    )


def reserve_capacity(ctx, current, proposed):
    # A single space lock serializes admission. Only the boolean result leaves this check.
    existing = []
    stmt = (
        select(WorkRecordRevision.data)
        .join(WorkRecord, WorkRecord.id == WorkRecordRevision.record_id)
        .where(
            WorkRecord.space_id == ctx["sid"],
            WorkRecord.kind == KIND,
            WorkRecord.opportunity_id != ctx["oid"],
            WorkRecord.revision == WorkRecordRevision.revision,
        )
    )
    # records.write advances the revision before invoking the callback: its current
    # row is not yet joinable. Include that ledger from the transaction explicitly.
    for blob in (current, *ctx["db"].scalars(stmt)):
        if blob.get("organization") != ctx["org_id"]:
            continue
        for c in blob["contracts"].values():
            if c.get("revoked"):
                continue
            for r in c["bookings"].values():
                if (
                    r["member"] == proposed["member"]
                    and busy(r, ctx["now"])
                    and overlap(proposed, r)
                ):
                    existing.append(r)
    for point in [
        at(proposed["start"]),
        *(at(x["start"]) for x in existing if at(x["start"]) >= at(proposed["start"])),
    ]:
        check(
            proposed["share"]
            + sum(
                r["share"] for r in existing if at(r["start"]) <= point < at(r["end"])
            )
            <= 100,
            "portfolio_resource_full",
        )


def contract(ctx, data, key, action, f):
    now, who = ctx["now"], ctx["who"]
    contracts = data["contracts"]
    p = ctx["award"]
    if action == "open":
        check(key and p and f["currency"] == p["currency"] and at(f["end"]) > now)
        check(len(set(f["signers"])) == len(f["signers"]))
        check(
            sum(
                c["amount"]
                for c in contracts.values()
                if c["award"] == ctx["award_key"]
            )
            + f["amount"]
            <= int(Decimal(p["amount"]) * 100),
            "portfolio_ceiling",
        )
        insert(
            contracts,
            key,
            {
                **f,
                "by": who,
                "award": ctx["award_key"],
                "comparisons": {},
                "signatures": [],
                "batches": {},
                "bookings": {},
                "changes": {},
                "receipts": {},
                "sites": {},
                "tickets": {},
                "windows": {},
                "incidents": {},
                "trials": {},
            },
        )
        return
    c = require_name(contracts, key)
    if action == "revoke":
        c["revoked"] = {**f, "by": who}
        return
    check(
        not c.get("revoked") and p and c["award"] == ctx["award_key"],
        "portfolio_award_stale",
    )
    check(not c.get("closed") or action == "renew", "portfolio_closed")
    if action == "schedule":
        check(
            not c.get("verified")
            and sum(f["amounts"]) == c["amount"]
            and f["tax"] + f["retained"] <= c["amount"],
            "portfolio_schedule_total",
        )
        c["comparisons"].pop("schedule", None)
        c["schedule"] = {
            **f,
            "by": who,
            "principal": c["amount"] - f["tax"] - f["retained"],
        }
        return
    if action == "compare":
        check(not c.get("verified") and f["document"] == c["original"])
        target = f["field"]
        if target == "schedule":
            check(c.get("schedule"), "portfolio_schedule_total")
        expected = str(c["amount"]) if target == "amount" else p[target]
        c["comparisons"][target] = {
            **f,
            "by": who,
            "matches": f["observed"] == expected,
            "expected": expected,
            **(
                {"plan_revision": digest(c["schedule"])} if target == "schedule" else {}
            ),
        }
        return
    if action == "signer":
        check(f["document"] == c["original"] and not c.get("verified"))
        check(
            len(c["signatures"]) < len(c["signers"])
            and f["signer"] == c["signers"][len(c["signatures"])],
            "portfolio_signing_order",
        )
        check(all(r["evidence"] != f["evidence"] for r in c["signatures"]))
        c["signatures"].append({**f, "by": who})
        return
    if action == "verify":
        check(
            c.get("schedule")
            and len(c["signatures"]) == len(c["signers"])
            and not c.get("verified")
        )
        checks = c["comparisons"]
        check(
            {"amount", "schedule", "clause", "scope"} <= set(checks)
            and checks["schedule"].get("plan_revision") == digest(c["schedule"])
            and all(x["matches"] for x in checks.values()),
            "portfolio_original_unchecked",
        )
        for original in [c, c["schedule"], *c["signatures"], *checks.values()]:
            independent(original, who)
        c["verified"] = {**f, "by": who, "at": now.isoformat()}
        return
    check(c.get("verified"), "portfolio_original_unchecked")
    if action == "batch":
        check(
            f["phase"] <= len(balances(c))
            and all(x in c["batches"] for x in f["requires"])
        )
        check(f["owner"] in ctx["members"] and now < at(f["due"]) <= at(c["end"]))
        insert(c["batches"], f["batch"], {**f, "by": who, "original_due": f["due"]})
    elif action == "accept":
        batch = require_name(c["batches"], f["batch"])
        check(
            not batch.get("accepted")
            and all(c["batches"][x].get("accepted") for x in batch["requires"])
        )
        check(not any(c["changes"][k]["batch"] == f["batch"] for k in pending(c)))
        check(ctx["member"] == batch["owner"] or supervisor(ctx), "portfolio_role", 403)
        independent(batch, who)
        batch["accepted"] = {**f, "by": who, "at": now.isoformat()}
    elif action == "hold":
        batch = require_name(c["batches"], f["batch"])
        member = f["member"]
        check(
            member in ctx["members"]
            and f["skill"] in ctx["roles"].get(member, [])
            and not batch.get("accepted"),
            "portfolio_skill_required",
        )
        start, end = interval(f["start"], f["end"])
        check(start >= now and end <= at(batch["due"]))
        reserve_capacity(ctx, data, f)
        insert(
            c["bookings"],
            f["booking"],
            {**f, "expires": (now + timedelta(minutes=30)).isoformat(), "by": who},
        )
    elif action == "booking":
        b = require_name(c["bookings"], f["booking"])
        check(not b.get("released"))
        if f["decision"] == "confirm":
            check(
                not c["batches"][b["batch"]].get("accepted")
                and at(b["end"]) <= at(c["batches"][b["batch"]]["due"])
                and at(b["end"]) > now
            )
            check(
                at(b["expires"]) > now
                and not b.get("confirmed")
                and b["skill"] in ctx["roles"].get(b["member"], [])
            )
            b["confirmed"] = who
        else:
            b["released"] = who
    elif action in ("amend", "dispute"):
        b = require_name(c["batches"], f["batch"])
        check(not b.get("accepted") and now < at(f["due"]) <= at(c["end"]))
        if action == "amend":
            check(
                now <= at(f["effective"]) <= at(f["due"])
                and at(b["due"]) >= at(f["effective"])
            )
        insert(
            c["changes"],
            f["reference"],
            {**f, "previous": b["due"], "by": who, "kind": action},
        )
    elif action == "decide":
        a = require_name(c["changes"], f["reference"])
        independent(a, who)
        check(not a.get("decision"))
        b = c["batches"][a["batch"]]
        if f["decision"] == "accept":
            check(
                a["previous"] == b["due"]
                and not b.get("accepted")
                and a.get("responsibility") != "unresolved"
            )
            check(
                not a.get("effective") or at(a["effective"]) <= now,
                "portfolio_not_effective",
            )
            check(
                not any(
                    r["batch"] == a["batch"]
                    and busy(r, now)
                    and at(r["end"]) > at(a["due"])
                    for r in c["bookings"].values()
                ),
                "portfolio_booking_pending",
            )
            b["due"] = a["due"]
        a.update(**f, reviewer=who)
    elif action == "receipt":
        check(c["currency"] == f["currency"] and f["phase"] <= len(balances(c)))
        if f["reverse"]:
            origin = require_name(c["receipts"], f["reverse"])
            check(not origin["reverse"] and origin["phase"] == f["phase"])
            check(
                f["amount"]
                + sum(
                    x["amount"]
                    for x in c["receipts"].values()
                    if x["reverse"] == f["reverse"]
                )
                <= origin["amount"]
            )
        else:
            check(f["amount"] <= balances(c)[f["phase"] - 1], "portfolio_overpayment")
        check(not any(f["receipt"] in x["receipts"] for x in contracts.values()))
        insert(c["receipts"], f["receipt"], {**f, "by": who})
        check(
            allocated(contracts, key) <= c["amount"] - sum(balances(c)),
            "portfolio_renewal_allocated",
        )
    elif action == "reconcile":
        receipt = require_name(c["receipts"], f["receipt"])
        independent(receipt, who)
        check(
            all(receipt.get(k) == f[k] for k in Receipt.model_fields)
            and at(f["booked"]) <= now,
            "portfolio_statement_mismatch",
        )
        check(
            not receipt.get("bank")
            and all(
                row.get("bank", {}).get("bank_reference") != f["bank_reference"]
                for other in contracts.values()
                for row in other["receipts"].values()
            ),
            "portfolio_statement_duplicate",
        )
        if f["reverse"]:
            original = c["receipts"][f["reverse"]].get("bank")
            check(
                original and at(original["booked"]) <= at(f["booked"]),
                "portfolio_statement_original",
            )
        receipt["bank"] = {
            **{k: f[k] for k in ("bank_reference", "booked", "evidence")},
            "reviewer": who,
            "at": now.isoformat(),
        }
    elif action == "close":
        # Legacy ledgers can still close internally. Once verification starts,
        # a partially checked statement must not pass the close check.
        if any(r.get("bank") for r in c["receipts"].values()):
            check(
                all(r.get("bank") for r in c["receipts"].values()),
                "portfolio_statement_pending",
            )
        check(
            c["batches"]
            and all(r.get("accepted") for r in c["batches"].values())
            and not pending(c)
            and not any(balances(c))
        )
        check(
            all(
                t.get("closed") and t.get("impact") and not t.get("offer")
                for t in c["tickets"].values()
            ),
            "portfolio_service_pending",
        )
        check(
            not any(busy(r, now) for r in c["bookings"].values()),
            "portfolio_booking_pending",
        )
        c["closed"] = {**f, "by": who, "at": now.isoformat()}
    elif action == "renew":
        successor = require_name(contracts, f["successor"])
        check(
            c.get("closed")
            and not c.get("renewal")
            and successor is not c
            and successor.get("verified")
            and not successor.get("revoked"),
            "portfolio_renewal_scope",
        )
        check(
            successor["award"] == ctx["award_key"]
            and at(successor["end"]) > at(c["end"]),
            "portfolio_renewal_scope",
        )
        seen = {key}
        cursor = f["successor"]
        while cursor:
            check(cursor not in seen, "portfolio_renewal_cycle")
            seen.add(cursor)
            cursor = require_name(contracts, cursor).get("renewal", {}).get("successor")
        check(
            successor["currency"] == c["currency"] == f["currency"]
            and f["amount"] + allocated(contracts, f["successor"])
            <= successor["amount"] - sum(balances(successor)),
            "portfolio_renewal_allocated",
        )
        same_line = c["line"] == successor["line"]
        retained = min(c["amount"], f["amount"]) if same_line else 0
        c["renewal"] = {
            **f,
            "retained": retained,
            "reduction": c["amount"] - retained,
            "expansion": f["amount"] - retained if same_line else 0,
            "new_product": 0 if same_line else f["amount"],
            "by": who,
        }
    else:
        from app.services.commercial_portfolio_site import handle

        handle(ctx, c, action, f)


def allocated(contracts, key):
    return sum(
        c["renewal"]["amount"]
        for c in contracts.values()
        if not c.get("revoked") and c.get("renewal", {}).get("successor") == key
    )


def supervisor(ctx):
    return ctx["profile"] == "manager" or "manager" in ctx["roles"].get(
        ctx["member"], ()
    )


POLICY = {
    "open": {"sales", "legal"},
    "schedule": {"finance"},
    "compare": {"legal"},
    "signer": {"legal"},
    "verify": {"legal"},
    "revoke": {"legal"},
    "receipt": {"finance"},
    "reconcile": {"finance"},
    "cost": {"finance"},
    "renew": {"sales", "finance"},
    "close": {"delivery"},
    "amend": {"delivery", "sales"},
    "dispute": {"delivery", "sales"},
    "batch": {"delivery", "sa"},
    "decide": {"delivery", "sa", "legal"},
    "accept": {"delivery", "sa"},
    "hold": {"delivery", "sa", "service"},
    "booking": {"delivery", "sa", "service"},
    "site": {"delivery", "service"},
    "ticket": {"service", "delivery", "sa"},
    "window": {"service", "delivery"},
    "handoff": {"service", "sa", "delivery"},
    "receive": {"service", "sa", "delivery"},
    "coverage": {"service", "sa", "delivery"},
    "wait": {"service", "sa", "delivery"},
    "pause": {"service", "delivery"},
    "partner": {"service", "sa", "delivery"},
    "feedback": {"service", "delivery"},
    "incident": {"service", "delivery"},
    "trial": {"service", "delivery", "sa"},
    "resolve": {"service", "delivery"},
    "impact": {"service", "delivery", "legal", "sa"},
}


def allowed(ctx, action):
    return (
        supervisor(ctx)
        or action not in POLICY
        or not POLICY[action].isdisjoint(ctx["roles"].get(ctx["member"], ()))
    )


def partner_batches(o, people, now, oid, reference):
    result = {}
    for key, batch in o.get("deliveries", {}).items():
        if batch["project"] != str(oid) or batch.get("needs_handoff"):
            continue
        inv = o["invitations"].get(batch["invite"])
        group = o["groups"].get(batch["invite"])
        if (
            not inv
            or inv["reference"] != reference
            or not org.verify_access(o, inv, now, people)
        ):
            continue
        if (
            not group
            or group["version"] != batch["group"]
            or at(group["through"]) <= now
        ):
            continue
        if o["awards"].get(inv["key"], {}).get("invite") != batch["invite"]:
            continue
        result[key] = {
            "label": inv["lot"] + " · " + batch["batch"],
            "lot": inv["lot"],
            "reported": batch.get("reported"),
        }
    return result


def scope(db, actor, oid, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    sid = opp.space_id
    if cmd:
        require_open_space(db, sid)
    authority = org.state(db, actor, sid)
    managed = authority["data"].get("organizations", {})
    organization = next(
        (i for i, o in managed.items() if str(oid) in o["projects"]), None
    )
    check(
        organization and (not cmd or str(cmd.organization) == organization),
        "portfolio_not_linked",
        403,
    )
    o = managed[organization]
    people = org.people.directory(db, actor, sid)
    user = org.member(o, people, actor)
    now = datetime.now(UTC)
    check(
        user
        and not o["paused"]
        and not org.stale(o, user, now)
        and user["role"] in ("reviewer", "manager"),
        "portfolio_role",
        403,
    )
    natural = org.identity(o, user, people)
    check(natural, "portfolio_identity", 403)
    original, _ = org.project(db, actor, sid, str(oid))
    check(original == o["projects"][str(oid)], "portfolio_project_changed", 403)
    existing = promises.read(db, actor, oid)
    award = existing["proposal"] if existing["usable"] else None
    stamp = digest([str(oid), existing["release"], award]) if award else None
    members = {
        mid: m["display"]
        for mid, m in o["members"].items()
        if m["role"] in ("reviewer", "manager")
        and not org.stale(o, m, now)
        and org.identity(o, m, people)
    }
    roles = promises.Authority(db, actor, opp).jobs
    return {
        "db": db,
        "actor": actor,
        "oid": oid,
        "sid": sid,
        "org_id": organization,
        "who": digest([organization, natural]),
        "members": members,
        "roles": {
            i: sorted(roles.get(o["members"][i]["account"], [])) for i in members
        },
        "now": now,
        "member": user["id"],
        "partners": partner_batches(o, people, now, oid, original),
        "award": award,
        "award_key": stamp,
        "profile": user["role"],
        "basis": digest(
            [
                original,
                organization,
                o["authority"],
                user["id"],
                user["epoch"],
                stamp,
                sorted(roles.get(user["account"], ())),
            ]
        ),
    }


def actions():
    from app.services import commercial_portfolio_metrics as metrics
    from app.services import commercial_portfolio_site as site

    return {**FORMS, **site.FORMS, **metrics.FORMS}


def project(ctx, revision, data):
    from app.services import commercial_portfolio_metrics as metrics
    from app.services import commercial_portfolio_site as site

    now = ctx["now"]
    contracts = {}
    for key, c in data.get("contracts", {}).items():
        stale = bool(c.get("revoked") or c["award"] != ctx["award_key"])
        window = at(c["end"]) - timedelta(days=c["notice_days"])
        visible = dict(c)
        if not allowed(ctx, "verify"):
            for k in ("original", "revoked", "award"):
                visible.pop(k, None)
            visible["signatures"] = [{} for _ in c["signatures"]]
            visible["signers"] = ["—"] * len(c["signers"])
            visible["comparisons"] = {}
            if c.get("verified"):
                visible["verified"] = {"internal": True}
        if not allowed(ctx, "receipt"):
            visible.pop("schedule", None)
            visible["receipts"] = {}
        if c.get("renewal"):
            successor = data["contracts"].get(c["renewal"]["successor"])
            visible["renewal"] = {
                **c["renewal"],
                "current": bool(
                    not stale
                    and successor
                    and not successor.get("revoked")
                    and successor["award"] == ctx["award_key"]
                ),
            }
        contracts[key] = {
            **visible,
            "stale": stale,
            "balances": balances(c) if allowed(ctx, "receipt") else [],
            "pending": pending(c),
            "notice": window.isoformat(),
            "days": (window - now).days,
            "service": site.summary(c, now),
        }

    def description(model):
        return model.model_json_schema()["properties"]

    return {
        "organization": ctx["org_id"],
        "basis": ctx["basis"],
        "revision": revision,
        "members": ctx["members"],
        "now": now.isoformat(),
        "currency": (ctx["award"] or {}).get("currency"),
        "ceiling": (ctx["award"] or {}).get("amount"),
        "partner_batches": {k: v["label"] for k, v in ctx["partners"].items()},
        "contracts": contracts,
        "metrics": metrics.report(data, ctx["now"], ctx["award_key"]),
        "actions": {
            k: {
                "label": title,
                "fields": description(model),
                "area": "contracts"
                if k in FORMS
                else "service"
                if k in site.FORMS
                else "metrics",
            }
            for k, (title, model) in actions().items()
            if allowed(ctx, k)
        },
        "external_action_authorized": False,
    }


def run(db, actor, oid, cmd=None):
    from app.services import commercial_portfolio_metrics as metrics

    ctx = scope(db, actor, oid, cmd)
    key = digest([ctx["org_id"], str(oid)])
    if not cmd:
        rows = records.documents(db, actor, ctx["sid"], KIND, oid, object_key=key)
        return (
            project(ctx, rows[0]["revision"], rows[0]["data"])
            if rows
            else project(ctx, 0, {})
        )
    forms = actions()
    check(cmd.action in forms, "portfolio_action", 422)
    check(allowed(ctx, cmd.action), "portfolio_role", 403)
    try:
        fields = forms[cmd.action][1].model_validate(cmd.fields).model_dump(mode="json")
    except ValidationError as e:
        raise HTTPException(
            422,
            {
                "code": "portfolio_fields",
                "fields": [str(err["loc"][0]) for err in e.errors() if err["loc"]],
            },
        ) from None

    def mutate(_, old):
        check(cmd.basis == ctx["basis"], "portfolio_scope_changed")
        data = deepcopy(old) or {"contracts": {}, "organization": ctx["org_id"]}
        if cmd.action in metrics.FORMS:
            metrics.handle(ctx, data, cmd.action, fields)
        else:
            check(cmd.contract, "portfolio_contract_required", 422)
            contract(ctx, data, cmd.contract, cmd.action, fields)
        data["last"] = {
            "action": cmd.action,
            "member": ctx["member"],
            "at": ctx["now"].isoformat(),
        }
        check(len(str(data)) < 800000, "portfolio_capacity")
        return data

    records.write(
        db,
        actor,
        space_id=ctx["sid"],
        opportunity_id=oid,
        kind=KIND,
        object_key=key,
        role="reviewer",
        command=cmd,
        expected=cmd.expected_revision,
        create_data=mutate,
    )
    return run(db, actor, oid)
