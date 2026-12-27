"""Resolve every citation against live per-lot visibility. No text in checkpoints."""

from copy import deepcopy
from hashlib import sha256
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from app.review import find
from app.review import references as refs
from app.services import commercial_business as business
from app.services import commercial_v3_volumes as volumes
from app.services import commercial_v4_retrieval as retrieval
from app.services import commercial_work_record as records
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_wave_sales import must

KIND = "wave_reference"
WRITES = {"build", "activate", "undo", "save", "rollback"}
CHUNK = 100


class Anchor(refs.Record):
    address: refs.Address
    paragraph_digest: refs.Hex
    start: int = Field(ge=0)
    end: int = Field(gt=0)


class Old(refs.Record):
    document: refs.Hex
    ref: refs.Hex | None = None
    expected_text: refs.Hex | None = None


class Command(refs.Record):
    action: Literal[
        "search",
        "list",
        "open",
        "locate",
        "amounts",
        "preview",
        "save",
        "rollback",
        "build",
        "activate",
        "undo",
        "manifest",
        "convert",
        "evaluate",
        "compare",
    ]
    lot: refs.Lot
    revision: refs.Hex
    role: find.Role = "presales"
    idempotency_key: str = Field(default="", pattern=r"^[a-zA-Z0-9_-]{8,96}$")
    expected: int = Field(default=0, ge=0)
    address: refs.Address | None = None
    anchor: Anchor | None = None
    legacy: list[Old] = Field(default_factory=list, max_length=500)
    terms: list[find.Term] = Field(default_factory=list, max_length=12)
    mode: Literal["all", "any"] = "all"
    aliases: dict[find.Term, list[find.Term]] | None = Field(
        default=None, max_length=40
    )
    confirmation: refs.Hex | None = None
    offset: int = Field(default=0, ge=0)
    relevant: list[refs.Hex] = Field(default_factory=list, max_length=100)
    semantic: bool = False
    hashes: dict[refs.Hex, refs.Hex] = Field(default_factory=dict, max_length=5000)


def snapshot(db, actor, oid):
    board = volumes.read(db, actor, oid)
    lots = {}
    for v in board["volumes"]:
        if v["block"]:
            continue
        for r in v["rows"]:
            part = v["parts"][r["part"] - 1]
            if not part["readable"]:
                continue
            lots.setdefault(v["lot"], []).append(
                {
                    "text": r["text"],
                    "text_digest": sha256(r["text"].encode()).hexdigest(),
                    "lot": v["lot"],
                    "document": part["digest"],
                    "ref": r["ref"],
                    "event": None,
                    "page": r["page"],
                    "part": r["part"],
                    "status": r["status"],
                    "mandatory": r["mandatory"],
                    "proof_count": len(r.get("response", {}).get("proofs", [])),
                    "frozen": v["frozen"],
                }
            )
    return {
        lot: (find.digest([board["basis"], rows]), rows) for lot, rows in lots.items()
    }


def tree(cmd):
    must(cmd.terms, "query_required", 422)
    return cmd.terms[0] if len(cmd.terms) == 1 else {cmd.mode: cmd.terms}


def book_change(cmd, engine):
    must(cmd.aliases is not None, "aliases_required", 422)
    new = find.Lexicon(
        role=cmd.role, version=engine.book.version + 1, aliases=cmd.aliases
    )
    proposal = find.compare(engine, tree(cmd), new.model_dump())
    must(proposal["status"] == "preview", "alias_collision", 422)
    return new, {
        "added": len(proposal["added"]),
        "removed": len(proposal["removed"]),
        "confirmation": find.digest(
            [cmd.revision, tree(cmd), new.model_dump(), proposal]
        ),
    }


