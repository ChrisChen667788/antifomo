"""Team radar workflow over source-authorized signals and versioned workspace records."""
from collections import defaultdict
from statistics import median
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, update

from app.models.commercial_business import CommercialOpportunity
from app.models.commercial_identity import CommercialCredential
from app.models.commercial_intelligence import IntelligenceSignal, IntelligenceSignalRevision, SourceRegistration
from app.models.commercial_triage import CommercialSignalTriage as Triage, CommercialSignalTriageEvent as TriageEvent
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision as Revision
from app.models.decision_studio_entities import KnowledgeSpaceMembership
from app.models.entities import User
from app.services import commercial_intelligence as intel, commercial_work_record as records
from app.services.commercial_business import _opportunity, _owner
from app.services.commercial_identity import Principal, require_role
from app.services.commercial_notice_obligations import obligations
from app.services.commercial_r10_packages import PackageIndex, key as normalize_project, lot_key, notice_stage, package_rows
from app.services.commercial_r7_radar import writable
from app.services.commercial_runtime import digest

WORK = "r10_radar_work"
VIEW = "r10_radar_view"
DEFAULT_COLUMNS = ["title", "status", "next_role", "revision"]
STATUS_ORDER = {"new": 0, "claimed": 1, "handed_off": 2, "accepted": 3, "returned": 4}
ACTIONS = {"claim", "return", "handoff", "accept"}
PERSONAS = {"sa": "presales", "product": "presales", "sales": "sales", "delivery": "delivery", "service": "service"}


def view_output(record):
    fields = record["data"]
    return dict({"columns": DEFAULT_COLUMNS, "sort": "recent"}, **fields, id=record["id"], revision=record["revision"])


def visible_views(db, actor, sid):
    return [view_output(record)
            for record in records.documents(db, actor, sid, VIEW)
            if record["data"]["scope"] == "team" or record["data"]["user_id"] == str(actor.user_id)]


def save_view(db, actor, sid, cmd):
    permission = "viewer" if cmd.scope == "personal" else "reviewer"
    require_role(db, sid, actor, permission)
    writable(db, sid)
    namespace = str(actor.user_id) if cmd.scope == "personal" else "team"
    record = records.write(db, actor, space_id=sid, opportunity_id=None, kind=VIEW,
                           object_key=digest([namespace, cmd.name.casefold()]), expected=cmd.expected_revision,
                           command=cmd, role=permission,
                           create_data=lambda _, old: dict(name=cmd.name, role=cmd.role, status=cmd.status,
                                                           scope=cmd.scope, user_id=old.get("user_id", str(actor.user_id)),
                                                           columns=cmd.columns or old.get("columns", DEFAULT_COLUMNS),
                                                           sort=cmd.sort or old.get("sort", "recent")))
    return view_output(record)


def related_snapshot(signal, related):
    snapshot = {signal["id"]: signal["version"]}
    snapshot.update({r["signal_id"]: r["revision"] for r in related if r["has_change"]})
    return snapshot


def owner_state(state, triage):
    status, owner, role = state.get("status", "new"), state.get("owner_id"), state.get("next_role", "sales")
    if triage and triage.revision != state.get("triage_revision"):
        # Changes made through the original inbox also take effect in the radar.
        owner = str(triage.owner_id) if triage.owner_id else None
        status = "claimed" if owner else ("returned" if triage.status == "stopped" else "new")
        role = "sales"
    return status, owner, role


def checked_opportunities(db, actor, sid, signal_id, triage):
    ids = set(db.scalars(select(CommercialOpportunity.id).where(
        CommercialOpportunity.space_id == sid, CommercialOpportunity.signal_id == signal_id)))
    if triage and triage.opportunity_id:
        ids.add(triage.opportunity_id)
    result = []
    for oid in sorted(ids):
        try:
            opp = _opportunity(db, actor, oid)
            if opp.space_id == sid:
                result.append(dict(id=str(opp.id), title=opp.title, stage=opp.stage))
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
    return result


