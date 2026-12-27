"""Long tender review. The only output is an internal, reversible checklist.

Only verified, independently bounded PDF parts contribute lines. Each committed
part is a checkpoint. Raw bytes are neither retained nor handed to any model.
"""

import base64
import json
import re
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
from threading import BoundedSemaphore
from uuid import uuid4

from fastapi import HTTPException

from app.services import commercial_bid_documents as documents
from app.services import commercial_bid_rules as rules
from app.services import commercial_bidroom as bids
from app.services import commercial_v3_volumes_access as access
from app.services import commercial_v3_volumes_proofs as evidence
from app.services import commercial_work_record as records
from app.services.commercial_bidroom import ensure, ticket, valid
from app.services.commercial_list_scope import project_list
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

KIND = "v3_bid_volumes"
POSITION = "v3_bid_position"
WRITERS = ["sa", "sales", "manager"]
ALL = WRITERS + ["delivery", "legal", "finance"]
SLOTS = BoundedSemaphore(2)
MAX_ATTEMPTS = 3
VERSION = "volume-1/" + documents.VERSION
NUMBER = re.compile(
    r"^\s*(?:(?:第[一二三四五六七八九十百零\d]+[章节条])|(?:\d+(?:[、)]|\.(?!\d))))\s*"
)
HEADING = re.compile(
    r"^(?:chapter\s+\d+|section\s+\d+|第[一二三四五六七八九十百零\d]+[章节])",
    re.IGNORECASE,
)
METRIC = re.compile(
    r"吞吐|延迟|时延|每秒|throughput|latency|\b(?:qps|tps|rps)\b", re.IGNORECASE
)
PROOF = re.compile(
    r"证书|证明|资质|授权|certificate|authori[sz]ation|evidence", re.IGNORECASE
)


def _key(oid, basis, reader=None):
    return digest([str(oid), basis, reader])


def _load(ctx, basis, reader=None, *, raw=False):
    docs = records.documents(
        ctx.db,
        ctx.actor,
        ctx.opp.space_id,
        POSITION if reader else KIND,
        ctx.oid,
        object_key=_key(ctx.oid, basis, reader),
    )
    if not docs:
        return 0, {}
    ctx.watch(docs[0]["id"], docs[0]["revision"])
    data = docs[0]["data"]
    if not raw and not reader and "lot_access" in data:
        auth, _, current = bids.source(ctx)
        ensure(current == basis, "basis")
        data = access.project(
            data, access.allowed(data, auth, str(ctx.actor.user_id), bids.clock())
        )
    return docs[0]["revision"], data


def _body(cmd):
    return cmd.model_dump(
        mode="json",
        exclude={
            "action",
            "idempotency_key",
            "expected_revision",
            "basis",
            "volume",
            "ref",
        },
    )


def _active(volumes):
    hidden = {v["replaces"] for v in volumes.values()}
    return {key: v for key, v in volumes.items() if key not in hidden}


def _current(ctx, linked, now):
    return bids.feed(linked, bids.load(ctx)[1] if linked.get("uk") else {}, now)


def _select(state, cmd, ctx, auth, current, now):
    vol = _active(state.get("volumes", {})).get(str(cmd.volume))
    ensure(vol, "volume_changed")
    ensure(
        not bids.freeze(vol, auth, current, now, cmd.basis, ctx.opp.stage), "blocked"
    )
    return vol


def _register(volumes, cmd, stamp, feed, market, now):
    prior = next((v for v in _active(volumes).values() if v["lot"] == cmd.lot), None)
    ensure(
        (not prior and not cmd.replaces)
        or (prior and prior["id"] == str(cmd.replaces)),
        "replace",
    )
    ensure(
        len(volumes) < 24 and cmd.deadline > now and not cmd.lot.startswith("~"),
        "lot",
        422,
    )
    if feed:
        ensure(
            not feed["block"]
            and any(
                row["available"]
                and row["lot"] == cmd.lot
                and bids.deadline(row["deadline"]) == cmd.deadline
                for row in feed["lots"]
            ),
            "uk_lot",
        )
    else:
        ensure(market != "GB", "uk_lot")
    vol = _body(cmd)
    vol.update(
        id=str(uuid4()), basis=cmd.basis, author=stamp, spans=[], maps=[], rows=[]
    )
    vol["parts"].sort(key=lambda p: p["start"])
    names, hashes = set(), set()
    last = 0
    for n, part in enumerate(vol["parts"], 1):
        name = bids._file_key(part["name"])
        ensure(name.endswith(".pdf"), "document_format", 422)
        ensure(
            name not in names and part["digest"] not in hashes,
            "document_duplicate",
            422,
        )
        ensure(
            last < part["start"] <= part["end"] <= vol["total"], "volume_overlap", 422
        )
        ensure(part["end"] - part["start"] < documents.MAX_PAGES, "document_size", 413)
        names.add(name)
        hashes.add(part["digest"])
        last = part["end"]
        part.update(part=n, attempts=0, status="pending", version=VERSION)
    volumes[vol["id"]] = vol


