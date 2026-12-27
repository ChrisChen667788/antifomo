"""Per-opportunity source decisions, invalidations and rebuildable impact projection.

Never return an indexed entry without re-reading its source under the caller's identity.
"""

from copy import deepcopy
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.core.config import get_settings
from app.models.commercial_reference import CommercialReference as Mapping
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_business as business
from app.services import commercial_reference_candidates as source
from app.services import commercial_reference_inventory as inventory
from app.services import commercial_reference_preview as preview
from app.services import commercial_work_record as records
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

KIND = "project_source_register"
Hash = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class Edit(StrictModel):
    action: Literal[
        "propose",
        "approve",
        "uncertain",
        "retract",
        "correct",
        "withdraw",
        "resume",
        "rebuild",
    ]
    expected_revision: int = Field(ge=0, strict=True)
    snapshot: Hash
    idempotency_key: str = Field(min_length=1, max_length=120)
    target: Hash
    choice: Hash | None = None
    sequence: int | None = Field(default=None, ge=1, le=2147483647, strict=True)
    reason: str = Field(min_length=1, max_length=500)


class Read(StrictModel):
    ref: Hash
    start: int = Field(ge=0, strict=True)
    end: int = Field(ge=1, strict=True)
    expected_text: Hash
    page: int | None = Field(default=None, strict=True, ge=1)
    column: int | None = Field(default=None, strict=True, ge=1)


def fail(code="reference_plan_changed"):
    raise HTTPException(409, {"code": code})


def state(db, actor, sid, oid):
    result = records.documents(db, actor, sid, KIND, oid, object_key=str(oid))
    return (result[0]["revision"], result[0]["data"]) if result else (0, {})


def choices(item, book):
    if item["reason"] != "conflict_document":
        return []
    files = book.get("coverage", {}).get("files", [])
    rows = {r["line"]: r for r in book["rows"]}
    place = rows[item["line"]].get("location", "")
    if not files or not place or not item["lot"]:
        return []
    names = [f.get("filename") for f in files]
    hashes = [source._hash(f.get("digest")) for f in files]
    if (
        not all(names)
        or not all(hashes)
        or len(set(hashes)) != len(files)
        or digest(hashes) != book.get("sha256")
        or any(type(f.get("rows")) != int or f["rows"] < 0 for f in files)
        or sum(f["rows"] for f in files) != len(rows)
    ):
        return []
    out = []
    start = 0
    for f in files:
        end = start + f["rows"]
        prefix = f["filename"] + " · "
        if (
            names.count(f["filename"]) > 1
            and place.startswith(prefix)
            and place[len(prefix) :].strip()
        ):
            out.append(
                {
                    "file": f["filename"],
                    "digest": f["digest"],
                    "from": start + 1,
                    "to": end,
                    "matches": start < item["line"] <= end,
                    "location": place,
                }
            )
        start = end
    return out if len(out) > 1 else []


def candidates(board, data):
    books = {b["id"]: b for b in board["books"]}
    items = source.candidates(board)
    for item in items:
        key = item["legacy_key"]
        book = books[item["book_id"]]
        options = choices(item, book)
        seal = digest([board["basis"], item, options])
        decision = data.get("decisions", {}).get(key, {})
        if decision.get("seal") != seal:
            decision = {}
        selected = next(
            (
                o
                for o in options
                if o["matches"] and o["digest"] == decision.get("choice")
            ),
            None,
        )
        if (
            selected
            and decision.get("state") == "approved"
            and decision["by"] != decision["reviewer"]
        ):
            item.update(
                document_digest=selected["digest"],
                reason="",
                location=selected["location"],
            )
        item.update(choices=options, seal=seal, decision=decision)
    return items


def live_candidates(db, actor, sid, oid, board):
    return candidates(board, state(db, actor, sid, oid)[1])


def ensure_live(data, documents):
    if set(documents).intersection(data.get("events", {})):
        fail("reference_withdrawn")


def _scope(db, actor, oid, cmd):
    if not get_settings().commercial_reference_rehearsal:
        raise HTTPException(404, {"code": "reference_preview_disabled"})
    role = (
        "owner"
        if cmd and cmd.action in {"approve", "correct", "withdraw", "resume", "rebuild"}
        else "editor"
    )
    sid = business._opportunity(db, actor, oid, role).space_id
    if cmd:
        require_open_space(db, sid)
    board = inventory.read(db, actor, oid)
    if board["closed"]:
        fail()
    return sid, role, board


