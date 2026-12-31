"""Inspect authorized CRM exports offline. No endpoint, credentials or write path."""

import json
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from forecast_io import Parser, ensure, identifier, instant, load, run
from forecast_review import amount
from pydantic import BaseModel, ConfigDict, Field, field_validator

Token = Annotated[
    str, Field(min_length=1, max_length=120, pattern=r"^[^\s\x00-\x1f\x7f]+$")
]
Hex = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
Money = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,15})(\.[0-9]{1,2})?$")]
Currency = Literal["CNY", "EUR", "USD"]
Revision = Annotated[int, Field(ge=1)]
FieldKind = Literal["text", "number", "boolean", "multi"]


def digest(value):
    return sha256(
        json.dumps(
            value, allow_nan=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


class Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Scope(Record):
    space_id: str
    system: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,48}$")
    environment: Literal["sandbox", "loopback"]

    @field_validator("space_id")
    @classmethod
    def valid_space(cls, v):
        return identifier(v)


class Input(Record):
    scope: Scope


class Contract(Record):
    id: Token
    currency: Currency
    paid: Money


class Customer(Record):
    external_id: Token
    external_revision: Revision
    name: str = Field(min_length=1, max_length=240)
    aliases: list[str] = Field(default_factory=list, max_length=100)
    identifier_scheme: Token
    identifier_value: Token
    branch: bool
    merged_into: Token | None = None
    parent: Token | None = None
    contracts: list[Contract] = Field(default_factory=list)


class Directory(Input):
    accounts: list[Customer] = Field(min_length=1, max_length=5000)


def unique(rows):
    index = {r.external_id: r for r in rows}
    ensure(len(index) == len(rows))
    return index


def trail(account, index, field):
    seen = set()
    result = []
    while True:
        ensure(account.external_id not in seen)
        seen.add(account.external_id)
        result.append(account.external_id)
        target = getattr(account, field)
        if not target:
            return result
        ensure(target in index)
        account = index[target]


def mapping(batch):
    idx = unique(batch.accounts)
    groups = defaultdict(list)
    contracts = set()
    candidates = defaultdict(list)
    for row in idx.values():
        ensure(row.name.strip() and all(x.strip() for x in row.aliases))
        trail(row, idx, "parent")
        chain = trail(row, idx, "merged_into")
        signature = (
            row.identifier_scheme,
            row.identifier_value,
            row.branch,
            row.parent,
        )
        for ext in chain[1:]:
            other = idx[ext]
            ensure(
                signature
                == (
                    other.identifier_scheme,
                    other.identifier_value,
                    other.branch,
                    other.parent,
                )
            )
        candidates[signature].append(chain[-1])
        history = defaultdict(Decimal)
        for bill in row.contracts:
            ensure(bill.id not in contracts)
            contracts.add(bill.id)
            history[bill.currency] += Decimal(bill.paid)
        groups[chain[-1]].append(
            {
                "external_id": row.external_id,
                "revision": row.external_revision,
                "aliases": list(dict.fromkeys([row.name, *row.aliases])),
                "path": chain,
                "parent": row.parent,
                "contracts": [c.id for c in row.contracts],
                "paid": {k: f"{v:.2f}" for k, v in history.items()},
            }
        )
    return {
        "masters": dict(groups),
        "possible_duplicates": [
            sorted(set(v)) for v in candidates.values() if len(set(v)) > 1
        ],
    }


class Profile(Input):
    permissions: list[Literal["opportunity_lookup", "account_lookup"]] = Field(
        min_length=1, max_length=2
    )
    object_type: Literal["account", "opportunity"]
    expected: dict[Token, FieldKind] = Field(min_length=1, max_length=100)
    samples: list[dict] = Field(min_length=1, max_length=100)


def kind(value):
    if type(value) is list and all(type(v) is str for v in value):
        return "multi"
    return {str: "text", bool: "boolean", int: "number", float: "number"}.get(
        type(value), "unsupported"
    )


def inspect(profile):
    ensure(profile.object_type + "_lookup" in profile.permissions)
    output = []
    for line, row in enumerate(profile.samples, 1):
        ensure(row.get("object_type") == profile.object_type)
        instant(row["updated_at"])
        ensure(
            type(row["external_revision"]) is int
            and row["external_revision"] > 0
            and type(row["external_id"]) is str
            and row["external_id"].strip()
        )
        issues = []
        sample = {}
        for name, expected in profile.expected.items():
            value = row.get(name)
            state = "missing" if value is None else kind(value)
            sample[name] = state
            if state != expected:
                issues.append(
                    {
                        "field": name,
                        "expected": expected,
                        "observed": state,
                        "risk": "missing"
                        if state == "missing"
                        else "multi_overwrite"
                        if "multi" in (state, expected)
                        else "type_change",
                    }
                )
        output.append({"row": line, "shape": sample, "issues": issues})
    return {
        "permissions": profile.permissions,
        "object_type": profile.object_type,
        "samples": output,
    }


class Change(Record):
    external_id: Token
    external_revision: Revision
    action: Literal["upsert", "delete"]
    account_ref: Token
    lot_id: Token


class Page(Record):
    scope: Scope
    cursor: Token
    after: Token
    changes: list[Change] = Field(max_length=5000)


class Copy(Change):
    opportunity_id: str


class State(Input):
    cursor: Token
    seen: dict[Token, Hex]
    checksum: Hex
    latest: list[Copy]
    issued: dict[Token, list[Token]] = Field(default_factory=dict)


class Pull(Input):
    page: Page
    state: State | None = None
    issued: dict[Token, list[Token]] = Field(default_factory=dict)


def local_id(scope, external):
    return str(
        uuid5(NAMESPACE_URL, digest([scope.model_dump(), "opportunity", external]))
    )


def pull(data):
    page = data.page
    # Stage the entire page separately. A rejected page must leave a usable checkpoint.
    state = (
        data.state.model_copy(deep=True)
        if data.state
        else State(
            scope=data.scope, cursor="start", seen={}, latest=[], checksum="0" * 64
        )
    )
    if data.state:
        ensure(state.checksum == digest(state.model_dump(exclude={"checksum"})))
    ensure(data.scope == state.scope == page.scope)
    rows = unique(state.latest)
    for item in rows.values():
        ensure(item.opportunity_id == local_id(data.scope, item.external_id))
    ensure(state.cursor not in state.seen)
    fingerprint = digest(page.model_dump())
    changes = []
    if page.cursor in state.seen:
        ensure(state.seen[page.cursor] == fingerprint)
        # Older checkpoints fingerprint only the page. Redelivery may omit
        # attachments, but must never silently register new ones.
        for key, ids in data.issued.items():
            ensure(key in state.issued and set(ids) <= set(state.issued[key]))
        status = "replay"
    else:
        ensure(
            page.cursor == state.cursor
            and page.after != page.cursor
            and page.after not in state.seen
        )
        for event in page.changes:
            previous = rows.get(event.external_id)
            record = Copy(
                **event.model_dump(),
                opportunity_id=local_id(data.scope, event.external_id),
            )
            if record == previous:
                continue
            if previous:
                ensure(
                    event.external_revision > previous.external_revision
                    and event.account_ref == previous.account_ref
                    and event.lot_id == previous.lot_id
                )
                ensure(previous.action != "delete")
            rows[event.external_id] = record
            changes.append(
                {
                    "project": record.opportunity_id,
                    "action": "quarantine"
                    if record.action == "delete"
                    else "update"
                    if previous
                    else "create",
                }
            )
        for key, ids in data.issued.items():
            ensure(key in rows)
            state.issued[key] = list(dict.fromkeys([*state.issued.get(key, []), *ids]))
        state.seen[page.cursor] = fingerprint
        state.cursor = page.after
        state.latest = list(rows.values())
        status = "advanced"
    material_ids = [ref for ids in state.issued.values() for ref in ids]
    ensure(len(material_ids) == len(set(material_ids)))
    state.checksum = digest(state.model_dump(exclude={"checksum"}))
    return {
        "status": status,
        "state": state.model_dump(),
        "events": changes,
        "preserved": state.issued,
        "quarantine": [
            {"external_id": key, "issued": state.issued.get(key, [])}
            for key, row in rows.items()
            if row.action == "delete"
        ],
    }


class Deal(Record):
    external_id: Token
    account_ref: Token
    lot_id: Token
    stage: Token
    amount: Money
    currency: Currency


class Pipeline(Input):
    local: list[Deal] = Field(max_length=10000)
    remote: list[Deal] = Field(max_length=10000)


def balance(batch):
    totals = defaultdict(lambda: {"local": [], "remote": []})
    values = defaultdict(Decimal)
    left, right = unique(batch.local), unique(batch.remote)
    for side, rows in (("local", left), ("remote", right)):
        for ref, row in rows.items():
            currency, value = amount({"value": row.amount, "currency": row.currency})
            key = (row.stage, currency)
            totals[key][side].append(ref)
            values[key, side] += value
    differences = []
    for ref in sorted(left.keys() & right.keys()):
        a, b = left[ref], right[ref]
        fields = [
            k
            for k in ("stage", "currency", "lot_id", "account_ref")
            if getattr(a, k) != getattr(b, k)
        ]
        if Decimal(a.amount) != Decimal(b.amount):
            fields.append("amount")
        if fields:
            differences.append({"external_id": ref, "fields": fields})
    report = []
    for key, sides in sorted(totals.items()):
        report.append(
            {
                "stage": key[0],
                "currency": key[1],
                **{
                    side: {"count": len(ids), "amount": f"{values[key, side]:.2f}"}
                    for side, ids in sides.items()
                },
                "delta_local_minus_remote": f"{values[key, 'local'] - values[key, 'remote']:.2f}",
            }
        )
    return {
        "stages": report,
        "only_local": sorted(left.keys() - right.keys()),
        "only_remote": sorted(right.keys() - left.keys()),
        "mismatch": differences,
    }


class Pair(Record):
    local: Token
    remote: Token


class Proposal(Input):
    baseline: Deal
    local: Deal
    remote: Deal
    owners: dict[Token, Pair]
    local_revision: Revision
    external_revision: Revision
    confirm: Hex | None = None


def propose(batch):
    before, a, b = batch.baseline, batch.local, batch.remote
    for other in (a, b):
        ensure(
            (before.external_id, before.account_ref, before.lot_id)
            == (other.external_id, other.account_ref, other.lot_id)
        )
    ensure(before.account_ref in batch.owners)
    pair = batch.owners[before.account_ref]
    ensure(pair.local != pair.remote)
    diffs = []
    # Amount and currency always travel together, never combine edits across sides.
    for fields in (("stage",), ("amount", "currency")):

        def extract(row, keys=fields):
            return {
                name: (
                    f"{Decimal(row.amount):.2f}"
                    if name == "amount"
                    else getattr(row, name)
                )
                for name in keys
            }

        original, local, remote = map(extract, (before, a, b))
        if local != remote:
            direction = (
                "inbound"
                if local == original
                else "outbound"
                if remote == original
                else "conflict"
            )
            diffs.append(
                {
                    "before": original,
                    "local": local,
                    "remote": remote,
                    "direction": direction,
                    "owners": pair.model_dump(),
                }
            )
    blocked = any(item["direction"] == "conflict" for item in diffs)
    token = digest(batch.model_dump(exclude={"confirm"}))
    if batch.confirm:
        ensure(diffs and not blocked and batch.confirm == token)
    return {
        "diffs": diffs,
        "confirmation": token if diffs and not blocked else None,
        "state": "resolve"
        if blocked
        else "aligned"
        if not diffs
        else "reviewed"
        if batch.confirm
        else "preview",
    }


class Request(Record):
    request_id: Token
    space_id: str
    external_id: Token
    field: Literal["case_status"]
    value: Token
    expected_revision: Token


class Lookup(Input):
    request: Request
    receipt_id: str | None = None
    lookup: dict | None = None
    lookup_scope: Scope | None = None


def retry(data):
    ensure(data.request.space_id == data.scope.space_id)
    action = "query_original"
    if data.lookup is not None:
        ensure(data.lookup_scope == data.scope)
        row = data.lookup
        receipt = row.get("receipt_id")
        if not row:
            action = "unknown"
        elif not (
            type(receipt) is str
            and receipt.strip()
            and len(receipt) <= 1700
            and all(row.get(k) == v for k, v in data.request.model_dump().items())
            and (data.receipt_id is None or receipt == data.receipt_id)
        ):
            action = "mismatch"
        elif row.get("status") == "applied":
            action = "settled"
        elif row.get("status") == "rejected" and not data.receipt_id:
            action = "reapprove_new_revision"
        else:
            action = "unknown"
    return {"action": action, "automatic_retry": False}


MODES = {
    "map": (Directory, mapping),
    "inspect": (Profile, inspect),
    "pull": (Pull, pull),
    "balance": (Pipeline, balance),
    "propose": (Proposal, propose),
    "retry": (Lookup, retry),
}


def execute(mode, raw):
    cls, fn = MODES[mode]
    data = cls.model_validate(raw)
    return {
        "scope": data.scope.model_dump(),
        "connected": False,
        "written": False,
        **fn(data),
    }


def main():
    cli = Parser(description=__doc__)
    cli.add_argument("mode", choices=sorted(MODES))
    cli.add_argument("input")
    args = cli.parse_args()
    return execute(args.mode, load(args.input))


if __name__ == "__main__":
    run(main)