def has_independent_pair(votes):
    sales, presales = set(), set()
    for actor_id, role in votes:
        if role == "sales":
            sales.add(actor_id)
        elif role == "presales":
            presales.add(actor_id)
    return any(other != voter for voter in sales for other in presales)


def blind_history(history, reader):
    votes = defaultdict(list)
    for event in history:
        if event["action"] == "review":
            votes[event["signal_revision"], event["track"]].append((event["actor_id"], event["role"]))
    revealed = {key for key, participants in votes.items() if has_independent_pair(participants)}
    for event in history:
        if event["action"] != "review":
            continue
        pending = (event["signal_revision"], event["track"]) not in revealed
        event["blind_pending"] = pending
        if pending and event["actor_id"] != str(reader):
            event.update(note="", verdict=None, span_id=None, check=None)


class BoardData:
    """Index authorized source rows once. Keep previously restricted revision notes out of reports."""
    def __init__(self, db, actor, sid, signal_id=None):
        self.db, self.actor, self.sid = db, actor, sid
        space = require_role(db, sid, actor)
        matches = None
        if signal_id is not None:
            origin = intel.get_signal(db, actor, signal_id)
            if origin["space_id"] != str(sid):
                raise HTTPException(404, "当前团队没有此信号")
            number = (origin.get("project") or {}).get("number")
            matches = [signal_id]
            if number:
                revision = IntelligenceSignalRevision
                # SQLite and PostgreSQL do not share Unicode NFKC normalization.
                # Compare just the current document identifiers before hydrating authorized peers.
                peers = select(IntelligenceSignal.id, revision.payload["project_snapshot"]["number"].as_string()).join(
                    revision, revision.revision_id == IntelligenceSignal.current_revision_id
                ).where(IntelligenceSignal.space_id == sid, IntelligenceSignal.kind == "procurement")
                normalized = normalize_project(number)
                matches.extend(peer for peer, peer_number in db.execute(peers) if peer != signal_id and normalize_project(peer_number) == normalized)
        signals = intel.list_signals(db, actor, sid, limit=None, group_duplicates=False, matching_ids=matches)
        self.signals = {s["id"]: s for s in signals}
        if signal_id is not None and str(signal_id) not in self.signals:
            raise HTTPException(404, "当前团队没有可见的此条信号")
        self.packages = PackageIndex(signals)
        self.events = defaultdict(list)
        self.ingested = {}
        self.triage = {}
        self.legacy_baseline = {}
        if signals:
            ids = [UUID(key) for key in self.signals]
            self.ingested = {str(key): at for key, at in db.execute(
                select(IntelligenceSignal.id, IntelligenceSignal.created_at).where(IntelligenceSignal.id.in_(ids)))}
            self.triage = {str(t.signal_id): t for t in db.scalars(select(Triage).where(Triage.signal_id.in_(ids)))}
            for key, version in db.execute(
                select(Triage.signal_id, IntelligenceSignalRevision.version)
                .join(TriageEvent, (TriageEvent.signal_id == Triage.signal_id) & (TriageEvent.revision == Triage.revision))
                .join(IntelligenceSignalRevision, IntelligenceSignalRevision.revision_id == TriageEvent.evidence_revision_id)
                .where(Triage.signal_id.in_(ids))):
                self.legacy_baseline[str(key)] = version
            for key, event in db.execute(select(WorkRecord.object_key, Revision).join(Revision, Revision.record_id == WorkRecord.id)
                    .where(WorkRecord.space_id == sid, WorkRecord.kind == WORK, WorkRecord.object_key.in_(self.signals))
                    .order_by(Revision.revision)):
                self.events[key].append(event)
        self.source_names = {str(key): name for key, name in db.execute(
            select(SourceRegistration.id, SourceRegistration.name).where(
                SourceRegistration.space_id == sid, SourceRegistration.id.in_({UUID(s["source_id"]) for s in signals})))}
        referenced = {str(t.owner_id) for t in self.triage.values() if t.owner_id}
        for events in self.events.values():
            for event in events:
                referenced.add(str(event.actor_id))
                referenced.update(v for v in (event.data.get("owner_id"), event.data.get("recipient_id")) if v)
        eligible = set(db.scalars(select(KnowledgeSpaceMembership.member_id).where(
            KnowledgeSpaceMembership.space_id == sid, KnowledgeSpaceMembership.member_id.in_(referenced))))
        eligible.add(str(space.owner_user_id))
        self.member_names = {str(key): name for key, name in db.execute(
            select(User.id, User.name).join(CommercialCredential, CommercialCredential.user_id == User.id).where(
                User.id.in_({UUID(uid) for uid in eligible & referenced}), CommercialCredential.is_active.is_(True)))}
        self.allowed = {}
        self.history_cache = {}

    def history(self, identifier):
        if identifier in self.history_cache:
            return self.history_cache[identifier]
        result = []
        signal = self.signals[identifier]
        for event in self.events[identifier]:
            data = event.data
            evidence = data["evidence_id"]
            if evidence not in self.allowed:
                if evidence == signal["revision_id"]:
                    self.allowed[evidence] = True
                else:
                    revision = self.db.scalar(select(IntelligenceSignalRevision).where(
                        IntelligenceSignalRevision.signal_id == UUID(identifier), IntelligenceSignalRevision.revision_id == UUID(evidence)))
                    try:
                        source = intel.source_for(self.db, self.actor, UUID(signal["source_id"]))
                        intel.require_revision_url(source, revision.payload["url"] if revision else None)
                        self.allowed[evidence] = True
                    except HTTPException as exc:
                        if exc.status_code not in (403, 404):
                            raise
                        self.allowed[evidence] = False
            if self.allowed[evidence]:
                result.append(dict(action=data["action"], actor_id=str(event.actor_id), actor_name=self.member_names.get(str(event.actor_id)), role=data["action_role"],
                                   revision=event.revision, signal_revision=data["signal_revision"], note=data["note"],
                                   evidence_id=evidence, track=data.get("track"), verdict=data.get("verdict"),
                                   recipient_id=data.get("recipient_id"), recipient_name=self.member_names.get(data.get("recipient_id")), created_at=event.created_at, handoff_revision=data.get("handoff_revision"),
                                   span_id=data.get("span_id"), check=data.get("check")))
        blind_history(result, self.actor.user_id)
        self.history_cache[identifier] = result
        return result

    def row(self, signal):
        identifier = signal["id"]
        events = self.events[identifier]
        last = events[-1] if events else None
        state = last.data if last else {}
        status, owner, role = owner_state(state, self.triage.get(identifier))
        related = self.packages.related(signal)
        snapshot = related_snapshot(signal, related)
        baseline = state.get("acknowledged", {})
        triage = self.triage.get(identifier)
        if triage and triage.revision != state.get("triage_revision"):
            baseline = {identifier: self.legacy_baseline.get(identifier, 0)}
        mine = owner == str(self.actor.user_id)
        changes = [key for key, version in snapshot.items() if version > baseline.get(key, 0)] if mine else []
        project = signal.get("project") or {}
        lot_names = [p["lot"] for p in self.packages.rows[identifier] if p["lot"]]
        lot = project.get("package_number") or (lot_names[0] if len(lot_names) == 1 else None)
        return dict(signal_id=identifier, title=signal["title"], source_id=signal["source_id"],
                    project_number=project.get("number"), lot=lot, revision=signal["version"],
                    evidence_id=signal["revision_id"], work_revision=last.revision if last else 0,
                    owner_id=owner, owner_name=self.member_names.get(owner), source_name=self.source_names.get(signal["source_id"]),
                    status=status, next_role=role, change_pending=bool(changes),
                    change_token=digest(snapshot) if mine else "", changed_signal_ids=changes, stage=notice_stage(signal),
                    source_url=signal["url"], kind=signal["kind"])

    def pending_changes(self, row):
        if not row["change_pending"]:
            return []
        origin = self.signals[row["signal_id"]]
        stages = {peer["signal_id"]: peer["relation"] for peer in self.packages.related(origin)}
        result = []
        for identifier in row["changed_signal_ids"]:
            current = self.signals[identifier]
            result.append(dict(signal_id=identifier, title=current["title"], stage=stages.get(identifier, notice_stage(current)),
                               revision=current["version"], evidence_id=current["revision_id"]))
        return result


