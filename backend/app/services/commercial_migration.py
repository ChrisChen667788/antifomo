"""Copy explicit owner-approved source versions. Original single-user rows are read-only."""

from collections import Counter
from hashlib import sha256
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.commercial_migration import MigrationGrant, MigrationItem, MigrationManifest
from app.models.entities import Item, KnowledgeEntry
from app.models.research_entities import ResearchReportVersion, ResearchTrackingTopic
from app.schemas.commercial_migration import ApplyRequest, GrantRequest, PreviewRequest, SourceRef
from app.services.commercial_identity import Principal, require_role


def fingerprint(value):
    return sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def _report_snapshot(report, topic, entry, item):
    if entry and entry.item_id and (not item or item.user_id != topic.user_id):
        return None
    if report.knowledge_entry_id and (entry is None or entry.user_id != topic.user_id):
        return None
    owner = topic.user_id
    content = {
        "title": report.report_title,
        "topic_id": str(report.topic_id),
        "report_payload": report.report_payload,
        "action_cards_payload": report.action_cards_payload,
        "knowledge_entry_id": str(entry.id) if entry else None,
        "content": entry.content if entry else None,
        "source_count": report.source_count,
        "evidence_density": report.evidence_density,
        "source_quality": report.source_quality,
    }
    return owner, content, fingerprint(content)


def visible_reports(db, space_id, item_ids):
    """Batch the same ownership, grant, live bytes and snapshot checks used for report detail."""
    grant = MigrationGrant
    report = ResearchReportVersion
    rows = db.execute(
        select(MigrationItem, grant, report, ResearchTrackingTopic, KnowledgeEntry, Item)
        .select_from(MigrationItem)
        .join(MigrationManifest, MigrationManifest.id == MigrationItem.manifest_id)
        .join(grant, grant.id == MigrationItem.grant_id)
        .join(report, report.id == MigrationItem.source_id)
        .join(ResearchTrackingTopic, ResearchTrackingTopic.id == report.topic_id)
        .outerjoin(KnowledgeEntry, KnowledgeEntry.id == report.knowledge_entry_id)
        .outerjoin(Item, Item.id == KnowledgeEntry.item_id)
        .where(
            MigrationItem.id.in_(item_ids),
            MigrationItem.source_kind == "report",
            MigrationManifest.space_id == space_id,
            MigrationManifest.status != "withdrawn",
            grant.space_id == space_id,
            grant.active_key.is_not(None),
            grant.source_kind == "report",
            grant.source_id == MigrationItem.source_id,
        )
        .execution_options(populate_existing=True)
    )
    owners = {}
    visible = {}
    for imported, permission, version, topic, entry, item in rows:
        owner = permission.owner_id
        if not permission.active_key or not imported.snapshot:
            continue
        if owner not in owners:
            try:
                require_role(db, space_id, Principal(owner), "editor")
                owners[owner] = True
            except HTTPException as exc:
                if exc.status_code != 403:
                    raise
                owners[owner] = False
        if owners[owner]:
            snapshot = _report_snapshot(version, topic, entry, item)
            if (
                snapshot
                and snapshot[0] == owner
                and snapshot[2] == permission.source_digest == imported.source_digest
            ):
                visible[imported.id] = imported.snapshot["title"]
    return visible


def source_snapshot(db, kind, source_id):
    """Read fresh source bytes and verify linked legacy owners before disclosure."""
    if kind == "report":
        report = db.get(ResearchReportVersion, source_id, populate_existing=True)
        if report is None:
            return None
        topic = db.get(ResearchTrackingTopic, report.topic_id, populate_existing=True)
        if topic is None:
            return None
        entry = (
            db.get(KnowledgeEntry, report.knowledge_entry_id, populate_existing=True)
            if report.knowledge_entry_id
            else None
        )
        item = db.get(Item, entry.item_id, populate_existing=True) if entry and entry.item_id else None
        return _report_snapshot(report, topic, entry, item)
    else:
        entry = db.get(KnowledgeEntry, source_id, populate_existing=True)
        if not entry or (kind == "focus_reference" and not entry.is_focus_reference):
            return None
        if kind == "action_card" and entry.source_domain != "research.action_card":
            return None
        owner = entry.user_id
        content = {
            "title": entry.title,
            "content": entry.content,
            "metadata": entry.metadata_payload,
            "is_focus_reference": entry.is_focus_reference,
            "source_domain": entry.source_domain,
        }
    if entry and entry.item_id:
        item = db.get(Item, entry.item_id, populate_existing=True)
        if item is None or item.user_id != owner:
            return None
    return owner, content, fingerprint(content)


def read_original(db, actor, space_id, kind, source_id):
    require_role(db, space_id, actor)
    original = source_snapshot(db, kind, source_id)
    if original is None or original[0] != actor.user_id:
        raise HTTPException(404, "Original not found")
    owner, content, digest = original
    return {"source_kind": kind, "source_id": str(source_id), "owner_id": str(owner),
            "status": "original", "source_digest": digest, "snapshot": content}