def update(cmd, data, engine, hashes):
    data = deepcopy(data)
    if cmd.action == "save":
        new, preview = book_change(cmd, engine)
        must(preview["confirmation"] == cmd.confirmation)
        data["previous"] = engine.book.aliases
        data["dictionary"] = new.model_dump()
    elif cmd.action == "rollback":
        must("previous" in data)
        data["dictionary"] = {
            "role": cmd.role,
            "version": engine.book.version + 1,
            "aliases": data.pop("previous"),
        }
    elif cmd.action == "build":
        shadow = data.get("shadow", {})
        if shadow.get("revision") != cmd.revision:
            shadow = {"revision": cmd.revision, "hashes": {}}
        start = len(shadow["hashes"])
        must(
            start < len(hashes)
            and shadow["hashes"] == dict(list(hashes.items())[:start])
        )
        shadow["hashes"].update(list(hashes.items())[start : start + CHUNK])
        data["shadow"] = shadow
    elif cmd.action == "activate":
        must(
            data.get("shadow") == {"revision": cmd.revision, "hashes": hashes}
            and hashes
        )
        data["backup"] = data.get("active")
        data["active"] = data.pop("shadow")
    elif cmd.action == "undo":
        must("backup" in data)
        data["active"] = data.pop("backup")
    return data


def inputs(cmd, projects, scope, data, rows):
    corpus = find.Corpus(
        projects=projects, scope=scope, role=cmd.role, dictionary=data.get("dictionary")
    )
    engine = find.Engine(corpus)
    must(engine.rows and engine.state is None, "index_pending")
    features = []
    hints = {
        "sales": ["预算", "预算金额", "budget"],
        "presales": ["必须", "mandatory", "must"],
        "delivery": ["验收", "acceptance"],
        "service": ["服务", "SLA", "响应"],
    }
    # Experience labels are derived only from approved source clauses.
    for r in rows:
        if r["status"] == "approved":
            words = [
                w
                for w in hints[cmd.role]
                if find.normalize(w) in find.normalize(r["text"])
            ]
            if words:
                engine.rows[r["ref"]]["cues"] = {
                    find.term(word) for word in hints[cmd.role]
                }
    if cmd.semantic and cmd.action in {"search", "evaluate"}:
        model = retrieval._model()
        if model and len(rows) <= 64:
            try:
                for row in rows:
                    vec = retrieval.vector(row["text"], model)
                    if vec:
                        features.append((row["ref"], find.unit(vec)))
                queries = {
                    find.term(w): find.unit(v)
                    for w in cmd.terms
                    if (v := retrieval.vector(w, model, query=True))
                }
                if (
                    features
                    and queries
                    and len(
                        {len(v) for _, v in features}
                        | {len(v) for v in queries.values()}
                    )
                    == 1
                ):
                    engine.vectors = queries
                    for ref, v in features:
                        engine.rows[ref]["vector"] = v
            except (OSError, ValueError, RuntimeError, OverflowError):
                engine.vectors = {}
    return engine


def evaluate(cmd, engine, rows, projects, scope, hashes):
    items = {r["ref"]: r for r in rows}

    def preview(address):
        row = items[address["ref"]]
        return {
            "page": row["page"],
            "part": row["part"],
            "status": row["status"],
            "text": row["text"][:220],
        }

    if cmd.action == "open":
        must(cmd.address is not None, "address_v2_required", 422)
        row = engine.rows.get(cmd.address.ref)
        must(row and row["address"] == cmd.address.model_dump(), "address_outdated")
        refs.resolve(projects, row["address"], 0, len(row["text"]))
        return {
            "source": {
                **preview(row["address"]),
                "text": row["text"],
                "address": row["address"],
            }
        }
    if cmd.action == "locate":
        must(cmd.anchor, "anchor_required", 422)
        return {"location": find.locate(engine, cmd.anchor.model_dump())}
    if cmd.action == "evaluate":
        return {
            "calibration": find.score(
                engine, [{"tree": tree(cmd), "relevant": cmd.relevant}]
            )
        }
    if cmd.action == "preview":
        return {"preview": book_change(cmd, engine)[1]}
    if cmd.action == "compare":
        return {
            "difference": {
                key: sorted(values)
                for key, values in (
                    ("added", hashes.keys() - cmd.hashes.keys()),
                    ("removed", cmd.hashes.keys() - hashes.keys()),
                    (
                        "changed",
                        {
                            k
                            for k in cmd.hashes.keys() & hashes.keys()
                            if cmd.hashes[k] != hashes[k]
                        },
                    ),
                )
            }
        }
    if cmd.action == "manifest":
        return {
            "manifest": {
                "schema": "af.ref.2",
                "scope": scope,
                "hashes": hashes,
                "citations": [r["address"] for r in engine.rows.values()],
                "impact": {
                    "frozen": any(r["frozen"] for r in rows),
                    "proof_links": sum(r["proof_count"] for r in rows),
                    "destruction_allowed": False,
                    "external_dependencies": "unverified",
                },
            }
        }
    if cmd.action == "convert":
        must(cmd.legacy, "migration_input_required", 422)
        return {
            "conversion": refs.plan(
                {
                    "projects": projects,
                    "legacy": [
                        {
                            **old.model_dump(),
                            **{k: v for k, v in scope.items() if k != "revision"},
                        }
                        for old in cmd.legacy
                    ],
                }
            )
        }
    if cmd.action == "amounts":
        result = find.amounts(engine)
        hits = result.pop("values")
        result["status"] = "matched" if hits else "no_match"
    elif cmd.action == "list":
        result = {"status": "matched"}
        hits = [{"address": r["address"]} for r in engine.rows.values()]
    else:
        result = engine.search(tree(cmd), anchors=True)
        hits = result.pop("hits")
        if not hits and len(cmd.terms) > 1 and cmd.mode == "all":
            result["suggested_any"] = len(engine.search({"any": cmd.terms})["hits"])
    return {
        **result,
        "total": len(hits),
        "offset": cmd.offset,
        "hits": [
            {**h, **preview(h["address"])} for h in hits[cmd.offset : cmd.offset + 12]
        ],
    }


