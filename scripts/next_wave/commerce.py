"""Read-only contract review and handover of a native settlement report."""

import json
import os
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from forecast_io import Parser, day, ensure, identifier, load, run
from pydantic import BaseModel, ConfigDict, Field

if __name__ == "__main__":
    os.environ.update(
        DATABASE_URL="sqlite://",
        LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
    )
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "acceptance"))
from v5_settlement import Rejected, compare, example, read_file

Name = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")]
Money = Annotated[int, Field(ge=0, le=10**15)]
Rate = Annotated[int, Field(ge=0, le=10000)]


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Rule(Strict):
    max_discount_bps: Rate
    minimum_margin_bps: Rate
    terms_days: Annotated[int, Field(ge=0, le=3650)]
    allowed: list[Name]
    service_reviewer: Name


class Line(Strict):
    sku: Name
    quantity: Annotated[int, Field(ge=1, le=10**6)]
    unit_minor: Money
    cost_minor: Money
    catalogue_minor: Money
    due: str


class Order(Strict):
    lines: list[Line] = Field(min_length=1, max_length=1000)
    terms_days: Annotated[int, Field(ge=0, le=3650)]
    promises: list[Name]
    accepted_bps: Rate
    billed: Money
    requested: Money


class Scenario(Strict):
    contract: Name
    currency: Literal["CNY", "USD", "SGD", "EUR", "GBP"]
    before: Order
    after: Order
    active: Rule
    candidate: Rule


def amounts(order):
    rows = {}
    for line in order.lines:
        ensure(line.sku not in rows and day(line.due) and line.catalogue_minor > 0)
        rows[line.sku] = {
            "quantity": line.quantity,
            "amount": line.quantity * line.unit_minor,
            "due": line.due,
        }
    return rows


def route(order, rule):
    escalations = []
    for line in order.lines:
        if line.unit_minor * 10000 < line.catalogue_minor * (
            10000 - rule.max_discount_bps
        ):
            escalations.append([line.sku, "discount", "sales_lead"])
        if (
            not line.unit_minor
            or (line.unit_minor - line.cost_minor) * 10000
            < line.unit_minor * rule.minimum_margin_bps
        ):
            escalations.append([line.sku, "margin", "finance"])
    if order.terms_days > rule.terms_days:
        escalations.append([None, "payment_window", "finance"])
    for p in sorted(set(order.promises) - set(rule.allowed)):
        escalations.append([p, "nonstandard_service", rule.service_reviewer])
    return escalations


def quote(raw):
    data = Scenario.model_validate(raw)
    before = amounts(data.before)
    after = amounts(data.after)
    changed = []
    for k in sorted(before.keys() | after.keys()):
        a, b = before.get(k), after.get(k)
        if a != b:
            changed.append(
                {
                    "sku": k,
                    "before": a,
                    "after": b,
                    "difference": (b or {}).get("amount", 0)
                    - (a or {}).get("amount", 0),
                }
            )
    order = data.after
    maximum = sum(x["amount"] for x in after.values()) * order.accepted_bps // 10000
    live = route(order, data.active)
    candidate = route(order, data.candidate)
    return {
        "currency": data.currency,
        "changes": changed,
        "active_review": live,
        "simulation": {
            "added": [r for r in candidate if r not in live],
            "removed": [r for r in live if r not in candidate],
        },
        "milestone": {
            "ceiling_minor": maximum,
            "remaining_minor": max(0, maximum - order.billed),
            "hold": order.requested + order.billed > maximum,
        },
        "approved": False,
        "sent": False,
        "posted": False,
    }


