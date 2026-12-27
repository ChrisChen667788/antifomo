"""Review scoped evidence dependencies and compare an independent ledger backup offline."""

import json
import sqlite3
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal, get_args

from forecast_io import Parser, ensure, identifier, instant, load, run
from pydantic import AfterValidator, Field
from references import Address, Hex, Record, catalogue, propose

Id = Annotated[str, AfterValidator(identifier)]
Kind = Literal[
    "bid", "formal_clause", "formal_proof", "notice_span", "notice_attachment"
]


class Link(Record):
    address: Address
    kind: Literal["issue", "contract", "knowledge"]
    item_id: Id


class Rule(Record):
    address: Address
    rule_id: Id
    kind: Literal["keep_until", "erase_by", "hold"]
    at: str | None = None


class Copy(Record):
    copy_id: Id
    address: Address
    expires_at: str


class Grant(Record):
    scope: Literal["lot_document"]
    subject: Id
    address: Address
    valid_from: str
    expires_at: str


class Review(Record):
    as_of: str
    subject: Id
    grant: Grant | None
    projects: list[dict] = Field(max_length=1)
    address: Address
    coverage: dict[
        Literal["issue", "contract", "knowledge", "retention", "copies"], bool
    ]
    links: list[Link] = Field(max_length=5000)
    rules: list[Rule] = Field(max_length=1000)
    copies: list[Copy] = Field(max_length=5000)


def denied():
    # Same output for missing, stale and withdrawn sources. The caller has to
    # invalidate the entire requested copy set, even if parsing fails.
    return {
        "decision": "unavailable",
        "copy_action": "invalidate_all",
        "access_granted": False,
        "can_delete": False,
    }


def review(raw):
    review = Review.model_validate(raw)
    now = instant(review.as_of)
    addr = review.address
    grant = review.grant
    if (
        not grant
        or grant.subject != review.subject
        or grant.address != addr
        or not instant(grant.valid_from) <= now < instant(grant.expires_at)
    ):
        return denied()

    index = catalogue(review.projects)
    if propose(index, addr)[1] != addr:
        return denied()
    ledger, lookup = index[addr.space_id, addr.project_id]
    if ledger.get("can_rebuild") is not True or len(
        {row["ref"] for row in ledger["entries"]}
    ) != len(ledger["entries"]):
        return denied()
    # A physical source can span multiple excerpts. Verify *all* its rows before
    # reporting an impact, even if a dependency mentions just the second one.
    local = {}
    for row in lookup[addr.lot, addr.document]:
        if row["ref"] in local or row.get("event", True) is not None:
            return denied()
        digest = row["text_digest"]
        if not row["text"].strip() or digest not in {
            sha256(s.encode()).hexdigest() for s in (row["text"], row["text"].strip())
        }:
            return denied()
        local[row["ref"]] = addr.model_copy(
            update={"ref": row["ref"], "expected_text": digest}
        )
    for item in (*review.links, *review.copies, *review.rules):
        if local.get(item.address.ref) != item.address:
            return denied()

    holds = []
    if len(review.coverage) != 5 or not all(review.coverage.values()):
        holds.append("incomplete_inventory")
    if any(doc == addr.document and lot != addr.lot for lot, doc in lookup):
        # Never return the other lot's name or number of references.
        holds.append("shared_source_review")
    links = {(x.kind, x.item_id, x.address.ref) for x in review.links}
    ensure(len(links) == len(review.links))
    if links:
        holds.append("dependent_records")
    ensure(len({r.rule_id for r in review.rules}) == len(review.rules))
    keep, erase, legal = [], [], False
    for rule in review.rules:
        if rule.kind == "hold":
            ensure(rule.at is None)
            legal = True
        else:
            (keep if rule.kind == "keep_until" else erase).append(instant(rule.at))
    if legal:
        holds.append("hold")
    if keep and max(keep) > now:
        holds.append("minimum_retention")
    conflict = bool(erase and (legal or (keep and max(keep) > min(erase))))
    if conflict:
        holds.append("policy_conflict")
    if erase and min(erase) <= now:
        holds.append("deadline_reached")
    if not review.rules:
        holds.append("missing_policy")

    ensure(len({c.copy_id for c in review.copies}) == len(review.copies))
    copies = []
    for copy in review.copies:
        expiry = min([instant(grant.expires_at), instant(copy.expires_at), *erase])
        copies.append(
            {
                "id": copy.copy_id,
                "action": "invalidate"
                if now >= expiry or conflict or "incomplete_inventory" in holds
                else "reauthorize",
                "expires_at": expiry.isoformat(),
            }
        )
    return {
        "decision": "freeze" if holds else "needs_manual_approval",
        "can_delete": False,
        "access_granted": False,
        "reasons": holds,
        "dependencies": [{"kind": k, "id": i, "ref": r} for k, i, r in sorted(links)],
        "copies": copies,
        "admin_queue": [
            {
                "role": "space_owner",
                "space_id": addr.space_id,
                "project_id": addr.project_id,
                "revision": addr.revision,
                "ref": addr.ref,
                "reasons": holds,
                "rules": sorted(r.rule_id for r in review.rules),
                "due_at": min(erase).isoformat() if erase else None,
                "sent": False,
            }
        ]
        if holds
        else [],
    }


class Source(Record):
    space_id: Id
    project_id: Id
    ledger: dict


class Export(Record):
    projects: list[Source] = Field(min_length=1, max_length=100)


class Evidence(Record):
    kind: Kind
    ref: Hex
    document: Hex
    lot: str
    text: str
    text_digest: Hex
    event: dict | None


