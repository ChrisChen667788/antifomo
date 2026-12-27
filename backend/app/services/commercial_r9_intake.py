"""Personal radar monitoring, correction follow-up and traceable research amendments."""

from uuid import UUID

from fastapi import HTTPException

from app.models.commercial_identity import CommercialCredential
from app.models.commercial_playbook import ActionAssignment
from app.schemas.commercial_r8_radar import Filters
from app.services import commercial_business as business
from app.services import commercial_playbook as plans
from app.services import commercial_r8_radar as radar
from app.services import commercial_work_record as records
from app.services.commercial_identity import Principal, require_role
from app.services.commercial_r7_radar import bid_options, writable
from app.services.commercial_r8_revenue import deadline
from app.services.commercial_runtime import digest

SEEN = "r9_view_seen"
ASSIGN = "r9_impact_assignment"


def personal_view(db, actor, sid, view_id):
    record, version = records.lookup(db, actor, sid, radar.VIEW, view_id)
    if version.data["user_id"] != str(actor.user_id):
        raise HTTPException(404, "检索视图不存在")
    return record, version


def view_matches(db, actor, sid, view):
    filters = Filters.model_validate(view.data["filters"])
    # The visible representative of a duplicate group can change on republication.
    # Each independently addressable notice has its own revision and seen state.
    return radar.search(db, actor, sid, filters, 0, None, group_duplicates=False)["items"]


def changes(db, actor, sid, view_id):
    _, view = personal_view(db, actor, sid, view_id)
    hits = view_matches(db, actor, sid, view)
    saved_views = records.documents(db, actor, sid, SEEN, object_key=str(view_id))
    prior = saved_views[0] if saved_views else None
    active = bool(prior and prior["data"]["view_revision"] == view.revision)
    saved = prior["data"]["seen"] if active else {}
    return {
        "revision": prior["revision"] if prior else 0,
        "view_revision": view.revision,
        "initialized": active,
        "matched": len(hits),
        "snapshot": digest(
            [view.revision, sorted((h["id"], h["version"]) for h in hits)]
        ),
        "items": [
            {**h, "change": "revised" if h["id"] in saved else "new"}
            for h in hits
            if active and saved.get(h["id"]) != h["version"]
        ],
    }


def mark_seen(db, actor, sid, view_id, cmd):
    require_role(db, sid, actor)
    writable(db, sid)
    _, view = personal_view(db, actor, sid, view_id)
    if view.revision != cmd.view_revision:
        raise HTTPException(409, "视图条件已更新，请重跑")

    def save(_id, old):
        hits = view_matches(db, actor, sid, view)
        seen = {h["id"]: h["version"] for h in hits}
        if digest([view.revision, sorted(seen.items())]) != cmd.snapshot:
            raise HTTPException(409, "可见命中已变化，请重跑后再确认")
        initialized = old.get("view_revision") == view.revision
        if initialized != (cmd.action == "acknowledge"):
            raise HTTPException(409, "当前视图的基线状态已改变")
        return {
            "view_id": str(view_id),
            "view_revision": view.revision,
            "user_id": str(actor.user_id),
            "seen": seen,
        }

    records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=SEEN,
        object_key=str(view_id),
        role="viewer",
        expected=cmd.expected_revision,
        command=cmd,
        create_data=save,
    )
    return changes(db, actor, sid, view_id)


def obligation(db, actor, opp, key, bid_id, bid_revision):
    row = next(
        (
            r
            for r in radar.impact_rows(db, actor, opp)
            if r["impact_key"] == key
            and r["bid_id"] == str(bid_id)
            and r["bid_revision"] == bid_revision
        ),
        None,
    )
    if not row:
        raise HTTPException(409, "该更正义务或标包版本已变更或不可读")
    return row


def authorize_task(db, actor, opp, record_id):
    _, rev = records.lookup(db, actor, opp.space_id, ASSIGN, record_id, opp.id)
    data = rev.data
    try:
        obligation(
            db, actor, opp, data["impact_key"], data["bid_id"], data["bid_revision"]
        )
    except HTTPException as exc:
        if exc.status_code in (403, 404, 409, 410, 422):
            raise HTTPException(403, "该落实任务的标包或更正依据已不可用") from None
        raise


def package_summary(db, actor, oid):
    opp = business._opportunity(db, actor, oid)
    lots = bid_options(db, actor, oid)["items"]
    groups = {
        lot["bid_id"]: {
            "bid_id": lot["bid_id"],
            "package": lot["package_key"],
            "open": 0,
            "pending": 0,
            "done": 0,
            "items": [],
        }
        for lot in lots
    }
    saved = {
        (doc["data"]["impact_key"], doc["data"]["bid_revision"]): doc
        for doc in records.documents(db, actor, opp.space_id, ASSIGN, oid)
    }
    for row in radar.impact_rows(db, actor, opp, lots=lots):
        group = groups[row["bid_id"]]
        disposition = (
            row["action"]["data"]["disposition"] if row["action_current"] else None
        )
        status = (
            "open"
            if not disposition
            else "pending"
            if disposition == "pending"
            else "done"
        )
        group[status] += 1
        assignment = saved.get((row["impact_key"], row["bid_revision"]))
        task = (
            db.get(ActionAssignment, UUID(assignment["data"]["assignment_id"]))
            if assignment
            else None
        )
        group["items"].append(
            {
                **row,
                "status": status,
                "assignment": plans.assignment_out(task) if task else None,
            }
        )
    return {"packages": list(groups.values())}


