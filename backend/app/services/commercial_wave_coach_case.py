"""Pattern matching and normalization from next_wave/mentor_case for project-scoped reviews."""

import json
import re
import unicodedata
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Role = Literal["销售", "售前", "交付", "服务"]
Code = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,47}$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Text = Annotated[str, Field(min_length=1, max_length=800)]
Category = Literal["person", "customer", "quote", "project"]


class Model(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)


def fingerprint(data):
    return sha256(
        json.dumps(
            data, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


PATTERNS = {
    "person": r"[\w.+-]+@[\w.-]+|(?<!\d)1[3-9][0-9]{9}(?!\d)|(?:联系人|经办人|姓名)[:： ]*[\u4e00-\u9fff]{2,5}",
    "customer": r"[\w·]{2,40}(?:有限公司|集团|银行|研究院|大学|医院)",
    "quote": r"(?:人民币|[¥￥$]|报价[:：]?)\s*[0-9][0-9,\.]*\s*[万亿]?元?|[0-9][0-9,.]*\s*(?:万元|元|USD|CNY|RMB)",
    "project": r"(?<![a-z0-9])[a-z]{2,10}[-_][a-z0-9_-]{2,30}",
}
LABELS = {
    "condition": "适用情形",
    "question": "先问一句",
    "stop": "停止或转人工的条件",
    "steps": "办理步骤",
    "handoff": "交给下一岗的产物",
    "verify": "复核问题",
}


def normalize(text):
    return "".join(
        c
        for c in unicodedata.normalize("NFKC", text)
        if unicodedata.category(c) != "Cf"
    )


def mask(text, aliases):
    text = normalize(text)
    spans = []
    for category, pattern in PATTERNS.items():
        matches = list(re.finditer(pattern, text, re.IGNORECASE))
        for token in aliases[category]:
            alias = normalize(token)
            if not alias.strip():
                raise ValueError("empty_alias")
            matches.extend(re.finditer(re.escape(alias), text, re.IGNORECASE))
        spans.extend((m.start(), m.end(), category) for m in matches)
    merged = []
    for a, b, category in sorted(spans):
        if merged and merged[-1][1] > a:
            merged[-1][1] = max(b, merged[-1][1])
        else:
            merged.append([a, b])
    for a, b in reversed(merged):
        text = text[:a] + "〔待核〕" + text[b:]
    return text, sorted(set(spans))


Industry = Literal["digital", "health", "public", "finance", "other"]
Scale = Literal["small", "medium", "large"]
Situation = Literal["discovery", "quote", "handoff", "acceptance", "support"]
Job = Literal["sales", "sa", "delivery", "service"]


class Finding(Model):
    revision: Digest
    reason: Literal["failed", "unsafe", "no_longer_applies"]
    record: Code


class Check(Model):
    action: Literal["check"]
    method: Digest
    industry: Industry
    scale: Scale
    forbidden: list[Situation] = Field(min_length=1, max_length=5)
    target_industry: Industry
    target_scale: Scale
    target_job: Job
    situation: Situation
    aliases: dict[Category, list[Text]] = Field(default_factory=dict)
    failures: list[Finding] = Field(default_factory=list, max_length=30)
    confirm: Digest | None = None
    checked: list[Category] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def unique(self):
        if (
            len({f.record for f in self.failures}) != len(self.failures)
            or len(set(self.forbidden)) != len(self.forbidden)
            or sum(map(len, self.aliases.values())) > 40
        ):
            raise ValueError("duplicate_or_invalid_condition")
        return self
