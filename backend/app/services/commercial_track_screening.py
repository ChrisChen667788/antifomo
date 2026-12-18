"""Read-only commercial screening. Only output scope from the currently authorized source revision."""

from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException

from app.services import commercial_intelligence as intel
from app.services import commercial_track_subscriptions as tracks
from app.services.commercial_identity import require_role
from app.services.commercial_r10_packages import LOT, key
from app.services.commercial_runtime import digest
from app.services.commercial_track_candidates import BEIJING, EQUIPMENT, NEGATED_EQUIPMENT, _moment, canonical_notice_url
from app.services.commercial_track_status import reconcile

# The signal may repeat the title or describe multiple lots. Only explicit
# acquisition or implementation lines are evidence of an actual deliverable.
SCOPE = re.compile(
    r"^(?:[一二三四五六七八九十\d.、（）() ]+)?(?:采购标的|标的名称|采购内容|采购范围|采购需要|采购需求|"
    r"采购品目|项目内容|服务内容|建设内容|实施要求|实施范围|技术要求|交付要求|产品名称|需求说明)\s*[：:]\s*(.+)"
)
SOLUTION = re.compile(
    r"软件|知识库|知识中台|知识问答|大模型应用|智能体应用|大模型平台|智能体平台|智能客服|智能坐席|"
    r"坐席辅助|智能导办|智能外呼|会话质检|文档解析|数据治理|数字档案|(?:平台|系统)(?:开发|建设|改造|升级)|"
    r"应用开发|数据中台|管理系统|检索增强生成|语义检索|智能审校|智能助手|智能工单|知识助手|"
    r"智能咨询|文档智能|智能审查|智能填报|行业大模型"
)
INTEGRATION = re.compile(r"系统集成|设备集成|集成服务|安装调试")
NEGATIVE = re.compile(
    r"(?:不采购|不涉及|不含|无需|不包括|不需要)(?:新购|提供|另购|新增)?(?:应用)?(?:软件(?:系统|实施|开发|许可)?|系统集成|知识库)"
)
AUTHORITY = re.compile(r"原厂授权|制造商授权|经销授权|厂商授权|厂家授权|生产商授权")
NO_AUTHORITY = re.compile(r"(?:无须|无需|不需|不要求|不用)(?:出具|提供|提交)?" + "(?:" + AUTHORITY.pattern + ")")
BUNDLE = re.compile(r"不得(?:拆分|分包|拆包|分项)|整包(?:投标|响应|报价)|不接受(?:拆分|拆包|分项)")
FORBID_JOINT = re.compile(r"(?:不接受|不允许|禁止|不得)(?:以)?联合体|联合体(?:投标)?[：:]\s*否")
LOT_LABEL = re.compile(r"^(?:采购包|合同包|分包|包件)\s*([A-Za-z0-9]+)(?=[(（:：\s]|$)")


def _lot_lines(spans, revision, package):
    """Keep same-revision evidence, with shared restrictions but no cross-lot claims."""
    current = None
    shared, own, headings = [], [], set()
    for span in spans:
        if span.get("revision_id") != revision:
            continue
        cursor = 0
        for line in span["text"].splitlines(keepends=True):
            text = line.strip()
            origin = cursor + len(line) - len(line.lstrip())
            cursor += len(line)
            if not text:
                continue
            heading = LOT.match(text) or LOT_LABEL.match(text)
            if heading:
                current = key(next(group for group in heading.groups() if group))
                headings.add(current)
                rest = text[heading.end():].lstrip(" ：:")
                origin += len(text) - len(rest)
                text = rest
            if current is None:
                shared.append((span, text, origin))
            elif current == key(package):
                own.append((span, text, origin))
    if headings and key(package) not in headings:
        return [], [], True
    return (own if headings else shared), (shared + own), False


def _cite(line, part, match=None):
    span, text, origin = line
    start = max(0, match.start() - 55) if match and match.end() > 180 else 0
    pos = origin + start
    excerpt = text[start:start + 180]
    return dict(code=part, span_id=span["id"], revision_id=span["revision_id"],
                offset=span["char_start"] + pos, quote=excerpt)


def _blank(match):
    return " " * len(match[0])


