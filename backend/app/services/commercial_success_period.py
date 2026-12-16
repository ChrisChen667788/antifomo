"""Contract-bounded handoff snapshots. An observation day is a single headcount cohort."""

from datetime import date, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field, model_validator

from app.models.commercial_identity import CommercialCredential
from app.schemas.commercial_workspace import StrictModel
from app.services import (
    commercial_business as business,
    commercial_work_record as records,
)
from app.services import (
    commercial_r12_success as plans,
    commercial_r11_delivery as delivery,
)
from app.services import (
    commercial_r7_service as service,
    commercial_service_shift as shifts,
)
from app.services.commercial_identity import Principal
from app.services.commercial_runtime import digest
from app.services.commercial_service_clocks import ZONE

KIND = "r15_success_period"


class Usage(StrictModel):
    observed_on: date
    active: int = Field(ge=0, strict=True)
    eligible: int = Field(gt=0, strict=True)
    evidence: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def valid(self):
        if self.active > self.eligible:
            raise ValueError("活跃人数不能超过可用人数")
        return self


class Publish(StrictModel):
    expected_revision: int = Field(ge=0)
    plan_revision: int = Field(ge=1)
    basis: str = Field(pattern=r"^[a-f0-9]{64}$")
    idempotency_key: str = Field(min_length=1, max_length=120)
    period_start: date
    period_end: date
    sales_id: UUID
    next_check: date
    note: str = Field(min_length=1, max_length=1000)
    adjustments: list[Usage] = Field(default_factory=list, max_length=366)


def require(ok, msg, code=409):
    if not ok:
        raise HTTPException(code, msg)


def in_period(day, start, end):
    return bool(day) and start <= date.fromisoformat(day) < end


def scope(db, actor, opp, rid):
    rec, version = records.lookup(db, actor, opp.space_id, plans.KIND, rid, opp.id)
    current, ticket = plans.permitted(db, actor, opp, version.data)
    contract = ticket["data"].get("contract")
    require(
        contract
        and (current["data"].get("contract") or {}).get("id") == contract["id"],
        "需从已关联正式合同的工单建计划",
    )
    shifts.terms(db, actor, opp, contract, latest=False)
    return rec.revision, version.data, current


def authorized(db, actor, opp, data):
    require(data["account_id"] == str(opp.account_id), "客户身份已更新", 403)
    _, _, origin = scope(db, actor, opp, UUID(data["plan_id"]))
    require(
        origin["data"]["contract"]["id"] == data["contract_id"], "合同范围已更新", 403
    )
    shifts.terms(
        db,
        actor,
        opp,
        {"id": data["contract_id"], "revision": data["contract_revision"]},
        latest=False,
    )
    for item in data["tickets"]:
        current, prior = plans.team.ticket_at(
            db, actor, opp, item["id"], item["revision"]
        )
        require(
            all(
                (r["data"].get("contract") or {}).get("id") == data["contract_id"]
                for r in (current, prior)
            ),
            "工单合同范围已更新",
            403,
        )
    for outcome in data["outcomes"]:
        _, old = records.lookup(
            db,
            actor,
            opp.space_id,
            delivery.KIND,
            UUID(outcome["id"]),
            opp.id,
            outcome["revision"],
        )
        delivery.permitted(db, actor, opp, old.data)


def archive_item(db, actor, sid, row, item):
    opp = business._opportunity(db, actor, row.opportunity_id)
    require(sid == opp.space_id, "不在当前空间", 403)
    authorized(db, actor, opp, item["data"])
    return item


def counts(entries, start, end):
    """Observations are people per day, never summed across days or units."""
    seen = {}
    diagnostics = {
        "received": 0,
        "duplicate": 0,
        "outside_period": 0,
        "undated": 0,
        "invalid": 0,
    }
    for point in entries:
        diagnostics["received"] += 1
        day = point.get("observed_on")
        if not day:
            diagnostics["undated"] += 1
        elif not in_period(day, start, end):
            diagnostics["outside_period"] += 1
        elif (
            point.get("unit", "people") != "people"
            or not point.get("eligible")
            or point.get("active") is None
            or not 0 <= point["active"] <= point["eligible"]
        ):
            diagnostics["invalid"] += 1
        elif day in seen:
            require(seen[day] == point, "同一日有冲突版本，请先校正")
            diagnostics["duplicate"] += 1
        else:
            seen[day] = point
    return seen, diagnostics


