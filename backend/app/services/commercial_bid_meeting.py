"""Read-only meeting projections. Keep lot checks separate and revalidate every signed source."""

from datetime import UTC, datetime

from fastapi import HTTPException

from app.services import commercial_business as business
from app.services import commercial_r12_bid as book
from app.services import commercial_signed_handoff as signed


def timing(db, actor, oid, bid_id):
    # read() checks current project, row, proof and notice permissions, then computes
    # the package clock from the effective submissions, never from a sibling lot.
    view = book.read(db, actor, oid, bid_id)
    impact = view["impact"]
    codes = {item["code"] for item in view["blockers"]}
    clock = view["clock"]
    now = datetime.now(UTC)
    inactive = impact["terminated"] or "lot_inactive" in codes or "closed" in codes
    uncertain = impact["manual"] or "unmapped_amendment" in codes or "clock" in codes
    comparable = not inactive and not uncertain and clock is not None and clock > now
    return {
        "bid_id": str(bid_id),
        "package_key": view["package_key"],
        "bid_revision": view["bid_revision"],
        "revision": view["revision"],
        "clock": clock if comparable else None,
        "state": "confirmed" if comparable else "inactive" if inactive else "check",
        "as_of": now,
    }


def handoff(db, actor, oid, bid_id, receipt_id):
    # Use the exact same signed choices as delivery import. A closed bidding
    # window can be valid for a won handoff, but never authorizes a new signature.
    opp = business._opportunity(db, actor, oid)
    options = signed.current_options(db, actor, opp, bid_id)
    checks = [row for row in options.values() if row["source"]["receipt_id"] == str(receipt_id)]
    if not checks:
        raise HTTPException(409, "没有匹配当前标包与签发回执的有效交接依据，请重新核读原件。")
    sections = {}
    for item in checks:
        link = item["source"]
        section = sections.setdefault(link["section_id"], {
            "id": link["section_id"], "heading": item["heading"], "wording": item["wording"],
            "requirements": [],
        })
        section["requirements"].append({
            "id": link["criterion_id"], "quote": item["requirement_quote"],
        })
    first = checks[0]
    return {
        **{k: first["source"][k] for k in ("bid_id", "bid_revision", "book_revision", "receipt_id")},
        "package_key": first["package_key"],
        "sha256": first["sha256"],
        "signed_at": first["signed_at"],
        "sections": list(sections.values()),
    }
