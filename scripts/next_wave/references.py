"""Prepare scoped reference migrations from authorized project ledger exports. No source text is emitted."""

import re
from collections import defaultdict
from hashlib import sha256
from typing import Annotated, Literal

from forecast_io import Parser, ensure, identifier, load, run
from pydantic import BaseModel, ConfigDict, Field, field_validator

Hex = Annotated[str, Field(pattern="^[0-9a-f]{64}$")]
Lot = Annotated[str, Field(min_length=1, max_length=200)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Scope(Record):
    space_id: str
    project_id: str
    lot: Lot

    @field_validator("space_id", "project_id")
    @classmethod
    def canonical(cls, value):
        return identifier(value)

    @field_validator("lot")
    @classmethod
    def exact(cls, value):
        ensure(value.strip() == value and value.isprintable())
        return value


class Legacy(Scope):
    document: Hex
    ref: Hex | None = None
    expected_text: Hex | None = None


class Address(Scope):
    schema_version: Literal["af.ref.2"]
    document: Hex
    ref: Hex
    expected_text: Hex
    revision: Hex


class Batch(Record):
    projects: list[dict] = Field(min_length=1, max_length=100)
    legacy: list[Legacy] = Field(min_length=1, max_length=5000)


def catalogue(projects):
    result = {}
    for p in projects:
        ensure(set(p) == {"space_id", "project_id", "ledger"})
        key = (identifier(p["space_id"]), identifier(p["project_id"]))
        ensure(key not in result)
        value = p["ledger"]
        ensure(
            re.fullmatch("[a-f0-9]{64}", value["snapshot"])
            and type(value["entries"]) is list
        )
        lookup = defaultdict(list)
        for e in value["entries"]:
            lookup[(e["lot"], e["document"])].append(e)
        result[key] = (value, lookup)
    return result


def propose(index, item):
    record = index.get((item.space_id, item.project_id))
    if not record:
        return "unavailable", None
    value, lookup = record
    if value.get("index_verified") is not True or not value.get("can_rebuild"):
        return "unverified_index", None
    matches = lookup.get((item.lot, item.document), [])
    if item.ref:
        matches = [r for r in matches if r["ref"] == item.ref]
    if item.expected_text:
        matches = [r for r in matches if r["text_digest"] == item.expected_text]
    if not matches:
        return "unavailable", None
    if len(matches) != 1:
        return "ambiguous", None
    row = matches[0]
    if "event" not in row or row["event"] is not None:
        return "held", None
    if (
        not isinstance(row.get("text"), str)
        or not row["text"].strip()
        or row["text_digest"]
        not in {
            sha256(t.encode()).hexdigest() for t in (row["text"], row["text"].strip())
        }
    ):
        return "source_changed", None
    return "candidate", Address(
        space_id=item.space_id,
        project_id=item.project_id,
        lot=item.lot,
        document=item.document,
        ref=row["ref"],
        expected_text=row["text_digest"],
        revision=value["snapshot"],
        schema_version="af.ref.2",
    )


def plan(data):
    batch = Batch.model_validate(data)
    index = catalogue(batch.projects)
    rows = []
    for number, item in enumerate(batch.legacy, 1):
        state, address = propose(index, item)
        rows.append(
            {
                "line": number,
                "bare_document": item.ref is None,
                "state": state,
                "address": address.model_dump() if address else None,
            }
        )
    return {
        "rows": rows,
        "blocked": sum(r["address"] is None for r in rows),
        "access_granted": False,
        "applied": False,
    }


def resolve(projects, address, start, end):
    """Convert a checked address into a native request only. The server still decides."""
    typed = Address.model_validate(address)
    index = catalogue(projects)
    _, candidate = propose(index, typed)
    ensure(
        typed == candidate
        and type(start) is int
        and type(end) is int
        and 0 <= start < end
    )
    rows = index[typed.space_id, typed.project_id][1][typed.lot, typed.document]
    target = [r for r in rows if r["ref"] == typed.ref]
    ensure(len(target) == 1 and end <= len(target[0]["text"]))
    return {
        "project_id": typed.project_id,
        "space_id": typed.space_id,
        "lot": typed.lot,
        "body": {
            "ref": typed.ref,
            "expected_text": typed.expected_text,
            "start": start,
            "end": end,
        },
        "access_granted": False,
    }


def main():
    cli = Parser(description=__doc__)
    cli.add_argument("mode", choices=["plan", "check"])
    cli.add_argument("input")
    args = cli.parse_args()
    data = load(args.input)
    if args.mode == "plan":
        return plan(data)
    ensure(set(data) == {"projects", "address", "start", "end"})
    return resolve(**data)


if __name__ == "__main__":
    run(main)
