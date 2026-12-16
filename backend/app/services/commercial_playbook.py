"""Team-context adapter around the original deterministic research card compiler."""

from uuid import UUID
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, update

from app.models.commercial_business import CommercialOpportunity
from app.models.commercial_migration import MigrationItem, MigrationManifest
from app.models.commercial_playbook import ActionAssignment, AssignmentEvent, PlaybookRevision
from app.schemas.research import ResearchReportResponse
from app.services import commercial_business as business
from app.services import commercial_migration as migration
from app.services.commercial_identity import require_role, utc
from app.services.research.clarification import require_formal_research_delivery
from app.services.research.delivery_truth import apply_delivery_truth
from app.services.research_service import build_research_action_cards

RULE = "legacy_six_cards_team_v1"


def source(db, actor, opp, item_id):
    item = db.get(MigrationItem, item_id)
    batch = db.get(MigrationManifest, item.manifest_id) if item else None
    if not batch or batch.space_id != opp.space_id or item.source_kind != "report":
        raise HTTPException(404, "Imported report not found in this opportunity's space")
    return migration.read_item(db, actor, item.id)


def compile_plan(db, actor, opp, item_id):
    imported = source(db, actor, opp, item_id)
    payload = imported["snapshot"]["report_payload"]
    try:
        report = apply_delivery_truth(ResearchReportResponse.model_validate(payload))
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, "Imported report needs evidence or repair before planning") from exc
    try:
        report = require_formal_research_delivery(report)
    except ValueError as exc:
        recovery = [x for x in build_research_action_cards(report) if x.action_type == "evidence_recovery"]
        if not recovery:
            raise HTTPException(
                409, "Formal delivery gate rejected this report. Collect additional evidence."
            ) from exc
        cards = recovery
    else:
        cards = build_research_action_cards(report)
    return {
        "migration_item_id": str(item_id),
        "source_digest": imported["source_digest"],
        "source_id": imported["source_id"],
        "rule_version": RULE,
        "evidence_kind": "report_excerpt",
        "mode": "recovery" if all(x.action_type == "evidence_recovery" for x in cards) else "formal",
        "cards": [c.model_dump(mode="json") for c in cards],
    }


def preview(db, actor, oid, payload):
    return compile_plan(db, actor, business._opportunity(db, actor, oid), payload.migration_item_id)


def locked_opp(db, actor, oid):
    business._opportunity(db, actor, oid, "reviewer")
    # SQLite and PostgreSQL both serialize writers on this project without changing its business revision.
    db.execute(
        update(CommercialOpportunity)
        .where(CommercialOpportunity.id == oid)
        .values(revision=CommercialOpportunity.revision)
    )
    return business._opportunity(db, actor, oid, "reviewer")


def plan_out(db, actor, opp, row):
    source(db, actor, opp, row.migration_item_id)
    return {"id": str(row.id), "opportunity_id": str(opp.id), "revision": row.revision, **row.content}


def save(db, actor, oid, payload):
    opp = locked_opp(db, actor, oid)
    request = migration.fingerprint(payload.model_dump(mode="json"))
    scope = select(PlaybookRevision).where(PlaybookRevision.opportunity_id == oid)
    prior = db.scalar(
        scope.where(
            PlaybookRevision.actor_id == actor.user_id, PlaybookRevision.request_key == payload.idempotency_key
        )
    )
    if prior:
        if prior.request_digest != request:
            raise HTTPException(409, "Playbook idempotency conflict")
        return plan_out(db, actor, opp, prior)
    content = compile_plan(db, actor, opp, payload.migration_item_id)
    latest = db.scalar(scope.order_by(PlaybookRevision.revision.desc()).limit(1))
    if latest and latest.content == content:
        return plan_out(db, actor, opp, latest)
    if (latest.revision if latest else 0) != payload.expected_revision:
        raise HTTPException(409, "Playbook revision changed")
    row = PlaybookRevision(
        opportunity_id=oid,
        actor_id=actor.user_id,
        request_key=payload.idempotency_key,
        request_digest=request,
        migration_item_id=payload.migration_item_id,
        revision=payload.expected_revision + 1,
        content=content,
    )
    db.add(row)
    business._commit(db)
    return plan_out(db, actor, opp, row)


