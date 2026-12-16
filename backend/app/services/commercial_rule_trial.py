"""Frozen manifest trials. Votes stay blind until both reviewers finish the sample."""
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from secrets import compare_digest, token_hex
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, update

from app.models.commercial_intelligence import IntelligenceSignal, IntelligenceSignalRevision, SourceRegistration
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_work_record as records
from app.services import commercial_r11_coverage as coverage
from app.services import commercial_track_reasons as reasons
from app.services import commercial_intelligence as intel
from app.services import commercial_track_subscriptions as tracks
from app.services.commercial_identity import require_role
from app.services.commercial_r7_radar import COVERAGE, coverage_result, writable
from app.services.commercial_runtime import digest

KIND = "rule_manifest_trial"
CHANGE = {(True, True): "retained", (False, True): "added", (True, False): "lost", (False, False): "outside"}


def now():
    return datetime.now(UTC)


def ensure(ok, msg):
    if not ok:
        raise HTTPException(409, msg)


def manifests(db, actor, sid, sources):
    output = []
    for item in records.documents(db, actor, sid, COVERAGE):
        data = item["data"]
        source = sources.get(data["source_id"])
        if not source or source.revision != data["source_revision"]:
            continue
        try:
            for url in data["expected_urls"]:
                intel.column_url(url, source.config)
        except HTTPException:
            continue
        output.append({"id": item["id"], "revision": item["revision"], "name": source.name,
                       "start": data["start"], "end": data["end"], "complete": data.get("manifest_complete", True)})
    return output


def non_lead(hit, notice_kind, at):
    """Determine whether an original can be assessed, even if neither rule matches it."""
    from app.services.commercial_track_candidates import classify_candidates

    # Use the document's own title so user-specified regions and aliases do not
    # change the denominator. Do not match against a search snippet.
    if notice_kind in {"result", "termination", "correction", "intention"}:
        return "follow_up"
    if hit.get("source_kind") == "policy" and notice_kind != "invitation":
        return "policy"
    rows = classify_candidates([hit], terms=[hit["source_title"]], as_of=at)
    for match in rows:
        if match["stage"] in {"result", "termination", "correction", "intention"}:
            return "follow_up"
        if match["stage"] == "policy":
            return "policy"
        if match["disposition"] == "archived" and match.get("deadline"):
            return "expired"
    return None


def _sample(db, actor, sid, state):
    manifest_id = UUID(state["manifest_id"])
    row, version = records.lookup(db, actor, sid, COVERAGE, manifest_id)
    ensure(row.revision == state["manifest_revision"], "目录已经修订")
    data = version.data
    ensure(data["source_id"] in state["sources"] and
           state["sources"][data["source_id"]] == data["source_revision"], "目录不在订阅授权范围内")
    period = coverage_result(db, actor, sid, records.output(row, version))
    readable = {UUID(item["revision_id"]) for item in period["rows"] if item["status"] == "covered"}
    signal, rev = IntelligenceSignal, IntelligenceSignalRevision
    ids = db.execute(select(signal.id, signal.current_revision_id).join(rev, signal.id == rev.signal_id)
                     .where(signal.space_id == sid, signal.source_id == UUID(data["source_id"]),
                            rev.revision_id.in_(readable)))
    pool = defaultdict(list)
    pairs = set()
    for sig, revision in ids:
        if sig in pairs:
            continue
        pairs.add(sig)
        doc = intel.get_signal(db, actor, sig)
        ensure(doc["revision_id"] == str(revision), "正文修订发生变化")
        hit = reasons.signal_hit(doc)
        flags, expired = [], False
        policy_only = doc["kind"] == "policy" and doc["notice_kind"] != "invitation"
        for rule in ("before", "after"):
            matches = reasons.classify([hit], state[rule], state["track_revision"], state["as_of"])
            accepted = [c for c in matches if not c.get("excluded")]
            policy_only |= bool(matches) and all(c["stage"] == "policy" for c in matches)
            flags.append(bool(accepted))
            expired |= any(c["disposition"] == "archived" and c.get("deadline") for c in accepted)
        group = "expired" if expired else CHANGE[tuple(flags)]
        # A policy can generate a verification task but cannot count as a tender lead.
        if state.get("separate_policy") and policy_only:
            group = "policy"
        if state.get("metric_version") == 2:
            group = non_lead(hit, doc["notice_kind"], state["as_of"]) or group
        pool[group].append({
            "signal_id": str(sig), "revision_id": str(revision), "key": digest([str(sig), str(revision)]),
            "change": group, "body_hash": doc["content_sha256"],
        })
    # Stable ordering with a per-stratum cap; no dependence on latest-80 inbox order.
    sample = [v for rows in pool.values() for v in sorted(rows, key=lambda r: r["key"])[:16]]
    sample.sort(key=lambda row: digest([state["manifest_id"], row["key"]]))
    return {
        "sample": sample, "sample_hash": digest([sorted([r["key"] for rows in pool.values() for r in rows]), sample]),
        "available": len(pairs), "gaps": period["expected"] - len(pairs),
        "complete": period["manifest_complete"],
    }


