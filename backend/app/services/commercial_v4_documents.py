"""Project-bound provenance, human correction and offline page inspection."""

import base64
import json
import re
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from fastapi import HTTPException

from app.services import commercial_bidroom as bids
from app.services import commercial_v3_volumes as volumes
from app.services import commercial_v4_documents_extraction as extraction
from app.services import commercial_v4_ocr_guard as guard
from app.services import commercial_v4_retrieval as retrieval
from app.services import commercial_work_record as records
from app.services.commercial_bidroom import ensure, ticket, valid
from app.services.commercial_list_scope import project_list
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

KIND = "v4_document_inspection"
EXCEPTION = re.compile(
    r"除非|但是|仅当|例外|unless|except|provided that|however", re.IGNORECASE
)
RISK = re.compile(r"\d|金额|印章|签章|日期|USD|CNY|GBP|EUR|[$€¥]", re.IGNORECASE)
REFERENCE = re.compile(
    r"(?:附件|附录|annex|appendix)\s*([一二三四五六七八九十A-Za-z0-9-]+)", re.IGNORECASE
)
MAX_AGE = timedelta(hours=24)


def load(ctx, basis):
    docs = records.documents(
        ctx.db,
        ctx.actor,
        ctx.opp.space_id,
        KIND,
        ctx.oid,
        object_key=volumes._key(ctx.oid, basis),
    )
    if not docs:
        return 0, {}
    ctx.watch(docs[0]["id"], docs[0]["revision"])
    return docs[0]["revision"], docs[0]["data"]


def _allowed(ctx, auth, linked, basis):
    now = bids.clock()
    feed = volumes._current(ctx, linked, now)
    _, state = volumes._load(ctx, basis)
    return {
        k: v
        for k, v in volumes._active(state.get("volumes", {})).items()
        if not bids.freeze(v, auth, feed, now, basis, ctx.opp.stage)
    }


def _active(state, allowed, auth):
    source = state.get("documents", {})
    replaced = {doc.get("replaces") for doc in source.values()}
    return {
        key: d
        for key, d in source.items()
        if key not in replaced and d["volume"] in allowed and valid(auth, d["author"])
    }


def _current_rows(active, auth):
    for doc in active.values():
        for row in doc["rows"]:
            if row.get("ocr") and not valid(auth, row["ocr"]):
                continue
            overlay = row.get("correction")
            approved = bool(
                overlay
                and valid(auth, overlay["author"])
                and valid(auth, overlay.get("review"))
                and guard.verified(doc, row)
            )
            effective = overlay["value"] if approved else row["text"]
            yield doc, row, effective, approved


def _graph(rows, state, auth):
    edges = {}
    for source, entry in state.get("edges", {}).items():
        if source in rows and entry["target"] in rows and valid(auth, entry["author"]):
            edges[source] = entry
    return edges


def trail(edges, start):
    visited = [start]
    while visited[-1] in edges:
        edge = edges[visited[-1]]
        if edge["target"] in visited:
            return visited, "cycle"
        if len(visited) >= 8:
            return visited, "depth"
        visited.append(edge["target"])
    return visited, None


def _visible(doc, row, effective, approved, active, edges, vol):
    ref = row["ref"]
    chain, issue = trail(edges, ref)
    token = REFERENCE.search(effective)
    candidates = []
    if token:
        for other in active.values():
            if other["volume"] != doc["volume"] or other["id"] == doc["id"]:
                continue
            match = REFERENCE.search(other["name"])
            if match and match[1].casefold() == token[1].casefold():
                candidates.append(other["id"])
    usable = row["mode"] in {"text", "inserted"} or approved and row["mode"] == "ocr"
    # Exact extraction identity only. Equal prose on another page is not a dependency.
    linked_line = None
    if doc.get("part") and row.get("page") and row["mode"] == "text":
        part = vol["parts"][doc["part"] - 1]
        page = part["start"] + row["page"] - 1
        linked_line = next(
            (
                r
                for r in vol["rows"]
                if r["part"] == doc["part"]
                and r["page"] == page
                and r["location"] == row["location"]
                and r["text"] == row["text"]
            ),
            None,
        )
    edge = edges.get(ref)
    impact = (
        None
        if not linked_line
        else {
            "ref": linked_line["ref"],
            "response": "response" in linked_line,
            "review": "review" in linked_line,
            "handoff": vol.get("handoff", {}).get("checksum"),
        }
    )
    return {
        **row,
        "effective": effective,
        "verified": approved,
        "usable": bool(usable and not (edge and edge["action"] == "supersede")),
        "chain": chain,
        "issue": issue,
        "edge": edge,
        "impact": impact,
        "candidates": candidates,
    }


