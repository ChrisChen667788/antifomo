"""Second look at unmatched, examined revisions. No search, automatic promotion or write."""
from collections import defaultdict
from uuid import UUID
import re

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_intelligence import IntelligenceSignal
from app.services import commercial_intelligence as intel
from app.services import commercial_track_reasons as reasons
from app.services.commercial_track_scope import sections

# Prefer named work products or a project title supported by a concrete implementation task.
FOCUS = re.compile(
    r"数据治理|数据平台|知识图谱|模型部署|模型能力|大模型应用|虚拟化软件|应用软件|平台软件|软件开发|"
    r"知识库|智能坐席|智能客服|推理服务框架|数据集制作|系统开发|教学软件|业务系统|业务中台|"
    r"平台建设|平台升级|平台改造|平台开发|管理系统|智能调度|驻点研发|系统改造|应用开发"
)
RENEWAL = re.compile(r"(?:平台|系统|应用|客户端).{0,10}(?:升级|改造|扩容|迁移|迭代|研发)")
WORK = re.compile(r"数据归集|接口对接|业务模块|数据分析|系统适配|功能升级|模型训练|功能优化|数据交互")
IT_CONTRACT = re.compile(r"(?:平台|系统)(?:运维|技术|维护)服务")
SOFTWARE_INDUSTRY = re.compile(r"(?:所属行业|行业类型|行业类别)[：: ]{1,6}软件和信息技术服务业")
FORMAL_BID = re.compile(r"公开招标采购[^。\n]{0,72}邀请[^。\n]{0,60}投标人(?:参加|前来)投标")
NEGATIVE = re.compile(r"不含|不涉及|无需|不包括|不采购|不需要")


def second_read(signal, cfg, track_revision, as_of):
    if signal["kind"] != "procurement":
        return []
    hit = reasons.signal_hit(signal)
    # Use immutable raw spans for quote offsets. Only the vocabulary changes.
    lines = list(sections(hit["source_spans"], hit["revision_id"]))
    words = {}
    it_contract = bool(SOFTWARE_INDUSTRY.search(hit["source_text"]))
    for line in lines:
        if line.subject_start is None:
            continue
        subject = line.text[line.subject_start:]
        if NEGATIVE.search(subject):
            continue
        for match in FOCUS.finditer(subject):
            words[match[0]] = None
        if it_contract:
            for match in IT_CONTRACT.finditer(subject):
                words[match[0]] = None
        if RENEWAL.search(hit["title"]):
            for match in WORK.finditer(subject):
                words[match[0]] = None
    if not words:
        return []
    shadow = {**cfg, "terms": list(words)[:24], "synonym_groups": [], "aliases": []}
    rows = reasons.classify([hit], shadow, track_revision, as_of)
    recovered = []
    for row in rows:
        unknown_invite = row["stage"] == "unknown" and FORMAL_BID.search(hit["source_text"][:600])
        if (row["stage"] != "invitation" and not unknown_invite) or row.get("excluded") or row["disposition"] == "archived":
            continue
        proof = [e for e in row["reasons"] if e["field"] in {"subject", "implementation"}
                 and e["polarity"] == "include"]
        if not proof:
            continue
        row.update(disposition="manual_review", reason="原订阅未命中。标的中有软件实施线索，须回原文核对范围与时点。",
                   signal_id=signal["id"], source_id=signal["source_id"],
                   matched_terms=sorted({e["term"] for e in proof}), recheck=proof[0])
        recovered.append(row)
    return recovered


def recover(db, actor, sid, batches, at):
    receipts = defaultdict(list)
    processed = set()
    for tid, run in batches:
        for source in run["sources"]:
            if source.get("status") not in {"succeeded", "partial"}:
                continue
            for revision, outcome in source.get("examined", {}).items():
                identity = (source["source_id"], revision)
                if outcome == "unmatched":
                    receipts[identity].append((tid, run))
                elif outcome == "matched":
                    processed.add(identity)
        for candidate in run["candidates"]:
            processed.add((candidate.get("source_id"), candidate.get("revision_id")))
    for key in processed:
        receipts.pop(key, None)
    if len(receipts) > 200:
        raise HTTPException(422, "未匹配原件超过 200 条，请减少订阅")
    if not receipts:
        return [], dict(examined=0, available=0, found=0)
    ids = list(db.scalars(select(IntelligenceSignal.id).where(
        IntelligenceSignal.space_id == sid,
        IntelligenceSignal.current_revision_id.in_([UUID(rev) for _, rev in receipts]),
    )))
    signals = intel.list_signals(db, actor, sid, matching_ids=ids, limit=None, group_duplicates=False)
    items = []
    valid, found = set(), set()
    for signal in signals:
        key = (signal["source_id"], signal["revision_id"])
        if key not in receipts:
            continue
        valid.add(key)
        for tid, run in receipts[key]:
            for candidate in second_read(signal, run["frozen_config"], run["track_revision"], at):
                items.append((tid, candidate))
                found.add(key)
                if len(items) > 200:
                    raise HTTPException(422, "查漏候选超过 200 条，请缩小订阅范围")
    return items, dict(examined=len(receipts), available=len(valid), found=len(found))

