"""Content contracts shared by planning, native Office export and the web preview."""

from __future__ import annotations

import re

# Only whole labels in the authored order. The browser consumes these same
# contracts from the compiled scene snapshot. No scoring on notes or filenames.
PATTERNS = {
    "metric": r"^[<>≤≥≈~±+-]?[$¥￥€]?[0-9]{1,6}(?:,[0-9]{3})*(?:\.[0-9]{1,4})? *(?:%|％|‰|pp|x|倍|个|项|家|台|条|人|道|笔|台次|张|组|套|款|例|工时|页|次|件|份|单|万|元|万元|亿元|毫秒|秒|分钟|小时|天|ms|s|min|h|gb|mb|k|m|days?)?$",
    "input": r"^(?:数据接入|请求接入|输入|输入层|接入|接入层|采集|请求|input|ingest|intake|request)$",
    "process": r"^(?:模型推理|推理层|推理|路由|策略路由|任务调度|处理|处理层|inference|processing|routing|router|process)$",
    "output": r"^(?:输出层|结果输出|生成答复|输出|结果回传|响应|应答|output|response|reply)$",
    "problem": r"^(?:问题|现象|客户痛点|故障现象|症状|challenge|problem|symptom|issue)$",
    "cause": r"^(?:根因|原因|定位|排查|诊断|原因分析|原因定位|cause|root cause|diagnosis|investigation)$",
    "response": r"^(?:对策|处置|修复|改进|处理措施|解决方案|整改措施|应对|行动|action|remedy|response|resolution|fix|solution)$",
    "before": r"^(?:优化前|改造前|上线前|调整前|现状|before|as is|current state)$",
    "after": r"^(?:优化后|改造后|上线后|调整后|目标|after|to be|target state)$",
}
CONTRACTS = {
    "inference": ("layers", "input", "process", "output"),
    "diagnosis": ("evidence", "problem", "cause", "response"),
    "change": ("evidence", "before", "after"),
}
PAIR = r"^([^｜：:\n]{1,18})(：|: )(\S[^\n]*)$"


def matched(layout, pairs):
    if not 2 <= len(pairs) <= 4:
        return None
    heads = [a.strip().lower() for a, b, sep in pairs]
    if not all(heads) or len(set(heads)) != len(heads):
        return None
    for name, (base, *roles) in CONTRACTS.items():
        if (
            (layout is None or base == layout)
            and len(roles) == len(heads)
            and all(
                re.fullmatch(PATTERNS[k], h) for k, h in zip(roles, heads, strict=True)
            )
        ):
            return name
    if layout in (None, "evidence") and all(
        len(a.strip()) <= 13
        and len(b.strip()) <= 14
        and re.fullmatch(PATTERNS["metric"], b.strip().lower())
        for a, b, sep in pairs
    ):
        return "indicators"
    return None


def detect(rows, layout=None):
    pairs = []
    for line in rows:
        head, split, copy = line.partition("｜")
        if not split:
            if not (m := re.fullmatch(PAIR, line)):
                return None
            head, split, copy = m.groups()
        if (
            not copy.strip()
            or head.strip() != head
            or copy.strip() != copy
            or "\n" in line
            or len(head) > 18
        ):
            return None
        pairs.append((head, copy, split))
    kind = matched(layout, pairs)
    return (kind, pairs) if kind else None


def ambiguous_metrics(lines):
    # Never silently turn the outside two numbers into framing prose.
    if len(lines) < 4:
        return False
    for line in lines:
        text = re.split(r"｜|：|: ", line, maxsplit=1)
        if len(text) != 2 or not re.fullmatch(
            PATTERNS["metric"], text[1].strip().lower()
        ):
            return False
    return not detect(lines, "evidence")


def structure(lines):
    clean = [s.strip() for s in lines if s.strip()]
    if not 2 <= len(clean) <= 6:
        return None
    if ambiguous_metrics(clean):
        return None
    if len(clean) == 4 and detect(clean):
        return "evidence"
    rows = clean[1:-1] if len(clean) >= 4 else clean
    if found := detect(rows):
        return "layers" if found[0] == "inference" else "evidence"
    if len(rows) != 3 or not all("｜" in row for row in rows):
        return None
    from .commercial_slides_scene import fields

    for layout in ("layers", "journey"):
        _, key = fields(
            {"layout": layout, "body": clean, "title": "", "source": ""}, 1, 1
        )
        if key and key[0] in ("retrieval", "retrievalUp", "peers", "gate"):
            return layout
    return None