def _documents(state, allowed, auth):
    active = _active(state, allowed, auth)
    visible = list(_current_rows(active, auth))
    edges = _graph({r["ref"] for _, r, _, _ in visible}, state, auth)
    result = {key: {**d, "rows": []} for key, d in active.items()}
    joined = {edge["target"] for edge in edges.values() if edge["action"] == "join"}
    for doc, row, value, approved in visible:
        view = _visible(
            doc, row, value, approved, active, edges, allowed[doc["volume"]]
        )
        if row["mode"] == "ocr":
            check = guard.assess(doc, row)
            view.update(
                inspection=check, manual=bool(row.get("manual") or check["flags"])
            )
        if row["ref"] in state.get("edges", {}) and row["ref"] not in edges:
            # Loss of a later edition or of its approver must not revive a superseded claim.
            view.update(usable=False, issue="unavailable")
        if row["ref"] in joined:
            view.update(usable=False, issue="repeated_header")
        if (
            row.get("page")
            and row["mode"] == "text"
            and doc["pages"][row["page"] - 1]["status"] != "read"
        ):
            view.update(usable=False, issue="page_uncertain")
        result[doc["id"]]["rows"].append(view)
    return list(result.values())


def read(db, actor, oid, cmd=None):
    with project_list(db, actor, oid) as ctx:
        auth, linked, basis = bids.source(ctx)
        allowed = _allowed(ctx, auth, linked, basis)
        revision, state = load(ctx, basis)
        result = {
            "basis": basis,
            "revision": revision,
            "documents": _documents(state, allowed, auth),
            "timezone": {"GB": "Europe/London", "SG": "Asia/Singapore"}.get(
                linked.get("market"), "Asia/Shanghai"
            ),
            "renderer": bool(extraction.renderer()),
            "roles": sorted(auth.roles),
        }
        search = state.get("retrieval", {})
        result["retrieval"] = retrieval.summary(search, result, auth, oid)
        if cmd:
            ensure(cmd.basis == basis and revision == cmd.expected_revision, "revision")
            if cmd.action == "search":
                result["search"] = retrieval.query(
                    cmd, search, result, auth, bids.clock()
                )
            else:
                result["evaluation"] = retrieval.evaluate(search, result, auth, oid)
        bids.reconfirm(ctx, auth, basis)
        return result


def _check_binding(cmd, active, allowed):
    volume = allowed.get(str(cmd.volume))
    ensure(volume, "volume_changed")
    name = bids._file_key(cmd.name)
    if cmd.action == "index":
        if cmd.replaces:
            old = active.get(str(cmd.replaces))
            ensure(old and old["volume"] == str(cmd.volume), "volume_changed")
        ensure(
            not any(
                d["digest"] == cmd.digest and d["volume"] == str(cmd.volume)
                for d in active.values()
            ),
            "document_duplicate",
        )
        if name.endswith(".pdf"):
            part = next(
                (
                    p
                    for p in volume["parts"]
                    if p["digest"] == cmd.digest and p["name"] == cmd.name
                ),
                None,
            )
            ensure(part, "document_changed")
            return part
    else:
        doc = active.get(str(cmd.document))
        ensure(
            doc
            and doc["volume"] == volume["id"]
            and doc["digest"] == cmd.digest
            and doc["name"] == cmd.name
            and 1 <= cmd.page <= len(doc["pages"]),
            "document_changed",
        )
        return doc["pages"][cmd.page - 1]