def _outcome(state, row):
    ballots = state["votes"].get(row["key"], {})
    votes = list(ballots.values())
    if len(votes) < 2:
        return "waiting"
    if row["key"] in state["resolutions"]:
        return state["resolutions"][row["key"]]["verdict"]
    flags = {(v["contact"], v["fit"]) for v in votes}
    if len(flags) != 1 or "uncertain" in next(iter(flags)):
        return "dispute"
    return "valid" if flags == {("yes", "yes")} else "invalid"


def _summary(state):
    counts = Counter()
    for row in state["sample"]:
        key, change = row["key"], row["change"]
        votes = state["votes"].get(key, {})
        outcome = _outcome(state, row)
        counts[change] += 1
        counts["votes"] += len(votes)
        counts["minutes"] += sum(v["minutes"] for v in votes.values())
        counts["disagreements"] += int(key in state["resolutions"] or outcome == "dispute")
        if change == "added":
            counts["added_minutes"] += sum(v["minutes"] for v in votes.values())
        if outcome in ("waiting", "dispute"):
            counts[outcome] += 1
        elif change in CHANGE.values():
            counts["eligible"] += 1
            for label, selected in (("old", change in ("lost", "retained")), ("new", change in ("added", "retained"))):
                counts[label+"_valid"] += int(selected and outcome == "valid")
                counts[label+"_false_positive"] += int(selected and outcome == "invalid")
                counts[label+"_true_negative"] += int(not selected and outcome == "invalid")
                counts[label+"_false_negative"] += int(not selected and outcome == "valid")
                counts[label+"_minutes"] += sum(v["minutes"] for v in votes.values()) if selected else 0
            counts["false_positive"] += int(change in ("added", "retained") and outcome == "invalid")
            counts["false_negative"] += int(change in ("outside", "lost") and outcome == "valid")
            counts["valid_added"] += int(change == "added" and outcome == "valid")
            counts["valid_lost"] += int(change == "lost" and outcome == "valid")
    return {
        **counts,
        **screening_metrics(counts, "old"),
        **screening_metrics(counts, "new"),
        "read_per_gain": counts["added"] / counts["valid_added"] if counts["valid_added"] else None,
    }


def screening_metrics(counts, label):
    """Use separate denominators for rejected hits and misses. Undefined is not zero."""
    def get(key):
        return counts.get(label + "_" + key, 0)

    def ratio(num, den):
        return round(num / den, 6) if den else None

    tp, fp = get("valid"), get("false_positive")
    fn, tn = get("false_negative"), get("true_negative")
    return {label + "_" + key: value for key, value in {
        "precision": ratio(tp, tp + fp),
        "false_discovery_rate": ratio(fp, tp + fp),
        "false_positive_rate": ratio(fp, fp + tn),
        "miss_rate": ratio(fn, tp + fn),
        "minutes_per_valid": ratio(get("minutes"), tp),
    }.items()}


def _view(state, row, actor):
    uid = str(actor.user_id)
    totals = _summary(state)
    blind = bool(totals.get("waiting"))
    items = []
    for sample in state["sample"]:
        ballots = state["votes"].get(sample["key"], {})
        result = {k: sample[k] for k in ("signal_id", "revision_id", "key")}
        if not blind:
            result.update(change=sample["change"], votes=ballots, outcome=_outcome(state, sample))
        items.append({**result, "voted": uid in ballots})
    return {
        "id": row["id"], "revision": row["revision"], "status": state["status"], "items": items,
        "manifest_revision": state["manifest_revision"], "track_revision": state["track_revision"],
        "as_of": state["as_of"], "gaps": state["gaps"], "complete": state["complete"],
        "metric_version": state.get("metric_version", 1),
        "sample_size": len(items), "available": state["available"], "summary": None if blind else totals,
        "judge": uid == state["judge"], "can_vote": uid in state["reviewers"] or len(state["reviewers"]) < 2,
        "before_hash": state["before_hash"], "after_hash": state["after_hash"],
        "sample_hash": state["sample_hash"], "published_revision": state.get("published_revision"),
    }


def index(db, actor, sid, tid):
    _, _, sources = coverage.configuration(db, actor, sid, tid)
    items = []
    for row in records.documents(db, actor, sid, KIND):
        state = row["data"]
        if state["track_id"] != str(tid) or not all(
            key in sources and sources[key].revision == version for key, version in state["sources"].items()
        ):
            continue
        items.append(_view(state, row, actor))
    return {"items": items}


def _replace_rules(db, actor, tid, cmd, state, rollback):
    expected = state["track_revision"] + int(rollback)
    changed = db.execute(update(WorkRecord).where(
        WorkRecord.id == tid, WorkRecord.revision == expected, WorkRecord.kind == tracks.KIND,
    ).values(revision=expected + 1))
    ensure(changed.rowcount == 1, "订阅已变更，请重新试算")
    db.add(WorkRecordRevision(
        record_id=tid, revision=expected + 1, actor_id=actor.user_id,
        request_key="trial:" + digest([str(cmd.trial_id), cmd.action]),
        request_digest=digest(cmd.model_dump(mode="json")),
        data=state["before" if rollback else "after"],
    ))
    state["status"] = "rolled_back" if rollback else "published"
    if not rollback:
        state["published_revision"] = expected + 1