def _part(vol, cmd):
    ensure(cmd.part <= len(vol["parts"]), "volume_part", 422)
    part = vol["parts"][cmd.part - 1]
    ensure(
        cmd.digest == part["digest"] and part["version"] == VERSION, "document_changed"
    )
    return part


def _readable(part, auth):
    return (
        part["status"] == "done"
        and part["version"] == VERSION
        and valid(auth, part.get("reader"))
    )


def _visible_rows(vol, auth):
    # The authority fingerprint belongs to the part. Check it once, not per line.
    allowed = {part["part"] for part in vol["parts"] if _readable(part, auth)}
    return [r for r in vol["rows"] if r["part"] in allowed]


def _verified_line(vol, ref, auth):
    row = _find(vol, ref)
    ensure(_readable(vol["parts"][row["part"] - 1], auth), "volume_source_changed")
    return row


def _input_volume(vol, volumes, cmd):
    if cmd.recheck == "prior":
        previous = volumes.get(vol.get("replaces"))
        ensure(previous, "volume_changed")
        return previous
    return vol


def _inspect(db, actor, oid, cmd):
    who = str(actor.user_id)
    with project_list(db, actor, oid) as ctx:
        auth, linked, basis = bids.source(ctx)
        require_open_space(db, ctx.opp.space_id)
        ensure(cmd.basis == basis, "basis")
        rev, state = _load(ctx, basis)
        now = bids.clock()
        vol = _select(state, cmd, ctx, auth, _current(ctx, linked, now), now)
        source = _input_volume(vol, state["volumes"], cmd)
        part = _part(source, cmd)
        stamp = ticket(auth, who, WRITERS)
        replay = part.get("request") == digest([who, cmd.idempotency_key])
        if not replay:
            ensure(rev == cmd.expected_revision, "revision")
            if cmd.recheck:
                ensure(
                    part["status"] == "done" and not _readable(part, auth), "revision"
                )
            else:
                ensure(part["status"] != "done", "revision")
                ensure(part["attempts"] < MAX_ATTEMPTS, "volume_retries", 429)
    db.rollback()
    try:
        raw = base64.b64decode(cmd.content, validate=True)
    except ValueError:
        raise HTTPException(422, {"code": "bidroom_document_invalid"}) from None
    ensure(0 < len(raw) <= documents.MAX_BYTES, "document_size", 413)
    ensure(sha256(raw).hexdigest() == cmd.digest, "document_changed")
    if replay:
        return None
    ensure(SLOTS.acquire(blocking=False), "volume_busy", 429)
    try:
        return stamp, documents.inspect_document(part["name"], raw)
    finally:
        SLOTS.release()


def _recheck(volumes, vol, cmd, stamp, parsed, auth):
    # Repeat extraction against the original digest. No prior review, reply or
    # split/merge that depended on an unverified part may silently come back.
    ensure(parsed and parsed[0] == stamp, "staff_changed")
    source = _input_volume(vol, volumes, cmd)
    part = _part(source, cmd)
    ensure(part["status"] == "done" and not _readable(part, auth), "revision")
    rows = sorted(
        (r for r in source["rows"] if r["part"] == cmd.part), key=lambda r: r["line"]
    )
    report = parsed[1]
    ensure(
        rows
        and report["complete"]
        and not report["limited"]
        and [(r["page"], r["location"], r["text"]) for r in rows]
        == [
            (r["page"] + part["start"] - 1, r["location"], r["text"])
            for r in report["rows"]
        ],
        "document_changed",
    )
    refs = {r["ref"] for r in rows}
    affected = set() if cmd.recheck == "prior" else set(refs)
    retained = []
    for mapping in vol["maps"]:
        if refs.intersection(mapping["before" if cmd.recheck == "prior" else "after"]):
            affected.update(mapping["after"])
        else:
            retained.append(mapping)
    vol["maps"] = retained
    for row in vol["rows"]:
        if row["ref"] in affected:
            row.pop("review", None)
            row.pop("response", None)
    if source is not vol:
        for row in rows:
            row.pop("review", None)
            row.pop("response", None)
        source.pop("handoff", None)
    part.update(reader=stamp, request=digest([stamp["actor"], cmd.idempotency_key]))