def _prepare(db, actor, oid, cmd):
    with project_list(db, actor, oid) as ctx:
        auth, linked, basis = bids.source(ctx)
        require_open_space(db, ctx.opp.space_id)
        rev, state = load(ctx, basis)
        ensure(cmd.basis == basis and rev == cmd.expected_revision, "revision")
        allowed = _allowed(ctx, auth, linked, basis)
        target = _check_binding(cmd, _active(state, allowed, auth), allowed)
        stamp = ticket(
            auth,
            str(actor.user_id),
            volumes.ALL if cmd.action == "page" else volumes.WRITERS,
        )
    db.rollback()
    try:
        raw = base64.b64decode(cmd.content, validate=True)
    except ValueError:
        raise HTTPException(422, {"code": "bidroom_document_invalid"}) from None
    ensure(0 < len(raw) <= bids.documents.MAX_BYTES, "document_size", 413)
    ensure(sha256(raw).hexdigest() == cmd.digest, "document_changed")
    if cmd.action == "index":
        ensure(volumes.SLOTS.acquire(blocking=False), "volume_busy", 429)
        try:
            result = extraction.extract(cmd.name, raw)
        finally:
            volumes.SLOTS.release()
        if target:
            ensure(
                len(result["pages"]) == target["end"] - target["start"] + 1,
                "inspection_page",
                422,
            )
    else:
        result = extraction.page(raw, cmd.page, target["rotation"], cmd.action == "ocr")
    return stamp, result


def _index(cmd, state, target, stamp, result):
    key = str(uuid4())
    docs = state.setdefault("documents", {})
    ensure(len(docs) < 48, "volume_limit", 413)
    for n, row in enumerate(result["rows"], 1):
        row["ref"] = digest([key, cmd.digest, extraction.VERSION, n, row["location"]])
    docs[key] = {
        **result,
        "id": key,
        "volume": str(cmd.volume),
        "author": stamp,
        "digest": cmd.digest,
        "name": cmd.name,
        "indexed_at": bids.clock().isoformat(),
        "part": target and target["part"],
        "version": extraction.VERSION,
        "replaces": str(cmd.replaces) if cmd.replaces else None,
    }


def _mount(cmd, state, stamp, result):
    doc = state["documents"][str(cmd.document)]
    existing = [r for r in doc["rows"] if r["page"] == cmd.page]
    if cmd.action == "ocr":
        ensure(not any(r["mode"] == "ocr" for r in existing), "inspection_duplicate")
        ensure(result["lines"], "inspection_unavailable", 422)
        for n, line in enumerate(result["lines"], 1):
            doc["rows"].append(
                {
                    **line,
                    "mode": "ocr",
                    "ocr": stamp,
                    "engine": result["version"],
                    "page": cmd.page,
                    "location": f"OCR {cmd.page}.{n}",
                    "confidence": guard.confidence(line.get("confidence")),
                    "manual": guard.confidence(line.get("confidence")) < 0.85
                    or bool(RISK.search(line["text"])),
                    "ref": digest([doc["id"], cmd.page, "ocr", n, result["version"]]),
                }
            )
    else:
        for row in existing:
            if row["mode"] != "text":
                continue
            matches = [item for item in result["lines"] if item["text"] == row["text"]]
            # Duplicate text and parser disagreements cannot yield a trustworthy box.
            row["bbox"] = (
                matches[0]["bbox"]
                if len(matches) == 1
                and sum(r["text"] == row["text"] for r in existing) == 1
                else []
            )
            row["words"] = matches[0].get("words", []) if row["bbox"] else []
            row["engine"] = result["version"]