def fingerprint(value):
    return sha256(
        json.dumps(
            value, sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def inventory(data):
    """Keep the complete exported row including locators, revision and events."""
    scopes, rows = {}, {}
    for source in Export.model_validate(data).projects:
        scope = (source.space_id, source.project_id)
        ledger = source.ledger
        ensure(
            scope not in scopes
            and ledger.get("index_verified") is True
            and ledger.get("can_rebuild") is True
        )
        snapshot = ledger["snapshot"]
        ensure(
            isinstance(snapshot, str)
            and len(snapshot) == 64
            and all(ch in "0123456789abcdef" for ch in snapshot)
        )
        entries = ledger["entries"]
        ensure(type(entries) is list)
        scopes[scope] = (
            snapshot,
            json.dumps(
                {k: v for k, v in ledger.items() if k != "entries"},
                sort_keys=True,
                allow_nan=False,
                separators=(",", ":"),
            ),
        )
        for entry in entries:
            item = Evidence.model_validate({k: entry[k] for k in Evidence.model_fields})
            key = (*scope, item.ref)
            ensure(
                key not in rows
                and item.text.strip()
                and item.text_digest
                in {
                    sha256(s.encode()).hexdigest()
                    for s in (item.text, item.text.strip())
                }
            )
            rows[key] = (item.kind, entry)
    return scopes, rows


def restore(reference, backup):
    """Load the backup into an empty database. Reference rows are never inserted."""
    expected, originals = inventory(reference)
    scopes, copies = inventory(backup)
    ensure(originals and expected.keys() == scopes.keys())
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            PRAGMA temp_store=MEMORY;
            PRAGMA foreign_keys=ON;
            CREATE TABLE projects(space, project, snapshot, metadata, PRIMARY KEY(space,project));
            CREATE TABLE evidence(space, project, ref, kind, record,
              PRIMARY KEY(space,project,ref),
              FOREIGN KEY(space,project) REFERENCES projects(space,project));
        """)
        with db:
            db.executemany(
                "INSERT INTO projects VALUES (?,?,?,?)",
                ((*k, *v) for k, v in scopes.items()),
            )
            db.executemany(
                "INSERT INTO evidence VALUES (?,?,?,?,?)",
                (
                    (*k, kind, json.dumps(row, allow_nan=False))
                    for k, (kind, row) in copies.items()
                ),
            )
        ensure(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
        metadata = {
            (s, p): (v, h) for s, p, v, h in db.execute("SELECT * FROM projects")
        }
        counts = dict(db.execute("SELECT kind,count(*) FROM evidence GROUP BY kind"))
        mismatches = extras = 0
        for s, p, r, payload in db.execute(
            "SELECT space,project,ref,record FROM evidence"
        ):
            before = originals.get((s, p, r))
            if before is None:
                extras += 1
            elif fingerprint(before[1]) != fingerprint(json.loads(payload)):
                mismatches += 1
    missing = len(originals) - len(copies) + extras
    baseline = Counter(k for k, _ in originals.values())
    return {
        "matches": expected == metadata
        and not (missing or extras or mismatches)
        and baseline == counts,
        "project_metadata_matches": expected == metadata,
        "missing": missing,
        "extra": extras,
        "changed": mismatches,
        "counts": {
            k: {"expected": baseline[k], "restored": counts.get(k, 0)}
            for k in get_args(Kind)
        },
        "target": "isolated_sqlite_memory",
        "production_modified": False,
    }


def example():
    def key(n):
        return f"00000000-0000-4000-8000-{n:012d}"

    ids = {"space_id": key(1), "project_id": key(2)}
    entry = {
        "lot": "L1",
        "ref": "e" * 64,
        "document": "c" * 64,
        "kind": "bid",
        "text": "test",
        "text_digest": sha256(b"test").hexdigest(),
        "event": None,
    }
    addr = {
        "schema_version": "af.ref.2",
        **ids,
        "revision": "a" * 64,
        "expected_text": entry["text_digest"],
        **{k: entry[k] for k in ("lot", "ref", "document")},
    }
    times = [f"2027-01-0{i}T00:00:00Z" for i in range(1, 6)]
    return {
        "as_of": times[1],
        "subject": key(3),
        "address": addr,
        "grant": {
            "scope": "lot_document",
            "address": addr,
            "subject": key(3),
            "valid_from": times[0],
            "expires_at": times[4],
        },
        "projects": [
            {
                **ids,
                "ledger": {
                    "index_verified": True,
                    "can_rebuild": True,
                    "snapshot": addr["revision"],
                    "entries": [entry],
                },
            }
        ],
        "coverage": dict.fromkeys(
            ["issue", "contract", "knowledge", "retention", "copies"], True
        ),
        "links": [{"kind": "contract", "item_id": key(4), "address": addr}],
        "rules": [
            {"address": addr, "rule_id": key(5), "kind": "keep_until", "at": times[4]},
            {"address": addr, "rule_id": key(6), "kind": "erase_by", "at": times[3]},
        ],
        "copies": [{"address": addr, "copy_id": key(7), "expires_at": times[2]}],
    }


def main():
    cli = Parser(description=__doc__)
    sub = cli.add_subparsers(dest="mode", required=True)
    sub.add_parser("example")
    sub.add_parser("review").add_argument("input")
    compare = sub.add_parser("restore")
    compare.add_argument("reference", type=Path)
    compare.add_argument("backup", type=Path)
    args = cli.parse_args()
    if args.mode == "example":
        return example()
    if args.mode == "review":
        return review(load(args.input))
    ensure(not args.reference.samefile(args.backup))
    try:
        result = restore(load(args.reference), load(args.backup))
        if not result["matches"]:
            print(json.dumps(result, indent=2))
            raise SystemExit(1)
        return result
    except sqlite3.Error:
        raise ValueError("restore_failed") from None


if __name__ == "__main__":
    run(main)
