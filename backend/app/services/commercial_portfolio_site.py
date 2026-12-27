"""Site-specific internal service operations. No simulated customer consent or automatic penalty."""

from datetime import timedelta
from typing import Literal

from pydantic import Field

from app.schemas.commercial_workspace import StrictModel
from app.services.commercial_portfolio import (
    Hash,
    Name,
    Note,
    When,
    at,
    check,
    independent,
    insert,
    interval,
    overlap,
    require_name,
    seconds,
    supervisor,
    union,
)


class Site(StrictModel):
    site: Name
    start: When
    end: When
    minutes: int = Field(strict=True, ge=1, le=525600)
    calendar: Literal["24x7", "weekdays_utc"]
    clause: Name


class Ticket(StrictModel):
    requirements: list[Name] = Field(min_length=1, max_length=50)
    site: Name
    ticket: Name
    component: Name
    reason: Note


class Handoff(StrictModel):
    tickets: list[Name] = Field(min_length=1, max_length=50)
    member: Name
    due: When
    note: Note


class Receive(StrictModel):
    ticket: Name
    decision: Literal["accept", "return"]
    note: Note


class Coverage(StrictModel):
    ticket: Name
    start: When
    end: When
    evidence: Name


class Wait(Coverage):
    party: Literal["customer", "internal"]
    follow_up: When


class Review(StrictModel):
    ticket: Name
    evidence: Name


class Partner(StrictModel):
    ticket: Name
    party: Name
    due: When
    scope: Note


class Incident(StrictModel):
    reference: Name
    tickets: list[Name] = Field(min_length=2, max_length=100)
    cause: Note


class Window(StrictModel):
    site: Name
    start: When
    end: When
    component: Name
    member: Name
    reference: Name
    mode: Literal["maintenance", "freeze"]


class Trial(StrictModel):
    ticket: Name
    requirement: Name
    version: Hash
    environment: Name
    result: Literal["pass", "fail"]
    evidence: Name
    observed: Note


FORMS = {
    "site": ("站点服务期与时限", Site),
    "ticket": ("登记现场工单", Ticket),
    "handoff": ("批量发起交接", Handoff),
    "receive": ("逐单确认或退回", Receive),
    "coverage": ("登记已值守区间", Coverage),
    "wait": ("登记等待与复联", Wait),
    "pause": ("独立核对暂停区间", Review),
    "partner": ("委托伙伴协办", Partner),
    "feedback": ("记录伙伴反馈", Review),
    "incident": ("关联同因事件", Incident),
    "window": ("维护或冻结窗口", Window),
    "trial": ("登记测试与复测", Trial),
    "resolve": ("复核并关闭工单", Review),
    "impact": ("核对服务影响", Review),
}