def list_plans(db, actor, oid, *, summary=False, after=None, limit=25, revision=None):
    from app.services.commercial_list_scope import bad_cursor, project_list

    if (after and not summary) or (revision is not None and summary):
        bad_cursor()
    with project_list(db, actor, oid) as scope:
        query = (
            select(PlaybookRevision)
            .where(PlaybookRevision.opportunity_id == oid)
            .order_by(PlaybookRevision.revision.desc())
        )
        if revision is not None:
            row = db.scalar(query.where(PlaybookRevision.revision == revision))
            if not row:
                raise HTTPException(404, "计划版本不存在")
            scope.reports.add(row.migration_item_id)
            return plan_out(db, actor, scope.opp, row)

        current_revision = (
            db.scalar(
                select(PlaybookRevision.revision)
                .where(PlaybookRevision.opportunity_id == oid)
                .order_by(PlaybookRevision.revision.desc())
                .limit(1)
            )
            or 0
        )

        def cursor(rev):
            return f"{rev}." + migration.fingerprint([scope.scope, rev, current_revision])

        if after:
            prefix = after.partition(".")[0]
            if not prefix.isdecimal() or len(prefix) > 12 or after != cursor(int(prefix)):
                bad_cursor()
            query = query.where(PlaybookRevision.revision < int(prefix))
        result = {"items": [], "current_revision": current_revision}
        if summary:
            result["next_cursor"] = None
        while True:
            rows = db.scalars(query.limit(100)).all()
            if not rows:
                return result
            allowed = migration.visible_reports(
                db, scope.opp.space_id, {row.migration_item_id for row in rows}
            )
            for row in rows:
                if row.migration_item_id not in allowed:
                    continue
                if summary and len(result["items"]) == limit:
                    result["next_cursor"] = cursor(result["items"][-1]["revision"])
                    return result
                scope.reports.add(row.migration_item_id)
                content = row.content
                if summary:
                    content = {
                        "title": (allowed[row.migration_item_id] or "")[:100],
                        "actor_id": str(row.actor_id),
                        "mode": content["mode"],
                        "rule_version": content["rule_version"],
                        "card_count": len(content["cards"]),
                    }
                result["items"].append(
                    {"id": str(row.id), "opportunity_id": str(oid), "revision": row.revision, **content}
                )
            if len(rows) < 100:
                return result
            query = query.where(PlaybookRevision.revision < rows[-1].revision)


def compare(db, actor, oid, version, base):
    opp = business._opportunity(db, actor, oid)
    scope = select(PlaybookRevision).where(PlaybookRevision.opportunity_id == oid)
    records = []
    for rev in (base, version):
        row = db.scalar(scope.where(PlaybookRevision.revision == rev))
        if not row:
            raise HTTPException(404, "Plan revision not found")
        plan = plan_out(db, actor, opp, row)
        records.append({c["action_type"]: c for c in plan["cards"]})
    before, after = records
    changes = {
        k: {"before": before.get(k), "after": after.get(k)}
        for k in sorted(before.keys() | after.keys())
        if before.get(k) != after.get(k)
    }
    return {"base_revision": base, "revision": version, "changed_action_types": list(changes), "changes": changes}


def assignment_out(row):
    return {
        "id": str(row.id),
        "opportunity_id": str(row.opportunity_id),
        "playbook_id": str(row.playbook_id) if row.playbook_id else None,
        "origin_key": row.origin_key,
        "title": row.title,
        "owner_id": str(row.owner_id) if row.owner_id else None,
        "due_at": utc(row.due_at).isoformat() if row.due_at else None,
        "in_focus": row.in_focus,
        "revision": row.revision,
        "status": row.status,
    }


