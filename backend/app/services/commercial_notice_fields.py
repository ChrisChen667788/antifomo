"""Locate explicit public notice fields, preserving the exact source line for spans."""

from datetime import UTC, datetime, timedelta, timezone
import re

TIMESTAMP = r"\d{4}年\s*\d{1,2}月\s*\d{1,2}日\s*\d{1,2}(?:[点时:]|：)\s*\d{1,2}分?(?:\s*[（(]北京时间[）)])?"
CLOCKS = {
    "deadline": ("提交投标文件截止时间", "投标截止时间", "响应截止时间"),
    "opening_time": ("开标时间",),
    "deposit_deadline": ("保证金缴纳截止时间",),
}
CLOCK_LABEL = "|".join(re.escape(v) for values in CLOCKS.values() for v in values)
LABEL_TO_FIELD = {label: key for key, labels in CLOCKS.items() for label in labels}
STAMP_RE = re.compile(
    r"(?P<labels>(?:"
    + CLOCK_LABEL
    + r")(?:(?:及|、|和)(?:"
    + CLOCK_LABEL
    + r"))*)\s*[:：]\s*(?P<stamp>"
    + TIMESTAMP
    + r")"
)
BUYER_SECTION = re.compile(r"^(?:[一二三四五六七八九十\d.、）)]+\s*)?采购人信息[：:]?$")
DOC_NUMBER = re.compile(r"^[\u3400-\u9fff]{2,12}[〔\[]\d{4}[〕\]]\s*\d+\s*号$")


def contextual_matches(lines):
    result = {}

    def add(key, value, line):
        result.setdefault(key, []).append((value, line))

    awaiting_buyer = False
    corrected_table = False
    package_table = False
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("包号 包名称 "):
            package_table = True
        elif package_table:
            number = re.match(r"^(\d{1,4})\s+\S", line)
            if number:
                add("package_number", number[1], line)
            else:
                package_table = False
        if awaiting_buyer:
            name = re.fullmatch(r"名\s*称\s*[:：]\s*(.+)", line)
            if name:
                add("buyer", name[1], line)
            awaiting_buyer = False
        if BUYER_SECTION.fullmatch(line):
            awaiting_buyer = True
        if DOC_NUMBER.fullmatch(line):
            add("notice_number", line, line)
        if "更正前内容" in line and "更正后内容" in line:
            corrected_table = line.index("更正前内容") < line.index("更正后内容")
            continue
        if not re.match(r"^\d+\s+", line):
            corrected_table = False
        if not corrected_table and not (re.match(CLOCK_LABEL, line) or re.match(r"^\d+[、.)）]", line)):
            continue
        if not corrected_table and any(marker in line for marker in ("原定", "原截止", "原公告", "示例", "假设")):
            continue
        clocks = list(STAMP_RE.finditer(line))
        if corrected_table and len(clocks) == 2 and clocks[0]["labels"] == clocks[1]["labels"]:
            # A numbered row beneath an explicit old→new header contains both values.
            clocks = [clocks[1]]
        for match in clocks:
            for label in re.findall(CLOCK_LABEL, match["labels"]):
                add(LABEL_TO_FIELD[label], match["stamp"], line)
    if lines and "notice_number" in result and "印发" in "".join(lines[:8]):
        last = lines[-1].strip()
        if re.fullmatch(r"\d{4}年\s*\d{1,2}月\s*\d{1,2}日", last):
            add("issued_date", last, last)
    return result


def qualification_clause(lines):
    for idx, line in enumerate(lines):
        if re.fullmatch(r"[一二三四五六七八九十]+、申请人(?:的)?资格要求[：:]?", line.strip()):
            rows = []
            for following in lines[idx + 1 :]:
                if re.match(r"^[一二三四五六七八九十]+、", following.strip()):
                    break
                if following.strip():
                    rows.append(following.strip())
            if rows and sum(map(len, rows)) <= 6000:
                return rows
    return []

# Notice fields carry only one supported value and its original span. An incomplete date stays unparsed.
NOTICE_CLOCKS = {"submission": "deadline", "question": "clarification_deadline",
                 "registration": "registration_deadline", "opening": "opening_time"}
NOTICE_STAMP = re.compile(
    r"(20\d{2})[-/年]\s*(\d{1,2})[-/月]\s*(\d{1,2})(?:日\s*|[T\s]+)"
    r"(\d{1,2})\s*[:：时点]\s*(\d{1,2})(?:分|[:：](\d{2}))?"
    r"\s*(?:[(（]?\s*(北京时间|UTC|GMT|Z|[+-]\d{2}:?\d{2})\s*[)）]?)?[。.]?", re.I
)


