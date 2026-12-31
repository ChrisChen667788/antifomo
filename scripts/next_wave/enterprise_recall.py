"""Bounded Chinese/English search over already authorized, reviewed extracts."""

import math
import re
import unicodedata
from collections import Counter

from forecast_io import ensure
from guarded import digest

ROLES = ("通用", "销售", "售前", "交付", "服务")
ALIASES = (
    ("交接", "交付接手", "移交", "交棒", "handover", "handoff"),
    ("验收", "验货", "验一下", "验签", "acceptance"),
    ("拒收", "不收", "打回来", "退回", "reject"),
    ("补件", "补材料", "缺文件", "缺材料", "补齐", "missing documents"),
    ("服务复验", "复验", "再测", "再试", "复测", "retest"),
    ("首响", "首次响应", "first response"),
    ("客户确认", "客户点头", "甲方确认", "客户认可", "customer sign-off"),
    (
        "关单",
        "结单",
        "关工单",
        "关闭工单",
        "close ticket",
        "close the ticket",
        "closing the ticket",
    ),
    ("付款", "回款", "尾款", "打款", "payment"),
    ("投标", "应标", "标书", "tender", "proposal"),
    ("授权", "资质", "许可", "证明", "authorization"),
    ("截止", "最晚", "来得及", "延期时间", "deadline"),
    ("决策人", "拍板", "决策链", "decision maker"),
    ("升级", "找谁处理", "上报", "escalate"),
    ("报价", "单价", "多少钱", "折扣", "price"),
)
CJK = re.compile(r"[\u3400-\u9fff]+|[a-z0-9]+")
STOP = {
    "是否",
    "一个",
    "需要",
    "怎么",
    "什么",
    "可以",
    "我们",
    "如何",
    "这个",
    "哪些",
    "the",
    "when",
    "how",
    "does",
    "what",
    "should",
    "and",
    "can",
    "for",
}


def norm(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def terms(text):
    tokens = []
    for unit in CJK.findall(norm(text)):
        if unit.isascii() or len(unit) < 2:
            tokens.append(unit)
        else:
            tokens.extend(unit[i : i + 2] for i in range(len(unit) - 1))
    return Counter(t for t in tokens if t not in STOP)


def concepts(text):
    return {
        group[0]
        for group in ALIASES
        if any(
            re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text)
            if term.isascii()
            else term in text
            for term in group
        )
    }


def task_concepts(text):
    """Give the requested action priority over a completed or prerequisite step."""
    # Use only the last explicit time boundary. A bare comma may be a list.
    clauses = re.split(
        r"(?:之前|之后|以后|已齐|已交|(?:单|交|验|复|完|响|付|标|价|过)[前后]|"
        r"\b(?:before|after)\b[^,，]{1,70}[,，])",
        text,
    )
    tail = clauses[-1].strip(" ,，")
    focused = concepts(tail) if len(clauses) > 1 else set()
    # 检查/检验 alone can describe unrelated inspections. Require repair context.
    if re.search(r"修(?:复|好|完)", text) and re.search(r"检验|检查|核验", tail):
        focused.add("服务复验")
    return focused


def parse_query(raw):
    ensure(type(raw) is str and 0 < len(raw.strip()) <= 180)
    text = norm(raw).replace("“", '"').replace("”", '"')
    ensure(text.count('"') % 2 == 0)
    positive = []
    mandatory = []
    banned = []
    for neg, quoted, word in re.findall(r'(-?)"([^"]+)"|(-?[^"\s]+)', text):
        if neg or word.startswith("-"):
            banned.append(quoted or word[1:])
        else:
            if quoted:
                mandatory.append(quoted)
            positive.append(quoted or word)
    ensure(all(x.strip() for x in banned + positive) and '""' not in text)
    query = " ".join(positive)
    ensure(terms(query) or mandatory)
    return query, mandatory, banned


def opposed(a, b):
    if {a["stance"], b["stance"]} != {"允许", "禁止"} or norm(a["topic"]) != norm(
        b["topic"]
    ):
        return False
    return all(
        "通用" in {norm(a[k]), norm(b[k])} or norm(a[k]) == norm(b[k])
        for k in ("role", "sector")
    )


def select(cards, role, sector):
    ensure(role in ROLES and type(sector) is str and len(sector) <= 40)
    return [
        c
        for c in cards
        if (role == "通用" or c["role"] in {role, "通用"})
        and (not sector.strip() or norm(c["sector"]) in {"通用", norm(sector)})
    ]


