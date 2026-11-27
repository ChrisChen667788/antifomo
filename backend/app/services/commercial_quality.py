"""Space-scoped evaluation ledger. All sample reads revalidate the opportunity and original source."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import secrets
from time import perf_counter
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from app.models.commercial_runtime import CommercialRun, CommercialStageCheckpoint
from app.models.commercial_intelligence import SourceFetchAttempt, SourceRegistration
from app.services import commercial_work_record as records
from app.services.commercial_business import _opportunity
from app.services.commercial_citation_support import support_predicate
from app.services.commercial_identity import require_role
from app.services.commercial_intelligence import get_evidence, get_signal, source_for
from app.services.commercial_notice_fields import contextual_matches
from app.services.commercial_runtime import digest

POLICY = "quality_policy"
SAMPLE = "quality_sample"
ROLES = ("sales", "presales", "delivery", "service")


@lru_cache(maxsize=1)
def protocol_reference():
    return json.loads((Path(__file__).resolve().parents[1] / "resources/quality-protocol.json").read_text())


def now_iso():
    return datetime.now(UTC).isoformat()


def percentile(values, fraction):
    return round(sorted(values)[math.ceil(len(values) * fraction) - 1], 6) if values else None


def policy(db, actor, sid):
    rows = records.documents(db, actor, sid, POLICY)
    return rows[0] if rows else None


def save_policy(db, actor, sid, cmd):
    return records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=POLICY,
        object_key="release",
        role="owner",
        command=cmd,
        expected=cmd.expected_revision,
        create_data=lambda _, old: {
            **cmd.model_dump(mode="json", exclude={"idempotency_key", "expected_revision"}),
            "registered_at": now_iso(),
        },
    )


def checked(db, actor, sid, data):
    opp = _opportunity(db, actor, UUID(data["opportunity_id"]))
    if opp.space_id != sid or str(opp.signal_id) != data["signal_id"]:
        raise HTTPException(404, "Sample outside this space")
    evidence = get_evidence(db, actor, UUID(data["source_revision"]))
    if evidence["space_id"] != str(sid) or evidence["source_id"] != data["source_id"]:
        raise HTTPException(404, "Evidence no longer in this space")
    return opp, evidence


def create_sample(db, actor, sid, cmd):
    require_role(db, sid, actor, "editor")
    opp = _opportunity(db, actor, cmd.opportunity_id)
    if opp.space_id != sid:
        raise HTTPException(404, "Opportunity outside this space")
    signal = get_signal(db, actor, opp.signal_id)
    current_policy = policy(db, actor, sid)
    if not current_policy:
        raise HTTPException(409, "Register release criteria before collecting samples")

    def create(_, _old):
        spans = signal["spans"]
        if cmd.answerable and not any(cmd.evidence_quote in s["text"] for s in spans):
            raise HTTPException(422, "Reference excerpt was not found in the selected source revision")
        # Split by stable customer identity within the space, never by question or role.
        bucket = int(digest([str(sid), str(opp.account_id)])[:8], 16) % 5
        return {
            **cmd.model_dump(mode="json", exclude={"idempotency_key"}),
            "signal_id": str(opp.signal_id),
            "source_id": signal["source_id"],
            "source_revision": signal["revision_id"],
            "account_id": str(opp.account_id),
            "split": "holdout" if bucket == 0 else "development",
            "registered_at": now_iso(),
            "release": current_policy["data"]["release"],
            "policy_revision": current_policy["revision"],
            "observations": [],
            "comparisons": [],
            "reviews": [],
            "author_id": str(actor.user_id),
        }

    out = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=SAMPLE,
        object_key=records.new_object_key(sid, actor, cmd.idempotency_key),
        command=cmd,
        role="editor",
        expected=0,
        create_data=create,
    )
    return sample_view(out, actor)


def sample_view(sample, actor):
    data = dict(sample["data"])
    data.pop("evidence_quote", None)
    reviews = data.pop("reviews")
    comparisons = []
    for comp in data["comparisons"]:
        related = [r for r in reviews if r["replay_id"] == comp["id"]]
        mine = next((r for r in related if r["reviewer"] == str(actor.user_id)), None)
        reveal = len(related) >= 2
        comparisons.append(
            {
                "id": comp["id"],
                "policy_revision": comp["policy_revision"],
                "release": comp["release"],
                "reference_limit": comp["limit"],
                "input_digest": comp["input_digest"],
                "outputs": comp["display"],
                "ratings": len(related),
                "my_review": mine,
                "can_rate": not reveal
                and str(actor.user_id) not in (comp["creator"], data["author_id"])
                and not mine,
                "revealed": reveal,
                "disagreement": len({r["preferred"] for r in related}) > 1 if reveal else None,
                "methods": comp["methods"] if reveal else None,
                "measures": comp["measures"] if reveal else None,
                "reviews": related if reveal else [],
            }
        )
    data["comparisons"] = comparisons
    return {**sample, "data": data}


def change(db, actor, sid, cid, cmd, callback):
    rec, state = records.lookup(db, actor, sid, SAMPLE, cid)
    _, evidence = checked(db, actor, sid, state.data)
    saved = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=SAMPLE,
        object_key=rec.object_key,
        command=cmd,
        expected=cmd.expected_revision,
        create_data=lambda _, old: callback(old, evidence),
    )
    return sample_view(saved, actor)


def observe(db, actor, sid, cid, cmd):
    def update(old, _evidence):
        observation = cmd.model_dump(mode="json", exclude={"idempotency_key", "expected_revision"})
        observation.update(
            actor_id=str(actor.user_id), duration_seconds=(cmd.ended_at - cmd.started_at).total_seconds()
        )
        return {**old, "observations": [*old["observations"], observation]}

    return change(db, actor, sid, cid, cmd, update)


def terms(value):
    value = value.casefold()
    chinese = re.findall(r"[\u4e00-\u9fff]+", value)
    return set(re.findall(r"[a-z0-9]+", value)) | {
        word[i : i + 2] for word in chinese for i in range(max(1, len(word) - 1))
    }


_QUERY_EQUIVALENTS = (
    (re.compile(r"(?:报价|投标价|价格)(?:的)?(?:金额)?上限|金额上限(?=.{0,5}报价)"), "最高限价"),
    (re.compile(r"公司"), "企业"),
    (re.compile(r"同时满足"), "同时符合"),
    (re.compile(r"好几项|多种"), "多项"),
)
_SERVICE_FORM = re.compile(r"服务(?:的)?(?:方式|形式|模式)|(?:形式|方式|模式).{0,5}(?:开展|提供)服务")
_FORM_VALUE = re.compile(r"(?:采用|采取|提供|通过|开展|实行).{0,35}(?:式|模式|方式|服务)|"
                         r"[“「][^”」]{2,10}[”」](?:[“「][^”」]{2,10}[”」])*(?:的)?服务")


def retrieval_terms(question):
    normalized = question
    if re.search(r"报价|投标价", question) and "金额上限" in question:
        normalized = normalized.replace("金额上限", "最高限价")
    for pattern, canonical in _QUERY_EQUIVALENTS:
        normalized = pattern.sub(canonical, normalized)
    return terms(question) | terms(normalized)


_PDF_PAGE = re.compile(r"^[—–-]\s*\d+\s*[—–-]$")
_DATE_VALUE = re.compile(r"\d{4}\s*年|\d{4}[-/.]\d{1,2}")
_REPLACED_BY = re.compile(r"(?:更正为|修改为|变更为|调整为)(?=[“\"‘])")
_METADATA_QUESTIONS = {
    "notice_number": re.compile(r"发文字号|通知文号|公文文号"),
    "issued_date": re.compile(r"成文日期|落款日期"),
    "published_date": re.compile(r"(?:官网|网页|网站|上网).{0,6}(?:发布|上传).{0,4}(?:日期|时间)"),
}


def metadata_lines(spans):
    lines = [s["text"] for s in spans]
    # An official notice and its annex may form a single PDF. The notice's
    # dated signature may occur at the foot of its cover page, before the annex.
    pages = [i for i, line in enumerate(lines) if _PDF_PAGE.fullmatch(line.strip())]
    contextual = contextual_matches(lines)
    if len(pages) >= 2 and pages[0] == 0:
        cover = contextual_matches(lines[pages[0] + 1 : pages[1]])
        for key in ("notice_number", "issued_date"):
            contextual.setdefault(key, []).extend(cover.get(key, []))
    confirmed = {}
    for field in _METADATA_QUESTIONS:
        matches = list(contextual.get(field, []))
        labels = {
            "published_date": "发布日期|发布时间",
            "issued_date": "成文日期",
            "notice_number": "公告编号|文号",
        }[field]
        for line in lines:
            found = re.fullmatch(r"(?:" + labels + r")\s*[:：]\s*(.+)", line.strip())
            if found:
                matches.append((found[1], line.strip()))
        if len({value for value, _ in matches}) == 1:
            for _, line in matches:
                confirmed.setdefault(line, set()).add(field)
    return confirmed


def candidates(evidence):
    result = []
    column_order = None
    previous_line = None
    printed_page = None
    spans = evidence["spans"]
    metadata = metadata_lines(spans)
    wrapped = any(s.get("page_no") or _PDF_PAGE.fullmatch(s["text"].strip()) for s in spans)
    for span in spans:
        text = span["text"]
        if _PDF_PAGE.fullmatch(text.strip()):
            printed_page = int(re.search(r"\d+", text)[0])
            continue
        if "更正前内容" in text and "更正后内容" in text:
            column_order = (
                ("old", "current")
                if text.index("更正前内容") < text.index("更正后内容")
                else ("current", "old")
            )
        elif not re.match(r"^\d+[.、\s]", text):
            column_order = None
        dated_labels = {}
        line_start = len(result)
        for match in re.finditer(r"[^\n。；;！？!?]+", text):
            line = match[0].strip()
            if line:
                offset = span["char_start"] + match.start() + len(match[0]) - len(match[0].lstrip())
                split = _REPLACED_BY.search(line)
                parts = (
                    [(0, line, None)]
                    if not split
                    else [
                        (0, line[: split.start()], "old"),
                        (split.start(), line[split.start() :], "current"),
                    ]
                )
                for left, part, version in parts:
                    if not part:
                        continue
                    result.append(
                        {
                            "span_id": span["id"],
                            "revision": span["revision_id"],
                            "start": offset + left,
                            "end": offset + left + len(part),
                            "page": span["page_no"] or printed_page,
                            "text": part,
                            "_version": version,
                            "_metadata": metadata.get(text.strip(), set()),
                        }
                    )
                    label, separator, value = part.partition("：")
                    if column_order and separator and _DATE_VALUE.search(value):
                        dated_labels.setdefault(label.strip(), []).append(len(result) - 1)
        # A paired before/after table repeats the *same field* twice on a single row.
        for pair in dated_labels.values():
            if len(pair) == 2:
                result[pair[0]]["_version"], result[pair[1]]["_version"] = column_order
        if len(result) > line_start:
            if (
                wrapped
                and previous_line is not None
                and not re.search(r"[。；;！？!?：:]$", previous_line[1])
                and not re.match(r"第[一二三四五六七八九十百\d]+[条章节]|[（(]?\d+[.)）、]|周政办〔", text)
            ):
                result[previous_line[0]]["_continues"] = line_start
            previous_line = (len(result) - 1, text)
    return result


def evaluate(question, method, refs, limit):
    started = perf_counter()
    query = terms(question)
    if method == "source_order":
        chosen = refs[:limit]
    else:
        # "招标文件更正后，工单重开的时限是多少" asks about the service term.
        # A match on the document or event in the preamble cannot answer it.
        focus = re.split(
            r"(?:更正|修订|变更|更新|发布|生效|终止|关闭|交付)[之以]?后[，,：:\s]*", question, maxsplit=1
        )
        focus_text = focus[1] if len(focus) == 2 and len(terms(focus[1])) >= 3 else question
        query = terms(focus_text)
        historic = re.compile(r"历史|原计划|已作废|已废止|旧版|原定|更正前|变更前")
        past = bool(historic.search(question))
        scope = [
            r
            for r in refs
            if (
                r.get("_version") != "current"
                if past
                else r.get("_version") != "old" and not historic.search(r["text"])
            )
        ]
        field_checked = method == "field_checked"
        verifier = support_predicate(question) if field_checked else None
        if verifier:
            scope = [row for row in scope if verifier(row)]
        expanded = retrieval_terms(focus_text) if field_checked else query
        prefer_form = field_checked and _SERVICE_FORM.search(question)

        ranked = sorted(
            (
                (len(expanded & terms(row["text"][:350] if field_checked else row["text"])), index, row)
                for index, row in enumerate(scope)
            ),
            key=lambda x: (-x[0], x[2].get("_version") != ("old" if past else "current"), x[1]),
        )
        minimum = max(2, math.ceil(len(query) * 0.17)) if len(query) >= 4 else 1
        chosen = [row for score, _, row in ranked if score >= minimum][:limit]
        if chosen and limit > 1 and "_continues" in chosen[0]:
            next_part = refs[chosen[0]["_continues"]]
            if not verifier and next_part in scope:
                chosen = [chosen[0], next_part, *[r for r in chosen[1:] if r is not next_part]][:limit]
        if prefer_form:
            # PDF line wraps may separate the service audience from the sentence describing the form.
            # Score the bounded local context but cite the actual line with the described form.
            visible = {id(row) for row in scope}
            by_next = {
                row["_continues"]: index
                for index, row in enumerate(refs)
                if "_continues" in row and id(row) in visible
            }
            form_candidates = []
            for i, r in enumerate(refs):
                if id(r) not in visible or not _FORM_VALUE.search(r["text"][:350]):
                    continue
                prev = by_next.get(i)
                context = r["text"] if prev is None else refs[prev]["text"] + r["text"]
                if re.search(r"[“「].{1,25}[”」](?:的)?服务|[一-龥]{2,5}式服务", context):
                    overlap = len(query & terms(context))
                    if overlap >= minimum:
                        form_candidates.append((overlap, i, r))
            if form_candidates:
                form_candidates.sort(key=lambda entry: (-entry[0], entry[1]))
                chosen = [row for _, _, row in form_candidates[:limit]]
        fields = [name for name, expr in _METADATA_QUESTIONS.items() if expr.search(question)]
        if len(fields) == 1:
            chosen = [r for r in refs if fields[0] in r.get("_metadata", ())][:limit]
    displayed = []
    for source in chosen:
        excerpt = source["text"][:350]
        ref = {**{k: v for k, v in source.items() if not k.startswith("_")}, "text": excerpt}
        if "start" in ref:
            ref["end"] = ref["start"] + len(excerpt)
        displayed.append(ref)
    excerpt = "；".join(r["text"] for r in displayed)
    review = {}
    if displayed and any(r.get("page") for r in refs):
        # A broad question can match text in several parts of a policy. Surface competing
        # page locations on either blind-review arm without asserting an answer is right.
        scores = [(len(query & terms(r["text"])), r) for r in refs if r.get("page")]
        peak = max(s for s, _ in scores)
        pages = {}
        for score, ref in sorted(scores, key=lambda item: -item[0]):
            if score < max(3, math.ceil(peak * 0.75)):
                break
            pages.setdefault(ref["page"], {k: ref[k] for k in ("page", "start", "end")})
        if len(pages) >= 3:
            review = {
                "review_hint": {"reason": "overlap_across_pages", "locations": list(pages.values())[:8]}
            }
    return {
        "text": ("原文依据：" + excerpt if method == "grounded_draft" and excerpt else excerpt) or "待补证",
        "references": displayed,
        **review,
    }, round((perf_counter() - started) * 1000, 4)


def replay(db, actor, sid, cid, cmd):
    def update(old, evidence):
        active = policy(db, actor, sid)
        if not active or not active["data"]["candidate_enabled"]:
            raise HTTPException(409, "Candidate comparison is paused for this workspace")
        if active["data"].get("paused_candidate") == cmd.candidate:
            raise HTTPException(409, "This candidate comparison is paused for this workspace")
        if active["revision"] != old["policy_revision"]:
            raise HTTPException(409, "Current criteria differ from this frozen sample; register a new sample")
        pinned_input = {
            "algorithm_version": "lexical-v4-field-support" if cmd.candidate == "field_checked" else "lexical-v3",
            "question": old["question"],
            "source": old["source_revision"],
            "source_hash": evidence["content_digest"],
            "reference_limit": cmd.reference_limit,
            "candidate": cmd.candidate,
            "baseline": cmd.baseline,
            "policy_revision": active["revision"],
        }
        original = candidates(evidence)
        order = [cmd.baseline, cmd.candidate]
        if secrets.randbelow(2):
            order.reverse()
        display, methods, measures = {}, {}, {}
        for letter, method in zip(("A", "B"), order):
            result, ms = evaluate(old["question"], method, original, cmd.reference_limit)
            refs = result["references"]
            correct = any(old["evidence_quote"] in r["text"] for r in refs) if old["answerable"] else not refs
            display[letter], methods[letter] = result, method
            measures[letter] = {
                "citation_correct": correct,
                "elapsed_ms": ms,
                "model_cost_minor": 0,
                "model_calls": 0,
                "reference_count": len(refs),
                "output_digest": digest(result),
            }
        key = digest([cmd.idempotency_key, str(actor.user_id), str(cid)])
        comp = {
            "id": key,
            "created_at": now_iso(),
            "creator": str(actor.user_id),
            "input_digest": digest(pinned_input),
            "limit": cmd.reference_limit,
            "candidate": cmd.candidate,
            "release": old["release"],
            "policy_revision": active["revision"],
            "display": display,
            "methods": methods,
            "measures": measures,
        }
        return {**old, "comparisons": [*old["comparisons"], comp]}

    return change(db, actor, sid, cid, cmd, update)


def review(db, actor, sid, cid, cmd):
    def update(old, _evidence):
        comp = next((c for c in old["comparisons"] if c["id"] == cmd.replay_id), None)
        if not comp:
            raise HTTPException(404, "Comparison not found")
        uid = str(actor.user_id)
        if uid in (comp["creator"], old["author_id"]):
            raise HTTPException(403, {"code": "quality_independent_reviewer_required"})
        if any(r["replay_id"] == comp["id"] and r["reviewer"] == uid for r in old["reviews"]):
            raise HTTPException(409, "An independent reviewer can vote only once")
        if sum(r["replay_id"] == comp["id"] for r in old["reviews"]) >= 2:
            raise HTTPException(409, "This blind comparison has been revealed")
        entry = {
            "reviewer": uid,
            "replay_id": comp["id"],
            "preferred": cmd.preferred,
            "reason": cmd.reason,
            "at": now_iso(),
        }
        return {**old, "reviews": [*old["reviews"], entry]}

    return change(db, actor, sid, cid, cmd, update)


def metrics(samples):
    result = []
    for provenance in ("synthetic", "internal_trial", "customer_trial"):
        for role in ROLES:
            for workflow in ("baseline", "assisted"):
                rows = [
                    o
                    for s in samples
                    if s["data"]["provenance"] == provenance and s["data"]["role"] == role
                    for o in s["data"]["observations"]
                    if o["workflow"] == workflow
                ]
                if not rows:
                    continue
                counts = Counter(r["outcome"] for r in rows)
                completed = [r for r in rows if r["outcome"] == "completed"]
                measured = [r for r in rows if r["outcome"] != "excluded"]
                costs = {}
                for field in ("model_cost_minor", "human_cost_minor"):
                    known = [r[field] for r in completed if r[field] is not None]
                    costs[field] = {
                        "known_total": sum(known),
                        "known_denominator": len(known),
                        "mean_per_known_task": round(sum(known) / len(known), 2) if known else None,
                        "unknown": len(completed) - len(known),
                    }
                result.append(
                    {
                        "role": role,
                        "workflow": workflow,
                        "provenance": provenance,
                        "denominator": len(measured),
                        "excluded": counts["excluded"],
                        "completed": counts["completed"],
                        "failed": counts["failed"],
                        "abandoned": counts["abandoned"],
                        "p50_seconds": percentile([r["duration_seconds"] for r in completed], 0.5),
                        "p95_seconds": percentile([r["duration_seconds"] for r in completed], 0.95),
                        "revisions": sum(r["revisions"] for r in measured),
                        "business_errors": dict(
                            Counter(r["business_error"] for r in measured if r["business_error"] != "none")
                        ),
                        **costs,
                    }
                )
    return result


def operational(db, actor, sid, since):
    # Source runs inherit each registration's live ACL even when only an aggregate is requested.
    runs = (
        select(
            CommercialRun.id.label("id"),
            CommercialRun.workflow_key.label("workflow"),
            CommercialRun.status.label("status"),
            CommercialRun.error_code.label("error"),
            CommercialRun.created_at.label("created_at"),
            CommercialRun.spent_minor_units.label("booked"),
            CommercialRun.reserved_minor_units.label("reserved"),
            CommercialRun.budget_minor_units.label("budget"),
        )
        .outerjoin(SourceFetchAttempt, SourceFetchAttempt.run_id == CommercialRun.id)
        .outerjoin(SourceRegistration, SourceRegistration.id == SourceFetchAttempt.source_id)
        .where(
            CommercialRun.space_id == sid,
            CommercialRun.created_at >= since,
            or_(
                SourceFetchAttempt.id.is_(None),
                and_(
                    SourceRegistration.access_revoked.is_(False),
                    or_(
                        SourceRegistration.owner_id == actor.user_id,
                        SourceRegistration.config["audience"].as_string() == "space",
                    ),
                ),
            ),
        )
    ).subquery()
    rows = db.execute(
        select(
            runs.c.status,
            func.count(),
            func.sum(runs.c.booked),
            func.sum(runs.c.reserved),
            func.sum(runs.c.budget),
        ).group_by(runs.c.status)
    )
    usage = [
        {
            "status": status,
            "count": n,
            "booked_minor": paid,
            "reserved_minor": reserved,
            "budget_minor": budget,
        }
        for status, n, paid, reserved, budget in rows
    ]
    stages = (
        select(
            CommercialStageCheckpoint.run_id.label("job"),
            func.min(CommercialStageCheckpoint.created_at).label("first"),
            func.max(CommercialStageCheckpoint.completed_at).label("last"),
        )
        .join(runs, runs.c.id == CommercialStageCheckpoint.run_id)
        .group_by(CommercialStageCheckpoint.run_id)
    ).subquery()
    waits = []
    executions = []
    for start, first, last in db.execute(
        select(runs.c.created_at, stages.c.first, stages.c.last).join(stages, stages.c.job == runs.c.id)
    ).yield_per(500):
        waits.append(max(0, (first - start).total_seconds()))
        if last is not None:
            executions.append(max(0, (last - first).total_seconds()))
    issues = [
        {"run_id": str(row.id), "workflow": row.workflow, "status": row.status, "error": row.error}
        for row in db.execute(
            select(runs.c.id, runs.c.workflow, runs.c.status, runs.c.error)
            .where(runs.c.status.in_(["failed", "reconcile_required"]))
            .order_by(runs.c.created_at.desc(), runs.c.id)
            .limit(20)
        )
    ]
    sources = []
    for source in db.scalars(select(SourceRegistration).where(SourceRegistration.space_id == sid)):
        try:
            source_for(db, actor, source.id)
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        attempts = db.execute(
            select(SourceFetchAttempt.status, func.count())
            .where(SourceFetchAttempt.source_id == source.id, SourceFetchAttempt.created_at >= since)
            .group_by(SourceFetchAttempt.status)
        )
        sources.append(
            {
                "id": str(source.id),
                "name": source.name,
                "status": source.last_status,
                "error": source.error_code,
                "attempts": dict(attempts.all()),
            }
        )
    return {
        "runs": usage,
        "sources": sources,
        "recent_failures": issues,
        "queue_wait_p95_seconds": percentile(waits, 0.95),
        "queue_wait_denominator": len(waits),
        "stage_p95_seconds": percentile(executions, 0.95),
        "stage_denominator": len(executions),
    }


def service_health(db, actor, sid, since, selected):
    from app.services import commercial_service_queue as queue, commercial_service_cases as service
    from app.models.commercial_work_record import WorkRecord, WorkRecordRevision as Revision

    cases, durations = [], []
    visible_cases = set()
    for opp, rec, scope, measures, timestamp in queue.visible(
        db, actor, sid, since=since, selected=selected, batch_size=160
    ):
        cases.append(measures)
        visible_cases.add(rec["id"])
        for item in rec["data"]["expansions"]:
            if (
                item["status"] == "accepted"
                and datetime.fromisoformat(item["decided_at"]) >= since
                and service.readable_ref(db, actor, sid, item.get("evidence"))
            ):
                durations.append(
                    (
                        datetime.fromisoformat(item["decided_at"])
                        - datetime.fromisoformat(item["created_at"])
                    ).total_seconds()
                )
    duplicates = 0
    attempts = (
        select(WorkRecord.opportunity_id, Revision.data)
        .join(Revision, and_(Revision.record_id == WorkRecord.id, Revision.revision == WorkRecord.revision))
        .where(
            WorkRecord.space_id == sid,
            WorkRecord.kind == "service_candidate_duplicate",
            Revision.created_at >= since,
        )
    )
    if selected is not None:
        attempts = attempts.where(WorkRecord.opportunity_id.in_([UUID(str(x)) for x in selected]))
    hidden_cases = set()
    for oid, item in db.execute(attempts):
        cid = item["case_id"]
        if cid in hidden_cases:
            continue
        # A rejected duplicate creates an audit event without mutating the case. The case
        # may predate the window, so authorize that scope independently when necessary.
        if cid not in visible_cases:
            try:
                service.get(db, actor, oid, UUID(cid))
            except HTTPException as exc:
                if exc.status_code not in queue.HIDDEN:
                    raise
                hidden_cases.add(cid)
                continue
            visible_cases.add(cid)
        if service.readable_ref(db, actor, sid, item["evidence"]):
            duplicates += 1
    known = [case for case in cases if case["overdue"] is not None]
    response = [
        case["first_response_minutes"] for case in cases if case["first_response_minutes"] is not None
    ]
    return {
        "cases": len(cases),
        "duplicate_candidates": duplicates,
        "handoff_denominator": len(durations),
        "handoff_p95_seconds": percentile(durations, 0.95),
        "sla_denominator": len(known),
        "overdue": sum(case["overdue"] for case in known),
        "unknown_target": len(cases) - len(known),
        "reopened": sum(case["reopen_count"] > 0 for case in cases),
        "first_response_denominator": len(response),
        "first_response_p95_minutes": percentile(response, 0.95),
    }


def dashboard(db, actor, space_id, window_days=90, *, opportunity_ids=None):
    sid = space_id
    require_role(db, sid, actor)
    since = datetime.now(UTC) - timedelta(days=window_days)
    active = policy(db, actor, sid)
    selected = {str(i) for i in opportunity_ids} if opportunity_ids is not None else None
    visible = []
    checked_sources = set()
    for sample in records.documents(db, actor, sid, SAMPLE):
        data = sample["data"]
        if selected is not None and data["opportunity_id"] not in selected:
            continue
        observations = [o for o in data["observations"] if datetime.fromisoformat(o["ended_at"]) >= since]
        comparisons = [c for c in data["comparisons"] if datetime.fromisoformat(c["created_at"]) >= since]
        if datetime.fromisoformat(data["registered_at"]) < since and not (observations or comparisons):
            continue
        try:
            key = (data["opportunity_id"], data["signal_id"], data["source_revision"], data["source_id"])
            if key not in checked_sources:
                checked(db, actor, sid, data)
                checked_sources.add(key)
        except HTTPException as exc:
            if exc.status_code in (403, 404, 410):
                continue
            raise
        visible.append({**sample, "data": {**data, "observations": observations, "comparisons": comparisons}})
    summary = metrics(visible)
    current = [s for s in visible if active and s["data"]["policy_revision"] == active["revision"]]
    participant_samples = [
        s for s in current if s["data"]["provenance"] != "synthetic" and s["data"]["observations"]
    ]
    gate_samples = participant_samples or current
    observations = [
        o
        for s in gate_samples
        for o in s["data"]["observations"]
        if o["workflow"] == "assisted" and o["outcome"] != "excluded"
    ]
    # Repeating one frozen input verifies determinism without increasing its weight.
    comparisons = {
        (s["id"], c["input_digest"]): c for s in gate_samples for c in s["data"]["comparisons"]
    }.values()
    measured = [
        m
        for c in comparisons
        for label, m in c["measures"].items()
        if c["methods"][label] == c.get("candidate")
        or ("candidate" not in c and c["methods"][label] != "source_order")
    ]
    rate = sum(r["citation_correct"] for r in measured) / len(measured) if measured else None
    p95 = percentile([o["duration_seconds"] for o in observations if o["outcome"] == "completed"], 0.95)
    failures = []
    if active:
        cfg = active["data"]
        # A recorded high-risk failure remains a blocker when later real trials are added.
        if any(
            o["business_error"] in ("privacy", "hard_qualification", "deadline")
            for sample in current
            for o in sample["data"]["observations"]
            if o["workflow"] == "assisted" and o["outcome"] != "excluded"
        ):
            failures.append("critical_business_error")
        if p95 is not None and p95 > cfg["max_p95_seconds"]:
            failures.append("duration")
        if rate is not None and rate < cfg["min_citation_fraction"]:
            failures.append("citations")
        if any(
            o["model_cost_minor"] is not None and o["model_cost_minor"] > cfg["max_cost_minor"]
            for o in observations
        ):
            failures.append("cost")
    gaps = []
    if not active:
        gaps.append("criteria")
    if not observations:
        gaps.append("observations")
    if p95 is None:
        gaps.append("completed_duration")
    if not measured:
        gaps.append("citation_labels")
    if any(o["model_cost_minor"] is None for o in observations):
        gaps.append("model_cost")
    if not participant_samples:
        gaps.append("participant_trial")
    return {
        "samples": [sample_view(s, actor) for s in visible],
        "protocol_reference": protocol_reference(),
        "metrics": summary,
        "policy": active,
        "gates": {
            "status": "blocked" if failures else "insufficient" if gaps else "observed",
            "reasons": failures,
            "missing": gaps,
            "sample_scope": "participant" if participant_samples else "synthetic",
            "citation_fraction": rate,
            "citation_denominator": len(measured),
            "p95_seconds": p95,
        },
        "operational": operational(db, actor, sid, since),
        "service": service_health(db, actor, sid, since, selected),
        "window_days": window_days,
    }


def archive_item(db, actor, space_id, record, item):
    """The same visibility and blind-review projection as a normal workspace read."""
    if record.space_id != space_id:
        raise HTTPException(404, "Record outside this space")
    require_role(db, space_id, actor)
    if record.kind == POLICY:
        return item
    if record.kind == SAMPLE:
        _, current = records.lookup(db, actor, space_id, SAMPLE, record.id)
        checked(db, actor, space_id, current.data)
        checked(db, actor, space_id, item["data"])
        return sample_view(item, actor)
    return None
