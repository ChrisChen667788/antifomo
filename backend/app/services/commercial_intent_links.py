"""Manual lot-level links. No opportunity, amount, budget or sales stage writes."""
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_intelligence import IntelligenceSignal, IntelligenceSignalRevision
from app.services import commercial_intelligence as intel
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_r7_radar import writable
from app.services.commercial_radar_operations import event_time, published_instant
from app.services.commercial_runtime import digest

KIND = "radar_intent_link"


def _events(db, actor, sid):
    sources = {s["id"]: s["config"] for s in intel.list_sources(db, actor, sid, limit=None)}
    rev = IntelligenceSignalRevision
    query = select(
        IntelligenceSignal.id, IntelligenceSignal.source_id,
        IntelligenceSignal.current_revision_id, rev.revision_id, rev.version, rev.payload,
    ).join(rev, rev.signal_id == IntelligenceSignal.id).where(
        IntelligenceSignal.space_id == sid, IntelligenceSignal.kind == "procurement",
        rev.payload["notice_kind"].as_string().in_(("intention", "invitation", "correction", "termination")),
    )
    for signal, source, current, revision, version, payload in db.execute(query.execution_options(yield_per=100)):
        grant = sources.get(str(source))
        if not grant:
            continue
        try:
            intel.column_url(payload["url"], grant)
        except HTTPException:
            continue
        facts = payload.get("facts", {})

        def known(key):
            fact = facts.get(key) or {}
            return fact["value"].strip() if fact.get("status") == "supported" and fact.get("value") else None

        date = published_instant(known("published_date"))
        yield {
            "signal_id": str(signal), "revision_id": str(revision), "version": version,
            "event": intel.event_label(payload), "current": current == revision, "title": payload["title"], "kind": payload["notice_kind"],
            "published_at": payload.get("published_at") or (date.isoformat() if date else None),
            "fetched_at": payload["fetched_at"], "buyer": known("buyer"),
            "buyer_code": (payload.get("entity_snapshot") or {}).get("identifier_value"),
            "project_number": known("project_number"), "lot_id": known("package_number"),
        }


def differences(intent, notice):
    result = {}
    for field in ("buyer", "project_number", "lot_id"):
        a, b = intent[field], notice[field]
        if field == "lot_id" and not a and b:
            result[field] = "split"
        elif not a or not b:
            result[field] = "missing"
        else:
            result[field] = "same" if a == b else "conflict"
    if intent["buyer_code"] and notice["buyer_code"] and intent["buyer_code"] != notice["buyer_code"]:
        result["buyer"] = "conflict"
    return result


def _identity(event):
    return (event["buyer"], event["project_number"], event["lot_id"])


def snapshot(db, actor, sid):
    require_role(db, sid, actor)
    decisions = {
        (row["data"]["intent_id"], row["data"].get("notice_id")): row
        for row in records.documents(db, actor, sid, KIND)
    }
    intents = []
    notices = []
    changes = defaultdict(list)
    for event in _events(db, actor, sid):
        if event["kind"] == "intention" and event["current"]:
            intents.append(event)
        elif event["kind"] == "invitation" and event["current"]:
            notices.append(event)
        elif event["kind"] in {"correction", "termination"}:
            changes[_identity(event)].append(event)

    items = []
    for intent in sorted(intents, key=event_time, reverse=True):
        iid = intent["signal_id"]
        track = decisions.get((iid, None), {})
        saved = track.get("data", {})
        tracked = saved.get("decision") == "track" and saved["intent_revision"] == intent["revision_id"]
        links = []
        for notice in notices if tracked else ():
            previous = decisions.get((iid, notice["signal_id"]), {})
            diff = differences(intent, notice)
            if not previous and diff["buyer"] != "same" and diff["project_number"] != "same":
                continue
            if not previous and event_time(notice)[0] < event_time(intent)[0]:
                continue
            prior = previous.get("data", {})
            pinned = (
                prior.get("intent_revision") == intent["revision_id"]
                and prior.get("notice_revision") == notice["revision_id"]
                and prior.get("tracking_revision") == track.get("revision")
            )
            valid = all(value in ("same", "split") for value in diff.values())
            state = prior["decision"] if pinned and valid else "pending"
            timeline = [notice]
            if state == "confirm":
                timeline.extend(
                    item for item in changes[_identity(notice)]
                    if event_time(item)[0] >= event_time(notice)[0]
                    and differences(notice, item)["buyer"] == "same"
                )
                timeline.sort(key=event_time)
            links.append({
                "notice": notice, "differences": diff, "can_confirm": valid,
                "decision": state, "revision": previous.get("revision", 0),
                "timeline": timeline, "terminated": any(t["kind"] == "termination" for t in timeline),
            })
        links.sort(key=lambda row: event_time(row["notice"]))
        items.append({
            "intent": intent, "tracked": tracked, "revision": track.get("revision", 0),
            "links": links,
        })
    return {"items": items}


def decide(db, actor, sid, cmd):
    require_role(db, sid, actor, "reviewer")
    writable(db, sid)
    group = next((
        row for row in snapshot(db, actor, sid)["items"]
        if row["intent"]["revision_id"] == str(cmd.intent_revision)
    ), None)
    if not group:
        raise HTTPException(409, "采购意向已修订或授权已变更，请重新核查")
    link = None
    if cmd.decision in ("confirm", "withdraw"):
        link = next((
            row for row in group["links"]
            if row["notice"]["revision_id"] == str(cmd.notice_revision)
        ), None)
        if not link or not link["can_confirm"] or link["notice"]["lot_id"] != cmd.lot_id:
            raise HTTPException(409, "主体、项目编号或包号尚未核清")
    elif cmd.notice_revision or cmd.lot_id:
        raise HTTPException(422, "跟踪意向无需指定标包")
    intent_id = group["intent"]["signal_id"]
    notice_id = link["notice"]["signal_id"] if link else None

    def build(_id, old):
        if cmd.decision == "withdraw" and link["decision"] != "confirm":
            raise HTTPException(409, "仅可撤回已确认的标包关联")
        return {
            "intent_id": intent_id, "intent_revision": str(cmd.intent_revision),
            "notice_id": notice_id, "notice_revision": str(cmd.notice_revision) if link else None,
            "tracking_revision": group["revision"] if link else None,
            "lot_id": cmd.lot_id, "decision": cmd.decision, "actor_id": str(actor.user_id),
        }

    return records.write(
        db, actor, space_id=sid, opportunity_id=None, kind=KIND,
        object_key=digest([intent_id, notice_id]), command=cmd,
        expected=cmd.expected_revision, create_data=build, role="reviewer",
    )