def search(cards, query, role="通用", sector="", limit=5, *, literal=False):
    ensure(type(limit) is int and 1 <= limit <= 12)
    requested, must, exclude = parse_query(query)
    docs = select(cards, role, sector)
    corpus = []
    for c in docs:
        text = norm(" ".join(c[k] for k in ("title", "topic", "quote", "advice")))
        if all(x in text for x in must) and not any(x in text for x in exclude):
            corpus.append((c, text, terms(text)))
    if not corpus:
        return []
    df = Counter(t for _, _, bag in corpus for t in bag)
    count = len(corpus)
    length = max(1, sum(sum(bag.values()) for _, _, bag in corpus) / count)
    words = terms(requested)
    focus = task_concepts(requested) if not literal else set()
    concepts_q = concepts(requested) | focus
    out = []
    for c, text, bag in corpus:
        phrase = requested in text
        hit = sorted(words.keys() & bag.keys())
        related = sorted(concepts_q & concepts(text))
        if literal and not phrase:
            continue
        if not phrase and not related and not hit and not must:
            continue
        # One common bigram in a long sentence is insufficient for an answer.
        if (
            not phrase
            and not related
            and not must
            and len(hit) / max(len(words), 1) < 0.20
        ):
            continue
        bm = sum(
            math.log(1 + (count - df[t] + 0.5) / (df[t] + 0.5))
            * bag[t]
            * 2.2
            / (bag[t] + 1.2 * (0.25 + 0.75 * sum(bag.values()) / length))
            for t in hit
        )
        # Reweight matched concepts only. Never expand the authorized corpus.
        bonus = 4 if focus.intersection(related) else 0
        score = round(8 * phrase + 3 * len(related) + bonus + bm, 4)
        out.append(
            {
                **c,
                "score": score,
                "reason": {
                    "literal": phrase,
                    "terms": hit[:10],
                    "topics": related,
                    "lexical": round(bm, 4),
                },
                "conflict": any(opposed(c, peer) for peer in cards),
            }
        )
    return sorted(out, key=lambda r: (-r["score"], r["key"]))[:limit]


def evidence(cards, byte_limit, reserved, max_items=5):
    """Pack whole JSON records, including array syntax and UTF-8 escaping."""
    import json

    ensure(
        type(byte_limit) is int
        and 512 <= byte_limit <= 65536
        and type(reserved) is int
        and 128 <= reserved <= byte_limit - 2
    )
    ensure(type(max_items) is int and 1 <= max_items <= 10)
    kept = []
    skipped = []

    def byte_size(xs):
        return len(json.dumps(xs, ensure_ascii=False, separators=(",", ":")).encode())

    for c in cards:
        unit = {k: c[k] for k in ("key", "stamp", "quote", "advice")}
        if c.get("conflict"):
            why = "conflict"
        elif len(kept) >= max_items:
            why = "limit"
        elif byte_size([*kept, unit]) + reserved > byte_limit:
            why = "budget"
        else:
            kept.append(unit)
            continue
        skipped.append({"key": unit["key"], "reason": why})
    return {
        "citations": kept,
        "omitted": skipped,
        "bytes": byte_size(kept),
        "reserved": reserved,
        "available": bool(kept),
        "stamp": digest(kept),
    }


# A public regression set. Never used to infer the quality of a customer's library.
FIXTURES = (
    ("销售", "决策人", "补齐决策人职责和引荐记录。"),
    ("售前", "投标授权", "投标授权书到期须先补件。"),
    ("交付", "交接", "交接之前核对清单，缺材料则退回。"),
    ("服务", "客户确认", "服务复验通过后必须客户确认才可关单。"),
    ("交付", "验收", "验收须核验成果并保留签字记录。"),
    ("销售", "付款", "付款前核对合同约定的回款条件。"),
)
QUESTIONS = (
    ("决策人", "销售", 0),
    ("谁能拍板", "销售", 0),
    ("标书许可", "售前", 1),
    ("投标授权", "售前", 1),
    ("移交打回来", "交付", 2),
    ("handoff", "交付", 2),
    ("关工单要甲方确认吗", "服务", 3),
    ("服务复验", "服务", 3),
    ("acceptance", "交付", 4),
    ("验收", "交付", 4),
    ("尾款", "销售", 5),
    ("payment", "销售", 5),
    ("酒店预订", "通用", None),
    ("报销差旅", "服务", None),
    ("投标授权", "服务", None),
    ("机房温度", "交付", None),
)


def diagnostic():
    docs = [
        {
            "role": r,
            "sector": "通用",
            "title": t,
            "topic": t,
            "quote": q,
            "stance": "提示",
            "advice": "",
            "key": str(i),
        }
        for i, (r, t, q) in enumerate(FIXTURES)
    ]
    rows = []
    for q, role, expected in QUESTIONS:
        row = {"question": q, "role": role, "expected": expected}
        for name in ("literal", "combined"):
            hits = search(docs, q, role, literal=name == "literal")
            row[name] = int(hits[0]["key"]) if hits else None
        rows.append(row)

    def stats(k):
        return {
            "hits": sum(
                r[k] == r["expected"] and r["expected"] is not None for r in rows
            ),
            "incorrect": sum(r[k] != r["expected"] and r[k] is not None for r in rows),
            "abstained": sum(r[k] is None for r in rows),
        }

    return {
        "rows": rows,
        "positives": sum(r["expected"] is not None for r in rows),
        "literal": stats("literal"),
        "combined": stats("combined"),
        "corpus": digest([FIXTURES, QUESTIONS]),
        "synthetic": True,
    }