def grant_key(ref, purpose):
    return f"{purpose}/{ref.source_kind}/{ref.source_id}"


def active_grant(db, space_id, ref, purpose):
    return db.scalar(
        select(MigrationGrant)
        .where(MigrationGrant.space_id == space_id, MigrationGrant.active_key == grant_key(ref, purpose))
        .execution_options(populate_existing=True)
    )


def live_source(db, grant):
    if grant is None or not grant.active_key:
        return None
    try:
        require_role(db, grant.space_id, Principal(grant.owner_id), "editor")
    except HTTPException as exc:
        if exc.status_code == 403:
            return None
        raise
    source = source_snapshot(db, grant.source_kind, grant.source_id)
    return source if source and (source[0], source[2]) == (grant.owner_id, grant.source_digest) else None


def candidates(db, actor, space_id, offset=0, limit=50):
    require_role(db, space_id, actor)
    reports = (
        select(ResearchReportVersion.id)
        .join(ResearchTrackingTopic, ResearchReportVersion.topic_id == ResearchTrackingTopic.id)
        .where(ResearchTrackingTopic.user_id == actor.user_id)
    )
    entries = select(KnowledgeEntry).where(
        KnowledgeEntry.user_id == actor.user_id,
        or_(KnowledgeEntry.is_focus_reference.is_(True), KnowledgeEntry.source_domain == "research.action_card"),
    )
    refs = {("report", sid) for sid in db.scalars(reports)}
    for entry in db.scalars(entries):
        if entry.is_focus_reference:
            refs.add(("focus_reference", entry.id))
        if entry.source_domain == "research.action_card":
            refs.add(("action_card", entry.id))
    refs.update(
        db.execute(
            select(MigrationGrant.source_kind, MigrationGrant.source_id).where(
                MigrationGrant.space_id == space_id, MigrationGrant.active_key.is_not(None)
            )
        ).tuples()
    )
    result = []
    for kind, sid in sorted(refs, key=lambda x: (x[0], str(x[1]))):
        ref = SourceRef(source_kind=kind, source_id=sid)
        grant = active_grant(db, space_id, ref, "team_enablement")
        source = live_source(db, grant)
        authorized = bool(source)
        if source is None:
            source = source_snapshot(db, kind, sid)
            if not source or source[0] != actor.user_id:
                continue
        result.append(
            {
                **ref.model_dump(mode="json"),
                "title": source[1]["title"],
                "owner_id": str(source[0]),
                "source_digest": source[2],
                "authorized": authorized,
                "grant_id": str(grant.id) if grant else None,
            }
        )
    return {"items": result[offset : offset + limit], "total": len(result)}


def authorize(db, actor, payload: GrantRequest):
    require_role(db, payload.space_id, actor, "editor")
    source = source_snapshot(db, payload.source_kind, payload.source_id)
    if not source or source[0] != actor.user_id:
        raise HTTPException(403, "Only the source owner can authorize its current version.")
    existing = active_grant(db, payload.space_id, payload, payload.purpose)
    if existing and existing.source_digest == source[2] and existing.owner_id == actor.user_id:
        return {"id": str(existing.id), "source_digest": source[2]}
    try:
        if existing:
            existing.active_key = None
            db.flush()
        grant = MigrationGrant(
            **payload.model_dump(),
            owner_id=actor.user_id,
            source_digest=source[2],
            active_key=grant_key(payload, payload.purpose),
        )
        db.add(grant)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Source permission changed concurrently. Refresh the candidate.")
    return {"id": str(grant.id), "source_digest": source[2]}


def revoke(db, actor, space_id, grant_id):
    require_role(db, space_id, actor)
    grant = db.get(MigrationGrant, grant_id)
    if not grant or grant.space_id != space_id:
        raise HTTPException(404, "Grant not found.")
    if actor.user_id != grant.owner_id:
        require_role(db, space_id, actor, "owner")
    grant.active_key = None
    db.commit()
    return {"id": str(grant.id), "status": "revoked"}


def review_sources(db, actor, payload):
    require_role(db, payload.space_id, actor, "owner")
    result, copies = [], []
    for ref in payload.items:
        grant = active_grant(db, payload.space_id, ref, payload.purpose)
        source = live_source(db, grant)
        row = {**ref.model_dump(mode="json"), "status": "permission_required"}
        if source:
            previous = db.scalar(select(MigrationItem.id).where(MigrationItem.active_grant_id == grant.id))
            row.update(
                title=source[1]["title"],
                source_digest=source[2],
                grant_id=str(grant.id),
                status="already_imported" if previous else "ready",
            )
        result.append(row)
        copies.append((grant if source else None, source[1] if source else None))
    snapshot_digest = fingerprint({"space_id": str(payload.space_id), "purpose": payload.purpose, "items": result})
    return {
        "snapshot_digest": snapshot_digest,
        "items": result,
        "counts": dict(Counter(row["status"] for row in result)),
    }, copies


