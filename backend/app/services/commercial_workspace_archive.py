"""Portable business records exported through the same source and role checks as the workbench."""

import base64
import json
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from app.api import (
    commercial_advisory as advisory,
)
from app.api import (
    commercial_citations as citations,
)
from app.api import (
    commercial_poc as poc,
)
from app.api import commercial_service_pack as service_pack
from app.models.commercial_business import CommercialAccount, CommercialOpportunity
from app.models.commercial_identity import CommercialCredential
from app.models.commercial_intelligence import (
    IntelligenceFeedback,
    IntelligenceSignal,
    IntelligenceWatchlist,
    SourceConfigRevision,
    SourceRegistration,
)
from app.models.commercial_memory_entities import CommercialMemoryRecord
from app.models.commercial_migration import MigrationItem, MigrationManifest
from app.models.commercial_playbook import (
    ActionAssignment,
    AssignmentEvent,
    PlaybookRevision,
)
from app.models.commercial_signal_evidence import SignalDuplicateDecision
from app.models.commercial_triage import CommercialSignalTriageEvent
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.models.commercial_workspace import (
    CommercialDraft,
    CommercialDraftRevision,
    CommercialReviewBinding,
    OrganizationProfileRevision,
)
from app.models.decision_studio_entities import KnowledgeSpaceMembership
from app.schemas.commercial_memory import MemoryScope
from app.services import (
    commercial_bid as bid,
)
from app.services import (
    commercial_business as biz,
)
from app.services import (
    commercial_delivery as delivery,
)
from app.services import (
    commercial_intelligence as intel,
)
from app.services import (
    commercial_knowledge as knowledge,
)
from app.services import commercial_migration as migration
from app.services import commercial_pilot as pilot
from app.services import (
    commercial_playbook as playbook,
)
from app.services import (
    commercial_signal_evidence as files,
)
from app.services import (
    commercial_work_record as records,
)
from app.services import (
    commercial_workspace as workspace,
)
from app.services.commercial_identity import Principal, require_role
from app.services.commercial_memory_bridge import (
    CommercialMemoryRuntime,
    memory_record_out,
    visible_record,
)

FORMAT = "antifomo-workspace-archive-v1"
BLOCKED = (403, 404, 409, 410)
EXCLUDED = [
    "用户密码、会话、私有原库、未授权或撤权的来源及其派生内容",
    "外部提供方的个人记忆与凭据、连接器配置及远端副本",
    "运行中任务租约、工具调用、队列检查点及机器本地缓存；使用原生数据库备份恢复可写运行环境",
    "跨成员内容不相同的对象按字段取该成员获准的子集；无法证明授权的旧修订不进入该成员归档",
    "擦除审批由原空间单独保存；用户个人工作区及尚未授权迁入的旧报告原库不在清单内",
    "队列和传输回执、外部实时计时、原库审计及只由提供方保存的资料需使用对应原生备份",
]


