"""Read-only presentation derived from the exact reviewed procedure body."""
from datetime import UTC, datetime
import re

from app.services.commercial_identity import utc

DISPLAY_MS = 25_000
_LABELS = {
    "适用岗位": "role", "适用情形": "applies", "停止或转人工的条件": "stop",
    "办理步骤": "steps", "交给下一岗的产物": "handoff", "先问一句": "question",
    "不适用反例": "counterexample", "替代动作": "alternative", "复核问题": "verify",
}
_MARKER = re.compile(r"^(" + "|".join(_LABELS) + r")：", re.M)


def ttl_ms(expires_at, now=None):
    """Browser rendering limit, never an authorization token."""
    if expires_at is None:
        return DISPLAY_MS
    remaining = (utc(expires_at) - (now or datetime.now(UTC))).total_seconds()
    return max(0, min(DISPLAY_MS, int(remaining * 1000)))


def skill_fields(kind, content):
    if kind != "procedure" or not content.lstrip().startswith("适用岗位："):
        return None
    fields = {}
    matches = list(_MARKER.finditer(content.lstrip()))
    text = content.lstrip()
    for i, match in enumerate(matches):
        key = _LABELS[match[1]]
        end = matches[i+1].start() if i+1 < len(matches) else len(text)
        if key in fields:
            return {}
        fields[key] = text[match.end():end].strip()
    if not all(fields.get(k) for k in ("role", "applies", "stop", "steps", "handoff")):
        return {}
    return fields


def needs_second_reader(record):
    return record.audience == "project" and skill_fields(record.kind, record.content) is not None

def promise_conflict(record):
    """Escalate contradictory instructions. A clean result is never an approval."""
    fields = skill_fields(record.kind, record.content)
    if not fields:
        return False
    stop = re.sub(r"\s+", "", fields["stop"])
    steps = re.sub(r"\s+", "", fields["steps"] + fields.get("alternative", ""))
    for verb in ("承诺", "签发", "保证", "放行", "外发", "代签"):
        if re.search(r"(?:禁止|不可|不能|不得|严禁|不允许).{0,10}" + verb, stop):
            if re.search(r"(?<!不)(?<!禁)(?:允许|可以|应当|务必|直接|无条件|必须|立即)(?:直接|先|向客户|对外)?" + verb, steps):
                return True
    return False