def metrics(data):
    totals = dict(assigned=0, handed_off=0, accepted=0)
    tracks = defaultdict(dict)
    sources = defaultdict(lambda: dict(signals=0, assigned=0, handed_off=0, accepted=0, times=[]))
    observed_times = []
    for identifier, signal in data.signals.items():
        history = data.history(identifier)
        source = sources[signal["source_id"]]
        source["signals"] += 1
        claim = next((e for e in history if e["action"] == "claim"), None)
        if claim:
            totals["assigned"] += 1
            source["assigned"] += 1
            minutes = (claim["created_at"] - data.ingested[identifier]).total_seconds() / 60
            source["times"].append(minutes)
            observed_times.append(minutes)
        visible_handoffs = {e["revision"] for e in history if e["action"] == "handoff"}
        for event in history:
            if event["action"] == "handoff":
                totals["handed_off"] += 1
                source["handed_off"] += 1
            elif event["action"] == "accept" and event["handoff_revision"] in visible_handoffs:
                totals["accepted"] += 1
                source["accepted"] += 1
            elif event["action"] == "review" and event["signal_revision"] == signal["version"]:
                # A new assessment supersedes only the same person's verdict for this track and signal.
                tracks[event["track"]][identifier, event["actor_id"]] = event
    stats = []
    for track, labels in sorted(tracks.items()):
        by_signal = defaultdict(list)
        for (identifier, _), label in labels.items():
            by_signal[identifier].append(label)
        counts = dict(relevant=0, irrelevant=0, missed=0, disputed=0, independent=0, pending=0)
        for labels_for_signal in by_signal.values():
            # No counters or derived rates may reveal a first reviewer's verdict to the next reviewer.
            if not has_independent_pair((e["actor_id"], e["role"]) for e in labels_for_signal):
                counts["pending"] += 1
                continue
            counts["independent"] += 1
            verdicts = {entry["verdict"] for entry in labels_for_signal}
            if len(verdicts) == 1:
                counts[verdicts.pop()] += 1
            else:
                counts["disputed"] += 1
        tp, fp, fn = counts["relevant"], counts["irrelevant"], counts["missed"]
        stats.append(dict(track=track, reviewed=len(by_signal), **counts,
                          precision=tp / (tp + fp) if tp + fp else None,
                          recall=tp / (tp + fn) if tp + fn else None))
    source_stats = []
    for identifier, source in sorted(sources.items()):
        times = source.pop("times")
        source_stats.append(dict(source_id=identifier, name=data.source_names.get(identifier), **source, median_first_claim_minutes=median(times) if times else None))
    return dict(**totals, sources=source_stats, median_first_claim_minutes=median(observed_times) if observed_times else None,
                adoption_rate=totals["accepted"] / totals["handed_off"] if totals["handed_off"] else None, tracks=stats)