def assign(db, actor, oid, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    if actor.persona not in ("sales", "sa"):
        raise HTTPException(403, "需由销售或售前分派")
    writable(db, opp.space_id)
    row = obligation(db, actor, opp, cmd.impact_key, cmd.bid_id, cmd.bid_revision)
    business._owner(db, actor, opp.space_id, cmd.owner_id)
    owner = db.get(CommercialCredential, cmd.owner_id)
    if cmd.owner_id != actor.user_id:
        # Check the target's actual live rights before placing a sourced task in their inbox.
        target = Principal(cmd.owner_id, persona=owner.persona)
        project = business._opportunity(db, target, oid)
        obligation(db, target, project, cmd.impact_key, cmd.bid_id, cmd.bid_revision)

    def create(record_id, old):
        if old or row["action_current"]:
            raise HTTPException(409, "仅能为尚未登记处置且未分派的义务创建任务")
        task = plans.add_assignment(
            db,
            actor,
            oid,
            origin_key=f"impact:{record_id}",
            title=cmd.title,
            owner_id=cmd.owner_id,
            due_at=deadline(cmd.due_on),
        )
        return {
            "bid_id": row["bid_id"],
            "bid_revision": row["bid_revision"],
            "impact_key": cmd.impact_key,
            "assignment_id": str(task.id),
        }

    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=ASSIGN,
        object_key=digest([cmd.impact_key, cmd.bid_revision]),
        expected=cmd.expected_revision,
        command=cmd,
        create_data=create,
    )


def supplement(db, actor, oid, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    writable(db, opp.space_id)
    options = radar.source_options(db, actor, opp)
    pin = {
        field: str(getattr(cmd, field))
        for field in ("signal_id", "revision_id", "span_id")
    }
    if not radar.pick_source(pin, options):
        raise HTTPException(409, "请重新核对补证来源及选段")

    def amended(_id, old):
        if old.get("status") not in ("approved", "returned"):
            raise HTTPException(409, "需要一份已完成复核的简报")
        claims = list(old["claims"])
        if any(
            c.get("signal_id") and not radar.pick_source(c, options) for c in claims
        ):
            raise HTTPException(409, "原简报依据已变化，请重新核对")
        if cmd.claim_index >= len(claims) or claims[cmd.claim_index].get("span_id"):
            raise HTTPException(409, "请选择待核判断")
        claims[cmd.claim_index] = {**claims[cmd.claim_index], **pin}
        return {
            **old,
            "claims": claims,
            "author_id": str(actor.user_id),
            "status": "draft",
            "review": None,
        }

    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=radar.BRIEF,
        object_key=str(oid),
        expected=cmd.expected_revision,
        command=cmd,
        create_data=amended,
    )
    return radar.brief_state(db, actor, opp)


def compare(db, actor, oid, start, end):
    if start >= end:
        raise HTTPException(422, "请选择前后两个不同修订")
    opp = business._opportunity(db, actor, oid)
    state = radar.brief_state(db, actor, opp)
    if not state["brief"]:
        raise HTTPException(409, "简报或其来源不可用")
    options = {
        tuple(s[k] for k in ("signal_id", "revision_id", "span_id")): s
        for s in state["sources"]
    }

    def claims_at(revision):
        _, item = records.lookup(
            db,
            actor,
            opp.space_id,
            radar.BRIEF,
            UUID(state["brief"]["id"]),
            oid,
            revision,
        )
        result = {}
        for index, claim in enumerate(item.data["claims"]):
            source = radar.pick_source(claim, options)
            if claim.get("signal_id") and not source:
                raise HTTPException(409, "所选修订含不可用来源")
            key = radar.claim_identity(oid, index, claim)
            result[key] = {
                "statement": claim["statement"],
                "position": index + 1,
                "source": source,
            }
        return result

    before, after = claims_at(start), claims_at(end)
    items = []
    for key in dict.fromkeys([*after, *before]):
        left, right = before.get(key), after.get(key)
        if left == right:
            continue
        if not left:
            change = "added"
        elif not right:
            change = "removed"
        elif not left["source"] and right["source"]:
            change = "supplemented"
        else:
            change = "changed"
        items.append({"change": change, "before": left, "after": right})
    return {"from_revision": start, "to_revision": end, "items": items}


def archive_item(db, actor, space_id, row, item):
    if row.kind == SEEN:
        data = item["data"]
        # Acknowledgement metadata is private; hidden signal IDs stay out of historical exports.
        _, view = personal_view(db, actor, space_id, UUID(data["view_id"]))
        if view.revision != data["view_revision"]:
            return None
        visible = {hit["id"] for hit in view_matches(db, actor, space_id, view)}
        return {
            **item,
            "data": {
                **data,
                "seen": {k: v for k, v in data["seen"].items() if k in visible},
            },
        }
    if row.kind == ASSIGN:
        opp = business._opportunity(db, actor, row.opportunity_id)
        authorize_task(db, actor, opp, row.id)
        return item
    return None
