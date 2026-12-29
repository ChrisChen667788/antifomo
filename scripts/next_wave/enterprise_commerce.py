"""Project-scoped review transitions. These records never authorize a payment or contract."""

import json
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

import commerce
from app.services import commercial_settlement_audit as audit
from forecast_io import ensure, identifier, instant
from pydantic import Field

Rule = commerce.Rule
Money = commerce.Money
Name = commerce.Name
Index = Annotated[int, Field(ge=1, le=100000)]
Actor = Annotated[str, Field(min_length=36, max_length=36)]


class Assignments(commerce.Strict):
    finance: Actor
    sales_lead: Actor
    service_lead: Actor


class Policy(commerce.Strict):
    rules: Rule
    reviewers: Assignments


class Draft(commerce.Strict):
    contract: Name
    currency: audit.Currency
    terms_days: int = Field(ge=0, le=3650)
    promises: list[Name] = Field(max_length=40)
    lines: list[commerce.Line] = Field(min_length=1, max_length=80)


class Simulation(Draft):
    candidate: Rule


class Decision(commerce.Strict):
    quote_id: Index
    checks: list[Index] = Field(min_length=1, max_length=201)
    decision: Literal["checked", "return"]
    evidence: audit.Snapshot


class Milestone(commerce.Strict):
    quote_id: Index
    accepted_bps: commerce.Rate
    billed: Money
    evidence: audit.Snapshot


class Invoice(commerce.Strict):
    quote_id: Index
    requested: int = Field(ge=1, le=10**15)


def _rule(rule):
    ensure(rule.service_reviewer == "service_lead" and len(rule.allowed) <= 40)
    ensure(len(set(rule.allowed)) == len(rule.allowed))
    return rule.model_dump()


def _binding(ctx, actor):
    ensure(actor in ctx["editors"])
    if "_tickets" not in ctx:
        return actor
    ticket = ctx["_tickets"].get(actor)
    ensure(ticket)
    return sha256(("finance/" + ticket).encode()).hexdigest()


def _policy_active(ctx, policy):
    ensure(
        all(
            _binding(ctx, user) == token
            for user, token in policy["assignments"].items()
        )
    )


def _stamp(ctx):
    return {"actor": ctx["actor"], "at": ctx["now"]}


def _policy(ctx, state, data):
    ensure(ctx["actor"] in ctx["admins"])
    roles = data.reviewers.model_dump()
    ensure(set(roles.values()) <= set(ctx["editors"]))
    record = dict(
        rules=_rule(data.rules),
        reviewers=roles,
        assignments={u: _binding(ctx, u) for u in roles.values()},
        **_stamp(ctx),
    )
    state.setdefault("policies", []).append(record)
    return dict(policy=len(state["policies"]), **record)


def _order(q):
    return {k: q[k] for k in ("lines", "terms_days", "promises")} | {
        "accepted_bps": 0,
        "billed": 0,
        "requested": 0,
    }


def _contracts(state):
    """Do not silently switch the currency or spelling of a reviewed contract."""
    known = {}

    def record(code, currency):
        ensure(known.setdefault(code.casefold(), (code, currency)) == (code, currency))

    for q in state.get("quotes", []):
        record(q["draft"]["contract"], q["draft"]["currency"])
    for batch in state.get("batches", []):
        if not batch.get("withdrawn"):
            for row in batch["balances"]:
                record(row["contract"], row["currency"])
    return record