def inspect_lot(signal, package):
    scope, rules, ambiguous = _lot_lines(signal["spans"], signal["revision_id"], package)
    evidence = {}
    components = set()
    for line in scope:
        match = SCOPE.match(line[1])
        if not match:
            continue
        subject = match[1]
        # Blanking preserves offsets when a negation precedes a positive clause.
        positive = " " * match.start(1) + NEGATIVE.sub(_blank, subject)
        equipment = NEGATED_EQUIPMENT.sub(_blank, positive)
        equipment = re.sub(r"(?:服务器|设备)(?:运维|维护|维保|巡检|运行环境)", _blank, equipment)
        for code, pattern in (("content", CONTENT), ("implementation", IMPLEMENT)):
            if (found := pattern.search(positive)) and (code != "content" or LICENSE.search(line[1])):
                evidence.setdefault(code, _cite(line, code, found))
        for kind, found in (
            ("hardware", re.search(EQUIPMENT, equipment)),
            ("software", SOLUTION.search(positive)),
            ("integration", INTEGRATION.search(positive)),
        ):
            if found:
                components.add(kind)
                evidence.setdefault(kind, _cite(line, kind, found))
        evidence.setdefault("scope", _cite(line, "scope"))
    for line in rules:
        for code, condition in (("authorization", AUTHORITY), ("bundle", BUNDLE), ("no_joint", FORBID_JOINT)):
            if found := condition.search(NO_AUTHORITY.sub(_blank, line[1])):
                evidence.setdefault(code, _cite(line, code, found))
    if "hardware" in components:
        kind = "mixed" if "software" in components else "hardware"
    elif "software" in components:
        kind = "software"
    elif "integration" in components:
        kind = "integration"
    else:
        kind = "unknown"
    return dict(kind=kind, ambiguous=ambiguous, evidence=list(evidence.values()),
                checks=[k for k in ("bundle", "authorization", "no_joint") if k in evidence])

# A title that mentions AI is weak evidence. A database subscription can
# co-exist with software delivery; it is only a diversion when sold alone.
CONTENT = re.compile(r"期刊|电子书|文献|学术资源|图书|科研数据库|外文数据库|电子资源")
LICENSE = re.compile(r"采购|订阅|续订|续购|租用|访问权|使用权|购买")
IMPLEMENT = re.compile(r"开发|改造|平台建设|系统建设|实施服务|定制|软件部署|新建|软件许可|平台搭建")


def review_flags(lot, locations):
    flags = []
    if locations and all(entry["fields"] == ["purchaser"] for entry in locations):
        flags.append("buyer_only")
    if lot["ambiguous"]:
        flags.append("unbound_lot")
    elif lot["kind"] == "hardware":
        flags.append("hardware_only")
    elif lot["kind"] == "integration":
        flags.append("integration_only")
    fields = {e["code"] for e in lot["evidence"]}
    if "scope" not in fields and not lot["ambiguous"]:
        flags.append("missing_scope")
    elif "content" in fields and "implementation" not in fields:
        flags.append("content_only")
    if not flags and lot["kind"] == "unknown":
        flags.append("scope_unclear")
    return flags



def time_window(deadline, now):
    stamp = _moment(deadline)
    if not stamp:
        return "unknown"
    end, clock = stamp
    local = now.astimezone(BEIJING)
    if end.date() < local.date() or (clock and end <= local):
        return "expired"
    if not clock:
        return "date_only"
    if end - local <= timedelta(hours=24):
        return "within24"
    return "within72" if end - local <= timedelta(hours=72) else "later"


QUEUE = ("change", "urgent", "ready", "qualify", "verify", "watch", "closed")


def route(stage, dispositions, window, lot, flags):
    if stage in {"termination", "result"}:
        return "closed"
    if stage == "correction" or "review_change" in dispositions:
        return "change"
    if stage in {"intention", "policy"}:
        return "watch"
    if window == "expired":
        return "closed"
    if stage != "invitation" or dispositions != {"priority_review"} or flags:
        return "verify"
    if window in {"date_only", "unknown"}:
        return "verify"
    if lot["kind"] != "software" or lot["checks"]:
        return "qualify"
    return "urgent" if window in {"within24", "within72"} else "ready"



