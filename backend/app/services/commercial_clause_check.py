"""A read-only second look at the exact saved quote, with native rule coverage."""

import re

from fastapi import HTTPException

from app.services import commercial_local_inference as local
from app.services import commercial_promises as promises

TOPICS = {
    "payment": r"付款|支付(?!行业|产业)|结算|价款|发票|回款|尾款|首款|定金|预付|\b(?:payments?(?![ \t-]+(?:industr(?:y|ies)|sector|ecosystem)\b)|payable|invoic\w*|paid|instalments?|installments?|wire[sd]? (?:the )?balance)\b",
    "acceptance": r"验收|终验|初验|复测|交验|签字测试报告|\b(?:acceptance|verification|signed test report|sign[- ]off)\b",
    "schedule": r"工期|交付期|里程碑|交付时间|交付日|履行期限|完工|上线|延期|\b(?:deadline|delivery (?:date|is due|deadline)|milestone[s]?|go[- ]live)\b",
    "scope": r"范围(?!编号)|不含|不包括|另行采购|排除|甲供|(?:客户|甲方|买方)(?:需|应|须)?(?:自行|自备|负责提供)|\b(?:excluded|exclusions?|scope|not included|supplied by (?:the )?(?:buyer|customer)|(?:buyer|customer) (?:shall )?provide[s]?)\b",
    "liability": r"违约|索赔|赔偿|罚金|罚款|免责|迟延[^。；\n]{0,18}扣(?:除|款|减)|\b(?:penalt\w+|(?:daily|late) fine|damages|indemn\w*|liability)\b",
    "service": r"响应时间|小时内响应|可用率|故障|服务等级|服务时限|恢复时间|(?:小时|分钟)内恢复|\b(?:sla|uptime|response time|(?:system |service )?availability(?! for (?:a |the )?(?:demo|meeting))|outage[s]?|response within|restoration within)\b",
}


def sentences(quote):
    # Preserve original positions for repeated passages and multi-byte characters.
    return [
        p.strip()
        for p in re.split(r"(?<=[。！？；!?;])|\r?\n|(?<=\.)\s+", quote)
        if p.strip()
    ]


def analyse(quote, mode):
    lines = sentences(quote)
    rules = {
        (i, key)
        for i, line in enumerate(lines, 1)
        for key, pattern in TOPICS.items()
        if re.search(pattern, line, re.IGNORECASE)
    }
    suggestions, metrics, reason = set(), {}, ""
    if mode == "local":
        if len(lines) > 24:
            reason = "budget"
        else:
            try:
                suggestions, metrics = local.classify(lines, TOPICS)
            except local.Unavailable as exc:
                reason = str(exc)
    return {
        "mode": "local" if metrics else "rules",
        "reason": reason,
        "metrics": metrics,
        "lines": len(lines),
        "matches": [
            {
                "line": i,
                "text": lines[i - 1],
                "topic": key,
                "rule": (i, key) in rules,
                "model": (i, key) in suggestions,
            }
            for i, key in sorted(rules | suggestions)
        ],
        "unmatched": [
            key for key in TOPICS if not any(k == key for _, k in rules | suggestions)
        ],
    }


def snapshot(db, actor, oid, cmd):
    board = promises.read(db, actor, oid)
    proposal = board["proposal"]
    if (
        not proposal
        or board["state"] == "stale"
        or board["revision"] != cmd.expected_revision
        or str(board["signal"]["revision_id"]) != str(cmd.signal_revision)
        or not any(
            s["id"] == proposal["span_id"] and proposal["quote"] in s["text"]
            for s in board["signal"]["spans"]
        )
    ):
        raise HTTPException(409, {"code": "clause_source_changed"})
    return proposal["quote"], proposal["span_id"], board["roles"]


def check(db, actor, oid, cmd):
    before = snapshot(db, actor, oid, cmd)
    if cmd.mode == "local":
        from app.services.commercial_v4_runner import migrated
        if migrated(db, actor, oid):
            raise HTTPException(409, {"code": "use_local_runner"})
    # This route performs reads only. Return the connection while the host works.
    db.rollback()
    result = analyse(before[0], cmd.mode)
    if snapshot(db, actor, oid, cmd) != before:
        raise HTTPException(409, {"code": "clause_source_changed"})
    return {
        **result,
        "revision": cmd.expected_revision,
        "signal_revision": str(cmd.signal_revision),
        "span_id": before[1],
        "review_required": True,
    }