def _catalog(db, actor, sid, oid, board, data):
    known = {
        r.id: r
        for r in db.scalars(
            select(Mapping)
            .where(
                Mapping.space_id == sid,
                Mapping.project_id == oid,
                Mapping.basis == board["basis"],
            )
            .execution_options(populate_existing=True)
        )
    }
    by_key = {r.legacy_key: r for r in known.values()}
    entries = []
    spans = {}
    damaged = False

    def add(values, entry):
        nonlocal damaged
        old = by_key.get(values["legacy_key"])
        if not old:
            return
        if any(getattr(old, k) != v for k, v in values.items()):
            damaged = True
            return
        if (
            entry.get("text")
            and sha256(entry["text"].strip().encode()).hexdigest() != old.text_digest
            and sha256(entry["text"].encode()).hexdigest() != old.text_digest
        ):
            damaged = True
            return
        entries.append(
            {
                **entry,
                "ref": old.id,
                "document": old.document_digest,
                "text_digest": old.text_digest,
            }
        )

    items = candidates(board, data)
    rows = {(b["id"], r["line"]): r for b in board["books"] for r in b["rows"]}
    disputes = []
    for item in items:
        row = rows[item["book_id"], item["line"]]
        label = {
            "lot": item["lot"],
            "line": item["line"],
            "location": item["location"],
            "text": row["text"],
        }
        if item["choices"]:
            disputes.append(
                {
                    **label,
                    "key": item["legacy_key"],
                    "options": item["choices"],
                    "decision": item["decision"],
                    "seal": item["seal"],
                }
            )
        if not item["reason"]:
            add(
                preview._values(sid, oid, board["basis"], item),
                {
                    **label,
                    "kind": "bid",
                    "page": row.get("page"),
                    "assigned": bool(row.get("owner")),
                    "status": row.get("status"),
                },
            )
    # Individual providers must re-authorize the underlying object. A restricted
    # provider contributes no metadata, even when its old references are indexed.
    incomplete = False
    for name in ("formal", "notice"):
        try:
            if name == "formal":
                from app.services.commercial_formal_candidates import collect
            else:
                from app.services.commercial_notice_candidates import collect
            raw = collect(db, actor, oid, reading=True)
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409):
                raise
            incomplete = True
            continue
        for r in raw:
            norm = inventory._normalize(name, [r])[0]
            if norm["reason"]:
                continue
            v = {
                "space_id": sid,
                "project_id": oid,
                "basis": board["basis"],
                "legacy_key": norm["legacy_key"],
                **{k: norm[k] for k in inventory.FIELDS},
            }
            v["id"] = digest(
                ["inventory-ref-v1", {k: str(val) for k, val in v.items()}]
            )
            if r.get("span"):
                spans[r["span"]] = v["id"]
            add(
                v,
                {
                    "kind": r["source_kind"],
                    "lot": r.get("package", ""),
                    "location": r.get("position", ""),
                    "text": r.get("excerpt", ""),
                    "line": None,
                    "assigned": False,
                    "status": None,
                },
            )
    if spans:
        from app.services import commercial_dealroom as deals

        try:
            info = deals.read(db, actor, oid)
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409):
                raise
            incomplete = True
        else:
            decision = info.get("decision") or {}
            by_ref = {r["ref"]: r for r in entries}
            for name in ("tasks", "matters", "trials", "receipts"):
                for obj in decision.get(name, []):
                    match = by_ref.get(spans.get(obj.get("span_id")))
                    if (
                        match
                        and obj.get("valid")
                        and obj.get("source_revision") == info["source_revision"]
                    ):
                        match.setdefault("actions", []).append(
                            {"kind": name, "id": obj["id"]}
                        )
    entries.sort(key=lambda r: (r["kind"], r["lot"], r["line"] or 0, r["location"], r["ref"]))
    return disputes, entries, damaged, incomplete


def projection(entries):
    index = {}
    for r in entries:
        index.setdefault(r["document"], []).append(r["ref"])
    return index