def handle(ctx, c, action, f):
    now, who, mid = ctx["now"], ctx["who"], ctx["member"]
    tickets = c["tickets"]
    if action == "site":
        start, end = interval(f["start"], f["end"])
        check(end <= at(c["end"]) and end - start <= timedelta(days=3652))
        insert(c["sites"], f["site"], f)
    elif action == "ticket":
        site = require_name(c["sites"], f["site"])
        check(at(site["start"]) <= now < at(site["end"]))
        check(
            len(set(f["requirements"])) == len(f["requirements"]),
            "portfolio_requirements",
            422,
        )
        insert(
            tickets,
            f["ticket"],
            {
                **f,
                "at": now.isoformat(),
                "owner": mid,
                "by": who,
                "revision": 1,
                "shifts": [],
                "waits": [],
                "tests": [],
                "history": [],
                "clause": site["clause"],
                "calendar": site["calendar"],
            },
        )
    elif action in ("handoff", "incident"):
        check(len(set(f["tickets"])) == len(f["tickets"]))
        rows = [require_name(tickets, k) for k in f["tickets"]]
        if action == "incident":
            insert(
                c["incidents"], f["reference"], {**f, "by": who, "at": now.isoformat()}
            )
            return
        check(
            at(f["due"]) > now and f["member"] in ctx["members"] and mid != f["member"]
        )
        for t in rows:
            check(t["owner"] == mid and not t.get("closed"))
            if t.get("offer"):
                t["history"].append(
                    {**t["offer"], "decision": "replaced", "at": now.isoformat()}
                )
            t["revision"] += 1
            t["offer"] = {
                "from": mid,
                "to": f["member"],
                "note": f["note"],
                "due": f["due"],
                "revision": t["revision"],
            }
    elif action == "window":
        site = require_name(c["sites"], f["site"])
        start, end = interval(f["start"], f["end"])
        check(
            start >= at(site["start"])
            and end <= at(site["end"])
            and f["member"] in ctx["members"]
        )
        for w in c["windows"].values():
            shared = (
                w["site"] == f["site"]
                and (
                    w["component"] == f["component"]
                    or "freeze" in (w["mode"], f["mode"])
                )
            ) or w["member"] == f["member"]
            check(not (shared and overlap(w, f)), "portfolio_window_collision")
        insert(c["windows"], f["reference"], {**f, "by": who})
    else:
        t = require_name(tickets, f["ticket"])
        site = c["sites"][t["site"]]
        check(not t.get("closed") or action == "impact", "portfolio_ticket_closed")
        if (
            t.get("offer")
            and action != "receive"
            and (
                at(t["offer"]["due"]) <= now or t["offer"]["revision"] != t["revision"]
            )
        ):
            t["history"].append(
                {**t.pop("offer"), "decision": "expired", "at": now.isoformat()}
            )
        if action == "receive":
            offer = t.get("offer")
            check(
                offer
                and offer["to"] == mid
                and offer["revision"] == t["revision"]
                and at(offer["due"]) > now
            )
            if f["decision"] == "accept":
                t["owner"] = mid
            t["history"].append(
                {
                    **offer,
                    "decision": f["decision"],
                    "reply": f["note"],
                    "at": now.isoformat(),
                }
            )
            t.pop("offer")
        elif action in ("coverage", "wait"):
            start, end = interval(f["start"], f["end"])
            check(at(t["at"]) <= start and t["owner"] == mid and end <= at(site["end"]))
            if action == "coverage":
                check(end <= now)
                acquired = max(
                    [at(t["at"])]
                    + [at(h["at"]) for h in t["history"] if h["decision"] == "accept"]
                )
                check(start >= acquired)
                t["shifts"].append({**f, "member": mid})
            else:
                check(now <= start and at(f["follow_up"]) >= end)
                t["waits"].append({**f, "by": who})
        elif action == "pause":
            check(t["waits"])
            item = t["waits"][-1]
            independent(item, who)
            check(
                item["party"] == "customer"
                and not item.get("approved")
                and now <= at(item["start"])
            )
            item.update(approved=who, reason=f["evidence"])
        elif action == "partner":
            check(
                at(f["due"]) > now
                and t["owner"] == mid
                and (not t.get("partner") or t["partner"].get("feedback"))
            )
            batch = ctx["partners"].get(f["party"])
            check(
                batch and batch["lot"] == c["lot"] and at(f["due"]) <= at(site["end"]),
                "portfolio_partner_scope",
            )
            t["partner"] = {**f, "internal": mid}
        elif action == "feedback":
            check(t.get("partner") and not t["partner"].get("feedback"))
            check(t["owner"] == mid or supervisor(ctx), "portfolio_role", 403)
            source = ctx["partners"].get(t["partner"]["party"])
            check(source and source["reported"], "portfolio_partner_pending")
            t["partner"].update(
                feedback=f["evidence"],
                at=now.isoformat(),
                by=who,
                reported=source["reported"],
            )
        elif action == "trial":
            check(
                f["requirement"] in t.get("requirements", []),
                "portfolio_requirements",
                422,
            )
            previous = next(
                (
                    item
                    for item in reversed(t["tests"])
                    if item["requirement"] == f["requirement"]
                ),
                None,
            )
            if previous and previous["result"] == "fail":
                independent(previous, who)
            t["tests"].append({**f, "by": who, "at": now.isoformat()})
        elif action == "resolve":
            check(t["tests"] and not t.get("offer"))
            latest = {x["requirement"]: x for x in t["tests"]}
            check(
                t.get("requirements") and set(latest) == set(t["requirements"]),
                "portfolio_requirements",
            )
            check(
                len({(r["version"], r["environment"]) for r in latest.values()}) == 1,
                "portfolio_retest",
            )
            for test in latest.values():
                independent(test, who)
                check(test["result"] == "pass")
            check(not t.get("partner") or t["partner"].get("feedback"))
            t["closed"] = {**f, "by": who, "at": now.isoformat()}
        elif action == "impact":
            check(t.get("closed") and not t.get("impact"))
            independent(t["closed"], who)
            t["impact"] = {**f, "by": who}
        else:
            check(False, "portfolio_action", 422)
        t["revision"] += 1


def business_hours(start, end, calendar):
    if calendar == "24x7":
        return [(start, end)]
    cursor = start.replace(hour=0, minute=0, second=0, microsecond=0)
    windows = []
    while cursor < end:
        if cursor.weekday() < 5:
            windows.append(
                (
                    max(cursor + timedelta(hours=9), start),
                    min(cursor + timedelta(hours=18), end),
                )
            )
        cursor += timedelta(days=1)
    return union(windows)


def subtract(windows, cuts):
    remaining = []
    trims = union(cuts)
    for start, end in union(windows):
        for a, b in trims:
            if a >= end:
                break
            if b <= start:
                continue
            if a > start:
                remaining.append((start, a))
            start = max(start, b)
        if start < end:
            remaining.append((start, end))
    return remaining


def summary(c, now):
    rows = []
    outages = {}
    for k, t in c["tickets"].items():
        s = c["sites"][t["site"]]
        end = min(at(t["closed"]["at"]) if t.get("closed") else now, at(s["end"]))
        windows = business_hours(at(t["at"]), end, s["calendar"])
        service = subtract(
            windows,
            [(at(w["start"]), at(w["end"])) for w in t["waits"] if w.get("approved")],
        )
        gaps = subtract(windows, [(at(w["start"]), at(w["end"])) for w in t["shifts"]])
        outages.setdefault(t["site"], []).extend(service)
        partner = t.get("partner", {})
        rows.append(
            {
                "ticket": k,
                "site": t["site"],
                "seconds": seconds(service),
                "gap_seconds": seconds(gaps),
                "gap_ranges": [[a.isoformat(), b.isoformat()] for a, b in gaps],
                "late": seconds(service) > s["minutes"] * 60,
                "partner_overdue": bool(
                    partner
                    and not partner.get("feedback")
                    and at(partner["due"]) <= now
                ),
                "follow_up": not t.get("closed")
                and any(at(w["follow_up"]) <= now for w in t["waits"]),
                "unresolved": not t.get("closed") or not t.get("impact"),
                "owner": t["owner"],
            }
        )
    return {
        "tickets": rows,
        "site_seconds": {k: seconds(v) for k, v in outages.items()},
        "risks": sorted(
            {
                x["site"]
                for x in rows
                if x["unresolved"] or x["gap_seconds"] or x["late"]
            }
        ),
        "automatic_penalty": False,
    }
