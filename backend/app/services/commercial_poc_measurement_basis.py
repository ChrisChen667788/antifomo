"""Bind an admission decision to a measured field in the authorized source span."""

from decimal import Decimal
import re
from unicodedata import normalize

BASIS_VERSION = 1
ACTUAL = r"(?:现场实测|实测|实际测量|测得|观察值|测量结果|observed|measured|actual)(?:\s*(?:结果|数值|值|value))?"
TARGET = r"(?:目标(?:值)?|阈值|要求|上限|下限|target|threshold|limit)"
SEP = r"\s*(?:[:=]|为|是|为:|is)?\s*"
NUMBER = r"(?P<value>[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)"
UNITS = {
    "ms": ("ms", "毫秒"),
    "毫秒": ("ms", "毫秒"),
    "s": ("s", "秒"),
    "秒": ("s", "秒"),
    "%": ("%", "百分比"),
    "百分比": ("%", "百分比"),
}


def reading_status(metric, span):
    if not metric.get("comparison"):
        return "missing_direction"
    if metric.get("observed") is None or not metric.get("evidence"):
        return "missing_measurement"

    source = normalize("NFKC", span)
    quote = normalize("NFKC", metric["evidence"]["quote"])
    origin = source.find(quote)
    if origin < 0 or source.find(quote, origin + 1) >= 0:
        return "ambiguous_basis"
    # Compare complete metric fields. A shorter name cannot absorb a different
    # field with the same units or the suffix of a longer metric name.
    field = re.escape(normalize("NFKC", metric["metric"]).strip())
    unit = normalize("NFKC", metric["unit"]).strip()
    units = "(?:" + "|".join(re.escape(u) for u in UNITS.get(unit, (unit,))) + ")"
    scalar = NUMBER + r"\s*" + units
    unit_label = r"\s*\(\s*" + units + r"\s*\)"
    actual_field = r"(?:" + field + SEP + ACTUAL + "|" + ACTUAL + SEP + field + ")"
    direct = re.compile(actual_field + SEP + scalar, re.I)
    labelled = re.compile(actual_field + unit_label + SEP + NUMBER, re.I)
    unit_first = re.compile(field + unit_label + SEP + ACTUAL + SEP + NUMBER, re.I)
    target = re.compile(
        r"(?:" + field + SEP + TARGET + "|" + TARGET + SEP + field + ")" + SEP + scalar,
        re.I,
    )
    continuation = re.compile(ACTUAL + SEP + scalar, re.I)

    # Only an adjacent comma can carry an explicit metric across two fields,
    # as in "时延目标 100 ms，实测 120 ms". A sentence break ends that scope.
    segments = re.finditer(r"(?:[^,;。\n|.]|(?<=\d)\.(?=\d)|,(?=\d{3}(?!\d)))+", source)
    values = []
    previous_target = False
    last_end = 0
    for segment in segments:
        raw = segment.group()
        part = raw.strip()
        gap = source[last_end : segment.start()].strip()
        match = (
            direct.fullmatch(part)
            or labelled.fullmatch(part)
            or unit_first.fullmatch(part)
        )
        if not match and previous_target and gap == ",":
            match = continuation.fullmatch(part)
        if match:
            start = (
                segment.start() + (len(raw) - len(raw.lstrip())) + match.start("value")
            )
            end = start + len(match["value"])
            if origin <= start and end <= origin + len(quote):
                values.append(Decimal(match["value"].replace(",", "")))
        previous_target = bool(target.fullmatch(part))
        last_end = segment.end()
    if len(values) != 1 or values[0] != Decimal(str(metric["observed"])):
        return "ambiguous_basis"
    return "verified"
