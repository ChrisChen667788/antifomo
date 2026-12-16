"""Recomputable work logs. Ranges are half-open minutes from the pilot start (Asia/Shanghai)."""
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import Field, model_validator

from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_pilot as pilot
from app.services.commercial_runtime import digest


class Expense(StrictModel):
    expense_id: str = Field(min_length=1, max_length=80, pattern=r"^[\w.-]+$")
    category: Literal["inference", "storage", "operations", "review"]
    fen: int = Field(ge=0, le=10**10)
    share_bp: int = Field(default=10000, ge=1, le=10000)


class WorkLog(StrictModel):
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)
    replaces: UUID | None = None
    opportunity_id: UUID
    task_ref: str = Field(min_length=1, max_length=120, pattern=r"^[\w.:-]+$")
    pair_id: str = Field(min_length=1, max_length=80, pattern=r"^[\w.-]+$")
    arm: Literal["baseline","local","enhanced"]
    proficiency: Literal["new","experienced","unknown"]
    phase: Literal["prepare","work","help","check","review","reentry","rework","wait"]
    start: int = Field(ge=0, le=10**7)
    end: int = Field(gt=0, le=10**7)
    hourly_fen: int | None = Field(default=None, ge=0, le=10**8)
    expense: Expense | None = None
    outcome: Literal["qualified","failed","abandoned","pending"] = "pending"
    handoff_first_pass: bool | None = None

    @model_validator(mode="after")
    def order(self):
        if self.end <= self.start or self.phase=="wait" and self.hourly_fen is not None:
            raise ValueError("结束时间须晚于开始时间，等待不计人工单价")
        return self


def union(intervals):
    merged = []
    for start,end in sorted(intervals):
        if not merged or start>merged[-1][1]:
            merged.append([start,end])
        else:
            merged[-1][1] = max(end,merged[-1][1])
    return merged


def length(ranges):
    return sum(end-start for start,end in union(ranges))