def _parse(volumes, vol, cmd, stamp, parsed):
    ensure(parsed and parsed[0] == stamp, "staff_changed")
    report = parsed[1]
    part = _part(vol, cmd)
    ensure(part["status"] != "done" and part["attempts"] < MAX_ATTEMPTS, "revision")
    part.update(
        attempts=part["attempts"] + 1,
        reader=stamp,
        status="failed",
        request=digest([stamp["actor"], cmd.idempotency_key]),
        warnings=report["warnings"],
    )
    if not report["complete"] or report["limited"]:
        part["issue"] = "unread"
        return
    rows = report["rows"]
    if {row["page"] for row in rows} != set(range(1, part["end"] - part["start"] + 2)):
        part["issue"] = "pages"
        return
    if sum(len(v["rows"]) for v in volumes.values()) + len(rows) > 4800:
        part["issue"] = "limit"
        return
    part.update(status="done", count=len(rows))
    part.pop("issue", None)
    for line, row in enumerate(rows, 1):
        text = row["text"]
        info = rules.interpret(text)
        vol["rows"].append(
            {
                "ref": digest([vol["basis"], vol["id"], cmd.digest, VERSION, line]),
                "text": text,
                "part": cmd.part,
                "line": line,
                "page": row["page"] + part["start"] - 1,
                "location": row["location"],
                "mandatory": info["hard"] or info["locked"],
                "required": info["proofs"],
                "needs_metric": bool(METRIC.search(text)),
                "needs_proof": bool(
                    info["proofs"] or PROOF.search(text) or METRIC.search(text)
                ),
            }
        )
    vol["rows"].sort(key=lambda r: (r["page"], r["line"]))


def _assign(vol, cmd, stamp, auth):
    ensure(cmd.end <= vol["total"], "volume_range", 422)
    owner = ticket(auth, str(cmd.owner), ALL)
    spans = []
    for span in vol["spans"]:
        if span["end"] < cmd.start or cmd.end < span["start"]:
            spans.append(span)
            continue
        ensure(cmd.arbitration and stamp["job"] == "manager", "volume_overlap")
        if span["start"] < cmd.start:
            spans.append({**span, "end": cmd.start - 1})
        if span["end"] > cmd.end:
            spans.append({**span, "start": cmd.end + 1})
    for row in vol["rows"]:
        if cmd.start <= row["page"] <= cmd.end:
            row.pop("response", None)
            row.pop("review", None)
    spans.append(
        {
            "start": cmd.start,
            "end": cmd.end,
            "owner": owner,
            "assigned": stamp,
            "reason": cmd.arbitration,
            "id": str(uuid4()),
        }
    )
    vol["spans"] = sorted(spans, key=lambda s: s["start"])


def _positions(vol, auth):
    return {
        p: s["owner"]["actor"]
        for s in vol["spans"]
        if valid(auth, s["owner"]) and valid(auth, s["assigned"])
        for p in range(s["start"], s["end"] + 1)
    }


def _holes(covered, total):
    missing = []
    for page in range(1, total + 1):
        if page not in covered:
            if missing and missing[-1][1] == page - 1:
                missing[-1][1] = page
            else:
                missing.append([page, page])
    return missing


def _find(vol, ref):
    row = next((row for row in vol["rows"] if row["ref"] == ref), None)
    ensure(row, "volume_ref")
    return row


def _canonical(text):
    return NUMBER.sub("", text).strip()


def _context(rows):
    chapter = ""
    for i, row in enumerate(rows):
        if HEADING.search(row["text"]):
            chapter = row["text"]
        yield (
            row,
            chapter,
            (
                rows[i - 1]["text"] if i else "",
                rows[i + 1]["text"] if i + 1 < len(rows) else "",
            ),
        )