def encoded(value):
    return json.dumps(
        jsonable_encoder(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def hashed(data):
    return sha256(data).hexdigest()


def view(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except HTTPException as exc:
        if exc.status_code in BLOCKED:
            return None
        raise


def subscription_projection(db, actor, sid, row, item):
    """Export the current operating configuration, without watch terms or execution details."""
    from app.services import commercial_track_subscriptions as tracks

    if row.space_id != sid or row.opportunity_id is not None or item["revision"] != row.revision:
        return None
    data = item["data"]
    if not isinstance(data, dict) or not isinstance(data.get("source_ids"), list):
        return None
    try:
        config = tracks.Definition.model_validate({**data, "idempotency_key": "archive"})
    except (TypeError, ValueError):
        return None
    for source_id in config.source_ids:
        # A private source can be readable to its owner, but cannot authorize a shared subscription.
        tracks._source(db, actor, sid, source_id, active=False)
    public_stages = {"invitation", "intention", "correction", "result", "termination", "policy", "unknown"}
    safe = config.model_dump(mode="json", include={
        "name", "enabled", "schedule_enabled", "timezone", "interval_minutes", "source_ids", "max_queries"
    })
    safe["stages"] = [stage for stage in config.stages if stage in public_stages]
    safe["index_domain_count"] = len(config.index_domains)
    return {"id": str(row.id), "space_id": str(sid), "revision": item["revision"], "data": safe}


def process_record(db, actor, space_id, row, item):
    kind, data = row.kind, item["data"]
    if kind == "track_subscription":
        return subscription_projection(db, actor, space_id, row, item)
    if kind in (knowledge.ANSWER, knowledge.CLAIM):
        project = UUID(data["project_id"]) if data.get("project_id") else None
        return knowledge.pinned(
            db,
            actor,
            space_id,
            row.id,
            item["revision"],
            opportunity_id=project,
            for_use=False,
        )
    if kind == "r12_bid_book":
        from app.services import commercial_r12_bid
        return commercial_r12_bid.archive_item(db, actor, space_id, row, item)
    if kind in {"r15_renewal_result", "r15_renewal_receipt"}:
        from app.services import commercial_renewal_results
        return commercial_renewal_results.archive_item(db, actor, space_id, row, item)
    if kind == "r15_success_period":
        from app.services import commercial_success_period
        return commercial_success_period.archive_item(db, actor, space_id, row, item)
    if kind == "r12_success_plan":
        from app.services import commercial_r12_success
        return commercial_r12_success.archive_item(db, actor, space_id, row, item)
    if kind == "r11_pursuit":
        from app.services import commercial_r11_pursuit
        return commercial_r11_pursuit.archive_item(db, actor, space_id, row, item)
    if kind == "r11_acceptance_lot":
        from app.services import commercial_r11_delivery
        return commercial_r11_delivery.archive_item(db, actor, space_id, row, item)
    if kind in {"r10_radar_work", "r10_radar_view"}:
        from app.services import commercial_r10_work
        return commercial_r10_work.archive_item(db, actor, space_id, row, item)
    if kind in {"r9_view_seen", "r9_impact_assignment"}:
        from app.services import commercial_r9_intake
        return commercial_r9_intake.archive_item(db, actor, space_id, row, item)
    if kind in {"r9_stakeholder", "r9_stakeholder_followup", "r9_scoring", "r9_readiness"}:
        from app.services import commercial_r9_deal
        return commercial_r9_deal.archive_item(db, actor, space_id, row, item)
    if kind in {"r9_scope_change", "r9_delivery_risk", "r9_service_recurrence"}:
        from app.services import commercial_r9_delivery
        return commercial_r9_delivery.archive_item(db, actor, space_id, row, item)
    if kind in {"r8_signal_view", "r8_impact_action", "r8_project_brief"}:
        from app.services import commercial_r8_radar
        return commercial_r8_radar.archive_item(db, actor, space_id, row, item)
    if kind in {"portfolio_demand_decision", "portfolio_checkpoint"}:
        from app.api import commercial_r8_portfolio
        return commercial_r8_portfolio.archive_item(db, actor, space_id, row, item)
    if kind == "r8_project_advice":
        from app.api import commercial_r8_materials
        return commercial_r8_materials.archive_item(db, actor, space_id, row, item)
    if kind in {"r7_source_coverage", "r7_policy_opportunity", "r7_bid_decision"}:
        from app.services import commercial_r7_radar
        return commercial_r7_radar.archive_item(db, actor, space_id, row, item)
    if kind == "radar_personal_interest":
        from app.services.commercial_radar_operations import visible_sources
        if data["owner_id"] != str(actor.user_id) or not set(data["source_ids"]) <= set(visible_sources(db, actor, space_id)):
            return None
        return item
    if kind == pilot.PILOT:
        return pilot.readable_trial(db, actor, space_id, item)
    if kind == pilot.EXIT:
        require_role(db, space_id, actor, "owner")
        current = pilot.exit_with_current_memory(db, space_id, item)
        # Keep existing manifest digests when the original inventory remains accurate.
        return current if current["data"]["unresolved"] != data["unresolved"] else item
    if kind.startswith("quality_"):
        from app.services import commercial_quality

        return commercial_quality.archive_item(db, actor, space_id, row, item)
    if row.opportunity_id is None:
        return None
    opp = biz._opportunity(db, actor, row.opportunity_id)
    if kind in {"r8_visit_agenda", "r8_material_handoff", "r8_renewal_readiness"}:
        from app.services import commercial_r8_revenue
        return commercial_r8_revenue.archive_item(db, actor, space_id, row, item)
    if kind == "competitor_objection":
        from app.services import commercial_r7_sales
        return commercial_r7_sales.objection_view(db, actor, opp, item)
    if kind == "r7_commitment_metric":
        from app.services import commercial_r7_service
        return commercial_r7_service.readable_metric(db, actor, opp, item)
    if kind == "followup_priority":
        from app.services.commercial_followup_priority import readable_priority
        return readable_priority(db, actor, opp, item)
    if kind in ("meeting", "bid_decision"):
        return item
    if kind in {"service_contract", "service_candidate_duplicate"}:
        from app.services import commercial_service_cases
        return commercial_service_cases.archive_item(db, actor, space_id, row, item)
    if kind == "field_policy_source":
        from app.services import commercial_field_checks
        return commercial_field_checks.archive_policy_source(db, actor, opp, item)
    if kind == "field_check":
        from app.services import commercial_field_checks
        return commercial_field_checks.archive_item(db, actor, opp, item)
    if kind == "project_citation":
        return citations.readable(db, actor, opp, item)
    if kind == "decision_review":
        return advisory.readable(db, actor, opp, item)
    if kind == "decision_plan_draft":
        advisory.review_for(db, actor, opp, UUID(data["review_id"]))
        return item
    if kind in {"role_practice", "first_visit"}:
        return advisory.readable_practice(db, actor, opp, item)
    if kind == "policy_check":
        from app.services.commercial_policy_checks import validate_evidence
        validate_evidence(db,actor,opp,data)
        biz._signal(db, actor, UUID(data["signal_id"]), space_id)
        refs = [
            {k: data[k] for k in ("signal_id", "revision_id")}
            | {"span_id": c["span_id"], "quote": c["quote"]}
            for c in data["criteria"]
            if c["span_id"]
        ]
        knowledge.authorize_sources(db, actor, space_id, refs, allow_historical=True)
        return item
    if kind == bid.KIND:
        return bid.safe(db, actor, opp, item)
    if kind == delivery.KIND:
        return {**item, "data": delivery.readable(db, actor, opp, data)}
    if kind == "service_pack":
        return service_pack.safe_item(db, actor, opp, item)
    if kind == "poc":
        poc.check_sources(db, actor, opp, data, historical=True)
        return item
    if kind == "service_case":
        from app.services import commercial_service_cases as cases

        safe = cases.output(db, actor, opp, item)
        safe.pop(
            "clocks", None
        )  # elapsed clocks are recomputed; event timestamps are persisted.
        return safe
    return None


def projections(db, actor, sid, memory_runtime):
    """Yield (type, stable ID, version, payload, optional bytes), omitting denied objects."""
    require_role(db, sid, actor)
    for src in db.scalars(
        select(SourceRegistration).where(SourceRegistration.space_id == sid)
    ):
        if view(intel.source_for, db, actor, src.id):
            yield "source", src.id, src.revision, intel.source_out(src), None
            for config in db.scalars(
                select(SourceConfigRevision).where(
                    SourceConfigRevision.source_id == src.id
                )
            ):
                if (
                    config.config.get("audience") == "space"
                    or src.owner_id == actor.user_id
                ):
                    yield (
                        "source_config",
                        src.id,
                        config.revision,
                        {
                            "source_id": src.id,
                            "config": config.config,
                            "updated_at": config.created_at,
                        },
                        None,
                    )
    for watch in db.scalars(
        select(IntelligenceWatchlist).where(IntelligenceWatchlist.space_id == sid)
    ):
        if all(
            view(intel.source_for, db, actor, UUID(key)) for key in watch.source_ids
        ):
            yield "watchlist", watch.id, watch.revision, intel.watch_out(watch), None
    for signal in db.scalars(
        select(IntelligenceSignal).where(IntelligenceSignal.space_id == sid)
    ):
        history = view(intel.signal_revisions, db, actor, signal.id)
        if history is None:
            continue
        for revision in history:
            yield "signal", signal.id, revision["version"], revision, None
            ev = intel.get_evidence(db, actor, UUID(revision["revision_id"]))
            yield "evidence", ev["revision_id"], 1, ev, None
        evidence_ids = {r["revision_id"] for r in history}
        for event in db.scalars(
            select(CommercialSignalTriageEvent).where(
                CommercialSignalTriageEvent.signal_id == signal.id
            )
        ):
            if str(event.evidence_revision_id) not in evidence_ids:
                continue
            if event.opportunity_id and not view(
                biz._opportunity, db, actor, event.opportunity_id
            ):
                continue
            yield (
                "triage",
                signal.id,
                event.revision,
                {
                    "signal_id": signal.id,
                    "revision_id": event.evidence_revision_id,
                    "opportunity_id": event.opportunity_id,
                    "owner_id": event.owner_id,
                    "status": event.status,
                    "reason": event.reason,
                    "due_at": event.due_at,
                    "actor_id": event.actor_id,
                    "created_at": event.created_at,
                },
                None,
            )
        for feedback in db.scalars(
            select(IntelligenceFeedback).where(
                IntelligenceFeedback.signal_id == signal.id
            )
        ):
            if str(feedback.revision_id) in evidence_ids and actor.user_id in {
                feedback.actor_id,
                feedback.target_user_id,
            }:
                yield (
                    "signal_feedback",
                    feedback.id,
                    1,
                    {
                        "signal_id": signal.id,
                        "revision_id": feedback.revision_id,
                        "outcome": feedback.outcome,
                        "reason": feedback.reason,
                        "actor_id": feedback.actor_id,
                        "target_user_id": feedback.target_user_id,
                    },
                    None,
                )
        for attachment in files.list_attachments(db, actor, signal.id)["items"]:
            doc = files.attachment(db, actor, UUID(attachment["id"]))
            content = base64.b64decode(doc.pop("content_base64"), validate=True)
            if hashed(content) != doc["sha256"]:
                raise HTTPException(409, "Attachment hash does not match the source")
            yield "attachment", doc["id"], doc["version"], doc, content
    for decision in db.scalars(
        select(SignalDuplicateDecision).where(SignalDuplicateDecision.space_id == sid)
    ):
        if all(
            view(intel.get_signal, db, actor, key)
            for key in (decision.left_id, decision.right_id)
        ):
            yield (
                "duplicate_review",
                decision.id,
                decision.version,
                {
                    "left_id": decision.left_id,
                    "right_id": decision.right_id,
                    "decision": decision.decision,
                    "reason": decision.reason,
                    "actor_id": decision.actor_id,
                    "at": decision.created_at,
                },
                None,
            )
    for account in db.scalars(
        select(CommercialAccount).where(CommercialAccount.space_id == sid)
    ):
        doc = view(biz.get_account, db, actor, account.id)
        if doc:
            yield "account", account.id, account.revision, doc, None
    for opp in db.scalars(
        select(CommercialOpportunity).where(CommercialOpportunity.space_id == sid)
    ):
        doc = view(biz.get_opportunity, db, actor, opp.id)
        if doc is None:
            continue
        yield "opportunity", opp.id, opp.revision, doc, None
        for assessment in view(biz.list_assessments, db, actor, opp.id) or []:
            yield "assessment", assessment["id"], 1, assessment, None
        proc = view(biz.procurement, db, actor, opp.id)
        if proc and (
            proc["deadlines"] or proc["notice_deadlines"] or proc["notice_kind"]
        ):
            yield "procurement", opp.id, opp.revision, proc, None
        for plan in db.scalars(
            select(PlaybookRevision).where(PlaybookRevision.opportunity_id == opp.id)
        ):
            card = view(playbook.plan_out, db, actor, opp, plan)
            if card is not None:
                yield (
                    "playbook",
                    plan.id,
                    plan.revision,
                    {**card, "migration_item_id": str(plan.migration_item_id)},
                    None,
                )
        for task in db.scalars(
            select(ActionAssignment).where(ActionAssignment.opportunity_id == opp.id)
        ):
            if not view(playbook.authorized, db, actor, task):
                continue
            for event in db.scalars(
                select(AssignmentEvent).where(AssignmentEvent.assignment_id == task.id)
            ):
                yield (
                    "assignment",
                    task.id,
                    event.revision,
                    {
                        **event.snapshot,
                        "reason": event.reason,
                        "event": event.action,
                        "at": event.created_at,
                    },
                    None,
                )
    for batch in db.scalars(
        select(MigrationManifest).where(MigrationManifest.space_id == sid)
    ):
        docs = []
        for item in db.scalars(
            select(MigrationItem).where(MigrationItem.manifest_id == batch.id)
        ):
            doc = view(migration.read_item, db, actor, item.id)
            if doc is not None:
                docs.append(str(item.id))
                yield "migrated_item", item.id, 1, {**doc, "batch_id": batch.id}, None
        if docs:
            yield (
                "migration_batch",
                batch.id,
                1,
                {**migration.summary(batch), "readable_items": sorted(docs)},
                None,
            )
    runtime = CommercialMemoryRuntime(
        source_guard=getattr(memory_runtime, "source_guard", None)
    )
    for memory in db.scalars(
        select(CommercialMemoryRecord).where(
            CommercialMemoryRecord.space_id == sid,
            CommercialMemoryRecord.audience == "project",
        )
    ):
        scope = MemoryScope(
            space_id=sid, actor_id=actor.user_id, project_id=memory.project_id
        )
        doc = view(visible_record, db, runtime.service(scope), scope, actor, memory.id)
        if doc is not None:
            yield "project_memory", doc.id, doc.revision, memory_record_out(doc), None
    for profile in db.scalars(
        select(OrganizationProfileRevision).where(
            OrganizationProfileRevision.space_id == sid
        )
    ):
        yield "organization_profile", sid, profile.revision, profile.payload, None
    for draft in db.scalars(
        select(CommercialDraft).where(CommercialDraft.space_id == sid)
    ):
        if draft.kind == "experience" or not view(
            workspace.draft_for_actor, db, actor, draft.id
        ):
            continue
        for version in db.scalars(
            select(CommercialDraftRevision).where(
                CommercialDraftRevision.draft_id == draft.id
            )
        ):
            if (
                view(workspace._lineage_current, db, sid, version.content, actor)
                is not None
            ):
                yield (
                    "draft",
                    draft.id,
                    version.revision,
                    {
                        "content": version.content,
                        "revision": version.revision,
                        "title": draft.title,
                        "kind": draft.kind,
                    },
                    None,
                )
        for binding in db.scalars(
            select(CommercialReviewBinding).where(
                CommercialReviewBinding.draft_id == draft.id
            )
        ):
            doc = view(workspace.review_out, db, binding, actor)
            if doc:
                yield (
                    "draft_review",
                    binding.review_id,
                    binding.draft_revision,
                    doc,
                    None,
                )
    for row in db.scalars(select(WorkRecord).where(WorkRecord.space_id == sid)):
        versions = db.scalars(
            select(WorkRecordRevision)
            .where(WorkRecordRevision.record_id == row.id)
            .order_by(WorkRecordRevision.revision.desc())
        ).all()
        for version in versions:
            doc = view(
                process_record, db, actor, sid, row, records.output(row, version)
            )
            if doc is None and version.revision == row.revision:
                break
            if doc is not None:
                yield row.kind, row.id, version.revision, doc, None


def subset_value(value, allowed):
    # Compare nested shared fields and list members; redaction placeholders may differ.
    if isinstance(value, dict) and isinstance(allowed, dict):
        return {
            k: result
            for k, v in value.items()
            if k in allowed and (result := subset_value(v, allowed[k])) is not OMIT
        }
    if isinstance(value, list) and isinstance(allowed, list):
        by_id = {
            v["id"]: v
            for v in allowed
            if isinstance(v, dict) and isinstance(v.get("id"), str)
        }
        result = []
        for v in value:
            if (
                isinstance(v, dict)
                and isinstance(v.get("id"), str)
                and v["id"] in by_id
            ):
                result.append(subset_value(v, by_id[v["id"]]))
            elif v in allowed:
                result.append(v)
        return result
    return value if type(value) is type(allowed) and value == allowed else OMIT


OMIT = object()


def archive_manifest(db, owner, sid, *, memory_runtime=None):
    space = require_role(db, sid, owner, "owner")
    roles = {
        m.member_id: m.role
        for m in db.scalars(
            select(KnowledgeSpaceMembership).where(
                KnowledgeSpaceMembership.space_id == sid
            )
        )
        if m.role in {"owner", "viewer", "reviewer", "editor"}
    }
    roles[str(space.owner_user_id)] = "owner"
    credentials = db.scalars(
        select(CommercialCredential).where(
            CommercialCredential.is_active.is_(True),
            CommercialCredential.user_id.in_([UUID(k) for k in roles if valid_uuid(k)]),
        )
    ).all()
    members = {
        str(c.user_id): {"role": roles[str(c.user_id)], "persona": c.persona}
        for c in credentials
    }
    owner_id = str(owner.user_id)
    objects, blobs, payloads = {}, {}, {}
    for kind, key, version, data, body in projections(db, owner, sid, memory_runtime):
        identity = f"{kind}/{key}/{version}"
        payload = jsonable_encoder(data)
        raw = encoded(payload)
        digest = hashed(raw)
        blobs[digest] = raw
        payloads[identity] = payload
        obj = {
            "key": identity,
            "kind": kind,
            "id": str(key),
            "revision": version,
            "views": {owner_id: digest},
        }
        if body is not None:
            obj["attachment"] = hashed(body)
            blobs[obj["attachment"]] = body
        objects[identity] = obj
    for c in credentials:
        uid = str(c.user_id)
        if uid == owner_id:
            continue
        for kind, key, version, content, _ in projections(
            db, Principal(c.user_id, persona=c.persona), sid, memory_runtime
        ):
            identity = f"{kind}/{key}/{version}"
            if identity not in objects:
                continue
            reader = subset_value(jsonable_encoder(content), payloads[identity])
            if reader is OMIT:
                continue
            raw = encoded(reader)
            fingerprint = hashed(raw)
            blobs[fingerprint] = raw
            objects[identity]["views"][uid] = fingerprint
    require_role(db, sid, owner, "owner")
    entries = sorted(objects.values(), key=lambda o: o["key"])
    targets = defaultdict(set)
    for o in entries:
        for member in o["views"]:
            targets[(member, o["id"])].add(o["kind"])
    for o in entries:
        # Resolve actual links for each reader's redacted payload; original version pins remain in payload.
        o["links"] = {}
        for uid, fingerprint in o["views"].items():
            refs = set()
            for key in referenced_ids(json.loads(blobs[fingerprint])):
                for kind in targets.get((uid, key), []):
                    if (kind, key) != (o["kind"], o["id"]):
                        refs.add((kind, key))
            o["links"][uid] = sorted([list(x) for x in refs])
    manifest = {
        "format": FORMAT,
        "space_id": str(sid),
        "name": space.name,
        "members": members,
        "objects": entries,
        "counts": dict(sorted(Counter(o["kind"] for o in entries).items())),
        "blobs": {k: len(v) for k, v in sorted(blobs.items())},
        "scope": EXCLUDED,
    }
    manifest["digest"] = hashed(encoded(manifest))
    return manifest, blobs


def valid_uuid(s):
    try:
        UUID(s)
    except (ValueError, TypeError):
        return False
    return True


def referenced_ids(data):
    if isinstance(data, dict):
        for value in data.values():
            yield from referenced_ids(value)
    elif isinstance(data, list):
        for value in data:
            yield from referenced_ids(value)
    elif isinstance(data, str) and len(data) == 36 and valid_uuid(data):
        yield data


def build_archive(db, actor, sid, *, memory_runtime=None):
    manifest, blobs = archive_manifest(db, actor, sid, memory_runtime=memory_runtime)
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as z:
        z.writestr("manifest.json", encoded(manifest))
        for digest, raw in sorted(blobs.items()):
            z.writestr("blobs/" + digest, raw)
    return out.getvalue(), manifest["digest"]
