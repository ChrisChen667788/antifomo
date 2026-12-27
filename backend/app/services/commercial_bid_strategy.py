"""Bounded, read-only effort planning. No predictions of award, eligibility or actual score."""
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
import re
import unicodedata

from fastapi import HTTPException
from app.services import commercial_r12_bid as books
from app.services.commercial_bid_quality import audit
from app.services.commercial_list_scope import project_list

POINTS = re.compile(r"(?:本项(?:满分|分值|最高)?|满分|分值|最高得分|本条满分)[:为共计]*(\d{1,3}(?:\.\d{1,2})?)分(?!钟)")
HOLD = {"ambiguous", "lot_inactive", "clock", "unmapped_amendment", "closed", "uncovered", "empty"}


def point_value(raw):
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", raw))
    if re.search(r"扣|每[项次份个家]|不得分|额外|最高可加|累计", text):
        return None
    values = POINTS.findall(text)
    if len(values) != 1 or len(re.findall(r"\d分(?!钟)", text)) != 1:
        return None
    points = Decimal(values[0])
    return int(points * 100) if 0 < points <= 100 else None


def tasks(book, rows):
    actual = {r["id"]: r for r in rows}
    pending = {b["target"] for b in book["blockers"] if b["code"] == "question"}
    questions = {q["target"] for q in book["questions"] if q["id"] in pending}
    unfinished = {b["target"] for b in book["blockers"] if b["code"] == "undrafted"}
    stale = {b["target"] for b in book["blockers"] if b["code"] == "section_stale"}
    pending_review = {b["target"] for b in book["blockers"] if b["code"] == "section_review"}
    section_for = {cid: s["id"] for s in book["sections"] if s["id"] in pending_review for cid in s["criteria"]}
    unfinished.update(section_for)
    unfinished.update(cid for s in book["sections"] if s["id"] in stale for cid in s["criteria"])
    counts = Counter(re.sub(r"\s+", "", r["quote"]) for r in rows if r["category"] == "scoring")
    result = []
    for row in book["rows"]:
        raw = actual[row["id"]]
        criteria = [c for c in book["criteria"] if c["row_id"] == row["id"]]
        live = [c for c in criteria if c["status"] != "retired"]
        if criteria and not live:
            continue
        hard = raw["category"] == "hard_gate" or any(c["obligation"] == "required" for c in live)
        changed = any(c["status"] == "changed" for c in live)
        inquiry = any(c["id"] in questions for c in live)
        gaps = [c for c in live if not c["ready"] or c["id"] in questions | unfinished]
        optional = all(c["status"] == "deviation" and c["obligation"] == "optional" for c in gaps)
        resolved = bool(live) and not gaps
        blockers = not resolved and (hard or not live or changed or inquiry or raw["category"] == "document" or any(c["ready"] for c in gaps))
        quote = raw["quote"]
        value = None
        if (raw["category"] == "scoring" and live and not changed
                and counts[re.sub(r"\s+", "", quote)] == 1):
            value = point_value(quote)
        first = (gaps or live or [None])[0]
        revision_target = first and first["ready"] and section_for.get(first["id"])
        stage = (
            "拆分要求" if not live else "重定原句" if changed else "等正式答复" if inquiry else
            "正文已覆盖" if resolved else "已审偏差" if optional else
            "复核修订" if revision_target else "编入正文" if first["ready"] else "独立复核" if first["status"] == "submitted" else "补充证明"
        )
        result.append({
            "id": row["id"], "label": row["label"], "quote": quote, "kind": raw["category"],
            "section": revision_target or None, "target": first and first["id"], "hard": hard, "stage": stage, "blocking": blockers,
            "ready": resolved, "points": value, "waiting": inquiry or changed or not live,
            "estimate": 0 if resolved else min(480, max(1, len(gaps)) * (15 if stage in {"独立复核", "编入正文", "复核修订"} else 45)),
        })
    return result


def choose(rows, capacity):
    """0/1 knapsack. Maximize supported points, break ties by lower effort then input order."""
    best = {0: (0, ())}
    for row in rows:
        if row["waiting"] or not row["points"] or row["ready"] or row["blocking"]:
            continue
        for spent, (score, ids) in sorted(best.items(), reverse=True):
            cost = spent + row["estimate"]
            proposed = score + row["points"]
            if cost <= capacity and proposed > best.get(cost, (-1, ()))[0]:
                best[cost] = (proposed, ids + (row["id"],))
    minutes = max(best, key=lambda m: (best[m][0], -m))
    score, ids = best[minutes]
    return list(ids), minutes, score


def scenario(book, rows, now, *, budget=240, reserve=30, effort=None):
    work = tasks(book, rows)
    edits = {str(item.row_id): item.minutes for item in (effort or [])}
    if len(edits) != len(effort or []) or set(edits) - {w["id"] for w in work if not w["ready"]}:
        raise HTTPException(409, "工时项目重复、已处理或不在本包，请刷新。")
    for w in work:
        w["estimate"] = edits.get(w["id"], w["estimate"])
    holds = [item["label"] for item in book["blockers"] if item["code"] in HOLD]
    if book["impact"]["manual"] or book["impact"]["terminated"]:
        holds.append("标包需重新核对")
    left = max(0, int((book["clock"] - now).total_seconds() // 60)) if book["clock"] else 0
    if not left and not holds:
        holds.append("截标时点不可用")
    capacity = max(0, min(budget, left - reserve)) if not holds else 0
    required = [w for w in work if w["blocking"]]
    effort_min = sum(w["estimate"] for w in required)
    mandatory = sum(w["points"] or 0 for w in required)
    covered = sum(w["points"] or 0 for w in work if w["ready"])
    ceiling = sum(w["points"] or 0 for w in work)
    waiting = any(w["waiting"] for w in required)
    eligible = not holds and not waiting and capacity >= effort_min and capacity > 0
    picks, extra, gain = choose(work, capacity - effort_min) if eligible else ([], 0, 0)
    verdict = (
        "先核对标包" if holds else "等待外部依据" if waiting else
        "预留时间不足" if not capacity else "需要协调人力" if effort_min > capacity else
        "先处理必备项" if any(w["hard"] for w in required) else "按计划补齐" if required or any(not w["ready"] for w in work) else
        "转签发检查"
    )
    return dict(tasks=work, holds=holds, verdict=verdict, left=left, budget=budget, reserve=reserve,
                capacity=capacity, required=effort_min,
                deficit=max(0, effort_min - capacity), picks=picks, extra=extra, covered=covered,
                ceiling=ceiling, projected=covered + mandatory + gain if eligible else None)


def read(db, actor, oid, bid_id, cmd=None):
    # Keep all source, membership and version checks live through the end of this read.
    with project_list(db, actor, oid) as scope:
        ctx = books.load_sources(db, actor, scope.opp, bid_id)
        revision, data = books.stored(db, actor, scope.opp, bid_id, window=scope)
        if cmd and (revision != cmd.expected_revision or ctx.bid_revision != cmd.bid_revision):
            raise HTTPException(409, "编审或标包改版，请刷新后再试算。")
        view = books.present(ctx, revision, data)
        kwargs = dict(budget=cmd.budget, reserve=cmd.reserve, effort=cmd.effort) if cmd else {}
        return {
            "revision": revision, "bid_revision": ctx.bid_revision, "bid_id": str(bid_id),
            "sha256": view["sha256"], "package_key": view["package_key"],
            "plan": scenario(view, ctx.bid["rows"], datetime.now(UTC), **kwargs),
            "audit": audit(view),
        }