def rounded(n):
    return int(Decimal(n).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def current(rows):
    superseded = {r["replaces"] for r in rows if r.get("replaces")}
    return [r for r in rows if r["id"] not in superseded]


def report(rows, *, breakdown=False):
    categories = defaultdict(lambda: defaultdict(int))
    active = current(rows)
    tasks = defaultdict(list)
    bills, shares, costs = {}, {}, defaultdict(Decimal)
    for row in active:
        key = row["pair_id"], row["arm"], row["task_ref"]
        tasks[key].append(row)
        if bill:=row.get("expense"):
            code = bill["expense_id"]
            if bills.setdefault(code,(bill["category"],bill["fen"])) != (bill["category"],bill["fen"]):
                raise HTTPException(422, "同一费用编号的类别和原始金额必须一致")
            if shares.setdefault((key,code),bill["share_bp"]) != bill["share_bp"]:
                raise HTTPException(422,"同一任务对该凭据的分摊比例有冲突")
    totals = defaultdict(int)
    for (key,code), bp in sorted(shares.items()):
        amount = bills[code][1]
        old = totals[code]
        totals[code] += bp
        if totals[code] > 10000:
            raise HTTPException(422, "同一凭据分摊合计超过 100%")
        # Round cumulative shares to avoid creating a cent when a payment is split.
        allocated = rounded(Decimal(amount)*totals[code]/10000) - rounded(Decimal(amount)*old/10000)
        costs[key] += allocated
        categories[key][bills[code][0]] += allocated
    detail, arms, pairs = [], {}, defaultdict(dict)
    task_identity = {}
    for key,group in sorted(tasks.items()):
        pair,arm,task = key
        if (len({r["opportunity_id"] for r in group}) != 1 or
            task_identity.setdefault((group[0]["opportunity_id"],arm,task),pair) != pair or arm in pairs[pair]):
            raise HTTPException(422,"每对任务的各方案只能对应一笔办理")
        people, waiting = defaultdict(list), []
        outcomes, first = set(),set()
        for row in group:
            if row["phase"] == "wait":
                waiting.append((row["start"],row["end"]))
            else:
                people[row["actor_id"]].append(row)
            if row["outcome"]!="pending":
                outcomes.add(row["outcome"])
            if row.get("handoff_first_pass") is not None:
                first.add(row["handoff_first_pass"])
        outcome = next(iter(outcomes)) if len(outcomes)==1 else "pending"
        minutes = unresolved = unknown = 0
        staff = []
        wage = Decimal(0)
        for actor,work in sorted(people.items()):
            per_phase = defaultdict(list)
            for r in work:
                per_phase[r["phase"]].append((r["start"],r["end"]))
            durations = {p:length(v) for p,v in per_phase.items()}
            spans = union((r["start"],r["end"]) for r in work)
            cost_minutes = length(spans)
            minutes += cost_minutes
            unresolved += sum(durations.values()) - cost_minutes
            rates = {r["hourly_fen"] for r in work}
            if len(rates)!=1 or None in rates:
                unknown += cost_minutes
            else:
                wage += Decimal(cost_minutes)*next(iter(rates))/60
            staff.append(dict(role=work[0]["role"],proficiency=work[0]["proficiency"],minutes=cost_minutes,
                              stages=durations,merged=spans))
        known = rounded(wage+costs[key])
        qualified = outcome=="qualified" and minutes>0
        item = dict(pair_id=pair,arm=arm,task_ref=task,difficulty=group[0]["difficulty"],people=staff,
                    minutes=minutes,waiting=length(waiting),unpriced=unknown,overlap=unresolved,outcome=outcome,
                    qualified=qualified,first_pass=next(iter(first)) if len(first)==1 else None,
                    external_fen=int(costs[key]),known_fen=known, total_fen=None if unknown else known)
        if breakdown:
            item["fees_by_category"] = dict(categories[key])
        detail.append(item)
        pairs[pair][arm] = item
    # A person cannot spend the same minute twice on two cases in the same workflow.
    # Retain both raw entries. Never silently award either case the disputed minutes.
    by_person = defaultdict(list)
    for key, group in tasks.items():
        for r in group:
            if r["phase"] != "wait":
                by_person[key[1],r["actor_id"]].append((r["start"],r["end"],key))
    collisions = set()
    unique_minutes = defaultdict(int)
    for (arm,_), periods in by_person.items():
        unique_minutes[arm] += length((a,b) for a,b,_ in periods)
        ends = {}
        for a,b,key in sorted(periods):
            ends = {k:end for k,end in ends.items() if end>a}
            if ends.keys() - {key}:
                collisions.update(ends)
                collisions.add(key)
            ends[key] = max(ends.get(key,0), b)
    for item in detail:
        item["time_conflict"] = (item["pair_id"],item["arm"],item["task_ref"]) in collisions
    for arm in sorted({x["arm"] for x in detail}):
        group = [x for x in detail if x["arm"]==arm]
        total = lambda k: sum(x[k] for x in group)
        n,price = total("qualified"),total("known_fen")
        conflicting = total("minutes") - unique_minutes[arm]
        bad = (not n or conflicting or total("unpriced") or total("overlap") or
               any(x["outcome"]=="pending" or not x["people"] for x in group))
        handoffs = [x["first_pass"] for x in group if x["first_pass"] is not None]
        arms[arm] = dict(tasks=len(group),qualified=n,minutes=unique_minutes[arm],conflicting=conflicting,waiting=total("waiting"),
                         known_fen=price if not conflicting else total("external_fen"),external_fen=total("external_fen"),
                         unpriced=total("unpriced"),overlap=total("overlap"),
                         unit_fen=None if bad else rounded(Decimal(price)/n),
                         first_pass=sum(handoffs)/len(handoffs) if handoffs else None,
                         reason=("同人跨任务时段待分摊" if conflicting else "没有合格件" if not n else "缺单价、结论、人工或阶段待归因" if bad else None))
    compare = []
    for pair,g in pairs.items():
        base = g.get("baseline")
        for arm in ("local","enhanced"):
            candidate = g.get(arm)
            if not candidate and not base:
                continue
            equivalent = bool(base and candidate and base["qualified"] and candidate["qualified"] and
                              base["difficulty"]==candidate["difficulty"] and not (base["overlap"] or candidate["overlap"] or base["time_conflict"] or candidate["time_conflict"]))
            compare.append(dict(pair_id=pair,arm=arm,missing="baseline" if not base else arm if not candidate else None,
                                quality_equivalent=equivalent,
                                released_minutes=base["minutes"]-candidate["minutes"] if equivalent else None,
                                extra_expense_fen=candidate["external_fen"]-base["external_fen"] if equivalent else None))
    return dict(currency="CNY",unit="fen",tasks=detail,arms=arms,pairs=compare,
                coverage={"active_rows":len(active),"history_rows":len(rows),
                          "missing_pairs":sum(bool(p["missing"]) for p in compare)})


def submit(db,actor,sid,pid,cmd):
    def save(_,data):
        role = pilot.role_for(actor,data)
        if data["status"]=="closed" or role not in data["confirmations"]:
            raise HTTPException(409,"请先确认参与范围，结案后不能修改")
        case = next((c for c in data["cases"] if c["opportunity_id"]==str(cmd.opportunity_id)),None)
        if not case or cmd.end > ((date.fromisoformat(data["end_date"])-date.fromisoformat(data["start_date"])).days+1)*1440:
            raise HTTPException(422,"项目或时段超出本期范围")
        rows = data.get("worklogs",[])
        if cmd.replaces and not any(r["id"]==str(cmd.replaces) and r["actor_id"]==str(actor.user_id) for r in current(rows)):
            raise HTTPException(409,"只允许更正自己当前有效的工时")
        item = cmd.model_dump(mode="json",exclude={"expected_revision","idempotency_key"})
        rows = [*rows,dict(**item,id=str(uuid4()),actor_id=str(actor.user_id),role=role,difficulty=case["difficulty"],
                           provenance=data["environment"],at=pilot.now(),capture="manual")]
        report(rows)
        return {**data,"worklogs":rows}
    return pilot.change(db,actor,sid,pid,cmd,save)


def snapshot(data,pid,revision):
    raw = data.get("worklogs",[])
    members = {actor:role for role,actor in data["participants"].items()}
    projects = {c["opportunity_id"]:i+1 for i,c in enumerate(data["cases"])}
    rows = [{**r,"actor_id":members[r["actor_id"]],"opportunity_id":str(projects[r["opportunity_id"]])} for r in raw]
    value = dict(pilot=str(pid),revision=revision,provenance=data["environment"],
                 start_date=data["start_date"],end_date=data["end_date"],rows=rows,**report(rows))
    return {**value,"digest":digest(value)}
