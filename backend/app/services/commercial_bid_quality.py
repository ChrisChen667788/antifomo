"""Explain numeric mismatches without inferring legal compliance or editing customer text."""
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
import re
import unicodedata

from fastapi import HTTPException

from app.services.commercial_runtime import digest

# Distinguish elapsed time from work days, and percentages from counts.
UNITS = {
    "毫秒": ("elapsed", 1), "ms": ("elapsed", 1), "秒": ("elapsed", 1000), "s": ("elapsed", 1000),
    "分钟": ("elapsed", 60000), "小时": ("elapsed", 3600000), "天": ("elapsed", 86400000),
    "工作日": ("work", 1), "年": ("years", 1), "%": ("percent", 1), "人": ("people", 1),
    "次/秒": ("throughput", 1), "qps": ("throughput", 1), "路": ("channels", 1),
}
METRIC = re.compile(r"p99|p95|响应时间|响应时延|响应|延时|时延|可用性|可用率|准确率|并发|吞吐量|吞吐|交付|修复|恢复|质保|留存|保存")
ALIASES = {"响应时间": "响应", "响应时延": "响应", "时延": "延时", "吞吐量": "吞吐", "可用性": "可用率"}
MEASURE = re.compile(
    r"(?P<op>不得超过|不超过|至多|最高|不高于|至少|不低于|不少于|最多|<=|>=|≤|≥|<|>|低于|小于|大于|高于)?"
    r"(?<![\d.±+-])(?P<value>\d{1,9}(?:\.\d{1,6})?)(?P<unit>次/秒|工作日|毫秒|分钟|小时|qps|ms|秒|天|年|%|人|路|s(?![a-z]))"
)


def measures(text):
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).lower())
    for phrase in re.split(r"[,。;!?、]", text):
        for m in MEASURE.finditer(phrase):
            before = phrase[max(0, m.start()-18):m.start()]
            names = METRIC.findall(before)
            if not names or re.search(r"(?:至|到|~|约|[-—])$", before):
                continue
            name = next((k for k in reversed(names) if k in {"p95", "p99"}), names[-1])
            unit, op = m["unit"], m["op"]
            family, scale = UNITS[unit]
            direction = "upper" if op in {"不得超过","不超过","至多","最高","不高于","最多","<=","≤","<","低于","小于"} else (
                "lower" if op else "unknown"
            )
            yield (ALIASES.get(name, name), family), {
                "amount": Decimal(m["value"]) * scale, "raw": m[0], "direction": direction,
                "strict": op in {"<",">","低于","小于","高于","大于"},
            }


def difference(rule, offered):
    if rule["direction"] == "unknown":
        return "边界未明" if rule["amount"] != offered["amount"] else None
    if offered["direction"] not in {"unknown", rule["direction"]}:
        return "约束方向不一致"
    delta = offered["amount"] - rule["amount"]
    if rule["direction"] == "lower":
        delta = -delta
    if delta > 0 or (not delta and rule["strict"] and not offered["strict"]):
        return "可能未达标"
    if delta < 0 or (not rule["strict"] and offered["strict"]):
        return "核实额外承诺"
    return None


def audit(book):
    criteria = {c["id"]: c for c in book["criteria"]}
    conflicts = defaultdict(list)
    findings = []
    for s in book["sections"]:
        offered = list(measures(s["wording"]))
        for cid in s["criteria"]:
            c = criteria.get(cid)
            if not c or not c["ready"]:
                continue
            for key, rule in measures(c["pin"]["quote"]):
                matches = [v for k, v in offered if k == key]
                warning = ("缺少同口径数值" if not matches else "存在多个候选值" if len(matches) > 1 else
                           difference(rule, matches[0]))
                if warning:
                    findings.append({"section": s["id"], "criterion": cid, "metric": key[0],
                                     "rule": rule["raw"], "actual": [v["raw"] for v in matches], "reason": warning})
            for key, value in offered:
                conflicts[(cid, key)].append((s["id"], value))
    disagreements = []
    for (cid, key), entries in conflicts.items():
        if len({sid for sid, _ in entries}) < 2:
            continue
        if len({(value["amount"], value["direction"], value["strict"]) for _, value in entries}) > 1:
            disagreements.append({"criterion": cid, "metric": key[0],
                                  "items": [{"section": sid, "actual": value["raw"]} for sid, value in entries]})
    return {"findings": findings, "disagreements": disagreements}


def stamp(section, criteria, bid_revision):
    return digest([section["id"], section["heading"], section["wording"], section["author"], bid_revision,
                   [(cid, criteria[cid]["edition"]) for cid in section["criteria"]]])


def status(section, criteria, bid_revision):
    latest = section.get("redlines", [])[-1:]
    if not latest:
        return None
    entry = latest[0]
    if entry["stamp"] != stamp(section, criteria, bid_revision):
        return "stale"
    return entry.get("decision", "pending")


def redact(ctx, data, checks, cmd, who):
    if data.get("active"):
        raise HTTPException(409, "请先处理当前签发回执。")
    section = next((s for s in data["sections"] if s["id"] == str(cmd.target)), None)
    if not section or not all(checks.get(cid, {}).get("ready") for cid in section["criteria"]):
        raise HTTPException(409, "段落或其引用已变化，请刷新依据。")
    events = section.setdefault("redlines", [])
    state = status(section, checks, ctx.bid_revision)
    now = datetime.now(UTC).isoformat()
    if cmd.action == "revise_section":
        if state == "pending" and who != section["author"]:
            raise HTTPException(409, "已有待审修改，请先由另一人处理。")
        before = section["wording"]
        if before.strip() == cmd.wording.strip() and state != "stale":
            raise HTTPException(422, "请填写有实质变化的正文。")
        section.update(wording=cmd.wording.strip(), author=who,
                       versions={cid: checks[cid]["edition"] for cid in section["criteria"]})
        # Do not duplicate old prose into the current object. Old snapshots remain revision-bound.
        events.append({"stamp": stamp(section, checks, ctx.bid_revision), "reason": cmd.reason.strip(),
                       "by": who, "at": now, "previous": digest(before)})
    else:
        if state != "pending":
            raise HTTPException(409, "先提交当前段落的修订说明。")
        if who == section["author"] or who == events[-1]["by"]:
            raise HTTPException(403, "须由其他编辑复核。")
        events[-1].update(decision=cmd.decision, review_reason=cmd.reason.strip(), reviewer=who, reviewed_at=now)
