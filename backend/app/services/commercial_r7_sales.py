"""Customer objections retain the revision of a competitor claim; render the evidence on each read."""

from uuid import UUID

from fastapi import HTTPException

from app.services import commercial_knowledge as knowledge
from app.services import commercial_work_record as records


OBJECTION = "competitor_objection"


def usable_claim(db, actor, opp, entry_id, revision):
    item = knowledge.pinned(db, actor, opp.space_id, entry_id, revision, opportunity_id=opp.id, for_use=True)
    record = knowledge.get_record(db, opp.space_id, entry_id)
    if record.revision != revision:
        raise HTTPException(409, "Competitor knowledge changed; review the latest revision")
    claim = item["data"]
    if (
        record.kind != knowledge.CLAIM
        or claim["subject_type"] != "competitor"
        or claim["claim_type"] in {"unknown", "candidate"}
        or not claim["sources"]
    ):
        raise HTTPException(422, "Choose a verified, sourced competitor claim")
    return {
        "subject": claim["subject_name"],
        "title": claim["title"],
        "body": claim["body"],
        "scope": claim["scenario"],
        "limitations": claim["limitations"],
        "product_version": claim["product_version"],
        "expires_at": claim["expires_at"],
        "sources": claim["sources"],
    }


def objection_view(db, actor, opp, row):
    data = row["data"]
    basis = None
    if data["entry_id"]:
        try:
            basis = usable_claim(db, actor, opp, UUID(data["entry_id"]), data["entry_revision"])
            if data.get("bid_focus"):
                from app.services.commercial_bid_compete import check_focus
                check_focus(db, actor, opp, data["bid_focus"], basis)
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409, 422):
                raise
            # Text entered in response to a withdrawn/private claim may itself quote the source.
            return {**row, "data": {"state": "needs_review", "basis": None}}
    return {**row, "data": {**data, "state": "supported" if basis else "pending", "basis": basis}}


def save_objection(db, actor, opp, cmd, row_id=None):
    require_open_space(db, opp.space_id)
    if row_id:
        record, _ = records.lookup(db, actor, opp.space_id, OBJECTION, row_id, opp.id)
        object_key = record.object_key
    else:
        object_key = records.new_object_key(opp.id, actor, cmd.idempotency_key)

    def apply(_id, _old):
        values = cmd.model_dump(mode="json", exclude={"idempotency_key", "expected_revision"})
        if _old and _old.get("bid_focus"):
            if _old["entry_id"] != values.get("entry_id") or _old["entry_revision"] != values.get("entry_revision"):
                raise HTTPException(409, "本次核查必须保留原始依据，换版请重新登记。")
            values["bid_focus"] = _old["bid_focus"]
        if cmd.entry_id:
            claim = usable_claim(db, actor, opp, cmd.entry_id, cmd.entry_revision)
            if values.get("bid_focus"):
                from app.services.commercial_bid_compete import check_focus
                check_focus(db, actor, opp, values["bid_focus"], claim, saving=True)
        if not values.get("bid_focus"):
            values.pop("bid_focus", None)
        return values

    row = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=opp.id,
        kind=OBJECTION,
        object_key=object_key,
        command=cmd,
        expected=getattr(cmd, "expected_revision", 0),
        create_data=apply,
    )
    return objection_view(db, actor, opp, row)


def require_open_space(db, space_id):
    from app.services.commercial_pilot import lock_space, scheduling_stopped

    lock_space(db, space_id)
    if scheduling_stopped(db, space_id):
        raise HTTPException(409, "workspace_scheduling_stopped")
