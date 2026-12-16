"""Period coverage, policy opportunity actions and evidence-backed package recommendations."""

from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, func

from app.models.collector_evidence_entities import CollectorDocumentRevision, CollectorSourceSpan
from app.models.commercial_intelligence import (
    IntelligenceSignal,
    IntelligenceSignalRevision,
)
from app.models.commercial_signal_evidence import SignalAttachmentRevision
from app.models.commercial_work_record import WorkRecord
from app.schemas.commercial_business import EvidenceRef
from app.services import commercial_bid as bids
from app.services import commercial_business as business
from app.services import commercial_intelligence as intel
from app.services import commercial_work_record as records
from app.services import commercial_pilot as pilot
from app.services import commercial_knowledge as kb
from app.services import commercial_policy_followup as followup
from app.services.commercial_meeting_guide import effective_submission
from app.services.commercial_runtime import digest

BEIJING = timezone(timedelta(hours=8))
COVERAGE = "r7_source_coverage"
POLICY = "r7_policy_opportunity"
DECISION = "r7_bid_decision"


def period_source(db, actor, sid, source_id, role="viewer"):
    source = intel.source_for(db, actor, source_id, role)
    if source.space_id != sid:
        raise HTTPException(404, "该栏目不属于当前团队")
    return source


def writable(db, sid):
    pilot.lock_space(db, sid)
    if pilot.scheduling_stopped(db, sid):
        raise HTTPException(409, "该空间已退出，不能写入新记录")


def readable_revision(db, actor, sid, signal_id, revision_id):
    from app.services.commercial_list_scope import current

    window = current(db, actor)
    key = UUID(str(signal_id))
    if window is not None and sid == window.opp.space_id and key in window.revisions:
        if str(window.revisions[key][1]) == str(revision_id):
            return intel.column_url(window.payload(key)["url"], window.grants[window.revisions[key][0]])
    signal = intel.signal_for(db, actor, UUID(signal_id), check_current_url=False)
    source = period_source(db, actor, sid, signal.source_id)
    payload = db.scalar(
        select(IntelligenceSignalRevision.payload).where(
            IntelligenceSignalRevision.signal_id == signal.id,
            IntelligenceSignalRevision.revision_id == UUID(revision_id),
        )
    )
    if not payload:
        raise HTTPException(404, "来源修订不存在")
    return intel.column_url(payload["url"], source.config)


def bid_scope(db, actor, opp, data):
    urls = {}
    refs = [r.get(k) for r in data["rows"] for k in ("evidence", "proof_evidence")]
    refs.extend(c["evidence"] for c in data["corrections"])
    for row in data["rows"]:
        if row.get("entry_id"):
            entry = kb.pinned(
                db,
                actor,
                opp.space_id,
                UUID(row["entry_id"]),
                row["entry_revision"],
                opportunity_id=opp.id,
                for_use=False,
            )
            refs.extend(ref for ref in entry["data"]["sources"] if "signal_id" in ref)
    for ref in refs:
        if ref and ref["revision_id"] not in urls:
            urls[ref["revision_id"]] = readable_revision(
                db, actor, opp.space_id, ref["signal_id"], ref["revision_id"]
            )
    return urls


def archive_item(db, actor, space_id, row, item):
    """Revalidate the references pinned by this exact work-record revision."""
    data = item["data"]
    try:
        if row.kind == COVERAGE:
            source = period_source(db, actor, space_id, UUID(data["source_id"]))
            for url in data["expected_urls"]:
                intel.column_url(url, source.config)
        elif row.kind == POLICY:
            if data.get("followup"):
                followup.readable(db,actor,business._opportunity(db,actor,row.opportunity_id),data["followup"])
            checks = policy_options(db, actor, row.opportunity_id)["items"]
            if not any(
                c["check_id"] == data["check_id"]
                and c["check_revision"] == data.get("check_revision",1)
                and c["revision_id"] == data["source_revision"]
                and c["signal_id"] == data["signal_id"]
                for c in checks
            ):
                return None
        elif row.kind == DECISION:
            opp = business._opportunity(db, actor, row.opportunity_id)
            if opp.space_id != space_id:
                return None
            historical = bids.record(
                db, actor, opp, UUID(data["bid_id"]), data["bid_revision"]
            )
            safe = bids.safe(db, actor, opp, records.output(*historical), strict=True, archive_only=True)
            bid_scope(db, actor, opp, safe["data"])
            decision_refs(db, actor, space_id, data.get("clock_refs"))
        else:
            return None
    except HTTPException as exc:
        if exc.status_code not in {403, 404, 409, 422}:
            raise
        return None
    return item