def authorized(db, actor, row, role="viewer"):
    opp = business._opportunity(db, actor, row.opportunity_id, role)
    if row.origin_key.startswith("claim-pair:"):
        from app.services.commercial_claim_pair import authorize_assignment
        authorize_assignment(db, actor, opp, row)
    if row.origin_key.startswith("impact:"):
        from app.services.commercial_r9_intake import authorize_task

        authorize_task(db, actor, opp, UUID(row.origin_key.partition(":")[2]))
    if row.origin_key.startswith("advice:"):
        from app.api.commercial_r8_materials import KIND, can_read_pin
        from app.services.commercial_work_record import lookup

        _, revision = lookup(db, actor, opp.space_id, KIND, UUID(row.origin_key.partition(":")[2]), opp.id)
        if not can_read_pin(db, actor, opp, revision.data):
            raise HTTPException(403, "The evidence for this assignment is no longer readable")
    if row.playbook_id:
        plan = db.get(PlaybookRevision, row.playbook_id)
        source(db, actor, opp, plan.migration_item_id)
    if row.origin_key.startswith("policy-follow:"):
        from app.services.commercial_policy_followup import authorize_task
        authorize_task(db,actor,opp,row)
    if row.origin_key.startswith("policy:"):
        from app.services.commercial_work_record import lookup

        _, policy = lookup(db, actor, opp.space_id, "policy_check", UUID(row.origin_key.split(":")[1]), opp.id)
        business._signal(db, actor, UUID(policy.data["signal_id"]), opp.space_id)
        from app.services.commercial_policy_checks import validate_evidence
        try:
            validate_evidence(db,actor,opp,policy.data)
        except HTTPException as exc:
            if exc.status_code in (409,422):
                raise HTTPException(404,"客户证明已修订，请重新核对") from None
            raise
    if row.origin_key.startswith(("coaching:", "first-visit:", "strategy-review:")):
        from app.api import commercial_advisory as advisory
        from app.services import commercial_work_record as records

        origin, record_id, *_ = row.origin_key.split(":")
        if origin in {"coaching", "first-visit"}:
            kind = "role_practice" if origin == "coaching" else "first_visit"
            record, revision = records.lookup(db, actor, opp.space_id, kind, UUID(record_id), opp.id)
            advisory.readable_practice(db, actor, opp, records.output(record, revision))
        else:
            advisory.review_for(db, actor, opp, UUID(record_id))
    return opp


def add_event(db, actor, row, action, reason, key, request):
    db.add(
        AssignmentEvent(
            assignment_id=row.id,
            opportunity_id=row.opportunity_id,
            actor_id=actor.user_id,
            revision=row.revision,
            action=action,
            reason=reason,
            request_key=key,
            request_digest=request,
            snapshot=assignment_out(row),
        )
    )


def add_assignment(
    db,
    actor,
    opportunity_id,
    *,
    origin_key,
    title,
    owner_id=None,
    due_at=None,
    playbook_id=None,
    in_focus=False,
    request_key=None,
    request_digest=None,
):
    """Add a task and its event, flush only. Caller commits the activity and task together."""
    opp = locked_opp(db, actor, opportunity_id)
    if owner_id:
        business._owner(db, actor, opp.space_id, owner_id)
    if not title or not title.strip() or len(title.strip()) > 400:
        raise HTTPException(422, "Assignment title must contain 1–400 characters")
    key = request_key or "origin:" + migration.fingerprint(origin_key)
    fingerprint = request_digest or migration.fingerprint(
        {
            "origin_key": origin_key,
            "title": title,
            "owner_id": str(owner_id),
            "due_at": utc(due_at).isoformat() if due_at else None,
        }
    )
    event = db.scalar(
        select(AssignmentEvent).where(
            AssignmentEvent.opportunity_id == opportunity_id,
            AssignmentEvent.actor_id == actor.user_id,
            AssignmentEvent.request_key == key,
        )
    )
    if event:
        if event.request_digest != fingerprint:
            raise HTTPException(409, "Assignment idempotency conflict")
        row = db.get(ActionAssignment, event.assignment_id)
        authorized(db, actor, row)
        return row
    existing = db.scalar(
        select(ActionAssignment).where(
            ActionAssignment.opportunity_id == opportunity_id, ActionAssignment.origin_key == origin_key
        )
    )
    if existing:
        authorized(db, actor, existing)
        return existing
    row = ActionAssignment(
        opportunity_id=opportunity_id,
        playbook_id=playbook_id,
        origin_key=origin_key,
        title=title.strip(),
        owner_id=owner_id,
        due_at=due_at,
        revision=1,
        in_focus=in_focus,
        status="open",
    )
    db.add(row)
    db.flush()
    add_event(db, actor, row, "create", "", key, fingerprint)
    db.flush()
    return row