def _candidates(vol, old):
    if not old:
        return {}
    index = defaultdict(list)
    for row, title, adjacent in _context(old["rows"]):
        index[_canonical(row["text"])].append((row, title, adjacent))
    suggestions = {}
    for row, title, adjacent in _context(vol["rows"]):
        matches = index.get(_canonical(row["text"]), [])
        if not matches:
            continue
        # A repeat remains ambiguous even if a neighbour happens to match.
        candidates = []
        for past, heading, nearby in matches[:16]:
            cues = ["lot", "exact" if past["text"] == row["text"] else "number"]
            if heading and title == heading:
                cues.append("chapter")
            if any(a and a == b for a, b in zip(adjacent, nearby, strict=True)):
                cues.append("neighbour")
            if row["page"] != past["page"]:
                cues.append("moved")
            candidates.append({"ref": past["ref"], "cues": cues})
        suggestions[row["ref"]] = {"count": len(matches), "candidates": candidates}
    return suggestions


def _map(vol, old, cmd, stamp, auth):
    ensure(old, "volume_map")
    before, after = set(cmd.before), set(cmd.after)
    ensure(
        (before or after)
        and len(before) == len(cmd.before)
        and len(after) == len(cmd.after),
        "volume_map",
        422,
    )
    if cmd.decision == "link":
        ensure(min(len(before), len(after)) == 1, "volume_map", 422)
    elif cmd.decision == "added":
        ensure(not before and after, "volume_map", 422)
    elif cmd.decision == "removed":
        ensure(before and not after, "volume_map", 422)
    for ref in before:
        _verified_line(old, ref, auth)
    affected = [_verified_line(vol, ref, auth) for ref in after]
    saved = []
    for entry in vol["maps"]:
        if not (
            before.intersection(entry["before"]) or after.intersection(entry["after"])
        ):
            saved.append(entry)
            continue
        ensure(
            stamp["job"] == "manager" or not valid(auth, entry["author"]),
            "volume_overlap",
        )
        for ref in entry["after"]:
            previous = _find(vol, ref)
            previous.pop("response", None)
            previous.pop("review", None)
    task = "rewrite"
    draft = None
    if cmd.decision == "unmatched":
        task = "arbitrate"
    elif cmd.decision == "link" and len(before) == len(after) == 1:
        previous = _find(old, cmd.before[0])
        if _canonical(previous["text"]) == _canonical(affected[0]["text"]):
            if any(
                old[k] != vol[k] for k in ("issuer", "bidder", "product", "delegated")
            ):
                task = "rewrite"
            elif (
                previous.get("response", {}).get("proofs") or affected[0]["needs_proof"]
            ):
                task = "check_proof"
            else:
                task = "number"
            if cmd.carry and task == "number":
                approval = previous.get("review")
                ensure(
                    valid(auth, approval)
                    and approval["approve"]
                    and valid(auth, previous.get("response")),
                    "volume_carry",
                )
                draft = previous["response"]["note"]
    ensure(not cmd.carry or draft, "volume_carry")
    for row in affected:
        row.pop("review", None)
        row.pop("response", None)
    vol["maps"] = [
        *saved,
        {**_body(cmd), "author": stamp, "task": task, "draft": draft},
    ]


def _record_proof(proofs, cmd, stamp):
    if cmd.action == "revoke":
        prior = proofs.get(str(cmd.proof))
        ensure(prior and not prior.get("revoked"), "volume_proof")
        prior["revoked"] = {**stamp, "reason": cmd.reason}
        return
    ensure(len(proofs) < 128, "volume_limit")
    ensure(
        all(p["digest"] != cmd.digest for p in proofs.values()),
        "document_duplicate",
        422,
    )
    prior = proofs.get(str(cmd.replaces))
    found = [
        p
        for p in proofs.values()
        if p["issuer"] == cmd.issuer and p["serial"] == cmd.serial
    ]
    if cmd.replaces or found:
        ensure(
            prior
            and prior in found
            and prior["kind"] == cmd.kind
            and not any(p["replaces"] == prior["id"] for p in found),
            "volume_chain",
        )
    key = str(uuid4())
    doc = {
        **_body(cmd),
        "id": key,
        "author": stamp,
        "chain": prior["chain"] if prior else key,
    }
    doc["gap_days"] = evidence.successor_window(prior, doc)
    proofs[key] = doc