def coverage_result(db, actor, sid, item):
    from app.services.commercial_manifest import reconcile
    from app.services.commercial_manifest_audit import audit_manifest
    from app.services.commercial_notice_fields import notice_instant

    data = item["data"]
    source = period_source(db, actor, sid, UUID(data["source_id"]))
    urls = [intel.column_url(url, source.config) for url in data["expected_urls"]]
    rev = IntelligenceSignalRevision
    seen, latest = {}, {}
    matches = db.execute(
        select(
            rev.payload, rev.revision_id, CollectorDocumentRevision.diagnostics_payload,
            CollectorDocumentRevision.normalized_sha256
        )
        .join(IntelligenceSignal, IntelligenceSignal.id == rev.signal_id)
        .join(
            CollectorDocumentRevision, CollectorDocumentRevision.id == rev.revision_id
        )
        .where(
            IntelligenceSignal.space_id == sid,
            IntelligenceSignal.source_id == source.id,
            rev.payload["url"].as_string().in_(urls),
        )
        .order_by(rev.created_at, rev.version)
    )
    for payload, revision_id, diagnostics, digest in matches:
        captured = datetime.fromisoformat(payload["fetched_at"])
        if captured.utcoffset() is None:
            continue
        capture_day = captured.astimezone(BEIJING).date().isoformat()
        if capture_day < data["start"] or (diagnostics or {}).get("source_config_revision") != data["source_revision"]:
            continue
        category = payload.get("notice_kind")
        if category not in {"intention", "invitation"}:
            category = "policy" if source.config["kind"] == "policy" else "unknown"
        deadline = (payload.get("facts") or {}).get("deadline") or {}
        due = notice_instant(deadline.get("value") or "") if deadline.get("status") == "supported" else None
        expired = bool(due and due < datetime.now(BEIJING))
        event = intel.event_label(payload)
        if payload["url"] not in latest or captured.timestamp() >= latest[payload["url"]][0]:
            latest[payload["url"]] = (
                captured.timestamp(), (digest, payload["title"]), revision_id,
                captured.isoformat(), expired or event == "termination", event,
            )
        # The denominator belongs to the operator's manifest. Only first capture per URL counts.
        if payload["url"] not in seen or captured < seen[payload["url"]][0]:
            seen[payload["url"]] = (
                captured,
                {
                    "status": "late" if capture_day > data["end"] else "covered",
                    "category": category, "expired": expired,
                    "captured_at": captured.isoformat(),
                    "revision_id": str(revision_id),
                    "method": (diagnostics or {}).get("capture_method", "unknown"),
                },
            )
    rows = [
        {"url": url, **(seen[url][1] if url in seen else {"status": "missing"})}
        for url in urls
    ]
    for row in rows:
        if row["url"] in latest:
            row["expired"] = latest[row["url"]][4]
    covered = sum(r["status"] == "covered" for r in rows)
    receipt = reconcile(db, actor, source, item, rows)
    return {
        **item,
        "source_name": source.name,
        "rows": rows,
        "expected": len(rows),
        "covered_on_time": covered,
        "late": sum(r["status"] == "late" for r in rows),
        "missing": sum(r["status"] == "missing" for r in rows),
        "period_closed": datetime.now(BEIJING).date().isoformat() > data["end"],
        "coverage_ratio": covered / len(rows) if rows and data.get("manifest_complete", True) else None,
        **receipt,
        "audit": audit_manifest(source, data, rows, latest),
    }


def coverage(db, actor, sid):
    result = []
    for item in records.documents(db, actor, sid, COVERAGE):
        try:
            result.append(coverage_result(db, actor, sid, item))
        except HTTPException as exc:
            if exc.status_code not in {403, 404, 422}:
                raise
    return {"items": result}