def _draft(ctx, state, data):
    simulate = isinstance(data, Simulation)
    draft = data.model_dump(exclude={"candidate"})
    ensure(len(set(data.promises)) == len(data.promises))
    orders = state.get("quotes", [])
    old = next(
        (x for x in reversed(orders) if x["draft"]["contract"] == data.contract), None
    )
    _contracts(state)(data.contract, data.currency)
    policies = state.get("policies", [])
    ensure(simulate or policies)
    policy = (
        policies[-1]
        if policies
        else {"rules": commerce.quote_example()["active"], "reviewers": {}}
    )
    active = policy["rules"]
    candidate = _rule(data.candidate) if simulate else active
    response = commerce.quote(
        {
            "contract": data.contract,
            "currency": data.currency,
            "before": _order(old["draft"] if old else draft),
            "after": _order(draft),
            "active": active,
            "candidate": candidate,
        }
    )
    if not old:
        response["changes"] = [
            {"sku": k, "before": None, "after": v, "difference": v["amount"]}
            for k, v in commerce.amounts(
                commerce.Order.model_validate(_order(draft))
            ).items()
        ]
    ensure(sum(x.quantity * x.unit_minor for x in data.lines) <= 10**15)
    if simulate:
        return dict(
            kind="simulation",
            draft=draft,
            policy=len(policies),
            active=active,
            candidate=candidate,
            active_review=response["active_review"],
            changes=response["changes"],
            **response["simulation"],
        )
    _policy_active(ctx, policy)
    checks = []
    for i, (item, reason, role) in enumerate(response["active_review"], 1):
        owner = policy["reviewers"][role]
        ensure(owner != ctx["actor"] and owner in ctx["editors"])
        checks.append(
            {"check": i, "item": item, "reason": reason, "owner": owner, "role": role}
        )
    finance = policy["reviewers"]["finance"]
    ensure(finance in ctx["editors"] and finance != ctx["actor"])
    row = dict(
        quote_id=len(orders) + 1,
        policy=len(policies),
        draft=draft,
        checks=checks,
        changes=response["changes"],
        previous=old["quote_id"] if old else None,
        finance=finance,
        milestones=[],
        **_stamp(ctx),
    )
    state.setdefault("quotes", []).append(row)
    return row


def _current(state, quote_id):
    quotes = state.get("quotes", [])
    ensure(1 <= quote_id <= len(quotes))
    q = quotes[quote_id - 1]
    ensure(
        q["policy"] == len(state["policies"])
        and not any(
            x["draft"]["contract"] == q["draft"]["contract"] for x in quotes[quote_id:]
        )
    )
    ensure(not any(c.get("decision") == "return" for c in q["checks"]))
    return q


def _review(ctx, state, data):
    q = _current(state, data.quote_id)
    _policy_active(ctx, state["policies"][-1])
    ids = set(data.checks)
    checks = [r for r in q["checks"] if r["check"] in ids]
    ensure(len(ids) == len(data.checks) == len(checks))
    ensure(all(c["owner"] == ctx["actor"] and "decision" not in c for c in checks))
    for c in checks:
        c.update(decision=data.decision, evidence=data.evidence, **_stamp(ctx))
    return q


def _milestone(ctx, state, data):
    q = _current(state, data.quote_id)
    _policy_active(ctx, state["policies"][-1])
    ensure(ctx["actor"] == q["finance"])
    ensure(
        all(
            c.get("decision") == "checked" and c["owner"] in ctx["editors"]
            for c in q["checks"]
        )
    )
    # Billed amounts are cumulative across the whole contract, including superseded revisions.
    prior = [
        m["billed"]
        for row in state["quotes"]
        if row["draft"]["contract"] == q["draft"]["contract"]
        for m in row["milestones"]
    ]
    ensure(data.billed >= max(prior, default=0))
    entry = dict(**data.model_dump(), **_stamp(ctx))
    q["milestones"].append(entry)
    return entry


def _invoice(ctx, state, data):
    q = _current(state, data.quote_id)
    _policy_active(ctx, state["policies"][-1])
    ensure(q["milestones"] and q["finance"] in ctx["editors"])
    ensure(all(c["owner"] in ctx["editors"] for c in q["checks"]))
    m = q["milestones"][-1]
    total = sum(x["quantity"] * x["unit_minor"] for x in q["draft"]["lines"])
    limit = total * m["accepted_bps"] // 10000
    return {
        "kind": "invoice",
        "quote_id": data.quote_id,
        "currency": q["draft"]["currency"],
        "ceiling_minor": limit,
        "remaining_minor": max(0, limit - m["billed"]),
        "requested": data.requested,
        "hold": data.requested + m["billed"] > limit,
        "evidence": m["evidence"],
        "issued": False,
    }


class Balance(commerce.Strict):
    contract: audit.Code
    phase: int = Field(ge=1, le=80)
    currency: audit.Currency
    outstanding: Money


class Cash(commerce.Strict):
    reviewer: Actor
    balances: list[Balance] = Field(min_length=1, max_length=100)
    plan: str
    statement: str
    fx: str | None = None


class ReviewCash(commerce.Strict):
    batch_id: Index
    lines: list[Index] = Field(min_length=1, max_length=300)
    evidence: audit.Snapshot


class AssignCash(commerce.Strict):
    batch_id: Index
    reviewer: Actor


class Withdraw(commerce.Strict):
    batch_id: Index
    evidence: audit.Snapshot


def _key(r):
    return r.contract, r.phase, r.currency


