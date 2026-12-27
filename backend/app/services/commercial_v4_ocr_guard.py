"""Read-only OCR risk assessment and proof tied to one source and proposal."""

import math
import re
from datetime import date
from unicodedata import normalize

from app.services.commercial_runtime import digest

FACTS = re.compile(
    r"\d{4}(?:[-/]\d{1,2}[-/]\d{1,2}|年\d{1,2}月\d{1,2}日)"
    r"|[+-]?\d+(?:[,.]\d+)*(?:[万亿%])?"
    r"|人民币|美元|英镑|欧元|新元|元|USD|CNY|GBP|SGD|EUR|RMB|[$€£¥]"
    r"|[壹贰叁肆伍陆柒捌玖拾佰仟萬亿圆角分整零]{2,}",
    re.IGNORECASE,
)
CONFUSABLE = re.compile(
    r"(?<=\d)[OoIl|](?=\d)|(?<=[¥$£€])[OoIl|](?=\d)"
    r"|(?:USD|SGD|CNY|GBP|EUR|人民币|金额[:：]?)\s*[OoIl|]\d"
    r"|\d[OoIl|](?=[.,年月日万元亿%]|$)"
    r"|(?:\d{4}[-/年])(?:[OoIl|]\d|\d[OoIl|])",
    re.IGNORECASE,
)
CALENDAR = re.compile(r"(?<!\d)(\d{4})([-/年])(\d{1,2})([-/月])(\d{1,2})(日?)(?!\d)")
AMOUNT = re.compile(
    r"金额|报价|预算|总价|万元|人民币|美元|英镑|欧元|币种|USD|CNY|GBP|SGD|EUR|[$€£¥]",
    re.IGNORECASE,
)
ANCHOR = re.compile(
    r"附件|附录|第.{1,8}页|条款|签章|印章|签字|编号|appendix|annex", re.IGNORECASE
)


def confidence(raw):
    if type(raw) not in (float, int) or not math.isfinite(raw) or not 0 <= raw <= 1:
        return 0
    return raw


def _inspect(raw):
    text = normalize("NFKC", raw)
    facts = FACTS.findall(text)
    problems = []
    if CONFUSABLE.search(text):
        problems.append("glyph")
    for match in CALENDAR.finditer(text):
        try:
            if (match[2], match[4], match[6]) not in {
                ("-", "-", ""),
                ("/", "/", ""),
                ("年", "月", "日"),
            }:
                raise ValueError()
            date(int(match[1]), int(match[3]), int(match[5]))
        except ValueError:
            problems.append("date_invalid")
            break
    return facts, problems


def assess(doc, row):
    raw = row["text"]
    proposal = row.get("correction") or {}
    source, errors = _inspect(raw)
    corrected, remaining = _inspect(proposal["value"]) if proposal else (source, errors)
    flags = []
    if confidence(row.get("confidence")) < 0.85:
        flags.append("low")
    if not row.get("bbox"):
        flags.append("position")
    if source != corrected:
        flags.append("changed")
    flags.extend(errors)
    required = bool(flags or remaining)
    if AMOUNT.search(raw):
        flags.append("amount")
    if CALENDAR.search(raw):
        flags.append("date")
    if ANCHOR.search(raw):
        flags.append("reference")
    proof = None
    if proposal and required:
        proof = digest(
            [
                "source-v1",
                doc["id"],
                doc["digest"],
                row["ref"],
                row["page"],
                row["location"],
                row.get("engine"),
                row.get("bbox"),
                raw,
                row.get("confidence"),
                proposal["id"],
                proposal["value"],
            ]
        )
    review = proposal.get("review")
    return {
        "flags": flags,
        "blocked": remaining,
        "required": required,
        "proof": proof,
        "source": source if required else [],
        "corrected": corrected if required else [],
        "needs_resubmit": bool(
            review and required and review.get("source_check") != proof
        ),
    }


def verified(doc, row):
    if row["mode"] != "ocr":
        return True
    check = assess(doc, row)
    return not (check["blocked"] or check["needs_resubmit"])
