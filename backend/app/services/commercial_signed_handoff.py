"""Trace deliverable commitments to the current signed bid without exposing internal assessments."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from app.services import commercial_r12_bid as book
from app.services import commercial_work_record as records


def candidates_for_book(db, actor, opportunity, bid_id, version, data):
    if not data.get("active"):
        return []
    ctx = book.load_sources(db, actor, opportunity, bid_id)
    state = book.checked_state(ctx, data, datetime.now(UTC), won_handoff=True)
    receipt = book.by_id(data["receipts"], data["active"])
    if not book.valid_receipt(data, state, receipt) or state["sha256"] != receipt["sha256"]:
        return []
    criteria = {row["id"]: row for row in state["criteria"] if row["ready"]}
    results = []
    for section in data["sections"]:
        for cid in section["criteria"]:
            criterion = criteria[cid]
            results.append(
                {
                    "source": {
                        "bid_id": str(bid_id),
                        "bid_revision": receipt["bid_revision"],
                        "book_revision": version,
                        "receipt_id": receipt["id"],
                        "section_id": section["id"],
                        "criterion_id": cid,
                    },
                    "heading": section["heading"],
                    "criterion": criterion["check"],
                    "package_key": ctx.bid["package_key"],
                    "wording": section["wording"],
                    "requirement_quote": criterion["pin"]["quote"],
                    "sha256": receipt["sha256"],
                    "signed_at": receipt["at"],
                }
            )
    return results


def current_options(db, actor, opp, bid_id):
    version, data = book.stored(db, actor, opp, bid_id)
    choices = candidates_for_book(db, actor, opp, bid_id, version, data)
    return {tuple(sorted(choice["source"].items())): choice for choice in choices}


def resolve(db, actor, opp, source):
    options = current_options(db, actor, opp, UUID(source["bid_id"]))
    candidate = options.get(tuple(sorted(source.items())))
    if candidate is not None:
        return candidate
    raise HTTPException(409, "签发依据已变化，请复核标包、更正、签发回执与能力证明")


def list_for_project(db, actor, opp, delivery, *, window=None):
    linked = {
        tuple(sorted(item["source"].items())): item["id"]
        for item in delivery["items"]
        if "receipt_id" in item["source"] and item["status"] != "excluded"
    }
    managed = {
        item["id"]
        for item in delivery["items"]
        if str(actor.user_id) in (item["owner_id"], delivery["delivery_owner_id"], str(opp.owner_id))
    }
    excluded = {
        tuple(sorted(item["source"].items())): item
        for item in delivery["items"]
        if item["status"] == "excluded" and "receipt_id" in item["source"]
    }
    dispositions = [
        {"item_id": item["id"], "reason": item["review_reason"], "at": item["received_at"]}
        for item in excluded.values()
        if item["receiver_id"] == str(actor.user_id)
    ]
    items, affected = [], []
    for stored in records.documents(db, actor, opp.space_id, book.KIND, opp.id):
        if window:
            window.watch(stored["id"], stored["revision"])
        data = stored["data"]
        try:
            choices = candidates_for_book(db, actor, opp, UUID(data["bid_id"]), stored["revision"], data)
        except HTTPException as exc:
            if exc.status_code in {403, 404, 410}:
                # Notify the responsible person without revealing protected source text, title or identifiers.
                for key, item_id in linked.items():
                    if dict(key)["bid_id"] == data["bid_id"] and item_id in managed:
                        affected.append(
                            {"item_id": item_id, "reason": "交接依据当前不可读取，请负责人复核授权。"}
                        )
                continue
            if exc.status_code != 409:
                raise
            choices = []
        keys = set()
        for choice in choices:
            key = tuple(sorted(choice["source"].items()))
            keys.add(key)
            items.append({**choice, "imported_item_id": linked.get(key), "was_excluded": key in excluded})
        for key, item_id in linked.items():
            if dict(key)["bid_id"] == data["bid_id"] and key not in keys and item_id in managed:
                affected.append(
                    {"item_id": item_id, "reason": "该项引用的签发或证明已变化，请重新核对后交接。"}
                )
    return {"items": items, "affected": affected, "dispositions": dispositions}


def page(result, project_scope, delivery_id, revision, *, summary, after, limit, detail_key):
    """Never dereference caller-supplied source IDs. Resolve only today's authorized candidates."""
    from app.services.commercial_list_scope import bad_cursor
    from app.services.commercial_runtime import digest

    if not summary and not detail_key:
        if after:
            bad_cursor()
        return result
    if detail_key and (summary or after):
        bad_cursor()
    scope = digest([project_scope, str(delivery_id), revision])
    items = []
    # records.documents sorts by timestamp then record ID. Within a signed version
    # the immutable section/criterion order is part of the approved document.
    pending = bool(after)
    for item in result["items"]:
        key = digest([scope, item["source"], item["sha256"]])
        if detail_key:
            if detail_key == key:
                return item
            continue
        if pending:
            if after == key:
                pending = False
            continue
        if len(items) == limit:
            return {**result, "items": items, "next_cursor": items[-1]["detail_key"]}
        items.append(
            {
                "source": item["source"],
                "heading": item["heading"][:100],
                "criterion": item["criterion"][:64],
                "package_key": item["package_key"],
                "sha256": item["sha256"],
                "signed_at": item["signed_at"],
                "imported_item_id": item["imported_item_id"],
                "was_excluded": item["was_excluded"],
                "detail_key": key,
            }
        )
    if pending:
        bad_cursor()
    if detail_key:
        raise HTTPException(404, "签发依据已变化或不可读取，请刷新")
    return {**result, "items": items, "next_cursor": None}