def _duplicates(rows, seen):
    counts = Counter(r.bank_reference.casefold() for r in rows)
    return [
        i
        for i, r in enumerate(rows, 1)
        if counts[r.bank_reference.casefold()] > 1
        or r.bank_reference.casefold() in seen
    ]


def _cash(ctx, state, data):
    ensure(data.reviewer in ctx["editors"] and data.reviewer != ctx["actor"])
    plan_data, statement_data = data.plan.encode(), data.statement.encode()
    fx_data = data.fx.encode() if data.fx else None
    plan = audit.Plan.model_validate_json(plan_data)
    bank = audit.Statement.model_validate_json(statement_data)
    ensure(max(len(plan.rows), len(bank.rows)) <= 300)
    ensure(all(str(r.project) == ctx["project"] for r in plan.rows))
    ensure(plan.organization == bank.organization == UUID(ctx["space"]))
    ensure(plan.window_start < plan.window_end <= instant(ctx["now"]))
    ensure(
        (bank.window_start, bank.window_end, bank.account)
        == (plan.window_start, plan.window_end, plan.account)
    )
    ensure(plan.statement_sha256 == sha256(statement_data).hexdigest())
    ensure(
        plan.fx_sha256 == (sha256(fx_data).hexdigest() if fx_data is not None else None)
    )
    fx = audit.Quotes.model_validate_json(fx_data) if fx_data is not None else None
    if fx is not None:
        ensure(
            (fx.organization, fx.account, fx.window_start, fx.window_end)
            == (plan.organization, plan.account, plan.window_start, plan.window_end)
        )
    record_contract = _contracts(state)
    for expected in plan.rows:
        record_contract(expected.contract, expected.currency)
    seen = set()
    receipts = set()
    batches = state.get("batches", [])
    for b in batches:
        if b.get("withdrawn"):
            continue
        for row in b["rows"]:
            if b["account"] == str(plan.account):
                seen.add(row["bank_reference"].casefold())
            receipts.add(row["receipt"].casefold())
    duplicate = _duplicates(bank.rows, seen)
    prior = [i for i, r in enumerate(plan.rows, 1) if r.receipt.casefold() in receipts]
    outside = [
        i
        for i, r in enumerate(bank.rows, 1)
        if not bank.window_start <= r.booked < bank.window_end
    ]
    expected_outside = [
        i
        for i, r in enumerate(plan.rows, 1)
        if not plan.window_start <= r.booked < plan.window_end
    ]
    try:
        result = audit.compare(
            plan_data,
            statement_data,
            organization=UUID(ctx["space"]),
            account=plan.account,
            as_of=instant(ctx["now"]),
            fx_data=fx_data,
        )
    except audit.Rejected as exc:
        if str(exc) not in {
            "duplicate_statement_reference",
            "reused_bank_reference",
            "duplicate_receipt",
            "duplicate_quote",
        }:
            raise
        result = {
            "status": "differences",
            "issues": [{"row": None, "fields": [str(exc)]}],
        }
    opening = {_key(b): b.outstanding for b in data.balances}
    ensure(
        len(opening) == len(data.balances)
        and set(opening) == {_key(r) for r in plan.rows}
    )
    problems = {
        "duplicate_statement": duplicate,
        "duplicate_plan": _duplicates(plan.rows, seen),
        "repeated_receipts": prior,
        "outside_statement": outside,
        "outside_plan": expected_outside,
        "mismatches": result["issues"],
        "statement_only": result.get("statement_only", []),
        "unused_fx": result.get("unused_fx", []),
    }
    blocked = any(problems.values()) or result["status"] != "review_required"
    record = dict(
        batch_id=len(batches) + 1,
        account=str(plan.account),
        reviewer=data.reviewer,
        assignment=_binding(ctx, data.reviewer),
        start=plan.window_start.isoformat(),
        end=plan.window_end.isoformat(),
        snapshot=sha256(plan_data).hexdigest(),
        statement_digest=plan.statement_sha256,
        original=bank.original_sha256,
        blocked=blocked,
        problems=problems,
        balances=[],
        rows=[],
        history=[],
        **_stamp(ctx),
    )
    if not blocked:
        rates = (
            {x.bank_reference: x.model_dump(mode="json") for x in fx.rows} if fx else {}
        )
        entries = {x.bank_reference: x for x in bank.rows}
        projected = defaultdict(int, opening)
        for i, r in enumerate(plan.rows, 1):
            actual = entries[r.bank_reference]
            projected[_key(r)] += r.amount if r.reverse else -r.amount
            record["rows"].append(
                {
                    "line": i,
                    "receipt": r.receipt,
                    "contract": r.contract,
                    "phase": r.phase,
                    "amount": r.amount,
                    "currency": r.currency,
                    "reverse": r.reverse,
                    "reverse_reference": actual.reverse_reference,
                    "booked": actual.booked.isoformat(),
                    "bank_reference": r.bank_reference,
                    "net_minor": actual.amount if not r.reverse else -actual.amount,
                    "bank_currency": actual.currency,
                    "rate": rates.get(r.bank_reference),
                }
            )
        for balance in data.balances:
            due = projected[_key(balance)]
            ensure(abs(due) <= 10**15)
            record["balances"].append(
                dict(**balance.model_dump(), projected_minor=due, overpaid=due < 0)
            )
    state.setdefault("batches", []).append(record)
    return record