def board(db, actor, sid, view_id):
    views = visible_views(db, actor, sid)
    chosen = next((v for v in views if v["id"] == str(view_id)), None)
    if view_id and not chosen:
        raise HTTPException(404, "未找到可见的岗位视图")
    data = BoardData(db, actor, sid)
    rows = [data.row(s) for s in data.signals.values()]
    notifications = []
    for row in rows:
        if not row["change_pending"]:
            continue
        changes = data.pending_changes(row)
        notifications.append(dict(signal_id=row["signal_id"], title=row["title"], change_token=row["change_token"], changes=changes))
    if chosen:
        rows = [r for r in rows if r["next_role"] == chosen["role"] and chosen["status"] in ("all", r["status"])]
    sort = chosen["sort"] if chosen else "recent"
    if sort == "title":
        rows.sort(key=lambda row: (normalize_project(row["title"]), row["signal_id"]))
    elif sort == "status":
        rows.sort(key=lambda row: (STATUS_ORDER[row["status"]], normalize_project(row["title"]), row["signal_id"]))
    from app.services.commercial_claim_pair import notifications as receipts
    return dict(rows=rows, views=views, columns=chosen["columns"] if chosen else DEFAULT_COLUMNS,
                assignment_notices=receipts(db, actor, sid, data.signals),
                sort=sort, notifications=notifications, metrics=metrics(data))