def cash(data, files):
    ensure(
        set(data)
        == {
            "organization",
            "account",
            "operator",
            "reviewer",
            "balances",
            "confirmed_lines",
        }
    )
    organization = identifier(data["organization"])
    account = identifier(data["account"])
    ensure(identifier(data["operator"]) != identifier(data["reviewer"]))
    balances = data["balances"]
    confirmed = data["confirmed_lines"]
    ensure(
        type(balances) is list
        and type(confirmed) is list
        and all(type(n) is int and n >= 1 for n in confirmed)
        and len(set(confirmed)) == len(confirmed)
    )
    totals = {}
    for line in balances:
        ensure(
            set(line) == {"project", "contract", "phase", "currency", "outstanding"}
            and type(line["phase"]) is int
            and type(line["outstanding"]) is int
            and 0 <= line["outstanding"] <= 10**15
        )
        key = (
            identifier(line["project"]),
            line["contract"],
            line["phase"],
            line["currency"],
        )
        ensure(key not in totals)
        totals[key] = line["outstanding"]

    def digest(key):
        return sha256(files[key]).hexdigest() if key in files else None

    plan = json.loads(files["plan"])
    statement = json.loads(files["statement"])
    ensure(
        plan["organization"] == statement["organization"] == organization
        and plan["account"] == statement["account"] == account
    )
    # Match the audit's ambiguity check, never case-fold for actual joins.
    references = [
        r["bank_reference"].casefold()
        if isinstance(r, dict) and isinstance(r.get("bank_reference"), str)
        else None
        for r in statement["rows"]
    ]
    counts = Counter(references)
    duplicates = [
        n for n, ref in enumerate(references, 1) if ref is not None and counts[ref] > 1
    ]
    base = {
        "posted": False,
        "close_allowed": False,
        "duplicate_statement_lines": duplicates,
    }
    try:
        native = compare(
            files["plan"],
            files["statement"],
            organization=UUID(organization),
            account=UUID(account),
            as_of=datetime.now(UTC),
            fx_data=files.get("fx"),
            bank_original_digest=digest("bank-original"),
            fx_original_digests={digest("fx-original")}
            if "fx-original" in files
            else None,
        )
    except Rejected:
        return {**base, "status": "rejected", "balances": []}
    lines = plan["rows"]
    ensure(all(n <= len(lines) for n in confirmed))
    base.update(
        native=native,
        reviewer=data["reviewer"],
        unconfirmed=[n for n in range(1, len(lines) + 1) if n not in confirmed],
    )
    if native["status"] != "review_required":
        return {**base, "status": "disputed", "balances": []}
    # Receipt numbers are unique within a project, not within a bank account.
    positions = {(row["project"], row["receipt"]): n for n, row in enumerate(lines, 1)}
    rates = {
        r["bank_reference"]: r
        for r in json.loads(files.get("fx", b'{"rows":[]}'))["rows"]
    }
    refs = defaultdict(list)
    pending = []
    for n, row in enumerate(lines, 1):
        key = tuple(row[k] for k in ("project", "contract", "phase", "currency"))
        ensure(key in totals)
        reversal = (
            positions[row["project"], row["reverse"]] if row.get("reverse") else None
        )
        totals[key] += row["amount"] if reversal else -row["amount"]
        refs[key].append(n)
        rate = rates.get(row["bank_reference"])
        pending.append(
            {
                "line": n,
                "reverse_line": reversal,
                "rate": rate
                and {
                    k: rate[k]
                    for k in (
                        "numerator",
                        "denominator",
                        "fee_minor",
                        "source",
                        "target",
                        "valid_from",
                        "valid_until",
                        "evidence",
                    )
                },
                "booked": row["booked"],
            }
        )
    ensure(set(refs) == set(totals))
    return {
        **base,
        "status": "review_only",
        "handover": pending,
        "balances": [
            {
                "input_line": i,
                "lines": refs[k],
                "currency": k[-1],
                "projected_minor": value,
                "overpaid": value < 0,
            }
            for i, (k, value) in enumerate(totals.items(), 1)
        ],
    }


def sample():
    files = example()
    plan = json.loads(files["plan"])
    return {
        "organization": plan["organization"],
        "account": plan["account"],
        "operator": "00000000-0000-4000-9000-000000000001",
        "reviewer": "00000000-0000-4000-9000-000000000002",
        "balances": [
            {
                **{
                    k: plan["rows"][0][k]
                    for k in ("project", "contract", "phase", "currency")
                },
                "outstanding": 10000,
            }
        ],
        "confirmed_lines": [1],
    }


def quote_example():
    line = {
        "sku": "L",
        "quantity": 1,
        "unit_minor": 80,
        "cost_minor": 70,
        "catalogue_minor": 100,
        "due": "2027-03-31",
    }
    before = {
        "lines": [line],
        "terms_days": 60,
        "promises": ["night"],
        "accepted_bps": 5000,
        "billed": 40,
        "requested": 41,
    }
    rule = {
        "max_discount_bps": 1500,
        "minimum_margin_bps": 1500,
        "terms_days": 30,
        "allowed": ["day"],
        "service_reviewer": "service_lead",
    }
    return {
        "contract": "SAMPLE",
        "currency": "CNY",
        "before": before,
        "after": {**before, "lines": [dict(line, quantity=2, due="2027-04-01")]},
        "active": rule,
        "candidate": dict(rule, terms_days=60),
    }


def main():
    cli = Parser(description=__doc__)
    cli.add_argument("mode", choices=["example", "demo", "quote", "cash"])
    cli.add_argument("target")
    cli.add_argument("paths", nargs="*")
    a = cli.parse_args()
    if a.mode == "cash":
        ensure(2 <= len(a.paths) <= 5)
        files = {
            k: read_file(Path(p))
            for k, p in zip(
                ("plan", "statement", "fx", "bank-original", "fx-original")[
                    : len(a.paths)
                ],
                a.paths,
                strict=True,
            )
            if p != "-"
        }
        return cash(load(a.target), files)
    ensure(not a.paths)
    if a.mode == "quote":
        return quote(load(a.target))
    ensure(a.target in ("cash", "quote"))
    data = sample() if a.target == "cash" else quote_example()
    if a.mode == "example":
        return data
    return cash(data, example()) if a.target == "cash" else quote(data)


if __name__ == "__main__":
    try:
        run(main)
    except Rejected:
        print('{"status":"invalid_files","posted":false}')
        raise SystemExit(2) from None