def save_period(db, actor, sid, command):
    source = period_source(db, actor, sid, command.source_id, "editor")
    writable(db, sid)
    urls = [intel.column_url(url, source.config) for url in command.expected_urls]
    if len(set(urls)) != len(urls):
        raise HTTPException(422, "应取清单中有重复公告地址")
    data = command.model_dump(
        mode="json", exclude={"expected_revision", "idempotency_key"}
    )
    data.update(expected_urls=urls, source_revision=source.revision)

    def update_manifest(_id, prior):
        for url in prior.get("expected_urls", []):
            intel.column_url(url, source.config)
        return data

    row = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=COVERAGE,
        object_key=digest([str(source.id), data["start"], data["end"]]),
        command=command,
        expected=command.expected_revision,
        create_data=update_manifest,
        role="editor",
    )
    return coverage_result(db, actor, sid, row)


def policy_options(db, actor, oid):
    from app.api.commercial_policy import listing

    # The policy view rechecks both source authorization and separately published amendments.
    checks = listing(oid, db, actor)["items"]
    opp = business._opportunity(db, actor, oid)
    saved = {
        r["data"]["check_id"]: r
        for r in records.documents(
            db, actor, opp.space_id, POLICY, oid
        )
    }
    results = []
    for check in checks:
        data = check["data"]
        try:
            policy_url = readable_revision(
                db,
                actor,
                UUID(check["space_id"]),
                data["signal_id"],
                data["revision_id"],
            )
        except HTTPException as exc:
            if exc.status_code not in {403, 404, 422}:
                raise
            continue
        status = check["status"]
        decision = saved.get(check["id"])
        decision_revision = decision["revision"] if decision else 0
        if decision and decision["data"].get("followup"):
            try:
                followup.readable(db,actor,opp,decision["data"]["followup"])
            except HTTPException as exc:
                if exc.status_code not in (403,404,409,422):
                    raise
                decision=None
                status="recheck"
        if decision and (
            decision["data"].get("check_revision",1)!=check["revision"]
            or decision["data"]["source_revision"] != data["revision_id"]
            or decision["data"]["signal_id"] != data["signal_id"]
        ):
            decision = None
        results.append(
            {
                "check_id": check["id"],
                "check_revision":check["revision"],
                **{key:data.get(key) for key in ("applicant_id","applicant_revision","window_tz","window_end_time","valid_until")},
                "subject": data["subject"],
                "title": data["policy_title"],
                "source_url": policy_url,
                "signal_id": data["signal_id"],
                "revision_id": data["revision_id"],
                "criteria": data["criteria"],
                "window_start": data["window_start"],
                "window_end": data["window_end"],
                "status": status,
                "decision": decision,
                "decision_revision": decision_revision,
                "action_current": bool(
                    decision
                    and (
                        decision["data"]["disposition"] != "pursue"
                        or status == "eligible"
                    )
                    and not check["needs_source_review"]
                ),
            }
        )
    return {"items":results,"due":followup.due_summary(results,actor)}


def save_policy(db, actor, oid, cmd):
    from app.services.commercial_playbook import locked_opp
    opp = locked_opp(db,actor,oid)
    writable(db, opp.space_id)
    business._owner(db, actor, opp.space_id, cmd.owner_id)
    option = next(
        (
            row
            for row in policy_options(db, actor, oid)["items"]
            if row["check_id"] == str(cmd.check_id)
        ),
        None,
    )
    if option is None:
        raise HTTPException(404, "当前项目没有可读的政策核对记录")
    if cmd.disposition == "pursue" and option["status"] != "eligible":
        raise HTTPException(409, "申报资格、窗口或政策版本尚未满足推进条件")
    if cmd.check_revision is not None and cmd.check_revision!=option["check_revision"]:
        raise HTTPException(409,"核对版本已变化，请刷新")
    prior=(option["decision"] or {}).get("data",{}).get("followup")
    signature=digest(cmd.model_dump(mode="json",exclude={"idempotency_key","expected_revision"}))
    if cmd.step=="assign" and prior and prior.get("dispatch_hash")==signature:
        return policy_options(db,actor,oid)
    data = cmd.model_dump(mode="json", include={"owner_id","disposition","check_id","next_step","step"})
    def build(_,old):
        if cmd.step=="review":
            if old.get("followup") and old.get("check_revision")==option["check_revision"]:
                raise HTTPException(409,"已有回访任务，请在任务中办理")
        else:
            ticket=followup.handoff(db,actor,opp,cmd,option,old)
            if cmd.step=="assign":
                ticket["dispatch_hash"]=signature
            data["followup"]=ticket
        return data
    data.update(
        signal_id=option["signal_id"],
        source_revision=option["revision_id"],
        status_at_review=option["status"],
        check_revision=option["check_revision"],
        applicant_id=option["applicant_id"],
    )
    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=POLICY,
        object_key=str(cmd.check_id),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=build,
    )
    return policy_options(db, actor, oid)