def opportunity_sources(db, actor, sid, opportunity_id, lot=None):
    require_role(db, sid, actor)
    opp = _opportunity(db, actor, opportunity_id)
    if opp.space_id != sid:
        raise HTTPException(404, "当前空间没有此商机")
    data = BoardData(db, actor, sid)
    origin = str(opp.signal_id)
    if origin not in data.signals:
        raise HTTPException(404, "商机来源已不可见")
    seeds = {origin: "origin"}
    seeds.update({key: "linked" for key, triage in data.triage.items()
                  if key != origin and triage.opportunity_id == opportunity_id})
    selected = lot_key(lot)
    hits = {}
    scoped_lots = defaultdict(set)
    for signal_id, relation in seeds.items():
        source_lots = set(data.packages.lots[signal_id])
        if selected and selected not in source_lots:
            continue
        scope = {selected} if selected else source_lots
        hits[signal_id] = relation
        scoped_lots[signal_id].update(scope)
        for peer in data.packages.related(data.signals[signal_id]):
            overlap = scope.intersection(peer["lots"])
            if not overlap and not peer["all_lots"]:
                continue
            peer_id = peer["signal_id"]
            hits.setdefault(peer_id, peer["relation"])
            scoped_lots[peer_id].update(overlap)
    items = []
    for signal_id, relation in hits.items():
        signal = data.signals[signal_id]
        lots = [p for p in data.packages.rows[signal_id] if not p["lot"] or lot_key(p["lot"]) in scoped_lots[signal_id]]
        items.append(dict(signal_id=signal_id, title=signal["title"], revision=signal["version"], evidence_id=signal["revision_id"],
                          lots=lots, relation=relation, source_url=signal["url"]))
    return dict(opportunity_id=str(opportunity_id), origin_signal_id=origin, items=items)


def detail(db, actor, sid, signal_id):
    data = BoardData(db, actor, sid, signal_id)
    signal = data.signals[str(signal_id)]
    versions = []
    for saved in intel.signal_revisions(db, actor, signal_id):
        project = saved.get("project") or {}
        versions.append(dict(revision=saved["version"], title=saved["title"], evidence_id=saved["revision_id"],
                             project_number=project.get("number"), lot=project.get("package_number"), stage=notice_stage(saved),
                             source_url=saved["url"], changed_fields=saved["changed_fields"], packages=package_rows(saved)))
    from app.services.commercial_claim_match import snapshot
    related = data.packages.related(signal)
    comparison = snapshot(db, actor, sid, signal, related)
    from app.services.commercial_claim_pair import summary
    dispatch = summary(db, actor, sid, signal, comparison, data.triage.get(signal["id"]))
    return dict(**data.row(signal), versions=versions, related=related, packages=data.packages.rows[signal["id"]],
                identity_match=comparison, dispatch=dispatch,
                changes=obligations(signal), opportunities=checked_opportunities(db, actor, sid, signal_id, data.triage.get(str(signal_id))),
                history=data.history(str(signal_id)))