def preview(db, actor, payload: PreviewRequest):
    return review_sources(db, actor, payload)[0]


def apply(db, actor, payload: ApplyRequest):
    require_role(db, payload.space_id, actor, "owner")
    request_digest = fingerprint(payload.model_dump(mode="json"))
    manifest_query = select(MigrationManifest).where(
        MigrationManifest.space_id == payload.space_id,
        MigrationManifest.idempotency_key == payload.idempotency_key,
    )
    prior = db.scalar(manifest_query)
    if prior:
        if prior.request_digest != request_digest:
            raise HTTPException(409, "Idempotency key belongs to another request.")
        return batch(db, actor, prior.id)
    report, copies = review_sources(db, actor, payload)
    if report["snapshot_digest"] != payload.snapshot_digest:
        raise HTTPException(409, "Source, permission or destination changed. Preview again.")
    if not report["counts"].get("ready"):
        raise HTTPException(409, "No eligible source to import.")
    manifest = MigrationManifest(
        space_id=payload.space_id,
        actor_id=actor.user_id,
        purpose=payload.purpose,
        idempotency_key=payload.idempotency_key,
        request_digest=request_digest,
        snapshot_digest=payload.snapshot_digest,
        status="applied",
    )
    try:
        db.add(manifest)
        db.flush()
        for ref, row, (grant, content) in zip(payload.items, report["items"], copies):
            imported = row["status"] == "ready"
            db.add(
                MigrationItem(
                    manifest_id=manifest.id,
                    **ref.model_dump(),
                    grant_id=grant.id if grant else None,
                    active_grant_id=grant.id if imported else None,
                    source_digest=row.get("source_digest"),
                    status="imported" if imported else row["status"],
                    snapshot=content if imported else None,
                )
            )
        db.commit()
    except IntegrityError:
        db.rollback()
        prior = db.scalar(manifest_query)
        if prior and prior.request_digest == request_digest:
            return batch(db, actor, prior.id)
        raise HTTPException(409, "Concurrent import changed the batch. Preview again.")
    return batch(db, actor, manifest.id)


def manifest_for_actor(db, actor, mid, role="viewer"):
    record = db.get(MigrationManifest, mid, populate_existing=True)
    if record is None:
        raise HTTPException(404, "Batch not found.")
    require_role(db, record.space_id, actor, role)
    return record


def summary(row):
    return {
        "id": str(row.id),
        "space_id": str(row.space_id),
        "actor_id": str(row.actor_id),
        "status": row.status,
        "purpose": row.purpose,
        "snapshot_digest": row.snapshot_digest,
        "created_at": row.created_at,
    }


def batches(db, actor, space_id, offset=0, limit=50):
    require_role(db, space_id, actor)
    records = db.scalars(
        select(MigrationManifest)
        .where(MigrationManifest.space_id == space_id)
        .order_by(MigrationManifest.created_at.desc(), MigrationManifest.id)
        .offset(offset)
        .limit(limit)
    )
    return {"items": [summary(row) for row in records]}


def item_out(db, record, manifest, include_content=False):
    row = {
        "id": str(record.id),
        "source_kind": record.source_kind,
        "source_id": str(record.source_id),
        "status": record.status,
        "source_digest": None,
    }
    if manifest.status == "withdrawn":
        row["status"] = "withdrawn"
    elif record.grant_id:
        grant = db.get(MigrationGrant, record.grant_id, populate_existing=True)
        if live_source(db, grant):
            row["source_digest"] = record.source_digest
            if record.snapshot:
                row["title"] = record.snapshot["title"]
                row["owner_id"] = str(grant.owner_id)
                if include_content:
                    row["snapshot"] = record.snapshot
        else:
            row["status"] = "permission_required"
    return row


def batch(db, actor, mid):
    manifest = manifest_for_actor(db, actor, mid)
    records = db.scalars(
        select(MigrationItem)
        .where(MigrationItem.manifest_id == mid)
        .order_by(MigrationItem.source_kind, MigrationItem.source_id)
    )
    return {**summary(manifest), "items": [item_out(db, item, manifest) for item in records]}


def read_item(db, actor, item_id):
    record = db.get(MigrationItem, item_id)
    if record is None:
        raise HTTPException(404, "Imported item not found.")
    result = item_out(db, record, manifest_for_actor(db, actor, record.manifest_id), True)
    if "snapshot" not in result:
        raise HTTPException(403, "Source permission, source version or batch is no longer active.")
    return result


def withdraw(db, actor, mid):
    manifest = manifest_for_actor(db, actor, mid, "owner")
    if manifest.status != "withdrawn":
        manifest.status = "withdrawn"
        for item in db.scalars(select(MigrationItem).where(MigrationItem.manifest_id == mid)):
            item.active_grant_id = None
        db.commit()
    return batch(db, actor, mid)