def _line(vol, state, cmd, stamp, auth):
    row = _verified_line(vol, cmd.ref, auth)
    if cmd.action == "scope":
        ensure(
            cmd.decision != "shared" or not (row["mandatory"] or row["needs_proof"]),
            "volume_required",
        )
        row["scope"] = {**_body(cmd), **stamp}
        row.pop("review", None)
        row.pop("response", None)
        return
    owner = _positions(vol, auth).get(row["page"])
    scope = row.get("scope")
    other_lots = _common(_active(state["volumes"]))[_canonical(row["text"])] - {
        vol["lot"]
    }
    ensure(scope or not other_lots, "volume_scope")
    ensure(
        owner and (not scope or valid(auth, scope) and scope["decision"] == "include"),
        "volume_scope",
    )
    if vol["replaces"]:
        previous = state["volumes"][vol["replaces"]]
        permitted = {
            r["ref"] for src in (previous, vol) for r in _visible_rows(src, auth)
        }
        ensure(
            any(
                cmd.ref in item["after"]
                and item["decision"] != "unmatched"
                and valid(auth, item["author"])
                and permitted.issuperset(item["before"])
                and permitted.issuperset(item["after"])
                for item in vol["maps"]
            ),
            "volume_map",
        )
    if cmd.action == "respond":
        ensure(owner == stamp["actor"], "job", 403)
        ensure(
            len(cmd.proofs) == len(set(cmd.proofs))
            and all(str(key) in state["proofs"] for key in cmd.proofs),
            "volume_proof",
            422,
        )
        ensure(
            (not row["needs_proof"] or cmd.rule)
            and (not row["needs_metric"] or cmd.metric),
            "volume_required",
            422,
        )
        row["response"] = {**stamp, **_body(cmd)}
        row.pop("review", None)
        return
    reply = row.get("response")
    ensure(valid(auth, reply) and reply["actor"] == owner, "volume_response")
    ensure(owner != stamp["actor"], "separate", 403)
    result = evidence.check(reply, state["proofs"], vol, auth)
    ensure(not cmd.approve or not result or result["usable"], "volume_proof")
    row["review"] = {**stamp, **_body(cmd)}


def _common(active):
    groups = defaultdict(set)
    for vol in active.values():
        for row in vol["rows"]:
            groups[_canonical(row["text"])].add(vol["lot"])
    return groups


def _row_view(row, auth, vol, proofs, owners, mapping, common):
    owner = owners.get(row["page"])
    scope = row.get("scope")
    other = sorted(common[_canonical(row["text"])] - {vol["lot"]})
    reply, review = row.get("response"), row.get("review")
    check = evidence.check(reply, proofs, vol, auth)
    task = mapping["task"] if mapping else "new"
    if vol["replaces"] and (not mapping or mapping["decision"] == "unmatched"):
        status, task = "mapping", "arbitrate"
    elif scope and not valid(auth, scope) or other and not scope:
        status = "scope"
    elif scope and scope["decision"] != "include":
        status = scope["decision"]
    elif not owner:
        status = "unassigned"
    elif not valid(auth, reply) or reply["actor"] != owner:
        status = "respond"
    elif check and not check["usable"]:
        status, task = "proof", "check_proof"
    elif not valid(auth, review):
        status = "review"
    else:
        status = "approved" if review["approve"] else "returned"
    return {
        **row,
        "status": status,
        "task": task,
        "owner": owner,
        "common": other,
        "check": check,
        "draft": mapping and mapping["draft"],
    }