def notice_instant(stamp):
    match = NOTICE_STAMP.fullmatch(stamp)
    instant = None
    if match:
        year, month, day, hour, minute, second, zone = match.groups()
        try:
            offset = timezone(timedelta(hours=8))
            if zone and zone.upper() in {"UTC", "GMT", "Z"}:
                offset = UTC
            elif zone and zone[0] in "+-":
                digits = zone[1:].replace(":", "")
                hours, minutes = int(digits[:2]), int(digits[2:])
                if hours > 23 or minutes > 59:
                    raise ValueError("Invalid notice timezone")
                offset = timezone((1 if zone[0] == "+" else -1) * timedelta(hours=hours, minutes=minutes))
            instant = datetime(int(year), int(month), int(day), int(hour), int(minute), int(second or 0),
                               tzinfo=offset).astimezone(UTC)
        except ValueError:
            pass
    return instant


def notice_deadlines(signal):
    if signal.get("kind") != "procurement":
        return {}
    spans = {s["id"]: s["text"] for s in signal.get("spans", [])}
    result = {}
    for kind, field in NOTICE_CLOCKS.items():
        fact = signal.get("facts", {}).get(field) or {}
        value = fact.get("value")
        if fact.get("status") != "supported" or not value:
            continue
        span_id = next((sid for sid in fact.get("span_ids", []) if value in spans.get(sid, "")), None)
        if not span_id:
            continue
        # Contextual extraction can stop at the minute before an explicit timezone.
        # Keep qualifiers from the cited line; unrecognised trailing text leaves the instant unknown.
        raw_line = (fact.get("raw_text") or value).strip()
        suffix = raw_line.rpartition(value)[2].strip()
        stamp = (value + " " + suffix).strip() if suffix else value.strip()
        instant = notice_instant(stamp)
        result[kind] = {"kind": kind, "at": instant,
                        "raw_text": raw_line if QUOTATION_LABEL.search(raw_line) else value, "span_id": span_id}
    return result


# Some quotation notices spell out the submission clock twice, once in parentheses.
# Keep the label narrow: a registration cutoff or a solicitation period is a different clock.
QUOTATION_LABEL = re.compile(r"响应材料递交的截止时间\s*[（(]\s*报价截止时间\s*[）)]")
QUOTATION_VALUE = re.compile(
    QUOTATION_LABEL.pattern
    + r"[ \t]*(?:为|是|[：:])[ \t]*"
    + r"(?P<stamp>20\d{2}年[ \t]*\d{1,2}月[ \t]*\d{1,2}日[ \t]*\d{1,2}[:：时点]\d{2}(?:[:：]\d{2})?分?"
      r"(?:[ \t]*[（(]北京时间[）)])?)(?=[ \t]*(?:[，,。；;]|$))"
)
LOT_MARKER = re.compile(r"(?:第\s*([一二三四五六七八九十百零〇两\d]+)\s*(?:标包|标段|包)|(?:标包号|标段号|包号|标段编号)[：:]\s*([\w.-]+))")
OLD_CLAUSE = re.compile(r"更正前|修改前|变更前|调整前|原定|原公告|原文|历史|示例|假设|举例|另[一外]?包|其他(?:标包|分包|包|标段)")

def quotation_clocks(lines, title=""):
    """Return exact current quotations and whether the new label is unresolved."""
    body = "\n".join(lines)
    if not QUOTATION_LABEL.search(body):
        return [], False
    lots = {a or b for a, b in LOT_MARKER.findall(title + "\n" + body)}
    if len(lots) > 1:
        return [], True
    result, unresolved = [], False
    old_section = False
    for raw in lines:
        line = raw.strip()
        if re.match(r"^(?:更正前|修改前|调整前|变更前|原公告(?:内容)?|历史版本|示例|假设)[：:]?$", line):
            old_section = True
        elif re.match(r"^(?:更正后|修改后|调整后|变更后|现公告内容)[：:]?$", line):
            old_section = False
        if not QUOTATION_LABEL.search(line):
            continue
        if old_section or OLD_CLAUSE.search(line):
            continue
        # Heading numbers are harmless. Text before the label may assign a different meaning.
        for clause in re.split(r"[。；;]", line):
            if not QUOTATION_LABEL.search(clause):
                continue
            normal = re.sub(r"^\s*(?:[（(]?[一二三四五六七八九十\d]+[）)、.．]\s*)?", "", clause)
            match = QUOTATION_VALUE.match(normal)
            if not match or notice_instant(match["stamp"]) is None or len(QUOTATION_LABEL.findall(clause)) != 1:
                unresolved = True
                continue
            suffix = normal[match.end():].lstrip("，, ").strip()
            if suffix and not re.match(r"^(?:递交方式|递交地址|递交地点|提交方式|提交地点|逾期送达|逾期递交)", suffix):
                unresolved = True
                continue
            result.append((match["stamp"], match[0], line))
    return result, unresolved