def _edit(cmd, state, active, stamp, auth):
    rows = {r["ref"]: (d, r) for d, r, _, _ in _current_rows(active, auth)}
    ensure(cmd.ref in rows, "volume_ref")
    doc, row = rows[cmd.ref]
    if cmd.action in {"correct", "verify"}:
        ensure(row["mode"] == "ocr", "inspection_original", 422)
        now = bids.clock()
        if cmd.action == "correct":
            ensure(not bids.documents.CONTROLS.search(cmd.value), "controls", 422)
            row["correction"] = {
                "id": str(uuid4()),
                "value": cmd.value,
                "reason": cmd.reason,
                "author": stamp,
                "at": now.isoformat(),
            }
        else:
            proposal = row.get("correction")
            ensure(
                proposal
                and proposal["id"] == str(cmd.proposal)
                and valid(auth, proposal["author"])
                and not proposal.get("review")
                and now < bids.deadline(proposal["at"]) + MAX_AGE,
                "inspection_expired",
            )
            ensure(proposal["author"]["actor"] != stamp["actor"], "separate", 403)
            check = guard.assess(doc, row)
            ensure(not check["blocked"], "inspection_ocr_uncertain", 422)
            if check["required"]:
                ensure(cmd.source_check == check["proof"], "inspection_ocr_source", 422)
                ensure(
                    cmd.checked_facts.split() == check["corrected"],
                    "inspection_ocr_facts",
                    422,
                )
            proposal["review"] = {**stamp, "at": now.isoformat(), "reason": cmd.reason}
            if check["required"]:
                proposal["review"]["source_check"] = check["proof"]
        return
    ensure(
        cmd.target in rows
        and rows[cmd.target][0]["volume"] == doc["volume"]
        and cmd.target != cmd.ref,
        "volume_ref",
    )
    edges = state.setdefault("edges", {})
    if cmd.action in {"unlink", "split"}:
        edge = edges.get(cmd.ref)
        ensure(
            edge
            and edge["target"] == cmd.target
            and (cmd.action == "split") == (edge["action"] == "join"),
            "inspection_edge",
        )
        ensure(edge["action"] != "supersede" or stamp["job"] == "manager", "job", 403)
        del edges[cmd.ref]
        return
    ensure(cmd.ref not in _graph(rows, state, auth), "inspection_edge")
    target = rows[cmd.target][1]
    if cmd.action == "supersede":
        ensure(
            cmd.published
            and cmd.published <= bids.clock()
            and row["mode"] in {"text", "inserted"}
            and target["mode"] in {"text", "inserted"},
            "inspection_source",
            422,
        )
    if cmd.action == "join":
        ensure(
            same_header(doc, row, rows[cmd.target][0], target), "inspection_table", 422
        )
    edges[cmd.ref] = {
        "target": cmd.target,
        "action": cmd.action,
        "reason": cmd.reason,
        "author": stamp,
        "published": cmd.published and cmd.published.isoformat(),
    }
    ensure(not trail(_graph(rows, state, auth), cmd.ref)[1], "inspection_cycle")


def same_header(doc, row, other, target):
    if (
        doc["id"] != other["id"]
        or not row.get("page")
        or target.get("page") != row["page"] + 1
    ):
        return False
    if not row.get("bbox") or not target.get("bbox"):
        return False
    if row["text"] != target["text"] or len(row["text"].split()) < 2:
        return False
    first, second = row.get("words", []), target.get("words", [])
    if len(first) < 2 or len(first) != len(second):
        return False
    return all(
        a.get("bbox")
        and b.get("bbox")
        and a["text"] == b["text"]
        and abs(a["bbox"][0] - b["bbox"][0]) < 0.015
        for a, b in zip(first, second, strict=True)
    )