def _view(vol, state, auth, feed, now, stage, common):
    block = bids.freeze(vol, auth, feed, now, vol["basis"], stage)
    positions = _positions(vol, auth)
    old = state["volumes"].get(vol["replaces"])

    # A historical edition may still be used for comparison, but invalid
    # parts must disappear from old text, suggestions, and carried drafts.
    live = _visible_rows(vol, auth)
    prior = _visible_rows(old, auth) if old else []
    invalid_prior = (
        [
            dict(p, readable=False, recheckable=p["version"] == VERSION)
            for p in old["parts"]
            if p["status"] == "done" and not _readable(p, auth)
        ]
        if old
        else []
    )
    permitted = {r["ref"] for r in live + prior}
    maps = [
        item
        for item in vol["maps"]
        if valid(auth, item["author"])
        and permitted.issuperset(item["before"])
        and permitted.issuperset(item["after"])
    ]
    mapped = {ref: item for item in maps for ref in item["after"]}
    handled = {
        ref
        for item in maps
        if item["decision"] != "unmatched"
        for ref in item["before"]
    }
    before = (
        [
            {k: r[k] for k in ("ref", "page", "text", "mandatory")}
            | {"pending": r["ref"] not in handled}
            for r in prior
        ]
        if old
        else []
    )
    parts = [
        dict(
            part,
            readable=_readable(part, auth),
            recheckable=part["status"] == "done"
            and part["version"] == VERSION
            and not _readable(part, auth),
        )
        for part in vol["parts"]
    ]
    covered = {
        page
        for part in parts
        if part["readable"]
        for page in range(part["start"], part["end"] + 1)
    }
    missing = _holes(covered, vol["total"])
    manifest_missing = _holes(
        {page for part in parts for page in range(part["start"], part["end"] + 1)},
        vol["total"],
    )
    rows = [
        _row_view(
            row, auth, vol, state["proofs"], positions, mapped.get(row["ref"]), common
        )
        for row in live
    ]
    # An obsolete comparison cannot supply a previously carried response or approval.
    for row in rows:
        if row["status"] == "mapping":
            row.pop("response", None)
            row.pop("review", None)
            row["check"] = None
    required = [r for r in rows if r["status"] not in {"exclude", "shared"}]
    checks = [r["check"] for r in required if r["needs_proof"] or r["check"]]
    reviewed = sum(r["status"] == "approved" for r in required)
    pending = sum(r["pending"] for r in before) + sum(
        r["status"] in {"scope", "mapping"} for r in rows
    )
    counts = {
        "pages": len(covered),
        "total": vol["total"],
        "applicable": len(required),
        "reviewed": reviewed,
        "proofs": len(checks),
        "usable": sum(bool(item and item["usable"]) for item in checks),
        "arbitrations": pending,
    }
    ready = bool(
        not block
        and not missing
        and not invalid_prior
        and not pending
        and required
        and reviewed == len(required)
    )
    receipt = vol.get("handoff")
    checksum = None
    if ready:
        # Snapshot only the evidence used in this lot. Unrelated uploads don't invalidate it.
        checksum = digest(
            [
                {
                    key: value
                    for key, value in vol.items()
                    if key not in {"rows", "handoff", "maps"}
                },
                [digest(item) for item in maps],
                [digest(row) for row in rows],
                sorted(
                    {
                        digest(state["proofs"][key])
                        for row in rows
                        for key in row.get("response", {}).get("proofs", [])
                    }
                ),
            ]
        )
    return {
        **vol,
        "parts": parts,
        "rows": rows,
        "before": before,
        "counts": counts,
        "maps": maps,
        "invalid_prior": invalid_prior,
        "suggestions": _candidates({"rows": live}, {"rows": prior} if old else None),
        "missing": missing,
        "manifest_missing": manifest_missing,
        "unassigned": _holes(positions, vol["total"]),
        "ready": ready,
        "block": block,
        "checksum": checksum,
        "frozen": bool(
            valid(auth, receipt) and checksum and receipt["checksum"] == checksum
        ),
    }


def read(db, actor, oid):
    who = str(actor.user_id)
    with project_list(db, actor, oid) as ctx:
        auth, linked, basis = bids.source(ctx)
        rev, source = _load(ctx, basis, raw=True)
        pos_rev, pos = _load(ctx, basis, who)
        now = bids.clock()
        current = _current(ctx, linked, now)
        lots = access.allowed(source, auth, who, now)
        state = access.project(source, lots)
        active = _active(state.get("volumes", {}))
        # Hidden duplicate clauses must still block an unscoped response.
        groups = _common(_active(source.get("volumes", {})))
        volumes = [
            _view(v, state, auth, current, now, ctx.opp.stage, groups)
            for v in active.values()
        ]
        if lots is not None:
            for vol in volumes:
                for row in vol["rows"]:
                    row["common"] = [item for item in row["common"] if item in lots]
        can_resume = (
            pos.get("access_id") == source.get("lot_access", {}).get("id")
            and valid(auth, pos.get("reader"))
        ) and any(
            v["id"] == pos.get("volume")
            and not v["block"]
            and any(
                row["ref"] == pos["ref"] and v["parts"][row["part"] - 1]["readable"]
                for row in v["rows"]
            )
            for v in volumes
        )
        result = {
            "revision": rev,
            "basis": basis,
            "as_of": now.isoformat(),
            "volumes": volumes,
            "proofs": list(state.get("proofs", {}).values()),
            "lot_access": access.summary(source, auth, now, who),
            "position_revision": pos_rev,
            "position": {k: pos[k] for k in ("volume", "part", "ref", "offset")}
            if can_resume
            else None,
            "roles": sorted(auth.roles),
        }
        bids.reconfirm(ctx, auth, basis)
        ensure(
            lots == access.allowed(source, auth, who, bids.clock()), "volume_grant", 403
        )
        return result