def assign_card(db, actor, oid, payload):
    opp = locked_opp(db, actor, oid)
    plan = db.get(PlaybookRevision, payload.playbook_id)
    if not plan or plan.opportunity_id != oid:
        raise HTTPException(404, "Plan not found")
    cards = plan_out(db, actor, opp, plan)["cards"]
    card = next((c for c in cards if c["action_type"] == payload.action_type), None)
    if not card:
        raise HTTPException(422, "Action type is absent from this plan")
    base_key = "card:" + payload.action_type
    candidates = db.scalars(
        select(ActionAssignment)
        .where(
            ActionAssignment.opportunity_id == oid,
            (ActionAssignment.origin_key == base_key)
            | ActionAssignment.origin_key.startswith(base_key + ":", autoescape=True),
        )
        .order_by(ActionAssignment.created_at.desc(), ActionAssignment.id)
    )
    origin_key = base_key
    for existing in candidates:
        try:
            authorized(db, actor, existing)
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
            # Keep the old action bound to its own source; the new card can start a separate action.
            origin_key = f"{base_key}:{plan.id}"
        else:
            origin_key = existing.origin_key
            break
    row = add_assignment(
        db,
        actor,
        oid,
        origin_key=origin_key,
        title=payload.title or card["title"],
        owner_id=payload.owner_id,
        due_at=payload.due_at,
        playbook_id=plan.id,
        in_focus=payload.in_focus,
        request_key=payload.idempotency_key,
        request_digest=migration.fingerprint(payload.model_dump(mode="json")),
    )
    business._commit(db)
    return assignment_out(row)


