"""Offline comparison only. No database, networking or posting dependency."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field

MAX_BYTES = 12 * 1024 * 1024
MAX_ROWS = 10000
Code = Annotated[
    str, Field(strict=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9.:/_-]{0,95}$")
]
Snapshot = Annotated[str, Field(strict=True, pattern="^[0-9a-f]{64}$")]
Currency = Literal["CNY", "SGD", "EUR", "GBP", "USD"]
Money = Annotated[int, Field(strict=True, ge=1, le=10**14)]
Factor = Annotated[int, Field(strict=True, ge=1, le=10**12)]


class Rejected(ValueError):
    """Only constant machine-readable codes may be passed to this exception."""


def iso_time(raw):
    if not isinstance(raw, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)", raw
    ):
        raise ValueError("invalid_time")
    return raw


Time = Annotated[AwareDatetime, BeforeValidator(iso_time)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Scope(Record):
    organization: UUID
    account: UUID
    window_start: Time
    window_end: Time


class Line(Record):
    bank_reference: Code
    booked: Time
    currency: Currency
    amount: Money


class Expected(Line):
    # These are the V5 Reconcile fields plus detached project/contract scope.
    project: UUID
    contract: Code
    receipt: Code
    phase: int = Field(strict=True, ge=1, le=80)
    reverse: Code | None = None
    evidence: Snapshot
    fx_evidence: Snapshot | None = None


class StatementRow(Line):
    direction: Literal["credit", "debit"]
    reverse_reference: Code | None = None


class Quote(Record):
    bank_reference: Code
    source: Currency
    target: Currency
    numerator: Factor
    denominator: Factor
    fee_minor: int = Field(strict=True, ge=0, le=10**14)
    valid_from: Time
    valid_until: Time
    evidence: Snapshot


class Plan(Scope):
    statement_sha256: Snapshot
    fx_sha256: Snapshot | None = None
    rows: list[Expected] = Field(min_length=1, max_length=MAX_ROWS)


class Statement(Scope):
    original_sha256: Snapshot
    rows: list[StatementRow] = Field(max_length=MAX_ROWS)


class Quotes(Scope):
    rows: list[Quote] = Field(min_length=1, max_length=MAX_ROWS)


def _unique_fields(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise Rejected("duplicate_json_field")
        values[key] = value
    return values


def _decode(data, model):
    if len(data) > MAX_BYTES:
        raise Rejected("input_too_large")
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_fields)
    return model.model_validate(obj)


def _index(rows, reason):
    result = {}
    seen = set()
    for i, row in enumerate(rows, 1):
        key = row.bank_reference
        # Reject ambiguous case variants, never case-fold for matching.
        if key.casefold() in seen:
            raise Rejected(reason)
        seen.add(key.casefold())
        result[key] = (i, row)
    return result


def _round_ratio(amount, quote):
    # Integer half-even, including exact half-minor-unit boundaries.
    whole, rem = divmod(amount * quote.numerator, quote.denominator)
    twice = 2 * rem
    return whole + int(
        twice > quote.denominator or (twice == quote.denominator and whole % 2 == 1)
    )


def _conversion(row, bank, quote):
    if row.currency == bank.currency:
        if quote or row.fx_evidence is not None:
            yield "unexpected_fx"
        if row.amount != bank.amount:
            yield "amount"
        return
    if not quote:
        yield "missing_fx"
        return
    if (quote.source, quote.target) != (row.currency, bank.currency):
        yield "fx_direction"
    if quote.evidence != row.fx_evidence:
        yield "fx_evidence"
    if not quote.valid_from <= bank.booked < quote.valid_until:
        yield "fx_window"
    gross = _round_ratio(row.amount, quote)
    # Bank credits are net of fee, debits include the fee.
    net = gross + quote.fee_minor if row.reverse else gross - quote.fee_minor
    if gross <= 0 or net <= 0:
        yield "invalid_net"
    if net != bank.amount:
        yield "converted_amount"


def _receipts(rows):
    by_id = {}
    contracts = {}
    seen = set()
    for i, row in enumerate(rows, 1):
        if (
            contracts.setdefault((row.project, row.contract), row.currency)
            != row.currency
        ):
            raise Rejected("inconsistent_contract_currency")
        key = row.project, row.receipt.casefold()
        if key in seen:
            raise Rejected("duplicate_receipt")
        seen.add(key)
        by_id[row.project, row.receipt] = (i, row)
    return by_id


def _refunds(rows, receipts, bank, problems):
    # Full and partial refunds require the original credit inside this export.
    # No netting against unrelated amounts or earlier periods.
    reversals = defaultdict(list)
    for i, row in enumerate(rows, 1):
        if row.reverse is None:
            continue
        original = receipts.get((row.project, row.reverse))
        if not original:
            problems[i].add("missing_original")
            continue
        j, prior = original
        if (
            prior.reverse
            or prior.phase != row.phase
            or prior.currency != row.currency
            or prior.contract != row.contract
            or prior.booked > row.booked
        ):
            problems[i].add("invalid_original")
            continue
        reversals[j].append(i)
        if row.bank_reference in bank:
            _, entry = bank[row.bank_reference]
            if entry.reverse_reference != prior.bank_reference:
                problems[i].add("original_bank_reference")
    for j, ids in reversals.items():
        if sum(rows[i - 1].amount for i in ids) > rows[j - 1].amount:
            problems[j].add("reversal_total")
        if problems.get(j):
            for i in ids:
                problems[i].add("original_unresolved")


def _summary(rows, bank, quotes):
    amounts = defaultdict(Counter)
    for row in rows:
        _, entry = bank[row.bank_reference]
        total = amounts[entry.currency]
        total[entry.direction] += entry.amount
        if entry.bank_reference in quotes:
            _, quote = quotes[entry.bank_reference]
            total["fee"] += quote.fee_minor
    return [
        {
            "currency": currency,
            "credit_minor": c["credit"],
            "debit_minor": c["debit"],
            "net_minor": c["credit"] - c["debit"],
            "included_fee_minor": c["fee"],
        }
        for currency, c in sorted(amounts.items())
    ]


def compare(
    plan_data: bytes,
    statement_data: bytes,
    *,
    organization: UUID,
    account: UUID,
    as_of: datetime,
    fx_data: bytes | None = None,
    bank_original_digest: str | None = None,
    fx_original_digests: set[str] | None = None,
):
    """Require an explicit cutoff. Never reveal identifiers, hashes or unmatched sums."""
    if as_of.tzinfo is None:
        raise Rejected("cutoff_required")
    plan = _decode(plan_data, Plan)
    if (plan.organization, plan.account) != (organization, account):
        raise Rejected("scope")
    if not plan.window_start < plan.window_end <= as_of:
        raise Rejected("invalid_window")
    if hashlib.sha256(statement_data).hexdigest() != plan.statement_sha256:
        raise Rejected("statement_digest")
    if (
        hashlib.sha256(fx_data).hexdigest() if fx_data is not None else None
    ) != plan.fx_sha256:
        raise Rejected("fx_digest")
    statement = _decode(statement_data, Statement)
    fx = _decode(fx_data, Quotes) if fx_data is not None else None
    for source in [statement, fx]:
        if source is None:
            continue
        if (source.organization, source.account) != (organization, account):
            raise Rejected("scope")
        if (source.window_start, source.window_end) != (
            plan.window_start,
            plan.window_end,
        ):
            raise Rejected("window_mismatch")
    if (
        bank_original_digest is not None
        and bank_original_digest != statement.original_sha256
    ):
        raise Rejected("bank_original_mismatch")
    if fx_original_digests is not None and (
        fx is None or fx_original_digests != {record.evidence for record in fx.rows}
    ):
        raise Rejected("fx_original_mismatch")
    expected = _index(plan.rows, "reused_bank_reference")
    receipts = _receipts(plan.rows)
    bank = _index(statement.rows, "duplicate_statement_reference")
    quotes = _index(fx.rows if fx else [], "duplicate_quote")
    issues = defaultdict(set)
    for i, row in enumerate(plan.rows, 1):
        if not plan.window_start <= row.booked < plan.window_end:
            issues[i].add("outside_window")
        if row.evidence != statement.original_sha256:
            issues[i].add("original_evidence")
        key = row.bank_reference
        if key not in bank:
            issues[i].add("missing_statement")
            continue
        _, entry = bank[key]
        if entry.booked != row.booked:
            issues[i].add("booking_time")
        if not plan.window_start <= entry.booked < plan.window_end:
            issues[i].add("outside_window")
        if entry.direction != ("debit" if row.reverse else "credit"):
            issues[i].add("direction")
        if not row.reverse and entry.reverse_reference is not None:
            issues[i].add("unexpected_reversal")
        for reason in _conversion(
            row, entry, quotes[key][1] if key in quotes else None
        ):
            issues[i].add(reason)
    _refunds(plan.rows, receipts, bank, issues)
    extra_bank = [i for key, (i, _) in bank.items() if key not in expected]
    extra_quotes = [
        i for key, (i, _) in quotes.items() if key not in expected or key not in bank
    ]
    blocked = bool(issues or extra_bank or extra_quotes)
    return {
        "status": "differences" if blocked else "review_required",
        "plan_rows": len(expected),
        "statement_rows": len(bank),
        "quote_rows": len(quotes),
        "issues": [
            {
                "row": i,
                "statement_row": bank[ref][0] if ref in bank else None,
                "fields": sorted(issues[i]),
            }
            for i in sorted(issues)
            for ref in [plan.rows[i - 1].bank_reference]
        ],
        "statement_only": extra_bank,
        "unused_fx": extra_quotes,
        "statement_totals": [] if blocked else _summary(plan.rows, bank, quotes),
        "posting_allowed": False,
        "file_digests": {
            "bank": "matched" if bank_original_digest is not None else "not_supplied",
            "fx": "matched" if fx_original_digests is not None else "not_supplied",
        },
        "originals_verified": False,
    }
