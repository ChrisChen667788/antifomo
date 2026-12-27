"""Conservative, explainable hints for individual tender lines. Never infer award or technical compliance."""

import re
from unicodedata import normalize

# Mask only the scoring consequence. In particular, do not remove a prohibition
# later in the same sentence, or an unrelated '不得' before a positive score.
_ZERO = re.compile(
    r"不得(?:此项|该项|本项)?分(?!包|项|发|配|割|拆|销|摊|离|类|散|期|享|开|组|段|解|别|支|流|布|转|给|数)|不予(?:计|得)?分|不计分|(?:计|得)\s*(?:0|零)\s*分"
)
_EXEMPT = re.compile(
    r"(?:并)?非必须|无[需须]|不必(?:须)?|免[于予](?:提供|提交)?|不要求|不[需须](?:要)?|可不(?:提供|提交)?|除外|除非|豁免|但(?=不|可)|\b(?:unless|except|exempt|not required|need not)\b",
    re.IGNORECASE,
)
_STRICT = re.compile(
    r"不得|不允许|严禁|禁止|必须|(?<!无)须|应当|应提供|一票否决|废标|(?:投标|响应)(?:文件)?(?:将|判定为|为)?无效|无效(?:投标|响应)|不予受理|\b(?:must|shall|mandatory|ineligible|required|disqualif\w*)\b",
    re.IGNORECASE,
)
_HARD = re.compile(r"(?<!非)资格|\bqualification\b", re.IGNORECASE)
_SCORE = re.compile(
    r"\b(?:scores?|points?|weighted|weighting|marks?)\b|分值|评分|得分|满分|权重|[0-9]+(?:[.][0-9]+)?\s*分(?!钟|米|贝|期|之|包|类)",
    re.IGNORECASE,
)
_LIMIT = re.compile(
    r"(?:普通|一般|非[★☆]号?)(?:技术)?(?:项|条款|指标|参数)?[^。；;]{0,24}?(?:负偏[离差]|不满足)[^。；;]{0,14}?(?P<op>不得超过|不超过|超过|大于等于|大于|多于|达到|不少于|>=|>|≥)\s*(?P<n>\d{1,4}|[一二三四五六七八九十])\s*(?:个|项|条|处)"
)
_PROOFS = (
    ("截图", r"(?:功能|页面|系统|运行)?截图|屏幕截[图屏]|\bscreenshots?\b"),
    (
        "第三方检测报告",
        r"第三方(?:机构)?(?:出具的?)?(?:检测|检验|测评|测试)?报告|third.party (?:test )?report",
    ),
    ("检测报告", r"(?:检测|检验|测评|测试)报告|\btest report\b"),
    ("原厂能力证明", r"原厂(?:商)?(?:出具的?)?(?:能力|技术|产品)?证明(?:材料)?"),
    ("承诺函", r"承诺(?:函|书)|letter of commitment"),
    ("授权书", r"(?:厂商|原厂)?授权(?:书|函)"),
    ("合同", r"合同(?:复印件|关键页|扫描件)"),
    ("验收证明", r"验收(?:证明|报告|单)"),
)
_MARKED = re.compile(r"★|☆|▲|#|演示|重要项|关键项|实质性|\*")


def interpret(text: str) -> dict:
    original = normalize("NFKC", text)
    zero = _ZERO.search(original)
    # Only exempt a qualifying phrase, not a whole sentence containing an exception.
    clean = _EXEMPT.sub(" ", _ZERO.sub(" ", original))
    exempt = bool(_EXEMPT.search(original))
    threshold = None
    match = _LIMIT.search(original)
    if match and not re.search(
        r"不(?:得)?(?:多于|大于)|未(?:达到|超过)", match.group()
    ):
        raw = match["n"]
        threshold = {
            "limit": int(raw)
            if raw.isdecimal()
            else "零一二三四五六七八九十".index(raw),
            "inclusive": match["op"] in {"达到", "不少于", "大于等于", ">=", "≥"},
        }
    strict = bool(_STRICT.search(clean) or threshold)
    hard = strict or bool(_HARD.search(clean))
    score = bool(zero or _SCORE.search(clean))
    found = []
    for name, pattern in _PROOFS:
        for m in re.finditer(pattern, original, re.IGNORECASE):
            # Do not treat the suffix of a third-party report as an extra generic report.
            if not any(a <= m.start() and b >= m.end() for a, b, _ in found):
                found.append((m.start(), m.end(), name))
                break
    found.sort()
    proofs = [p[2] for p in found]
    mode = "none"
    if len(found) >= 2:
        between = original[found[0][1] : found[-1][0]]
        either = re.search(
            r"或|任选|任一|二选一|其中一|\bor\b",
            between + original[found[-1][1] :][:12],
            re.IGNORECASE,
        )
        mode = (
            "any"
            if either
            and len(found) == 2
            and not re.search(r"同时|均须|缺一|二者齐备", original)
            else "all"
        )
    ordinary = bool(
        not threshold
        and not _MARKED.search(original)
        and re.search(r"(?<!非)(?:普通|一般)(?:技术)?(?:项|条款|指标|参数)", original)
    )
    cues = [
        m.group()
        for m in (
            _STRICT.search(clean),
            _HARD.search(clean),
            zero,
            _SCORE.search(clean),
            _EXEMPT.search(original),
            match,
        )
        if m
    ]
    return {
        "hard": hard,
        "scored": score,
        "exception": exempt,
        "proofs": proofs,
        "mode": mode,
        "ordinary": ordinary,
        "threshold": threshold,
        "locked": strict,
        "cues": list(dict.fromkeys(cues)),
        "requires_dual": bool(
            exempt or threshold or (hard and score) or mode != "none"
        ),
    }


def classify(info: dict) -> str:
    return "required" if info["hard"] else "scored" if info["scored"] else "unknown"


def dual(row: dict) -> bool:
    return bool(
        row.get("correction_reason")
        or row.get("interpretation", {}).get("requires_dual")
    )


def proof_complete(info: dict, refs: dict) -> bool:
    if info["mode"] == "none":
        return not refs
    values = [
        normalize("NFKC", re.sub(r"\s+", "", v)).casefold() for v in refs.values()
    ]
    return bool(
        values
        and all(values)
        and len(set(values)) == len(values)
        and refs.keys() <= set(info["proofs"])
        and (info["mode"] == "any" or len(refs) == len(info["proofs"]))
    )


def lot_limits(rows: list[dict]) -> list[dict]:
    # Only declared ordinary lines in the same active lot count. Never infer scope from absence of a star.
    count = sum(
        1
        for row in rows
        if row.get("interpretation", {}).get("ordinary")
        and row.get("response", {}).get("variance") is True
    )
    return [
        {
            "line": row["line"],
            **limit,
            "count": count,
            "exceeded": count >= limit["limit"]
            if limit["inclusive"]
            else count > limit["limit"],
        }
        for row in rows
        if (limit := row.get("interpretation", {}).get("threshold"))
    ]