def update_assignment(db, actor, aid, payload):
    row = db.get(ActionAssignment, aid, populate_existing=True)
    if not row:
        raise HTTPException(404, "Assignment not found")
    if row.origin_key.startswith(("impact:", "coaching:", "first-visit:", "strategy-review:")):
        from app.services.commercial_r7_sales import require_open_space
        project = business._opportunity(db, actor, row.opportunity_id, "reviewer")
        require_open_space(db, project.space_id)
    opp = locked_opp(db, actor, row.opportunity_id)
    db.refresh(row)
    authorized(db, actor, row, "reviewer")
    if row.origin_key.startswith("claim-pair:") and (
        payload.action in {"claim", "return"} or "owner_id" in payload.model_fields_set or "due_at" in payload.model_fields_set
    ):
        raise HTTPException(409, "请在岗位协作的标包派工单中办理")
    if row.origin_key.startswith("policy-follow:"):
        raise HTTPException(409,"请在政策机会研判中办理和回填回访依据")
    fingerprint = migration.fingerprint({"id": str(aid), **payload.model_dump(mode="json", exclude_unset=True)})
    prior = db.scalar(
        select(AssignmentEvent).where(
            AssignmentEvent.opportunity_id == opp.id,
            AssignmentEvent.actor_id == actor.user_id,
            AssignmentEvent.request_key == payload.idempotency_key,
        )
    )
    if prior:
        if prior.request_digest != fingerprint:
            raise HTTPException(409, "Assignment idempotency conflict")
        return prior.snapshot
    from app.services.commercial_weekly_plan import protect_legacy
    protect_legacy(db, row, payload.action)
    if row.revision != payload.expected_revision:
        raise HTTPException(409, "Assignment changed. Reload before retrying.")
    if payload.action == "claim" and row.owner_id not in (None, actor.user_id):
        raise HTTPException(409, "Assignment already has an owner")
    if row.owner_id not in (None, actor.user_id) and actor.user_id != opp.owner_id:
        require_role(db, opp.space_id, actor, "owner")
    allowed = {
        "open": {"claim", "return", "complete", "edit"},
        "returned": {"reopen", "claim", "edit"},
        "completed": {"reopen"},
    }
    if payload.action not in allowed.get(row.status, set()):
        raise HTTPException(409, "Invalid assignment transition")
    fields = payload.model_fields_set
    if (
        ("owner_id" in fields and payload.action != "edit")
        or ("title" in fields and not payload.title)
        or ("in_focus" in fields and payload.in_focus is None)
    ):
        raise HTTPException(422, "Use edit to change the owner; title and focus cannot be null")
    if "owner_id" in fields and payload.owner_id:
        business._owner(db, actor, opp.space_id, payload.owner_id)
        if row.origin_key.startswith("impact:"):
            from app.models.commercial_identity import CommercialCredential
            from app.services.commercial_identity import Principal

            member = db.get(CommercialCredential, payload.owner_id)
            authorized(db, Principal(member.user_id, persona=member.persona), row, "reviewer")
    if row.origin_key.startswith("impact:") and "due_at" in fields and payload.due_at is None:
        raise HTTPException(422, "标包落实任务须保留截止时间")
    for key in fields & {"title", "due_at", "in_focus", "owner_id"}:
        setattr(row, key, getattr(payload, key))
    if payload.action == "return":
        if not payload.reason:
            raise HTTPException(422, "Return reason required")
        previous_owner = None
        if row.origin_key.startswith("joint-visit:"):
            previous_owner = UUID(row.origin_key.split(":")[1])
            business._owner(db, actor, opp.space_id, previous_owner)
        row.owner_id, row.status = previous_owner, "returned"
    elif payload.action == "claim":
        row.owner_id, row.status = actor.user_id, "open"
    elif payload.action == "complete":
        row.status = "completed"
    elif payload.action == "reopen":
        row.status = "open"
    row.revision += 1
    add_event(db, actor, row, payload.action, payload.reason, payload.idempotency_key, fingerprint)
    business._commit(db)
    return assignment_out(row)


def assignments(db, actor, *, oid=None, space_id=None, focus_only=False, only_mine=False):
    if oid is not None:
        business._opportunity(db, actor, oid)
        stmt = select(ActionAssignment).where(ActionAssignment.opportunity_id == oid)
    else:
        require_role(db, space_id, actor)
        stmt = (
            select(ActionAssignment).join(CommercialOpportunity).where(CommercialOpportunity.space_id == space_id)
        )
    if focus_only:
        stmt = stmt.where(ActionAssignment.in_focus.is_(True))
    coordination = (
        select(AssignmentEvent.reason)
        .where(AssignmentEvent.assignment_id == ActionAssignment.id, AssignmentEvent.action == "weekly_coordination")
        .order_by(AssignmentEvent.revision.desc()).limit(1).scalar_subquery()
    )
    from app.services import commercial_weekly_plan as planning
    weekly_state = (
        select(AssignmentEvent.snapshot)
        .where(AssignmentEvent.assignment_id == ActionAssignment.id, AssignmentEvent.action == planning.EVENT)
        .order_by(AssignmentEvent.revision.desc()).limit(1).scalar_subquery()
    )
    result = []
    for row, note, state in db.execute(
        stmt.add_columns(coordination, weekly_state).order_by(
            ActionAssignment.due_at.asc().nullslast(), ActionAssignment.created_at, ActionAssignment.id
        )
    ):
        try:
            opp = authorized(db, actor, row)
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        receipt = planning.assignment_receipt(db, actor, opp, state["coordination"]) if state else {}
        if only_mine and row.owner_id != actor.user_id and not receipt.get("weekly_receipt",{}).get("can_respond"):
            continue
        result.append({**assignment_out(row), **receipt, **({"weekly_decision": note} if note else {})})
    return {"items": result}