def sync_inbox(db, actor, sid, signal, triage, owner, state, cmd, *, linked_id=None):
    """Persist both inbox representations in the same revision transaction."""
    if triage and triage.opportunity_id:
        _opportunity(db, actor, triage.opportunity_id)
    prior = triage.revision if triage else 0
    target = UUID(owner) if owner else None
    status = "stopped" if state == "returned" else "assigned"
    linked = linked_id or (triage.opportunity_id if triage else None)
    values = dict(owner_id=target, status="linked" if linked and status == "assigned" else status,
                  opportunity_id=linked, due_at=triage.due_at if triage else None,
                  reason={"dispatch": "按包派工", "reclaim": "重新认领", "claim": "销售雷达认领", "accept": "接收岗位交接", "handoff": "移交岗位核查"}.get(cmd.action, "退回"),
                  revision=prior + 1)
    signal_id = UUID(signal["id"])
    if triage:
        changed = db.execute(update(Triage).where(Triage.signal_id == signal_id, Triage.revision == prior).values(**values))
        if changed.rowcount != 1:
            raise HTTPException(409, "原收件箱已被其他人更新，请刷新")
    else:
        db.add(Triage(signal_id=signal_id, **values))
        db.flush()
    db.add(TriageEvent(signal_id=signal_id, actor_id=actor.user_id, evidence_revision_id=UUID(signal["revision_id"]),
                       request_key="radar:" + digest(cmd.idempotency_key), request_digest=digest(cmd.model_dump(mode="json")), **values))
    return prior + 1


def dispatched(db, sid, identifier):
    return db.scalar(select(WorkRecord.id).join(
        Revision, (Revision.record_id == WorkRecord.id) & (Revision.revision == WorkRecord.revision)
    ).where(WorkRecord.space_id == sid, WorkRecord.kind == "radar_claim_pair",
            Revision.data["signal_id"].as_string() == identifier).limit(1)) is not None