def _needs_review(b):
    return (
        b["blocked"]
        or any(r["overpaid"] for r in b["balances"])
        or any("confirmation" not in r for r in b["rows"])
    )


def _batch(ctx, state, data):
    ensure(1 <= data.batch_id <= len(state.get("batches", [])))
    b = state["batches"][data.batch_id - 1]
    ensure(not b.get("withdrawn"))
    if not isinstance(data, AssignCash):
        ensure(b["assignment"] == _binding(ctx, b["reviewer"]))
    if isinstance(data, Withdraw):
        ensure(b["reviewer"] == ctx["actor"] and _needs_review(b))
        b["withdrawn"] = dict(evidence=data.evidence, **_stamp(ctx))
    elif isinstance(data, AssignCash):
        ensure(ctx["actor"] == b["actor"] or ctx["actor"] in ctx["admins"])
        ensure(
            data.reviewer in ctx["editors"]
            and data.reviewer not in (b["actor"], b["reviewer"])
        )
        ensure(_needs_review(b))
        b["history"].append(
            dict(previous=b["reviewer"], reviewer=data.reviewer, **_stamp(ctx))
        )
        b["reviewer"] = data.reviewer
        b["assignment"] = _binding(ctx, data.reviewer)
    else:
        ensure(not b["blocked"] and ctx["actor"] == b["reviewer"])
        ids = set(data.lines)
        lines = [r for r in b["rows"] if r["line"] in ids]
        ensure(len(ids) == len(data.lines) == len(lines))
        ensure(all("confirmation" not in r for r in lines))
        for r in lines:
            r["confirmation"] = dict(evidence=data.evidence, **_stamp(ctx))
    return b


def _close(ctx, state, data):
    pending = []
    count = 0
    for b in state.get("batches", []):
        if b.get("withdrawn"):
            continue
        count += 1
        lines = [r["line"] for r in b["rows"] if "confirmation" not in r]
        overpaid = [i for i, r in enumerate(b["balances"], 1) if r["overpaid"]]
        if lines or b["blocked"] or overpaid:
            pending.append(
                dict(
                    batch_id=b["batch_id"],
                    unconfirmed=lines,
                    overpaid=overpaid,
                    account=b["account"],
                    start=b["start"],
                    end=b["end"],
                    **b["problems"],
                )
            )
    return {
        "kind": "close_check",
        "active_batches": count,
        "exceptions": pending,
        "ready_for_manual_review": bool(count and not pending),
    }


_COMMANDS = {
    "policy": (Policy, _policy),
    "simulate": (Simulation, _draft),
    "quote": (Draft, _draft),
    "review_quote": (Decision, _review),
    "milestone": (Milestone, _milestone),
    "invoice": (Invoice, _invoice),
    "cash": (Cash, _cash),
    "review_cash": (ReviewCash, _batch),
    "reassign_cash": (AssignCash, _batch),
    "withdraw_cash": (Withdraw, _batch),
    "close_check": (commerce.Strict, _close),
}


def run(ctx, state, cmd):
    """Actor, workspace, access roster and timestamp must be supplied by the host."""
    ensure(
        isinstance(cmd, dict)
        and isinstance(cmd.get("action"), str)
        and cmd["action"] in _COMMANDS
    )
    ensure(ctx["actor"] in ctx["editors"])
    identifier(ctx["actor"])
    model, fn = _COMMANDS[cmd["action"]]
    data = model.model_validate({k: v for k, v in cmd.items() if k != "action"})
    result = fn(ctx, state, data)
    return dict(deepcopy(result), posted=False, approved=False, close_allowed=False)