def package_clocks(db, actor, opp, data, origin, base, lot_count, cache):
    """Resolve each lot from its own cited solicitation, never borrow a sibling's deadline."""
    lot = data["package_key"].strip().casefold()
    origin_lot = (origin.get("project") or {}).get("package_number")
    if (origin_lot and origin_lot.strip().casefold() == lot) or (
        not origin_lot and lot_count == 1
    ):
        return origin, base
    candidates = set()
    for row in data["rows"]:
        ref = row.get("evidence")
        if ref:
            candidates.add(UUID(ref["signal_id"]))
        elif row.get("attachment_id"):
            signal = db.scalar(
                select(SignalAttachmentRevision.signal_id).where(
                    SignalAttachmentRevision.id == UUID(row["attachment_id"])
                )
            )
            if signal:
                candidates.add(signal)
    anchors = []
    for cid in candidates:
        source = intel.get_signal(db, actor, cid)
        info = source.get("project") or {}
        if (
            source["notice_kind"] == "invitation"
            and (info.get("package_number") or "").strip().casefold() == lot
        ):
            anchors.append(source)
    if len(anchors) != 1:
        return None, None
    source = anchors[0]
    return source, business.procurement(
        db, actor, opp.id, package_signal_id=UUID(source["id"]), lot_cache=cache
    )


def decision_refs(db, actor, sid, refs):
    if refs is None:
        raise HTTPException(409, "该决策的公告依据需要重新登记")
    for ref in refs:
        readable_revision(db, actor, sid, ref["signal_id"], ref["revision_id"])


def annotate_bid_citations(db, items):
    # All references passed bid_scope and decision_refs. Build labels from their pinned versions.
    citations = []
    for item in items:
        if item["termination_source"]:
            citations.append(item["termination_source"])
        for row in item["rows"]:
            if row["requirement_ref"]:
                row["requirement_source"] = dict(row["requirement_ref"])
                citations.append(row["requirement_source"])
    if not citations:
        return
    revisions = {UUID(ref["revision_id"]) for ref in citations}
    model = IntelligenceSignalRevision
    metadata = {
        (str(signal), str(revision)): (version, payload)
        for signal, revision, version, payload in db.execute(
            select(model.signal_id, model.revision_id, model.version, model.payload)
            .where(model.revision_id.in_(revisions))
        )
    }
    span = CollectorSourceSpan
    positions = {}
    for revision, span_id, number in db.execute(
        select(span.revision_id, span.id, func.row_number().over(
            partition_by=span.revision_id, order_by=span.char_start
        )).where(span.revision_id.in_(revisions))
    ):
        positions[str(revision), str(span_id)] = number
    for ref in citations:
        record = metadata.get((ref["signal_id"], ref["revision_id"]))
        if record:
            version, payload = record
            ref.update(title=payload.get("title"), version=version, published_at=payload.get("published_at"),
                       paragraph=positions.get((ref["revision_id"], ref.get("span_id"))))


def termination_source(data, anchor, purchase, cache):
    for correction in reversed(data["corrections"]):
        if correction["kind"] == "termination":
            return dict(correction["evidence"])
    candidates = [r for r in (purchase or {}).get("lot_sources", []) if r["notice_kind"] == "termination"]
    if anchor and anchor.get("notice_kind") == "termination":
        candidates.append({"signal_id": anchor["id"], "revision_id": anchor["revision_id"]})
    # Do not pick an arbitrary notice when several could explain the state.
    if len(candidates) == 1:
        source = {key: candidates[0][key] for key in ("signal_id", "revision_id")}
        notice = (anchor if anchor and anchor["id"] == source["signal_id"]
                  else cache.get(UUID(source["signal_id"])))
        if notice and notice["revision_id"] == source["revision_id"]:
            passages = [span for span in notice["spans"]
                        if any(word in span["text"] for word in ("终止", "废标", "撤销"))]
            if len(passages) == 1:
                source.update(span_id=passages[0]["id"], quote=passages[0]["text"])
        return source
    return None


