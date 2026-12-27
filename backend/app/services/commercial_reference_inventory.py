"""Cross-source rehearsal. Never accept page, digest, authority or text from a client."""

import re
from collections import Counter

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.models.commercial_reference import CommercialReference as Mapping
from app.services import commercial_reference_preview as marking
from app.services.commercial_bidroom import read
from app.services.commercial_runtime import digest

HEX = re.compile("[a-f0-9]{64}")
FIELDS = ("document_digest", "text_digest", "locator_digest")


def _collect(db, actor, oid, source):
    if source == "notice":
        from app.services.commercial_notice_candidates import collect
    elif source == "formal":
        from app.services.commercial_formal_candidates import collect
    else:
        raise HTTPException(422, {"code": "reference_source_invalid"})
    return collect(db, actor, oid)


def _hash(value):
    return value if isinstance(value, str) and HEX.fullmatch(value) else ""


def _normalize(source, rows):
    if not isinstance(rows, list) or len(rows) > 5000:
        raise HTTPException(409, {"code": "reference_inventory_incomplete"})
    values = []
    for r in rows:
        if not isinstance(r, dict):
            raise HTTPException(409, {"code": "reference_inventory_incomplete"})
        kind = r.get("source_kind")
        raw = _hash(r.get("legacy_key"))
        reason = r.get("reason")
        data = {k: _hash(r.get(k)) for k in FIELDS}
        label = ""
        if not isinstance(kind, str) or not kind.strip() or not isinstance(reason, str):
            label = "unsupported"
        elif reason:
            label = (
                "missing"
                if reason.startswith("missing")
                else "conflict"
                if reason.startswith(("conflict", "ambiguous", "mismatch"))
                else "unsupported"
            )
        elif not raw or not all(data.values()):
            label = "missing"
        key = digest(
            ["inventory-v1", source, kind if isinstance(kind, str) else "", raw]
        )
        values.append({"legacy_key": key, **data, "reason": label})
    counts = Counter(r["legacy_key"] for r in values)
    for row in values:
        if counts[row["legacy_key"]] > 1:
            row["reason"] = "conflict"
    return sorted(values, key=lambda r: (r["legacy_key"], digest(r)))


def _state(db, actor, sid, oid, source):
    board = read(db, actor, oid)
    if board["closed"] or not _hash(board["basis"]):
        marking.conflict()
    basis, rev = board["basis"], board["revision"]
    rows = _normalize(source, _collect(db, actor, oid, source))
    # The attachment or response reader may need several queries. The board
    # must still be visible under the same project and source when they finish.
    checked = read(db, actor, oid)
    if (
        checked["closed"]
        or checked["basis"] != basis
        or checked["revision"] != rev
        or checked["roles"] != board["roles"]
    ):
        marking.conflict()
    keys = [r["legacy_key"] for r in rows if not r["reason"]]
    old = {}
    for start in range(0, len(keys), 200):
        stmt = (
            select(Mapping)
            .where(
                Mapping.project_id == oid,
                Mapping.space_id == sid,
                Mapping.basis == basis,
                Mapping.legacy_key.in_(keys[start : start + 200]),
            )
            .execution_options(populate_existing=True)
        )
        old.update({r.legacy_key: r for r in db.scalars(stmt)})
    snapshot = digest(
        [
            "inventory-v1",
            str(sid),
            str(oid),
            source,
            basis,
            rev,
            str(actor.user_id),
            [digest(r) for r in rows],
        ]
    )
    pending, refs, prior = [], [], set()
    reasons = Counter()
    for r in rows:
        if r["reason"]:
            reasons[r["reason"]] += 1
            continue
        value = {
            "space_id": sid,
            "project_id": oid,
            "basis": basis,
            "legacy_key": r["legacy_key"],
            **{k: r[k] for k in FIELDS},
        }
        value["id"] = digest(
            ["inventory-ref-v1", {k: str(v) for k, v in value.items()}]
        )
        match = old.get(r["legacy_key"])
        if match is None:
            pending.append(value)
        elif any(getattr(match, k) != v for k, v in value.items()):
            reasons["conflict"] += 1
        else:
            refs.append(match.id)
            if actor.user_id == match.actor_id and rev == match.revision:
                prior.add(match.batch_id)
    batch = pending[: marking.LIMIT]
    result = {
        "source": source,
        "revision": rev,
        "basis": basis,
        "plan_id": digest(
            [snapshot, [v["id"] for v in batch], sorted(refs), dict(reasons)]
        ),
        "eligible": len(pending) + len(refs),
        "mapped": len(refs),
        "blocked": sum(reasons.values()),
        "reasons": dict(reasons),
        "references": refs,
    }
    return result, batch, prior, snapshot


def inventory(db, actor, oid, source, cmd=None):
    if not get_settings().commercial_reference_rehearsal:
        raise HTTPException(404, {"code": "reference_preview_disabled"})
    sid = marking._scope(db, actor, oid, cmd is not None)
    result, batch, prior, fingerprint = _state(db, actor, sid, oid, source)
    marking._scope(db, actor, oid, cmd is not None)
    if cmd is None:
        return result
    if cmd.expected_revision != result["revision"]:
        marking.conflict()
    if cmd.plan_id != result["plan_id"]:
        if cmd.plan_id in prior:
            return result
        marking.conflict()
    if not batch:
        return result
    try:
        for value in batch:
            db.add(
                Mapping(
                    **value,
                    batch_id=cmd.plan_id,
                    actor_id=actor.user_id,
                    revision=cmd.expected_revision,
                )
            )
        db.flush()
        after, _, _, final = _state(db, actor, sid, oid, source)
        if fingerprint != final or set(after["references"]) != (
            set(result["references"]) | {v["id"] for v in batch}
        ):
            marking.conflict()
        marking._scope(db, actor, oid, True)
        db.commit()
        return after
    except IntegrityError:
        db.rollback()
        marking.conflict()
    except Exception:
        db.rollback()
        raise


def verify(db, actor, oid, cmd):
    """Preflight only. Never return material, re-usable permission or a partial success."""
    if cmd.source == "bid":
        plan = marking.preview(db, actor, oid)
        known = {s["reference_id"] for s in plan["entries"] if not s["reason"]}
    else:
        plan = inventory(db, actor, oid, cmd.source)
        known = set(plan["references"])
    if (
        cmd.expected_revision != plan["revision"]
        or cmd.plan_id != plan["plan_id"]
        or len(set(cmd.references)) != len(cmd.references)
        or not set(cmd.references) <= known
    ):
        marking.conflict()
    return {"checked": len(cmd.references), "write_authorized": False}