def _latest(db, actor, sid, tid):
    record, state = tracks.records.lookup(db, actor, sid, tracks.KIND, tid)
    if not state.data.get("enabled"):
        return "paused", None
    job = db.scalar(tracks.run_query(sid, tid).order_by(
        tracks.CommercialRun.created_at.desc(), tracks.CommercialRun.id
    ).limit(1))
    if not job:
        return "unrun", None
    run = tracks.run_view(db, actor, job, live=False)
    if run["frozen_config_status"] != "available" or run["track_revision"] != record.revision:
        return "changed", None
    if run["status"] != "succeeded":
        return "unfinished", None
    return ("partial" if run.get("coverage") != "covered" else "covered"), run


def _binding(candidate, signal):
    if not signal or candidate.get("source_id") != signal["source_id"]:
        return None
    if candidate.get("revision_id") != signal["revision_id"]:
        return None
    url = canonical_notice_url(signal.get("url"))
    if not url or canonical_notice_url(candidate.get("url")) != url:
        return None
    return (signal["id"], signal["revision_id"], candidate.get("package_id"), candidate["stage"])


def _row(binding, signal, copies, now):
    sid, revision, package, stage = binding
    lot = inspect_lot(signal, package)
    flags = review_flags(lot, [loc for _, item in copies for loc in item.get("term_locations", [])])
    dispositions = {item["disposition"] for _, item in copies}
    deadlines = {item.get("deadline") for _, item in copies}
    deadline = next(iter(deadlines)) if len(deadlines) == 1 else None
    if len(deadlines) > 1 or len(dispositions) > 1:
        flags.append("conflict")
    if any(item.get("excluded") for _, item in copies):
        flags.append("rule_excluded")
    window = time_window(deadline, now)
    queue = route(stage, dispositions, window, lot, flags)
    return dict(
        ref=digest(binding)[:16], signal_id=sid, revision_id=revision, title=signal["title"],
        package=package, stage=stage, flags=flags, queue=queue, deadline=deadline, window=window, **lot,
        matches=[dict(track=tid, terms=item["matched_terms"], reason=item["reason"]) for tid, item in copies],
    )


def shortlist(db, actor, sid, selected, confirm=None):
    """Rebuild the shortlist at read and export time. No pull or workflow state change."""
    require_role(db, sid, actor, "reviewer" if confirm else "viewer")
    if not 1 <= len(selected) <= 6 or len(set(selected)) != len(selected):
        raise HTTPException(422, "请选择 1 至 6 个不重复的订阅")
    batches, items, skipped = [], [], Counter()
    for tid in sorted(selected):
        state, run = _latest(db, actor, sid, tid)
        batches.append(dict(track=str(tid), state=state, run_id=run["id"] if run else None,
                            started_at=run["created_at"].isoformat() if run else None))
        if not run:
            continue
        for item in run["candidates"]:
            if not item.get("signal_id") or item.get("evidence", {}).get("level") != "source":
                skipped["snippet"] += 1
                continue
            items.append((str(tid), item))
        if len(items) > 200:
            raise HTTPException(422, "候选超过 200 条，请缩小订阅范围")
    ids = {UUID(item["signal_id"]) for _, item in items}
    signals = {signal["id"]: signal for signal in intel.list_signals(
        db, actor, sid, matching_ids=ids, limit=None, group_duplicates=False
    )} if ids else {}
    groups = {}
    for tid, item in items:
        binding = _binding(item, signals.get(item["signal_id"]))
        if not binding:
            skipped["unavailable"] += 1
            continue
        groups.setdefault(binding, []).append((tid, item))
    reconcile(db, actor, sid, [item for group in groups.values() for _, item in group])
    now = datetime.now(UTC)
    rows = [_row(binding, signals[binding[0]], group, now) for binding, group in groups.items()]
    rows.sort(key=lambda row: (QUEUE.index(row["queue"]), row["deadline"] or "9999", row["ref"]))
    result = dict(rows=rows, batches=batches, skipped=dict(skipped),
                  merged=sum(len(group) - 1 for group in groups.values()))
    token = digest(result)
    if confirm:
        if token != confirm:
            raise HTTPException(409, "原文、批次或截止窗口已变化，请重新核读")
        # Only fixed enumerations and opaque identifiers cross the export boundary.
        return dict(snapshot=token, rows=[
            dict(ref=row["ref"], queue=row["queue"], kind=row["kind"], window=row["window"],
                 checks=row["checks"], flags=row["flags"], hits=len(row["matches"]))
            for row in rows
        ])
    return dict(**result, snapshot=token, checked_at=now.isoformat())