def command(db, actor, sid, tid, cmd):
    role = "reviewer" if cmd.action == "vote" else "editor"
    require_role(db, sid, actor, role)
    writable(db, sid)
    record, cfg, sources = coverage.configuration(db, actor, sid, tid)
    db.scalars(select(SourceRegistration.id).where(
        SourceRegistration.id.in_([s.id for s in sources.values()])
    ).order_by(SourceRegistration.id).with_for_update()).all()
    uid = str(actor.user_id)
    grants = {key: src.revision for key, src in sources.items()}
    ensure(len(sources) == len(cfg["source_ids"]), "来源已失权")
    token = token_hex(32) if cmd.action == "sign" else None
    if cmd.action == "freeze":
        key = digest([str(tid), uid, cmd.idempotency_key])
        expected = 0
    else:
        trial, version = records.lookup(db, actor, sid, KIND, cmd.trial_id)
        ensure(version.data["track_id"] == str(tid) and version.data["sources"] == grants, "试算范围已失效")
        key, expected = trial.object_key, cmd.expected_revision

    def build(_, state):
        if cmd.action == "freeze":
            ensure(record.revision == cmd.track_revision, "订阅已更新")
            proposed = coverage.validated_rules(cfg, cmd.rules)
            ensure(proposed != cfg, "词表未发生变化")
            state = {
                "track_id": str(tid), "track_revision": record.revision, "sources": grants,
                "manifest_id": str(cmd.manifest_id), "manifest_revision": cmd.manifest_revision,
                "as_of": now().isoformat(), "before": cfg, "after": proposed,
                "before_hash": digest(cfg), "after_hash": digest(proposed),
                "metric_version": 2,
                "separate_policy": True, "reviewers": [], "judge": uid, "votes": {}, "resolutions": {}, "status": "review",
            }
            return {**state, **_sample(db, actor, sid, state)}
        if cmd.action == "rollback":
            ensure(state["status"] == "published" and digest(cfg) == state["after_hash"], "仅能恢复刚发布的版本")
            _replace_rules(db, actor, tid, cmd, state, True)
            return state
        ensure(state["status"] == "review", "本次试算已结束")
        if cmd.action == "discard":
            return {**state, "status": "discarded"}
        ensure(record.revision == state["track_revision"] and digest(cfg) == state["before_hash"], "订阅已修改")
        if cmd.action in {"vote", "resolve"}:
            sample = next((r for r in state["sample"] if r["key"] == cmd.sample_key), None)
            ensure(sample, "请选择本次样本")
            key = sample["key"]
            if cmd.action == "vote":
                ensure(cmd.contact and cmd.fit and cmd.minutes, "请分别判断可联系性、技术适配并记录核读分钟")
                ensure(uid in state["reviewers"] or len(state["reviewers"]) < 2, "评审人已锁定")
                ballots = state["votes"].setdefault(key, {})
                ensure(uid not in ballots, "每人每条仅可提交一份独立意见")
                if uid not in state["reviewers"]:
                    state["reviewers"].append(uid)
                ballots[uid] = {"contact": cmd.contact, "fit": cmd.fit, "minutes": cmd.minutes}
            else:
                ensure(uid == state["judge"] and cmd.verdict and _outcome(state, sample) == "dispute", "该项须由指定复核人裁决")
                state["resolutions"][key] = {"actor_id": uid, "verdict": cmd.verdict}
            return state
        metrics = _summary(state)
        ensure(not metrics.get("waiting") and not metrics.get("dispute") and len(state["reviewers"]) == 2,
               "请先完成双人独立复核及全部裁决")
        ensure(state["complete"] and bool(state["sample"]), "目录未核全或样本不足")
        check = _sample(db, actor, sid, state)
        ensure(check["sample_hash"] == state["sample_hash"], "原件、目录或判定已变化，请重新试算")
        if cmd.action == "sign":
            state["approval"] = {"actor": uid, "hash": digest(token), "at": now().isoformat()}
        elif cmd.action == "publish":
            approval = state.get("approval", {})
            ensure(approval.get("actor") == uid and cmd.token and compare_digest(digest(cmd.token), approval["hash"])
                   and timedelta() <= now() - datetime.fromisoformat(approval["at"]) < timedelta(minutes=30),
                   "发布令牌已过期或不匹配，请重新核验")
            _replace_rules(db, actor, tid, cmd, state, False)
        return state

    result = records.write(
        db, actor, space_id=sid, opportunity_id=None, kind=KIND, object_key=key,
        expected=expected, command=cmd, create_data=build, role=role,
    )
    receipt = _view(result["data"], result, actor)
    if token and result["data"]["approval"]["hash"] == digest(token):
        receipt["token"] = token
    return receipt
