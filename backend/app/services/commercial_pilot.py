"""Workspace pilot participation, decisions and the scheduling exit barrier."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, update

from app.models.commercial_identity import CommercialCredential
from app.models.commercial_runtime import CommercialRun, CommercialToolCall
from app.models.commercial_work_record import WorkRecord
from app.models.decision_studio_entities import KnowledgeSpace
from app.services import commercial_work_record as records
from app.services.commercial_business import _opportunity, _owner
from app.services.commercial_identity import require_role

PILOT = "commercial_pilot"
EXIT = "workspace_scheduling_exit"
ERASURE = "workspace_erasure_review"
ROLES = ("sales", "sa", "delivery", "service")
METRICS = {
    "sales": "preparation_minutes",
    "sa": "missed_items",
    "delivery": "returned_handoffs",
    "service": "reopened_cases",
}
TASKS = {
    "sales": "收到情报分派后，查原文并准备首次拜访。提交拜访要点和下一步，记录准备分钟数。",
    "sa": "商机进入方案评审后，核对需求与证据缺口。提交核对清单，记录复核人发现的遗漏项数。",
    "delivery": "商机进入交付后，逐条核对交接范围与验收条件。提交签收或退回记录，统计退回次数。",
    "service": "接收有交付依据的工单后，跟踪处理与验证。记录关闭或重开的理由，统计重开数。",
}


def now():
    return datetime.now(UTC).isoformat()


def scheduling_stopped(db, space_id):
    return (
        db.scalar(
            select(WorkRecord.id).where(
                WorkRecord.space_id == space_id,
                WorkRecord.kind == EXIT,
                WorkRecord.object_key == "exit",
            )
        )
        is not None
    )


def lock_space(db, space_id):
    db.execute(
        update(KnowledgeSpace)
        .where(KnowledgeSpace.id == space_id)
        .values(status=KnowledgeSpace.status)
    )


def check_projects(db, actor, sid, data):
    for case in data["cases"]:
        opp = _opportunity(db, actor, UUID(case["opportunity_id"]))
        if opp.space_id != sid:
            raise HTTPException(403, "Project is outside the pilot workspace")


def readable_trial(db, actor, sid, item):
    from app.services import commercial_quality as quality

    data = item["data"]
    check_projects(db, actor, sid, data)
    decisions = []
    for decision in data["decisions"]:
        report = decision.get("quality")
        if report is None:
            decisions.append(decision)
            continue
        allowed = []
        for ref in report["sample_versions"]:
            try:
                row, version = records.lookup(
                    db,
                    actor,
                    sid,
                    quality.SAMPLE,
                    UUID(ref["id"]),
                    version=ref["revision"],
                )
                quality.archive_item(db, actor, sid, row, records.output(row, version))
            except HTTPException as exc:
                if exc.status_code not in (403, 404, 409, 410):
                    raise
            else:
                allowed.append(ref)
        decisions.append(
            {**decision, "quality": {**report, "sample_versions": allowed}}
        )
    from app.services.commercial_pilot_capacity import readiness
    from app.services.commercial_trial_options import comparison_report, readable_comparisons, readable_decisions
    visible = readable_comparisons(db, actor, sid, data)
    visible_ids = {c["id"] for c in visible}
    options = readable_decisions(db, actor, data, visible_ids)
    # Cost inputs have their own role-checked view and never travel with the general listing.
    listed = {k:v for k,v in data.items() if k!="worklogs"}
    return {**item, "data": {**listed, "decisions": decisions, "option_comparisons": visible, "option_decisions": options,
                             "option_metrics": comparison_report(visible), "capacity": readiness(sid, item["id"])}}


def store(db, actor, sid, kind, key, cmd, fn, role="owner", expected=None):
    return records.write(
        db,
        actor,
        space_id=sid,
        kind=kind,
        object_key=key,
        opportunity_id=None,
        command=cmd,
        expected=cmd.expected_revision if expected is None else expected,
        create_data=fn,
        role=role,
    )


def start(db, actor, sid, cmd):
    require_role(db, sid, actor, "owner")
    lock_space(db, sid)
    if scheduling_stopped(db, sid):
        raise HTTPException(409, "Workspace has exited")
    data = cmd.model_dump(mode="json", exclude={"idempotency_key"})
    check_projects(db, actor, sid, data)
    for role, user_id in cmd.participants.items():
        _owner(db, actor, sid, user_id)
        credential = db.get(CommercialCredential, user_id)
        if credential is None or not credential.is_active or credential.persona != role:
            raise HTTPException(422, "Participant does not hold the nominated role")
    data.update(
        role_tasks={**TASKS, **(data.get("role_tasks") or {})},
        confirmations={},
        observations=[],
        decisions=[],
        status="awaiting_confirmation",
        created_at=now(),
    )
    return store(
        db,
        actor,
        sid,
        PILOT,
        records.new_object_key(sid, actor, cmd.idempotency_key),
        cmd,
        lambda _id, _: data,
        expected=0,
    )


def eligible_items(db, actor, sid):
    items = []
    for item in records.documents(db, actor, sid, PILOT):
        try:
            item = readable_trial(db, actor, sid, item)
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        items.append(item)
    return items


def role_for(actor, data):
    role = actor.persona
    if role not in ROLES or data["participants"][role] != str(actor.user_id):
        raise HTTPException(
            403, "Only the nominated participant can attest their own work"
        )
    return role


def change(db, actor, sid, pid, cmd, fn, role="reviewer"):
    require_role(db, sid, actor, role)
    row, current = records.lookup(db, actor, sid, PILOT, pid)
    check_projects(db, actor, sid, current.data)
    lock_space(db, sid)
    if scheduling_stopped(db, sid):
        raise HTTPException(409, "Workspace has exited")
    saved = store(db, actor, sid, PILOT, row.object_key, cmd, fn, role=role)
    return readable_trial(db, actor, sid, saved)


def confirm(db, actor, sid, pid, cmd):
    def save(_id, data):
        role = role_for(actor, data)
        if data["status"] == "closed" or role in data["confirmations"]:
            raise HTTPException(409, "This scope has already been confirmed or closed")
        if cmd.attestation == "participant" and data["environment"] == "rehearsal":
            raise HTTPException(422, "Rehearsals only accept simulated attestations")
        confirmations = {
            **data["confirmations"],
            role: {
                "actor_id": str(actor.user_id),
                "at": now(),
                "attestation": cmd.attestation,
                "scope_note": cmd.note,
            },
        }
        return {
            **data,
            "confirmations": confirmations,
            "status": "active"
            if set(confirmations) == set(ROLES)
            else "awaiting_confirmation",
        }

    return change(db, actor, sid, pid, cmd, save)


def observe(db, actor, sid, pid, cmd):
    def save(_id, data):
        role = role_for(actor, data)
        if role not in data["confirmations"] or data["status"] == "closed":
            raise HTTPException(409, "Confirm the scope before recording work")
        if str(cmd.opportunity_id) not in {c["opportunity_id"] for c in data["cases"]}:
            raise HTTPException(422, "Case outside signed scope")
        item = cmd.model_dump(
            mode="json", exclude={"expected_revision", "idempotency_key"}
        )
        if role != "sales" and any(
            n is not None and n != int(n) for n in (item["baseline"], item["result"])
        ):
            raise HTTPException(422, "Counts must be whole numbers")
        obs = {
            **item,
            "role": role,
            "metric": METRICS[role],
            "actor_id": str(actor.user_id),
            "at": now(),
        }
        if any(
            x["role"] == role and x["opportunity_id"] == item["opportunity_id"]
            for x in data["observations"]
        ):
            raise HTTPException(
                409, "An observation for this role and case already exists"
            )
        return {**data, "observations": [*data["observations"], obs]}

    return change(db, actor, sid, pid, cmd, save)


def evidence(data):
    rows = data["observations"]
    by_role = {}
    for role in ROLES:
        relevant = [r for r in rows if r["role"] == role]
        paired = [
            r
            for r in relevant
            if r["baseline"] is not None
            and r["result"] is not None
            and r["outcome"] == "completed"
        ]
        by_role[role] = {
            "metric": METRICS[role],
            "observations": len(relevant),
            "paired": len(paired),
            "deltas": [r["result"] - r["baseline"] for r in paired],
            "failed": sum(r["outcome"] == "failed" for r in relevant),
            "abandoned": sum(r["outcome"] == "abandoned" for r in relevant),
            "maintenance_minutes": sum(r["maintenance_minutes"] for r in relevant),
        }
        for field in ("baseline_minutes", "assisted_minutes", "missed_items", "rework_count", "human_checks", "actual_cost_fen"):
            known = [r[field] for r in relevant if r.get(field) is not None]
            by_role[role][field] = {"total":sum(known), "known":len(known), "unknown":len(relevant)-len(known)}
    return by_role


def decide(db, actor, sid, pid, cmd):
    def save(_id, data):
        from app.services.commercial_quality import dashboard

        if data["status"] == "closed":
            raise HTTPException(409, "The pilot has a final decision")
        metrics = evidence(data)
        live = all(
            data["confirmations"].get(r, {}).get("attestation") == "participant"
            for r in ROLES
        )
        paired = all(g["paired"] > 0 for g in metrics.values())
        represented = {
            r["opportunity_id"]
            for r in data["observations"]
            if r["outcome"] == "completed"
        }
        if cmd.decision == "expand" and (
            not live or not paired or len(represented) != len(data["cases"])
        ):
            raise HTTPException(
                422,
                "Expansion requires signed real participation, completed case coverage and paired role evidence",
            )
        case_ids = {c["opportunity_id"] for c in data["cases"]}
        board = dashboard(db, actor, sid, opportunity_ids=case_ids)
        registered = board["policy"]
        matching = [
            s
            for s in board["samples"]
            if registered
            and s["data"]["opportunity_id"] in case_ids
            and s["data"]["policy_revision"] == registered["revision"]
            and s["data"]["provenance"] != "synthetic"
            and any(
                o["workflow"] == "assisted" and o["outcome"] != "excluded"
                for o in s["data"]["observations"]
            )
        ]
        gates = board["gates"]
        if cmd.decision == "expand" and (
            gates["status"] != "observed"
            or {s["data"]["opportunity_id"] for s in matching} != case_ids
        ):
            raise HTTPException(
                422,
                "Expansion requires observed operational criteria and authorized quality samples for each pilot project",
            )
        from app.services.commercial_pilot_capacity import readiness
        capacity = readiness(sid, pid)
        if cmd.decision == "expand":
            if not capacity["ready"]:
                raise HTTPException(422, "扩容须核对两个版本的24小时连续回执和本试点的目标环境负载")
            for role in ROLES:
                if not any(row["role"] == role and row["outcome"] == "completed"
                           and all(row.get(k) is not None for k in ("baseline", "result", "baseline_minutes", "assisted_minutes",
                                                                    "missed_items", "rework_count", "human_checks", "actual_cost_fen"))
                           for row in data["observations"]):
                    raise HTTPException(422, "各岗位须有成对记录及完整耗时、错漏、复核与费用")
        decision = {
            "capacity": capacity,
            "choice": cmd.decision,
            "reason": cmd.reason,
            "next_review": cmd.next_review,
            "actor_id": str(actor.user_id),
            "at": now(),
            "evidence": metrics,
            "quality": {
                "policy_revision": registered["revision"] if registered else None,
                "status": gates["status"],
                "reasons": gates["reasons"],
                "missing": gates["missing"],
                "sample_versions": [
                    {"id": s["id"], "revision": s["revision"]} for s in matching
                ],
            },
            "basis": "paired" if paired else "observational",
            "environment": data["environment"],
        }
        return {
            **data,
            "decisions": [*data["decisions"], decision],
            "status": data["status"] if cmd.decision == "revise" else "closed",
        }

    return change(db, actor, sid, pid, cmd, save, role="owner")


def memory_exit_items(db, sid):
    from app.models.commercial_memory_entities import CommercialMemoryReceipt as Receipt, CommercialMemoryRecord as Record

    query = select(Receipt, Record).join(Record).where(
        Record.space_id == sid,
        Receipt.status.in_(("pending", "unknown", "dispatching", "deleting", "delete_unknown", "delete_pending"))
        | ((Receipt.provider == "memos") & (Receipt.status == "deleted")),
    ).order_by(Receipt.id)
    return [
        {"kind": "memory_projection", "id": str(receipt.id), **(
            {"memory_id": str(record.id), "project_id": str(record.project_id) if record.project_id else None}
            if record.audience == "project" else {}
        )}
        for receipt, record in db.execute(query)
    ]


def exit_with_current_memory(db, sid, snapshot):
    if snapshot is None:
        return None
    historical = snapshot["data"]["unresolved"]
    others = [item for item in historical if item["kind"] != "memory_projection"]
    return {**snapshot, "data": {**snapshot["data"], "unresolved_at_exit": historical,
                                 "unresolved": [*others, *memory_exit_items(db, sid)]}}


def exit_space(db, actor, sid, cmd):
    require_role(db, sid, actor, "owner")
    lock_space(db, sid)
    _owner(db, actor, sid, cmd.reconciliation_owner_id)

    def close(_id, _data):
        from app.services import commercial_runtime as runtime

        unresolved = []
        unresolved_runs = select(CommercialToolCall.run_id).where(
            CommercialToolCall.status.in_(("reserved", "unknown"))
        )
        runs = db.scalars(
            select(CommercialRun)
            .where(
                CommercialRun.space_id == sid,
                (
                    CommercialRun.status.not_in(runtime.TERMINAL)
                    | CommercialRun.id.in_(unresolved_runs)
                ),
            )
            .with_for_update()
        )
        for run in runs:
            calls = db.scalars(
                select(CommercialToolCall).where(
                    CommercialToolCall.run_id == run.id,
                    CommercialToolCall.status.in_(("unknown", "reserved")),
                )
            ).all()
            for call in calls:
                call.status = "unknown"
                call.error_code = "workspace_exit_reconciliation"
                unresolved.append(
                    {"kind": "tool", "id": str(call.id), "run_id": str(run.id)}
                )
            run.status = "reconcile_required" if calls else "cancelled"
            run.fence += 1
            run.lease_expires_at = None
            runtime._receipt(
                db,
                run,
                "workspace_exited",
                "failed" if calls else "cancelled",
                actor=str(actor.user_id),
                payload={"reason": cmd.reason},
            )
        unresolved.extend(memory_exit_items(db, sid))
        from app.models.commercial_work_record import WorkRecordRevision
        from app.services import commercial_service_cases as cases

        active_cases = db.execute(
            select(WorkRecord, WorkRecordRevision)
            .join(
                WorkRecordRevision,
                (WorkRecordRevision.record_id == WorkRecord.id)
                & (WorkRecordRevision.revision == WorkRecord.revision),
            )
            .where(WorkRecord.space_id == sid, WorkRecord.kind == cases.KIND)
        )
        for case, ver in active_cases:
            intent = ver.data.get("crm", {}).get("intent", {})
            if intent.get("status") != "unknown":
                continue
            item = {"kind": "crm_write"}
            try:
                cases.get(db, actor, case.opportunity_id, case.id)
            except HTTPException as exc:
                if exc.status_code not in (403, 404, 409, 410):
                    raise
            else:
                item.update(id=str(case.id), request_id=intent["request_id"])
            unresolved.append(item)
        return {
            "stopped_at": now(),
            "reason": cmd.reason,
            "reconciliation_owner_id": str(cmd.reconciliation_owner_id),
            "unresolved": unresolved,
            "actor_id": str(actor.user_id),
            "erased_objects": 0,
        }

    return exit_with_current_memory(db, sid, store(db, actor, sid, EXIT, "exit", cmd, close, expected=0))