def summarize(db, actor, opp, rid, start, end, prior, updates=()):
    today = plans.business_date()
    require(
        start < end <= today + timedelta(days=1) and (end - start).days <= 366,
        "观察期含起日，不含止日，最长 366 天，不能包含未来日期",
        422,
    )
    revision, data, ticket = scope(db, actor, opp, rid)
    raw = ticket["data"]
    contract = raw["contract"]
    cid = contract["id"]
    if raw.get("term_sequence"):
        applicable = [
            entry
            for entry in raw["term_sequence"]
            if datetime.fromisoformat(entry["effective_at"]).astimezone(ZONE).date()
            < end
        ]
        require(applicable, "观察期内没有已生效条款")
        contract = {"id": cid, "revision": applicable[-1]["revision"]}
    terms = shifts.terms(db, actor, opp, contract, latest=False)
    amendments, extra = counts(updates, start, end)
    require(not extra["outside_period"], "补录日期不在本期", 422)
    saved = prior.get("adjustments", {}) | amendments
    points, diag = counts(data["observations"], start, end)
    points.update(saved)
    diag["received"] += extra["received"]
    diag["duplicate"] += extra["duplicate"]
    usage = []
    for day, p in sorted(points.items()):
        usage.append(
            {
                "source_kind": "daily_usage",
                "event_id": f"{rid}/{day}",
                "observed_on": day,
                "active": p["active"],
                "eligible": p["eligible"],
                "unit": "people",
                "evidence": p["evidence"],
                "corrected": day in saved,
            }
        )
    missing = [
        (start + timedelta(days=i)).isoformat()
        for i in range((end - start).days)
        if (start + timedelta(days=i)).isoformat() not in points
    ]
    tickets = []
    scopes = set()
    for _, row, *_ in plans.tickets.visible(db, actor, opp.space_id, oid=opp.id):
        source = row["data"]
        if (source.get("contract") or {}).get("id") != cid:
            continue
        events = [
            e
            for e in source["events"]
            if e.get("at")
            and datetime.fromisoformat(e["at"]).astimezone(ZONE).date() < end
        ]
        if not events:
            continue
        state = next((e["state"] for e in reversed(events) if e.get("state")), None)
        if not state or state == "closed":
            continue
        tickets.append(
            {
                "id": row["id"],
                "revision": row["revision"],
                "title": source["title"],
                "state": state,
                "owner_id": events[-1].get("owner_id") or source["owner_id"],
            }
        )
    scopes.add(
        (raw["delivery_id"], raw["delivery_revision"], raw["purpose"], raw["item_id"])
    )
    outcomes = []
    for row in records.documents(db, actor, opp.space_id, delivery.KIND, opp.id):
        candidate = row["data"]
        outcome = candidate.get("outcome") or {}
        if not (
            delivery.pin_key(candidate["scope"]) in scopes
            and outcome.get("decision") == "confirm"
            and outcome.get("reviewer")
            and outcome["reviewer"] != outcome.get("author")
            and in_period(outcome.get("observed_on"), start, end)
        ):
            continue
        # Delivery scope may be reused by more than one contract. Require a matching tracked case.
        if not any(
            w["ticket"]["id"] == ticket["id"] for w in candidate.get("watches", [])
        ):
            continue
        try:
            delivery.permitted(db, actor, opp, candidate)
        except HTTPException as exc:
            if exc.status_code in service.HIDDEN:
                continue
            raise
        outcomes.append(
            {
                "id": row["id"],
                "revision": row["revision"],
                **{
                    k: outcome[k]
                    for k in (
                        "metric",
                        "before",
                        "after",
                        "unit",
                        "observed_on",
                        "proof",
                        "finding",
                    )
                },
            }
        )
    commitments = []
    totals = {"met": 0, "gap": 0, "unknown": 0}
    for item in data["commitments"]:
        verified = item.get("evidence") and in_period(
            item.get("checked_on"), start, end
        )
        state = item["finding"] if verified else "unknown"
        totals[state] += 1
        commitments.append(
            {
                "id": item["id"],
                "title": item["title"],
                "finding": state,
                "evidence": item["evidence"] if verified else None,
            }
        )
    latest, first = (usage[-1], usage[0]) if usage else (None, None)
    decline = bool(
        usage
        and latest["active"] * first["eligible"] < first["active"] * latest["eligible"]
    )
    calendar = plans.window(data.get("calendar"), today)
    return {
        "plan_id": str(rid),
        "plan_revision": revision,
        "contract_id": cid,
        "contract_revision": contract["revision"],
        "contract_ref": terms["contract_ref"],
        "account_id": str(opp.account_id),
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "notice_on": calendar["deadline"] if calendar else None,
        "commitments": commitments,
        "totals": totals,
        "usage": usage,
        "usage_diagnostics": diag,
        "adjustments": saved,
        "missing_days": missing,
        "decline": decline,
        "tickets": tickets,
        "outcomes": outcomes,
        "amount": None,
        "internal_choice": (data.get("decision") or {}).get("choice"),
    }