def _synthetic_cash(ctx, reviewer):
    files = commerce.example()
    plan, bank, rates = [
        json.loads(files[name]) for name in ("plan", "statement", "fx")
    ]
    for part in (plan, bank, rates):
        part["organization"] = ctx["space"]
    for row in plan["rows"]:
        row["project"] = ctx["project"]
    statement = json.dumps(bank, indent=2)
    fx = json.dumps(rates, indent=2)
    plan.update(
        statement_sha256=sha256(statement.encode()).hexdigest(),
        fx_sha256=sha256(fx.encode()).hexdigest(),
    )
    return {
        "action": "cash",
        "reviewer": reviewer,
        "balances": [
            {"contract": "C1", "phase": 1, "currency": "USD", "outstanding": 10000}
        ],
        "plan": json.dumps(plan, indent=2),
        "statement": statement,
        "fx": fx,
    }


def examples(ctx, state):
    """Demonstration and suggested actions. Never manufacture a confirmation digest."""
    actor = ctx["actor"]
    if actor not in ctx["editors"]:
        return []
    other = next((x for x in ctx["editors"] if x != actor), None)
    sample = commerce.quote_example()
    draft = {k: sample[k] for k in ("contract", "currency")}
    draft.update({k: sample["after"][k] for k in ("lines", "terms_days", "promises")})
    policies = state.get("policies", [])
    if state.get("quotes"):
        draft = state["quotes"][-1]["draft"]
    actions = []

    def add(label, action, **kwargs):
        actions.append({"label": label, "cmd": dict(action=action, **kwargs)})

    add("模拟报价差异", "simulate", **draft, candidate=sample["candidate"])
    add("检查账期异常", "close_check")
    if actor in ctx["admins"]:
        if policies:
            policy = policies[-1]
            rules = policy["rules"]
            reviewers = policy["reviewers"]
        else:
            rules = sample["active"]
            reviewers = {"finance": actor, "service_lead": actor, "sales_lead": actor}
        add("设置会签规则", "policy", rules=rules, reviewers=reviewers)
    if policies and actor != policies[-1]["reviewers"]["finance"]:
        add("提交报价复核", "quote", **draft)
    seen = set()
    billed = {}
    for row in state.get("quotes", []):
        if row["milestones"]:
            billed[row["draft"]["contract"]] = row["milestones"][-1]["billed"]
    for q in reversed(state.get("quotes", [])):
        contract = q["draft"]["contract"]
        if contract in seen:
            continue
        seen.add(contract)
        if q["policy"] != len(policies) or any(
            c.get("decision") == "return" for c in q["checks"]
        ):
            continue
        tag = q["draft"]["contract"]
        qid = q["quote_id"]
        assigned = [
            c["check"]
            for c in q["checks"]
            if c["owner"] == actor and "decision" not in c
        ]
        if assigned:
            for name, choice in [("核对", "checked"), ("退回", "return")]:
                add(
                    f"{name}报价 {tag}",
                    "review_quote",
                    quote_id=qid,
                    checks=assigned,
                    decision=choice,
                    evidence="",
                )
        if q["finance"] == actor and all(
            c.get("decision") == "checked" for c in q["checks"]
        ):
            add(
                f"登记验收 {tag}",
                "milestone",
                quote_id=qid,
                accepted_bps=0,
                billed=billed.get(tag, 0),
                evidence="",
            )
        if q["milestones"]:
            add(f"核算可申请金额 {tag}", "invoice", quote_id=qid, requested=1)
    if other:
        actions.append({"label": "交接合成流水", "cmd": _synthetic_cash(ctx, other)})
    for b in reversed(state.get("batches", [])):
        pending = [r["line"] for r in b["rows"] if "confirmation" not in r]
        if b.get("withdrawn") or not _needs_review(b):
            continue
        bid = b["batch_id"]
        if actor == b["reviewer"]:
            if pending:
                add(
                    f"复核流水 #{bid}",
                    "review_cash",
                    batch_id=bid,
                    lines=pending,
                    evidence="",
                )
            add(f"退回批次 #{bid}", "withdraw_cash", batch_id=bid, evidence="")
        if actor == b["actor"] or actor in ctx["admins"]:
            new = next(
                (x for x in ctx["editors"] if x not in (b["actor"], b["reviewer"])),
                None,
            )
            if new:
                add(f"改派批次 #{bid}", "reassign_cash", batch_id=bid, reviewer=new)
    return deepcopy(actions)
