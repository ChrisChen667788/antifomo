"""Current-authority read model for one service ticket. No fuzzy joins or writes."""

from uuid import UUID

from fastapi import HTTPException

from app.services import (
    commercial_business as business,
    commercial_demand_check as checks,
    commercial_demand_events as events,
    commercial_r11_delivery as lots,
    commercial_renewal_results as renewals,
    commercial_service_cases as tickets,
    commercial_service_shift as shifts,
    commercial_work_record as records,
)
from app.services.commercial_delivery import frozen_delivery

HIDDEN = (403, 404, 409, 410, 422)


def timeline(data):
    """Preserve unsuccessful attempts and sealed batches across protocol changes."""
    seen = set()
    rows = []
    for batch in [*(p["contents"] for p in data.get("packets", [])), data]:
        fixes = {
            f.get("run_id"): f for f in batch.get("corrections", []) if f.get("run_id")
        }
        authors = set()
        previous = None
        for run in batch.get("samples", []):
            key = run.get("run_id")
            if not key:
                continue
            fix = fixes.get(key, {})
            independent = bool(
                run.get("kind") == "verify_sample"
                and run.get("meets")
                and previous
                and previous["meets"]
                and run.get("parent_run") == previous["run_id"]
                and previous.get("conditions_digest") == run.get("conditions_digest")
                and previous.get("basis_digest") == run.get("basis_digest")
                and run.get("author")
                and run["author"] not in authors
            )
            authors.update((run.get("author"), fix.get("author")))
            previous = run
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    **{
                        k: run.get(k)
                        for k in (
                            "run_id",
                            "trace_id",
                            "parent_run",
                            "kind",
                            "at",
                            "tested",
                            "passed",
                            "meets",
                            "conditions_digest",
                            "author",
                        )
                    },
                    "independent_pass": independent,
                    "repair_owner": fix.get("author"),
                    "repair": fix.get("fix"),
                }
            )
    return rows


def sources(db, actor, opp, ticket):
    d = ticket["data"]
    pin = (d["delivery_id"], d["delivery_revision"], d["purpose"], d["item_id"])
    frozen = frozen_delivery(db, actor, opp.id, UUID(pin[0]), pin[1], pin[2])
    if not frozen or frozen["content_digest"] != ticket["baseline"]["digest"]:
        raise HTTPException(409, "交付范围已变化，请重新核对")
    item = next(i for i in frozen["items"] if i["id"] == pin[3])
    src = item["source"]
    signing = (
        {
            k: src[k]
            for k in (
                "bid_id",
                "bid_revision",
                "book_revision",
                "section_id",
                "criterion_id",
                "receipt_id",
            )
        }
        if src.get("receipt_id")
        else None
    )
    batches = []
    for row in records.documents(db, actor, opp.space_id, lots.KIND, opp.id):
        data = row["data"]
        if (
            lots.pin_key(data["scope"]) != pin
            or data["scope_digest"] != frozen["content_digest"]
        ):
            continue
        try:
            lots.permitted(db, actor, opp, data)
        except HTTPException as exc:
            if exc.status_code in HIDDEN:
                continue
            raise
        batches.append(
            dict(
                id=row["id"],
                revision=row["revision"],
                title=data["title"],
                state=data["state"],
                runs=timeline(data),
                verifier_id=data.get("verifier_id"),
            )
        )
    return dict(
        signing=signing,
        current=frozen["current"],
        batches=batches,
        changes=sum(c["item_id"] == pin[3] for c in frozen["changes"]),
        direct_tests=len(frozen["acceptance"].get(pin[3], {}).get("tests", [])),
    )


def feedback(db, actor, opp, ticket, batches):
    allowed = {(lots.KIND, b["id"]) for b in batches} | {(tickets.KIND, ticket["id"])}
    rows = []
    for r in records.documents(db, actor, opp.space_id, "project_citation", opp.id):
        data = r["data"]
        if (data.get("source_kind"), data.get("event_id")) not in allowed or data.get(
            "reporter_id"
        ) != str(actor.user_id):
            continue
        try:
            events.visible(db, actor, opp, data)
        except HTTPException as exc:
            if exc.status_code in HIDDEN:
                continue
            raise
        rows.append(dict(r))
    checks.callbacks(db, actor, opp, rows)
    return [
        dict(id=r["id"], issue=r["data"]["issue_key"], callback=r.get("callback"))
        for r in rows
    ]


def contracts(db, actor, opp, ticket):
    data = ticket["data"]
    pin = data.get("contract")
    blocked = {"applies": False, "charged_minutes": None, "periods": []}
    if not pin:
        return blocked
    try:
        terms = shifts.terms(db, actor, opp, pin, latest=False)
    except HTTPException as exc:
        if exc.status_code in HIDDEN:
            return blocked
        raise
    if terms["contract_ref"] != data.get("contract_ref"):
        return blocked
    # A contract can include several sites. Restrict even a matching period to the source ticket.
    plans = {
        r["id"]
        for r in records.documents(
            db, actor, opp.space_id, renewals.period.plans.KIND, opp.id
        )
        if r["data"]["ticket"]["id"] == ticket["id"]
    }
    periods = []
    if plans:
        for h in renewals.board(db, actor, opp.id)["items"]:
            p = h["period"]
            if p["contract_id"] != pin["id"] or p["plan_id"] not in plans:
                continue
            periods.append(
                {
                    **{
                        k: p.get(k)
                        for k in (
                            "contract_revision",
                            "period_start",
                            "period_end",
                            "notice_on",
                            "totals",
                        )
                    },
                    "issues": [
                        x["title"] for x in p["commitments"] if x["finding"] != "met"
                    ],
                    "status": h["status"],
                    "choice": h["result"].get("choice") or "pending",
                    "read_back": bool(h["receipt"]),
                }
            )
    clock = ticket["clocks"]
    return dict(
        applies=True,
        charged_minutes=None if clock["pending_review"] else clock["charged_minutes"],
        periods=sorted(periods, key=lambda p: p["period_end"], reverse=True),
    )


def read(db, actor, oid, cid, expected):
    opp = business._opportunity(db, actor, oid, "reviewer")
    ticket = tickets.get(db, actor, oid, cid)
    if ticket["revision"] != expected:
        raise HTTPException(409, "工单版本已更新，请刷新后核对")
    source = sources(db, actor, opp, ticket)
    links = feedback(db, actor, opp, ticket, source["batches"])
    terms = contracts(db, actor, opp, ticket)
    if tickets.get(db, actor, oid, cid)["revision"] != expected:
        raise HTTPException(409, "读取期间工单已换版")
    return dict(
        **source,
        **terms,
        ticket_id=str(cid),
        revision=expected,
        product=links,
        expansions=len(ticket["data"]["expansions"]),
        recognized_revenue=None,
    )