def bid_options(db, actor, oid):
    opp = business._opportunity(db, actor, oid)
    packages = bids.list_bids(db, actor, oid)["items"]
    if not packages:
        return {"items": []}
    origin = intel.get_signal(db, actor, opp.signal_id)
    cache = {}
    base = business.procurement(db, actor, oid, lot_cache=cache)
    saved = {
        r["data"]["bid_id"]: r
        for r in records.documents(db, actor, opp.space_id, DECISION, oid)
    }
    result = []
    for package in packages:
        data = package["data"]
        restricted = any(r["status"] == "restricted" for r in data["rows"])
        decision = saved.get(package["id"])
        # A removed/private clause must not leak via an earlier decision's rationale or failed IDs.
        if restricted:
            continue
        try:
            urls = bid_scope(db, actor, opp, data)
            anchor, purchase = package_clocks(
                db, actor, opp, data, origin, base, len(packages), cache
            )
            clock_refs = []
            if purchase:
                references = [
                    dict(signal_id=anchor["id"], revision_id=anchor["revision_id"]),
                    *purchase["lot_sources"],
                    *[d["evidence"] for d in purchase["deadlines"]],
                ]
                clock_refs = [
                    dict(signal_id=sid, revision_id=rid)
                    for sid, rid in sorted(
                        {(ref["signal_id"], ref["revision_id"]) for ref in references}
                    )
                ]
                decision_refs(db, actor, opp.space_id, clock_refs)
        except HTTPException as exc:
            if exc.status_code not in {403, 404, 422}:
                raise
            continue
        if decision:
            try:
                historical = bids.record(
                    db,
                    actor,
                    opp,
                    UUID(package["id"]),
                    decision["data"]["bid_revision"],
                )
                prior = bids.safe(
                    db, actor, opp, records.output(*historical), strict=True
                )
                bid_scope(db, actor, opp, prior["data"])
                decision_refs(
                    db, actor, opp.space_id, decision["data"].get("clock_refs")
                )
            except HTTPException as exc:
                if exc.status_code not in {403, 404, 409, 422}:
                    raise
                decision = None
        hard = []
        for row in data["rows"]:
            if row["category"] != "hard_gate":
                continue
            verified = (
                row["status"] == "approved"
                and not row.get("citation_status")
                and bool(row.get("owner_id"))
            )
            # The buyer's requirement text is not the bidder's qualification evidence.
            proof = row.get("proof_evidence")
            if verified and proof:
                try:
                    business.validate_ref(
                        db, actor, opp.space_id, EvidenceRef.model_validate(proof)
                    )
                except HTTPException as exc:
                    if exc.status_code not in {403, 404, 409, 422}:
                        raise
                    verified = False
            reference = row.get("evidence")
            if verified and reference:
                try:
                    business.validate_ref(
                        db, actor, opp.space_id, EvidenceRef.model_validate(reference)
                    )
                except HTTPException as exc:
                    if exc.status_code not in {403, 404, 409, 422}:
                        raise
                    verified = False
            if proof and reference and proof["signal_id"] == reference["signal_id"]:
                verified = False
            if verified and row.get("attachment_id"):
                model = SignalAttachmentRevision
                pair = db.execute(
                    select(
                        model.signal_id, model.url_key, model.version, model.revision_id
                    ).where(model.id == UUID(row["attachment_id"]))
                ).one()
                latest = db.scalar(
                    select(func.max(model.version)).where(
                        model.signal_id == pair.signal_id, model.url_key == pair.url_key
                    )
                )
                current = intel.get_signal(db, actor, pair.signal_id)
                verified = (
                    latest == pair.version
                    and current["revision_id"] == str(pair.revision_id)
                    and (not proof or str(pair.signal_id) != proof["signal_id"])
                )
            attachment_signal = db.scalar(
                select(SignalAttachmentRevision.signal_id).where(
                    SignalAttachmentRevision.id == UUID(row["attachment_id"])
                )
            ) if row.get("attachment_id") else None
            hard.append(
                {
                    "id": row["id"],
                    "label": row["label"],
                    "quote": row["quote"],
                    "owner_id": row.get("owner_id"),
                    "proof_quote": (proof or {}).get("quote"),
                    "requirement_ref": reference,
                    "proof_ref": proof,
                    "attachment_id": row.get("attachment_id"),
                    "attachment_signal_id": str(attachment_signal) if attachment_signal else None,
                    "page_no": row.get("page_no"),
                    "requirement_url": urls.get((reference or {}).get("revision_id")),
                    "proof_url": urls.get((proof or {}).get("revision_id")),
                    "knowledge_revision": row.get("entry_revision"),
                    "gap": row.get("gap"),
                    "verified": bool(verified and (proof or row.get("entry_id"))),
                }
            )
        applied = {
            (c.get("evidence") or {}).get("revision_id")
            for c in data["corrections"]
            if c["kind"] == "requirements"
        }
        reasons = []
        if not hard or any(not r["verified"] for r in hard):
            reasons.append("硬资格条款或企业证明待核")
        if purchase is None:
            reasons.append("未能唯一匹配本包的原始采购公告")
        else:
            if purchase["deadline_status"] != "upcoming" or data["terminated"]:
                reasons.append("投标期限未确认或采购已结束")
            if (
                purchase["lot_review_required"]
                or set(purchase["qualification_updates"]) - applied
            ):
                reasons.append("标包公告发生变动，需复核")
        current = bool(
            decision and decision["data"]["bid_revision"] == package["revision"]
        )
        failed = set(decision["data"]["failed_row_ids"]) if current else set()
        clock = effective_submission(purchase) if purchase else None
        for entry in hard:
            entry["state"] = (
                "failed"
                if entry["id"] in failed
                else "met"
                if entry["verified"]
                else "gap"
            )
        result.append(
            {
                "bid_id": package["id"],
                "bid_revision": package["revision"],
                "package_key": data["package_key"],
                "title": data["title"],
                "rows": hard,
                "blockers": reasons,
                "clock_refs": clock_refs,
                "termination_source": termination_source(data, anchor, purchase, cache),
                "terminated": bool(
                    data["terminated"]
                    or (anchor and anchor.get("notice_kind") == "termination")
                    or any(ref["notice_kind"] == "termination" for ref in (purchase or {}).get("lot_sources", []))
                ),
                "deadline_status": purchase["deadline_status"] if purchase else "unknown",
                "deadline": clock["at"] if clock else None,
                "clock_title": anchor["title"] if anchor else None,
                "decision": decision,
                "decision_current": current,
                "decision_revision": saved.get(package["id"], {}).get("revision", 0),
                "recommendation_current": current
                and decision["data"]["outcome"] == "recommend"
                and decision["data"]["clock_refs"] == clock_refs
                and decision["data"].get("deadline_at_review")
                == (clock or {}).get("at")
                and not reasons,
            }
        )
    annotate_bid_citations(db, result)
    return {"items": result}


