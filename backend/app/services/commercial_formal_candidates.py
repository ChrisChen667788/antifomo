"""Read-only references in the live, source-authorised formal response book.

This projection is independent of the bidroom, signing, release and migration
writers. Never substitute a package's unselected proof for an assessment.
"""

from base64 import b64decode
from hashlib import sha256
from uuid import UUID

from app.services import commercial_business as business
from app.services import commercial_intelligence as intel
from app.services import commercial_knowledge as knowledge
from app.services import commercial_r12_bid as formal
from app.services import commercial_signal_evidence as files
from app.services import commercial_work_record as records
from app.services.commercial_runtime import digest


def _locate(pin, body, offset, address, document):
    quote = pin.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        return {"reason": "missing_text"}
    start = body.find(quote)
    if start < 0 or body.find(quote, start + 1) >= 0:
        return {"reason": "conflict_location"}
    return {
        "document_digest": document,
        "text_digest": sha256(quote.encode("utf-8")).hexdigest(),
        "locator_digest": digest(
            [*address, offset + start, offset + start + len(quote)]
        ),
    }


def _attachment(db, actor, pin):
    item = files.attachment(db, actor, UUID(pin["attachment_id"]), with_content=True)
    if any(
        pin.get(k) != item.get(k)
        for k in ("signal_id", "revision_id", "version", "page_no")
    ):
        return {"reason": "source_changed"}
    if formal.latest_attachment(db, actor, item["id"])["id"] != item["id"]:
        return {"reason": "source_changed"}
    raw = b64decode(item["content_base64"], validate=True)
    if not raw or sha256(raw).hexdigest() != item.get("sha256"):
        return {"reason": "conflict_document"}
    if not item.get("text"):
        return {"reason": "missing_text"}
    address = ["attachment", item["id"], item["version"], item.get("page_no")]
    return _locate(pin, item["text"], 0, address, item["sha256"])


def _signal(db, actor, space, pin, cache):
    if not all(pin.get(k) for k in ("signal_id", "revision_id", "span_id")):
        return {"reason": "missing_location"}
    key = (pin["signal_id"], pin["revision_id"])
    if key not in cache:
        signal = intel.get_signal(db, actor, UUID(pin["signal_id"]))
        if signal["revision_id"] != pin["revision_id"] or signal["space_id"] != str(
            space
        ):
            return {"reason": "source_changed"}
        proof = intel.get_evidence(db, actor, UUID(pin["revision_id"]))
        if any(proof[k] != signal[k] for k in ("space_id", "source_id", "revision_id")):
            return {"reason": "source_changed"}
        raw = proof.get("raw_text")
        if not raw:
            return {"reason": "missing_document"}
        if (
            intel.sha(raw) != proof.get("raw_sha256")
            or proof["content_digest"] != signal["content_sha256"]
        ):
            return {"reason": "conflict_document"}
        # An HTML capture's raw offsets are not normalized-body offsets. Do
        # not reconstruct stripped spacing, or silently use a raw character
        # position for a quote whose normalized body cannot be verified.
        if proof["raw_sha256"] != proof["content_digest"]:
            return {"reason": "normalized_body_unavailable"}
        cache[key] = (proof, {s["id"]: s for s in signal["spans"]})
    proof, spans = cache[key]
    span = spans.get(pin["span_id"])
    if not span or span["revision_id"] != pin["revision_id"]:
        return {"reason": "missing_location"}
    start, end = span["char_start"], span["char_end"]
    if (
        type(start) is not int
        or type(end) is not int
        or not 0 <= start < end <= len(proof["raw_text"])
    ):
        return {"reason": "missing_location"}
    if span not in proof["spans"] or proof["raw_text"][start:end] != span["text"]:
        return {"reason": "conflict_location"}
    return _locate(
        pin,
        span["text"],
        start,
        ["signal", *key, span["id"], span.get("page_no")],
        proof["content_digest"],
    )


def _proofs(db, actor, opp, criterion):
    proof = (criterion.get("assessment") or {}).get("proof")
    if not proof:
        return [({}, "missing_proof")]
    if not criterion["proof_check"]["valid"]:
        return [({}, "proof_stale")]
    if proof.get("entry_id"):
        pinned = knowledge.pinned(
            db,
            actor,
            opp.space_id,
            UUID(proof["entry_id"]),
            proof["entry_revision"],
            opportunity_id=opp.id,
            for_use=False,
        )
        if not pinned["usable"]:
            return [({}, "proof_stale")]
        return [(p, "") for p in pinned["data"]["sources"]] or [({}, "missing_proof")]
    return [(proof.get("evidence") or {}, "")]


def collect(db, actor, oid, *, criterion_scope=None, reading=False) -> list[dict]:
    """Read current response criteria and each explicitly selected proof reference.

    Authorisation exceptions intentionally propagate, including on one bad
    dependency. A nonempty reason never carries reusable hashes.
    """
    opp = business._opportunity(db, actor, oid, "reviewer")
    result, cache = [], {}
    for edition in records.documents(db, actor, opp.space_id, formal.KIND, opp.id):
        # Use the stored book only to enumerate package IDs. All candidate
        # data comes from the formal module's live, permission-checked read.
        bid_id = UUID(edition["data"]["bid_id"])
        if criterion_scope is not None and criterion_scope[0] != bid_id:
            continue
        view = formal.read(db, actor, oid, bid_id,check_references=False)
        inactive = any(
            b["code"] in ("lot_inactive", "closed") for b in view["blockers"]
        )
        for criterion in view["criteria"]:
            if (
                criterion_scope is not None
                and str(criterion_scope[1]) != criterion["id"]
            ):
                continue
            state = criterion["status"]
            if state == "retired":
                continue
            issue = (
                "inactive"
                if inactive
                else "source_changed"
                if state == "changed"
                else ""
            )
            refs = [("formal_clause", 0, criterion["pin"], "")]
            refs.extend(
                ("formal_proof", index, pin, reason)
                for index, (pin, reason) in enumerate(
                    _proofs(db, actor, opp, criterion)
                )
            )
            for kind, index, pin, reason in refs:
                # Assessment also increments edition. The identity of a citation
                # slot stays stable so changes can be detected by its digests.
                key = digest(
                    [
                        "antifomo:formal-reference:v1",
                        kind,
                        str(opp.space_id),
                        str(opp.id),
                        str(bid_id),
                        criterion["id"],
                        index,
                    ]
                )
                item = {
                    "source_kind": kind,
                    "legacy_key": key,
                    "document_digest": "",
                    "text_digest": "",
                    "locator_digest": "",
                    "reason": issue or reason,
                }
                if not item["reason"]:
                    if pin.get("attachment_id"):
                        item.update(_attachment(db, actor, pin))
                    else:
                        item.update(_signal(db, actor, opp.space_id, pin, cache))
                if reading and not item["reason"]:
                    item.update(
                        excerpt=pin["quote"],
                        package=str(bid_id),
                        position=str(pin.get("page_no") or pin.get("span_id") or ""),
                    )
                result.append(item)
    return sorted(result, key=lambda item: item["legacy_key"])