def write(db, actor, oid, cmd):
    who = str(actor.user_id)
    parsed = _inspect(db, actor, oid, cmd) if cmd.action == "parse" else None
    opp = locked_opp(db, actor, oid)
    require_open_space(db, opp.space_id)
    personal = cmd.action == "position"

    def apply(_id, old):
        with project_list(db, actor, oid) as ctx:
            auth, linked, basis = bids.source(ctx)
            ensure(cmd.basis == basis, "basis")
            ensure(ctx.opp.stage not in ("lost", "won"), "closed")
            now = bids.clock()
            feed = _current(ctx, linked, now)
            if personal:
                rev, project = _load(ctx, basis, raw=True)
                access.guard(project, auth, who, cmd, now)
                ensure(rev == cmd.expected_revision, "revision")
                vol = _select(project, cmd, ctx, auth, feed, now)
                entry = {}
                if cmd.ref:
                    row = _verified_line(vol, cmd.ref, auth)
                    ensure(cmd.offset <= len(row["text"]), "volume_ref", 422)
                    entry = {
                        "volume": vol["id"],
                        "ref": cmd.ref,
                        "offset": cmd.offset,
                        "part": row["part"],
                        "reader": ticket(auth, who, ALL),
                        "access_id": project.get("lot_access", {}).get("id"),
                    }
                bids.reconfirm(ctx, auth, basis)
                access.guard(project, auth, who, cmd, bids.clock())
                return entry
            access.guard(old, auth, who, cmd, now)
            stamp = ticket(
                auth,
                who,
                ["manager"]
                if cmd.action in {"scope", "revoke", "freeze", "lot_access"}
                or (cmd.action == "map" and "manager" in auth.roles)
                or getattr(cmd, "arbitration", None)
                else ALL
                if cmd.action in {"respond", "review"}
                else WRITERS,
            )
            state = deepcopy(old)
            volumes = state.setdefault("volumes", {})
            proofs = state.setdefault("proofs", {})
            if cmd.action == "lot_access":
                access.configure(state, cmd, stamp, auth, now)
            elif cmd.action == "register":
                _register(volumes, cmd, stamp, feed, linked.get("market"), now)
            elif cmd.action in {"evidence", "revoke"}:
                _record_proof(proofs, cmd, stamp)
            else:
                vol = _select(state, cmd, ctx, auth, feed, now)
                vol.pop("handoff", None)
                if cmd.action == "parse":
                    if cmd.recheck:
                        _recheck(volumes, vol, cmd, stamp, parsed, auth)
                    else:
                        _parse(volumes, vol, cmd, stamp, parsed)
                elif cmd.action == "assign":
                    _assign(vol, cmd, stamp, auth)
                elif cmd.action == "map":
                    _map(vol, volumes.get(vol["replaces"]), cmd, stamp, auth)
                elif cmd.action == "freeze":
                    view = _view(
                        vol,
                        state,
                        auth,
                        feed,
                        now,
                        ctx.opp.stage,
                        _common(_active(volumes)),
                    )
                    ensure(
                        view["ready"] and view["checksum"] == cmd.checksum, "incomplete"
                    )
                    vol["handoff"] = {
                        **stamp,
                        "checksum": cmd.checksum,
                        "at": now.isoformat(),
                        "counts": view["counts"],
                        "revision": cmd.expected_revision,
                    }
                else:
                    _line(vol, state, cmd, stamp, auth)
            ensure(
                len(json.dumps(state, ensure_ascii=False).encode()) <= 8_000_000,
                "volume_limit",
                413,
            )
            bids.reconfirm(ctx, auth, basis)
            access.guard(old, auth, who, cmd, bids.clock())
            return state

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=POSITION if personal else KIND,
        object_key=_key(oid, cmd.basis, who if personal else None),
        command=cmd,
        expected=cmd.position_revision if personal else cmd.expected_revision,
        create_data=apply,
    )
    return read(db, actor, oid)