def save_bid(db, actor, oid, cmd):
    opp = business._opportunity(db, actor, oid, "editor")
    writable(db, opp.space_id)
    business._owner(db, actor, opp.space_id, cmd.owner_id)
    db.scalar(
        select(WorkRecord.id)
        .where(
            WorkRecord.id == cmd.bid_id,
            WorkRecord.opportunity_id == oid,
            WorkRecord.kind == bids.KIND,
        )
        .with_for_update()
    )
    option = next(
        (
            item
            for item in bid_options(db, actor, oid)["items"]
            if item["bid_id"] == str(cmd.bid_id)
        ),
        None,
    )
    if not option:
        raise HTTPException(404, "未找到可读标包")
    if option["bid_revision"] != cmd.bid_revision:
        raise HTTPException(409, "标包已更新，请重新核对")
    failed = {str(i) for i in cmd.failed_row_ids}
    if not failed.issubset({r["id"] for r in option["rows"]}):
        raise HTTPException(422, "资格不满足项应取自当前标包")
    if cmd.outcome == "recommend" and (option["blockers"] or failed):
        raise HTTPException(409, "仍有硬资格、截止时间或更正事项待处理")
    payload = cmd.model_dump(
        mode="json", exclude={"expected_revision", "idempotency_key"}
    )
    payload["clock_refs"] = option["clock_refs"]
    payload["deadline_at_review"] = option["deadline"]
    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=DECISION,
        object_key=str(cmd.bid_id),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=lambda *_: payload,
        role="editor",
    )
    return bid_options(db, actor, oid)
