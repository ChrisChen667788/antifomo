"""Local question selection, dependency analysis and reservation overlap checks."""

import re
import unicodedata
from datetime import datetime

TOPICS = {
    "pain": (
        "业务影响",
        r"成本|人工|效率|问题|风险|耗时|痛点|积压",
        "现在哪一步最耗时？如果不改，哪个业务结果会受到影响？",
    ),
    "metric": (
        "成功指标",
        r"验收|达标|准确率|指标|毫秒|并发|[%％]|时延",
        "当前基线是多少？谁用哪一批样本判定达标？",
    ),
    "process": (
        "决策流程",
        r"评审|采购|决策|预算|审批|招标",
        "需求、选型和预算分别由谁批准？哪次评审会决定去留？",
    ),
    "timing": (
        "关键窗口",
        r"上线|到期|截止|排期|计划|月\d+日|季度",
        "最迟哪天要看到结果？错过窗口会影响哪项工作？",
    ),
    "constraint": (
        "实施边界",
        r"本地|断网|离线|安全|隐私|合规|权限|脱敏",
        "哪些数据能用于复测？部署边界和例外由谁批准？",
    ),
}
OPTIONS = {
    "incumbent": "维持现状每月的实际损失有多大？什么条件下继续沿用反而更合适？",
    "build": "内部团队愿意承担哪部分维护？请把实施与运维放到同一周期测算。",
    "vendor": "能否让各方使用相同样本、版本边界和指标复测？哪些证据会推翻现有判断？",
}


def questions(signal, facts):
    lines = [
        (s["id"], part.strip())
        for s in signal["spans"]
        for part in re.split("[。；\\n]", s["text"])
        if part.strip()
    ]
    result = []
    for key, (label, pattern, ask) in TOPICS.items():
        hits = [
            (len(set(re.findall(pattern, text))), -i, span, text)
            for i, (span, text) in enumerate(lines)
            if re.search(pattern, text)
        ]
        selected = max(hits) if hits else None
        result.append(
            dict(
                topic=key,
                label=label,
                ask=ask,
                fact=facts.get(key),
                quote=selected[3][:240] if selected else "",
                span=selected[2] if selected else None,
            )
        )
    return sorted(result, key=lambda row: (bool(row["fact"]), not row["quote"]))


def norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def coverage(links, roles):
    """Direct routes originate at the team. Count the roles lost when one contact disappears."""
    names = {norm(row["alias"]): row["alias"] for row in links}

    edges = {}
    for row in links:
        edges.setdefault(norm(row["via"] or ""), set()).add(norm(row["alias"]))

    def reachable(without=None):
        seen, pending = set(), [""]
        while pending:
            for name in edges.get(pending.pop(), ()):
                if name != without and name not in seen:
                    seen.add(name)
                    pending.append(name)
        return seen

    available = reachable()
    alternatives = {name: reachable(name) for name in available}
    mapped = {
        key: {norm(r["alias"]) for r in links if r["role"] == key} for key in roles
    }
    summaries = []
    for key, aliases in mapped.items():
        reached = aliases & available
        lost = [
            names[n]
            for n in sorted(available)
            if reached and not reached & alternatives[n]
        ]
        summaries.append(
            dict(
                role=key,
                label=roles[key],
                reached=sorted(names[n] for n in reached),
                lost=lost,
            )
        )
    ordered = sorted(
        summaries, key=lambda r: 0 if not r["reached"] else 1 if r["lost"] else 2
    )
    priority = next((r for r in ordered if not r["reached"] or r["lost"]), None)
    if not priority:
        next_step = "各角色都有替代联系路径，请核实是否仍在本次决策范围内。"
    elif not priority["reached"]:
        next_step = f"下一次请引荐{priority['label']}岗位，核实其参与范围。"
    else:
        next_step = (
            f"若无法通过{priority['lost'][0]}联系，谁还能引荐{priority['label']}岗位？"
        )
    return {"roles": summaries, "contacts": len(available), "next": next_step}


def overlaps(existing, incoming):
    return (
        existing.get("state") == "accept"
        and existing["assignee"] == incoming["assignee"]
        and datetime.fromisoformat(existing["end"])
        > datetime.fromisoformat(incoming["start"])
        and datetime.fromisoformat(existing["start"])
        < datetime.fromisoformat(incoming["end"])
    )
