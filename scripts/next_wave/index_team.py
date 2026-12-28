"""Candidate keyword partitions, per authorized session and lot, one worker only."""

from collections import OrderedDict, defaultdict
from dataclasses import dataclass, replace
from secrets import token_hex
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import UUID

from app.api.commercial_bidroom import DB, Actor, BidRoute
from app.review import find
from app.review.references import Hex, Lot, Record
from app.services import commercial_business as business
from app.services import commercial_wave_evidence as evidence
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab", route_class=BidRoute
)


class Input(Record):
    action: Literal["search", "edit", "stage", "activate", "undo", "discard"]
    lot: Lot
    revision: Hex
    tree: str | dict
    change: dict | None = None
    generation: str = Field(default="", pattern=r"^(?:[a-f0-9]{32})?$")


def grams(value, n):
    return {value[i : i + n] for i in range(len(value) - n + 1)}


def tokens(text):
    normalized = find.normalize(text)
    return {find.digest(g) for n in (1, 2) for g in grams(normalized, n)}


def hashes(rows):
    return {r["ref"]: find.digest(r) for r in rows}


def changes(before, after):
    return {
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "changed": sorted(
            k for k in before.keys() & after.keys() if before[k] != after[k]
        ),
    }


@dataclass(frozen=True)
class Partition:
    basis: str
    postings: dict
    fingerprints: dict

    @classmethod
    def build(cls, basis, rows):
        table = defaultdict(set)
        if sum(len(r["text"]) for r in rows) > 180000:
            raise HTTPException(413, "partition_limit")
        for row in rows:
            for k in tokens(row["text"]):
                table[k].add(row["ref"])
        return cls(basis, dict(table), hashes(rows))

    def verify(self, rows):
        if self.fingerprints != hashes(rows):
            return False
        # Independent reverse read. A missing or superfluous posting must block publication.
        reverse = defaultdict(set)
        for k, refs in self.postings.items():
            for ref in refs:
                reverse[ref].add(k)
        return set(reverse) == set(self.fingerprints) and all(
            reverse[row["ref"]] == tokens(row["text"]) for row in rows
        )

    def select(self, terms):
        result = set()
        for term in terms:
            parts = grams(term, min(len(term), 2))
            buckets = [self.postings.get(find.digest(g), set()) for g in parts]
            result.update(set.intersection(*buckets))
        return result


@dataclass(frozen=True)
class Slot:
    active: Partition | None = None
    shadow: Partition | None = None
    previous: Partition | None = None
    generation: str = ""
    created: float = 0


class Catalog:
    def __init__(self):
        self.lock = Lock()
        self.slots = OrderedDict()

    def read(self, key):
        with self.lock:
            for k in list(self.slots):
                if monotonic() - self.slots[k].created > 900:
                    del self.slots[k]
            return self.slots.get(key, Slot())

    def publish(self, key, old, new):
        with self.lock:
            if self.slots.get(key, Slot()).generation != old.generation:
                raise HTTPException(409, "index_generation_changed")
            if new is None:
                self.slots.pop(key, None)
                return Slot()
            result = replace(new, generation=token_hex(16), created=monotonic())
            self.slots[key] = result
            self.slots.move_to_end(key)
            if len(self.slots) > 12:
                self.slots.popitem(last=False)
            return result


def query(rows, tree, partition):
    terms = set(find.parse_tree(tree))
    group = partition.select(terms) if partition else None
    union = set()
    matched = []
    for row in rows:
        if group is not None and row["ref"] not in group:
            continue
        text = find.normalize(row["text"])
        found = {word for word in terms if word in text}
        union.update(found)
        if find.satisfies(tree, found):
            matched.append(row["ref"])
    return {
        "refs": matched,
        "status": "matched"
        if matched
        else "filter_conflict"
        if find.satisfies(tree, union)
        else "no_match",
    }


def view(cmd, scope, rows, slot):
    if slot.generation != cmd.generation and cmd.action not in ("search", "edit"):
        raise HTTPException(409, "index_generation_changed")
    tree = cmd.tree
    find.parse_tree(tree)
    edit = None
    if cmd.action == "edit":
        edit = find.edit(scope, tree, cmd.change or {})
        tree = edit["tree"]
    old = slot.active
    if cmd.action == "discard":
        return None, {"status": "discarded", "refs": []}
    if cmd.action == "stage":
        slot = replace(slot, shadow=Partition.build(cmd.revision, rows))
    if cmd.action in ("activate", "undo"):
        candidate = slot.shadow if cmd.action == "activate" else slot.previous
        if (
            not candidate
            or candidate.basis != cmd.revision
            or not candidate.verify(rows)
        ):
            raise HTTPException(409, "rebuild_required")
        if query(rows, tree, None) != query(rows, tree, candidate):
            raise HTTPException(409, "dual_read_mismatch")
        rollback = (
            old
            if cmd.action == "activate" and old and old.basis == cmd.revision
            else None
        )
        slot = Slot(active=candidate, previous=rollback)
    ready = bool(slot.active and slot.active.basis == cmd.revision)
    result = query(rows, tree, slot.active if ready else None)
    if not ready and result["status"] == "no_match":
        result["status"] = "index_pending"
    result.update(
        scope=scope,
        base=find.digest([scope, tree]),
        tree=tree,
        undo=edit["undo"] if edit else None,
        read_from="active" if ready else "live_fallback",
        rebuilding=bool(slot.shadow),
        can_undo=slot.previous is not None,
    )
    if old and old.basis != cmd.revision:
        result["changes"] = changes(old.fingerprints, hashes(rows))
    return slot, result


@router.post("/index")
def endpoint(oid: UUID, cmd: Input, db: DB, actor: Actor, request: Request):
    opp = business._opportunity(db, actor, oid, "reviewer")
    scope = {
        "space_id": str(opp.space_id),
        "project_id": str(oid),
        "lot": cmd.lot,
        "revision": cmd.revision,
    }
    catalog = request.app.state.index_catalog
    key = (actor.session_id, actor.user_id, opp.space_id, oid, cmd.lot)
    snap = evidence.snapshot(db, actor, oid)
    if cmd.lot not in snap:
        raise HTTPException(403, "volume_grant")
    rev, rows = snap[cmd.lot]
    if rev != cmd.revision:
        raise HTTPException(409, "refresh_revision")
    old = catalog.read(key)
    try:
        updated, result = view(cmd, scope, rows, old)
    except (ValueError, RecursionError):
        raise HTTPException(422, "invalid_tree_or_edit") from None
    db.expire_all()
    latest = evidence.snapshot(db, actor, oid)
    if cmd.lot not in latest:
        raise HTTPException(403, "volume_grant")
    after, current = latest[cmd.lot]
    if rev != after:
        raise HTTPException(
            409,
            {
                "code": "revision_changed",
                "changes": changes(hashes(rows), hashes(current)),
                "basis": after,
            },
        )
    visible = catalog.publish(key, old, updated) if updated is not old else old
    return {**result, "generation": visible.generation}
