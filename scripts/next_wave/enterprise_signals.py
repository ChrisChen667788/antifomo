"""Explain an internal call with fixed prompts. No customer text or numbers go to a model."""

import re
import unicodedata
from datetime import timedelta

import enterprise_order as ordering
from enterprise_library import clean
from forecast_io import day, ensure, instant
from guarded import digest

# Local, controlled vocabulary. The model is only ever offered generic checklist items.
TOPICS = {
    "timing": (
        "成交是否会滑期",
        r"滑期|延[期误]|推迟|成交日|赶得上|来得及|\b(?:slip(?:ping|ped|page)?|delay(?:ed)?|close date|late)\b",
        "向采购人核对新的成交日期和仍未完成的审批。",
    ),
    "proof": (
        "依据是否会失效",
        r"过期|失效|原文|凭据|有效期|依据|\b(?:expir\w*|validity|proof|evidence)\b",
        "按页码复核原文和有效期，到期前取得新依据。",
    ),
    "pilot": (
        "技术验收缺什么",
        r"验证|售前|技术|测试|\b(?:poc|pilot|technical|validation)\b",
        "请售前提供已复核的验证结论、失败样本与适用限制。",
    ),
    "buyer": (
        "采购决策谁确认",
        r"客户|采购|决策|买方|拍板|\b(?:buyer|procurement|decision|stakeholder)\b",
        "请销售确认采购决策人和双方认可的行动计划。",
    ),
    "variance": (
        "金额偏差如何复查",
        r"金额|偏差|收入|高估|低估|\b(?:amount|variance|miss|overestimate)\b",
        "按原预测期末对照实际赢单金额，晚签项目另列。",
    ),
    "confidence": (
        "置信程度是否有依据",
        r"概率|把握|靠谱|信心|\b(?:probability|confidence|odds)\b",
        "高概率尚未达到承诺门槛，请核实乐观假设。",
    ),
}
GENERAL = re.compile(r"下次该问什么|有什么风险|风险有哪些|\b(?:risks?|what to ask)\b")


def cards(row, trend, now, result=None):
    items = []

    def add(key, reason):
        items.append({"key": key, "quote": TOPICS[key][2], "reason": reason})

    if result is not None:
        if result["late_win"]:
            add("timing", "赢单日已晚于原预测期末")
        if result["variance"]:
            add("variance", "已核实结果与加权额不同")
    else:
        if day(row["close"]) < now.date():
            add("timing", "预计成交日已过")
        elif trend["slips"]:
            add("timing", "相邻核准版本出现滑期")
        if instant(row["expires"]) <= now + timedelta(days=7):
            add("proof", "依据将在七天内到期")
        if "mutual" not in row["pins"]:
            add("buyer", "本次预测未绑定客户计划")
        if "pilot" not in row["pins"]:
            add("pilot", "本次预测未绑定验证结论")
        if row["probability"] >= 8000 and row["tier"] != "承诺":
            add("confidence", "概率达到八成但尚未进入承诺")
    return {"items": items, "stamp": digest([row, items])}


def topics(question):
    text = unicodedata.normalize("NFKC", clean(question, 100)).casefold()
    if re.search(
        r"利润|成本|单价|技术参数|配置规格|服务器|发票|回款|\b(costs?|margins?|prices?|specs?|invoices?|payment|hardware)\b",
        text,
    ):
        return [], False
    return [
        k for k, (_, pattern, _) in TOPICS.items() if re.search(pattern, text)
    ], bool(GENERAL.search(text))


def pack_pair(cards, keys, focus, budget):
    ensure(
        type(keys) is list and 2 <= len(keys) <= 6 and all(type(x) is str for x in keys)
    )
    allowed = {r["key"] for r in cards["items"]}
    ensure(len(keys) == len(set(keys)) and set(keys) <= allowed and focus in keys)
    ensure(type(budget) is int and 512 <= budget <= 3000)
    quotes = [
        {"key": r["key"], "quote": TOPICS[r["key"]][2]}
        for r in cards["items"]
        if r["key"] in keys
    ]

    def pack(items):
        # Generate fresh opaque identifiers, not document ids, deal amounts or live digests.
        hints = [{**r, "stamp": digest(r)} for r in items]
        return ordering.selected(
            {"citations": hints}, TOPICS[focus][0], keys, budget, 128
        )

    return pack(quotes), pack(quotes[::-1])


def compare(pair, probe, circuit=None):
    disagreement = False

    def both(safe):
        nonlocal disagreement
        reverse = pair[1]
        responses = []
        for candidate in [safe, reverse]:
            from copy import deepcopy

            reply = probe(deepcopy(candidate))
            ensure(type(reply) is dict and set(reply) == {"stamp", "selection"})
            selection = reply["selection"]
            ensure(reply["stamp"] == candidate["stamp"] and type(selection) is list)
            ensure(
                sorted(selection) == sorted(r["key"] for r in candidate["citations"])
            )
            responses.append(reply)
        if responses[0]["selection"][0] != responses[1]["selection"][0]:
            disagreement = True
        return responses[0]

    verdict = ordering.order(pair[0], both if probe else None, circuit=circuit)
    # A disagreement is a valid comparison, not a transport failure. Do not
    # trip the shared availability circuit or suppress the next independent question.
    if verdict["route"] == "review" and disagreement:
        return {
            "route": "rules",
            "reason": "position_sensitive",
            "approved": False,
            "items": pair[0]["citations"],
        }
    return verdict


def query(cards, cmd, probe=None, *, circuit=None):
    ensure(cmd["stamp"] == cards["stamp"])
    focus, general = topics(cmd["question"])
    matches = [
        item
        for item in cards["items"]
        if item["key"] in focus or (not focus and general)
    ]
    result = {
        "route": "rules",
        "items": matches,
        "approved": False,
        "reason": "matched" if matches else "no_evidence",
    }
    if cmd["action"] == "question":
        return result
    ensure(len(focus) == 1 and matches)
    pair = pack_pair(cards, cmd["keys"], focus[0], cmd["budget"])
    verdict = compare(pair, probe, circuit)
    result.update(
        route=verdict["route"],
        reason=verdict.get("reason", "consistent"),
        max_bytes=max(p["bytes"] for p in pair),
    )
    # A stable but irrelevant selection is still not an answer.
    if verdict["route"] == "review" and verdict["items"][0]["key"] != focus[0]:
        result.update(route="rules", reason="irrelevant")
    return result