def period_key(opp, cid, start, end):
    return digest(
        [str(opp.id), str(opp.account_id), cid, start.isoformat(), end.isoformat()]
    )


def read(db, actor, oid, rid, start, end, revision):
    opp = business._opportunity(db, actor, oid)
    _, _, ticket = scope(db, actor, opp, rid)
    key = period_key(opp, ticket["data"]["contract"]["id"], start, end)
    rows = records.documents(db, actor, opp.space_id, KIND, opp.id, object_key=key)
    latest = rows[0] if rows else None
    if latest:
        authorized(db, actor, opp, latest["data"])
        require(latest["data"]["plan_id"] == str(rid), "本合同期间已有另一计划发起交接")
    if revision:
        require(latest, "尚未发出此版交接", 404)
        item = records.output(
            *records.lookup(
                db, actor, opp.space_id, KIND, UUID(latest["id"]), oid, revision
            )
        )
        authorized(db, actor, opp, item["data"])
        return item
    preview = summarize(
        db, actor, opp, rid, start, end, latest["data"] if latest else {}
    )
    return {"preview": preview, "basis": digest(preview), "latest": latest}


def publish(db, actor, oid, rid, cmd):
    opp = service.writable(db, actor, oid)
    plans.team.persona(actor, *plans.SERVICE)
    _, _, ticket = scope(db, actor, opp, rid)
    start, end = cmd.period_start, cmd.period_end
    key = period_key(opp, ticket["data"]["contract"]["id"], start, end)

    def save(_id, prior):
        require(
            not prior or prior["plan_id"] == str(rid), "不得覆盖同合同期间的其他计划"
        )
        if prior:
            authorized(db, actor, opp, prior)
        initial = summarize(db, actor, opp, rid, start, end, prior)
        require(
            initial["plan_revision"] == cmd.plan_revision
            and digest(initial) == cmd.basis,
            "计划或工单变化，请重读交接预览",
        )
        require(cmd.next_check >= plans.business_date(), "回访日不能早于今天", 422)
        business._owner(db, actor, opp.space_id, cmd.sales_id)
        person = db.get(CommercialCredential, cmd.sales_id)
        require(person.persona == "sales", "接收人须为销售", 422)
        payload = (
            summarize(
                db,
                actor,
                opp,
                rid,
                start,
                end,
                prior,
                [p.model_dump(mode="json") for p in cmd.adjustments],
            )
            if cmd.adjustments
            else initial
        )
        payload.update(
            sales_id=str(cmd.sales_id),
            owner_id=str(actor.user_id),
            next_check=cmd.next_check.isoformat(),
            note=cmd.note,
        )
        authorized(db, Principal(cmd.sales_id, persona="sales"), opp, payload)
        return payload

    row = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=key,
        expected=cmd.expected_revision,
        command=cmd,
        create_data=save,
    )
    authorized(db, actor, opp, row["data"])
    return row