def read(db, actor, oid, reader=None, cmd=None):
    sid, role, board = _scope(db, actor, oid, cmd)
    revision, data = state(db, actor, sid, oid)
    disputes, entries, damaged, incomplete = _catalog(db, actor, sid, oid, board, data)
    events = data.get("events", {})
    index = projection(entries)
    snapshot = digest(
        [
            str(oid),
            str(actor.user_id),
            board["revision"],
            board["basis"],
            revision,
            disputes,
            index,
            damaged,
            incomplete,
            [digest(r) for r in entries],
        ]
    )
    current = {r["ref"]: r for r in entries}
    if reader:
        r = current.get(reader.ref)
        if not r:
            raise HTTPException(404, {"code": "reference_unavailable"})
        ensure_live(data, [r["document"]])
        if (
            not r["text"]
            or reader.expected_text != r["text_digest"]
            or not reader.start < reader.end <= len(r["text"])
        ):
            fail("reference_location_changed")
        if reader.page is not None and r.get("page") != reader.page:
            fail("reference_location_changed")
        if reader.column is not None:
            cells = r["text"].split("\t")
            offset = sum(len(c) + 1 for c in cells[: reader.column - 1])
            if (
                len(cells) < 2
                or reader.column > len(cells)
                or reader.start < offset
                or reader.end > offset + len(cells[reader.column - 1])
            ):
                fail("reference_location_changed")
        return {
            **r,
            "start": reader.start,
            "end": reader.end,
            "selection": r["text"][reader.start : reader.end],
            "related": [
                {k: x[k] for k in ("kind", "lot", "line", "assigned", "status", "ref")}
                for x in entries
                if x["document"] == r["document"]
            ],
        }
    if not cmd:
        return {
            "revision": revision,
            "snapshot": snapshot,
            "disputes": disputes,
            "index_verified": not damaged
            and not incomplete
            and data.get("index") == index,
            "can_rebuild": not damaged and not incomplete,
            "entries": [
                {
                    **r,
                    "event": (
                        {
                            k: v
                            for k, v in events[r["document"]].items()
                            if k in ("action", "sequence", "processed", "total")
                        }
                        if r["document"] in events
                        else None
                    ),
                }
                for r in entries
            ],
        }
    who = str(actor.user_id)

    def apply(_, old):
        if snapshot != cmd.snapshot or not cmd.reason.strip():
            fail()
        value = deepcopy(old)
        if cmd.action == "rebuild":
            if cmd.target != snapshot or damaged or incomplete:
                fail("reference_projection_incomplete")
            value["index"] = index
        elif cmd.action in ("correct", "withdraw", "resume"):
            r = current.get(cmd.target)
            if not r or cmd.sequence is None:
                fail()
            document = r["document"]
            log = value.setdefault("events", {})
            event = log.get(document, {})
            if cmd.action == "resume":
                if cmd.sequence != event.get("sequence") or not event.get("pending"):
                    fail()
                for ref in event["pending"][:80]:
                    value.setdefault("invalid", {})[ref] = cmd.sequence
                event["pending"] = event["pending"][80:]
                event["processed"] = event["total"] - len(event["pending"])
            elif cmd.sequence > event.get("sequence", 0):
                ids = index[document]
                for ref in ids[:80]:
                    value.setdefault("invalid", {})[ref] = cmd.sequence
                log[document] = {
                    "sequence": cmd.sequence,
                    "action": cmd.action,
                    "total": len(ids),
                    "processed": min(80, len(ids)),
                    "pending": ids[80:],
                }
            else:
                fail("reference_sequence_old")
        else:
            row = next((r for r in disputes if r["key"] == cmd.target), None)
            if not row:
                fail()
            existing = row["decision"]
            decisions = value.setdefault("decisions", {})
            if cmd.action == "approve":
                if existing.get("state") != "pending" or who == existing["by"]:
                    fail("reference_independent_review_required")
                decisions[cmd.target] = {
                    **existing,
                    "state": "approved",
                    "reviewer": who,
                }
            elif cmd.action == "propose":
                if not any(
                    o["digest"] == cmd.choice and o["matches"] for o in row["options"]
                ):
                    fail("reference_choice_conflict")
                decisions[cmd.target] = {
                    "state": "pending",
                    "by": who,
                    "choice": cmd.choice,
                    "seal": row["seal"],
                }
            else:
                decisions[cmd.target] = {
                    "state": cmd.action,
                    "by": who,
                    "seal": row["seal"],
                }
        value["last"] = {
            "target": cmd.target,
            "action": cmd.action,
            "by": who,
            "reason": cmd.reason.strip(),
        }
        return value

    records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=oid,
        kind=KIND,
        object_key=str(oid),
        command=cmd,
        expected=cmd.expected_revision,
        role=role,
        create_data=apply,
    )
    return read(db, actor, oid)