def review(db, actor, oid, cmd=None):
    opp = business._opportunity(db, actor, oid, "reviewer")
    writing = cmd and cmd.action in WRITES
    if writing:
        require_open_space(db, opp.space_id)
        locked_opp(db, actor, oid)
        db.refresh(opp)
        must(cmd.idempotency_key, "request_key_required", 422)
    lots = snapshot(db, actor, oid)
    header = {
        "lots": [
            {"lot": lot, "revision": rev, "count": len(items)}
            for lot, (rev, items) in lots.items()
        ]
    }
    if not cmd:
        return header
    must(cmd.lot in lots, "volume_grant", 403)
    revision, rows = lots[cmd.lot]
    must(revision == cmd.revision, "revision_changed")
    ids = {"space_id": str(opp.space_id), "project_id": str(oid)}
    scope = {**ids, "lot": cmd.lot, "revision": revision}
    projects = [
        {
            **ids,
            "ledger": {
                "entries": rows,
                "can_rebuild": True,
                "index_verified": True,
                "snapshot": revision,
            },
        }
    ]
    key = find.digest([str(actor.user_id), str(oid), cmd.lot, cmd.role])
    docs = records.documents(db, actor, opp.space_id, KIND, oid, object_key=key)
    doc = docs[0] if docs else {"data": {}, "revision": 0}
    data = doc["data"]
    try:
        engine = inputs(cmd, projects, scope, data, rows)
        hashes = {k: find.digest(r["address"]) for k, r in sorted(engine.rows.items())}
        if writing:
            records.write(
                db,
                actor,
                space_id=opp.space_id,
                opportunity_id=oid,
                kind=KIND,
                object_key=key,
                command=cmd,
                expected=cmd.expected,
                create_data=lambda _, old: update(cmd, old, engine, hashes),
            )
            db.expire_all()
            return review(
                db, actor, oid, cmd.model_copy(update={"action": "list", "offset": 0})
            )
        active = data.get("active") or {}
        verified = active == {"revision": revision, "hashes": hashes}
        if verified:
            engine.rows = {ref: engine.rows[ref] for ref in active["hashes"]}
        result = evaluate(cmd, engine, rows, projects, scope, hashes)
    except ValueError:
        raise HTTPException(422, {"code": "invalid_or_out_of_scope"}) from None
    db.expire_all()
    latest = snapshot(db, actor, oid)
    must(cmd.lot in latest, "volume_grant", 403)
    must(latest[cmd.lot][0] == revision, "revision_changed")
    header["lots"] = [
        {"lot": lot, "revision": rev, "count": len(items)}
        for lot, (rev, items) in latest.items()
    ]
    shadow = data.get("shadow", {})
    return {
        **header,
        **result,
        "expected": doc["revision"],
        "dictionary": engine.book.model_dump(),
        "can_restore": "previous" in data,
        "semantic": bool(engine.vectors),
        "index": {
            "active": verified,
            "undo": "backup" in data,
            "complete": len(shadow["hashes"])
            if shadow.get("revision") == revision
            else 0,
            "size": len(hashes),
            "batch": CHUNK,
        },
    }