def quote(rows, cmd):
    i = next((n for n, r in enumerate(rows) if r["ref"] == cmd.ref), None)
    ensure(i is not None, "volume_ref")
    selected = rows[i]
    first = last = i
    if i and EXCEPTION.search(selected["effective"]):
        first -= 1
    while last + 1 < len(rows) and EXCEPTION.search(rows[last + 1]["effective"]):
        last += 1
    block = rows[first : last + 1]
    value = selected["effective"]
    size = sum(len(r["effective"]) for r in block)
    fits = size <= cmd.budget and all(r["usable"] for r in block)
    matched = (
        0 <= cmd.start < cmd.end <= len(value)
        and value[cmd.start : cmd.end] == cmd.value
    )
    complete = cmd.start == 0 and cmd.end == len(value) and len(block) == 1
    return {
        "ref": cmd.ref,
        "exact": matched,
        "size": size,
        "manual": not fits,
        "status": "review" if matched and complete and fits else "insufficient",
        "segments": [
            {"ref": r["ref"], "start": 0, "end": len(r["effective"])} for r in block
        ]
        if fits
        else [],
    }


def _probe(result, cmd):
    docs = result["documents"]
    if cmd.action == "quote":
        doc = next(
            (d for d in docs if any(r["ref"] == cmd.ref for r in d["rows"])), None
        )
        ensure(doc, "volume_ref")
        result["check"] = quote(doc["rows"], cmd)
    else:
        locators = {
            r["ref"]: {
                "document": d["id"],
                "ref": r["ref"],
                "mode": r["mode"],
                "version": d["version"],
                "physical": r.get("page"),
                "usable": r["usable"],
            }
            for d in docs
            for r in d["rows"]
        }
        result["locators"] = [
            locators.get(ref, {"ref": ref, "issue": "unavailable"}) for ref in cmd.refs
        ]
    return result


def write(db, actor, oid, cmd):
    if cmd.action in {"search", "evaluate"}:
        return read(db, actor, oid, cmd)
    if cmd.action in {"quote", "locate"}:
        result = read(db, actor, oid)
        ensure(
            result["basis"] == cmd.basis
            and result["revision"] == cmd.expected_revision,
            "revision",
        )
        return _probe(result, cmd)
    prepared = (
        _prepare(db, actor, oid, cmd)
        if cmd.action in {"index", "page", "ocr"}
        else None
    )
    opp = locked_opp(db, actor, oid)
    require_open_space(db, opp.space_id)

    def apply(_id, old):
        with project_list(db, actor, oid) as ctx:
            auth, linked, basis = bids.source(ctx)
            ensure(basis == cmd.basis, "basis")
            allowed = _allowed(ctx, auth, linked, basis)
            state = deepcopy(old)
            active = _active(state, allowed, auth)
            if cmd.action in retrieval.ACTIONS:
                stamp = ticket(
                    auth,
                    str(actor.user_id),
                    ["manager"] if cmd.action in retrieval.MANAGER else volumes.ALL,
                )
                retrieval.change(
                    cmd,
                    state.setdefault("retrieval", {}),
                    {"documents": _documents(state, allowed, auth)},
                    stamp,
                    auth,
                    bids.clock(),
                )
            elif prepared:
                target = _check_binding(cmd, active, allowed)
                stamp, result = prepared
                ensure(valid(auth, stamp), "staff_changed")
                if cmd.action == "index":
                    _index(cmd, state, target, stamp, result)
                else:
                    _mount(cmd, state, stamp, result)
            else:
                roles = (
                    ["manager"]
                    if cmd.action == "supersede"
                    or cmd.action == "unlink"
                    and "manager" in auth.roles
                    else volumes.ALL
                )
                _edit(cmd, state, active, ticket(auth, str(actor.user_id), roles), auth)
            ensure(
                len(json.dumps(state, ensure_ascii=False).encode()) < 6000000,
                "volume_limit",
                413,
            )
            bids.reconfirm(ctx, auth, basis)
            return state

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=volumes._key(oid, cmd.basis),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )
    output = read(db, actor, oid)
    if cmd.action in {"page", "ocr"}:
        ensure(
            output["basis"] == cmd.basis
            and any(d["id"] == str(cmd.document) for d in output["documents"]),
            "volume_changed",
        )
        output["preview"] = {
            "document": str(cmd.document),
            "page": cmd.page,
            "png": prepared[1]["png"],
            "seconds": 120,
        }
    return output