def act(db, actor, sid, signal_id, cmd):
    require_role(db, sid, actor, "reviewer")
    writable(db, sid)
    data = BoardData(db, actor, sid, signal_id)
    identifier = str(signal_id)
    signal = data.signals[identifier]
    who = str(actor.user_id)
    current_role = PERSONAS.get(actor.persona, "sales")
    if cmd.action in ACTIONS and dispatched(db, sid, identifier):
        raise HTTPException(409, "该信号已按包派工，请在标包派工单中办理")
    source = intel.source_for(db, actor, UUID(signal["source_id"]))
    if cmd.action == "handoff":
        _owner(db, actor, sid, cmd.recipient_id)
        if source.config["audience"] == "owner" and cmd.recipient_id != source.owner_id:
            raise HTTPException(403, "接手人没有该来源的读取权")
        assignee = db.get(CommercialCredential, cmd.recipient_id, populate_existing=True)
        if PERSONAS.get(assignee.persona) != cmd.role:
            raise HTTPException(422, "接手岗位与该成员已登记的岗位不符")
        if cmd.recipient_id == actor.user_id:
            raise HTTPException(422, "请选择其他接手人")
    if cmd.action == "review" and cmd.role != current_role:
        raise HTTPException(422, "请使用当前账号的岗位复核")
    if cmd.action == "annotate" and cmd.role and cmd.role != current_role:
        raise HTTPException(422, "请使用当前账号的岗位记录核查意见")
    triage = data.triage.get(identifier)
    if triage and triage.opportunity_id:
        _opportunity(db, actor, triage.opportunity_id)
        if cmd.action == "handoff":
            # Check target read access separately. The acting principal remains the author of the handoff.
            _opportunity(db, Principal(cmd.recipient_id), triage.opportunity_id)
    snapshot = related_snapshot(signal, data.packages.related(signal))

    def change(_, old):
        status, owner, role = owner_state(old, triage)
        baseline = old.get("acknowledged", {})
        if triage and triage.revision != old.get("triage_revision"):
            baseline = {identifier: data.legacy_baseline.get(identifier, 0)}
        if cmd.evidence_id and str(cmd.evidence_id) != signal["revision_id"]:
            raise HTTPException(409, "核查期间原文已更新，请查看新版本")
        if cmd.span_id and str(cmd.span_id) not in {span["id"] for span in signal["spans"]}:
            raise HTTPException(422, "该引文不属于当前信号修订")
        if cmd.action == "claim":
            if status not in {"new", "returned"} or owner:
                raise HTTPException(409, "该信号已有负责人")
            status, owner, role = "claimed", who, current_role
            baseline = snapshot
        elif cmd.action in {"return", "handoff", "accept", "ack_change"}:
            direct_return = cmd.action == "return" and status == "new" and not owner and current_role == "sales"
            if owner != who and not direct_return:
                raise HTTPException(403, "请由当前负责人处理")
            if cmd.action == "return":
                status, owner, role = "returned", None, "sales"
                baseline = {}
            elif cmd.action == "handoff":
                if status not in {"claimed", "accepted"}:
                    raise HTTPException(409, "请先接收当前交接")
                status, owner, role = "handed_off", str(cmd.recipient_id), cmd.role
            elif cmd.action == "accept":
                if status != "handed_off":
                    raise HTTPException(409, "没有待接收的交接")
                status = "accepted"
            else:
                if cmd.change_token != digest(snapshot):
                    raise HTTPException(409, "原文已变更，请重新查看")
                baseline = snapshot
        triage_revision = triage.revision if triage else 0
        if cmd.action in ACTIONS:
            triage_revision = sync_inbox(db, actor, sid, signal, triage, owner, status, cmd)
        return dict(status=status, owner_id=owner, next_role=role, acknowledged=baseline,
                    triage_revision=triage_revision, action=cmd.action, action_role=current_role, target_role=cmd.role,
                    evidence_id=signal["revision_id"], signal_revision=signal["version"], note=cmd.note,
                    recipient_id=str(cmd.recipient_id) if cmd.recipient_id else None, track=cmd.track, verdict=cmd.verdict,
                    handoff_revision=cmd.expected_revision + 1 if cmd.action == "handoff" else old.get("handoff_revision"),
                    span_id=str(cmd.span_id) if cmd.span_id else None, check=cmd.check)

    result = records.write(db, actor, space_id=sid, opportunity_id=None, kind=WORK, object_key=identifier,
                           command=cmd, expected=cmd.expected_revision, create_data=change)
    # A replay of an old request must still be entitled to its exact original revision.
    intel.get_evidence(db, actor, UUID(result["data"]["evidence_id"]))
    return dict(signal_id=identifier, work_revision=result["revision"], status=result["data"]["status"],
                owner_id=result["data"]["owner_id"], next_role=result["data"]["next_role"])


def archive_item(db, actor, sid, row, item):
    data = item["data"]
    if row.kind == VIEW:
        if data["scope"] == "personal" and data["user_id"] != str(actor.user_id):
            return None
        return item
    signal = intel.get_signal(db, actor, UUID(row.object_key))
    if signal["space_id"] != str(sid):
        return None
    evidence = intel.get_evidence(db, actor, UUID(data["evidence_id"]))
    if evidence["source_id"] != signal["source_id"]:
        return None
    # Acknowledgment keys can refer to a separate correction source with narrower audience.
    # Export the audit event only, leaving the reader-specific notification cursor private.
    safe = {k: v for k, v in data.items() if k != "acknowledged"}
    safe["signal_id"] = signal["id"]
    if data["action"] == "review":
        votes = db.execute(select(Revision.actor_id, Revision.data["action_role"].as_string()).where(
            Revision.record_id == row.id, Revision.data["action"].as_string() == "review",
            Revision.data["evidence_id"].as_string() == data["evidence_id"],
            Revision.data["track"].as_string() == data["track"]))
        safe["blind_pending"] = not has_independent_pair(votes)
        if safe["blind_pending"] and item["actor_id"] != str(actor.user_id):
            safe.update(note="", verdict=None, span_id=None, check=None)
    return {**item, "data": safe}
