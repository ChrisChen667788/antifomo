"""Private, local-only procedure review. The caller supplies an authorized snapshot."""

import json
import re
import unicodedata
from datetime import UTC, datetime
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


def instant(value):
    time = datetime.fromisoformat(value)
    if time.utcoffset() is None:
        raise ValueError("timezone_required")
    return time.astimezone(UTC)


class Grant(Model):
    id: Code
    person: Code
    job: Role
    start: Text
    end: Text
    revoked: bool
    deputy_for: Code | None = None


class Applicability(Model):
    industry: Code
    scale: Literal["small", "medium", "large"]
    job: Role


class Target(Applicability):
    situation: Code


class Procedure(Applicability):
    card: Code
    revision: int = Field(ge=1)
    author: Code
    forbidden: list[Code] = Field(min_length=1, max_length=30)
    condition: Text
    question: Text
    stop: Text
    steps: Text
    handoff: Text
    verify: Text


class Finding(Model):
    revision: Digest
    reason: Literal["failed", "unsafe", "no_longer_applies"]
    record: Code


class Case(Model):
    space: Code
    procedure: Procedure
    target: Target
    grants: list[Grant] = Field(max_length=100)
    reviewer_grant: Code
    aliases: dict[Category, list[Text]]
    failures: list[Finding] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def coverage(self):
        if (
            set(self.aliases) != {"person", "customer", "quote", "project"}
            or sum(map(len, self.aliases.values())) > 200
        ):
            raise ValueError("alias_checklist")
        if len({g.id for g in self.grants}) != len(self.grants):
            raise ValueError("grant_collision")
        if len({f.record for f in self.failures}) != len(self.failures):
            raise ValueError("failure_collision")
        for grant in self.grants:
            if instant(grant.start) >= instant(grant.end):
                raise ValueError("grant_interval")
        return self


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


def case_review(case, *, confirm=None, checked=(), now=None):
    now = now or datetime.now(UTC)
    card = case.procedure
    revision = fingerprint([case.space, card.model_dump()])
    version = fingerprint(case.model_dump())
    if any(mask(code, case.aliases)[1] for code in [card.industry, *card.forbidden]):
        raise ValueError("unsafe_condition_label")
    reasons = []
    current = next((g for g in case.grants if g.id == case.reviewer_grant), None)
    if (
        not current
        or current.job != card.job
        or current.revoked
        or not instant(current.start) <= now < instant(current.end)
    ):
        reasons.append("mentor_unavailable")
    elif card.author in {current.person, current.deputy_for}:
        reasons.append("self_review")
    for dim in ("industry", "scale", "job"):
        if getattr(card, dim) != getattr(case.target, dim):
            reasons.append("wrong_" + dim)
    if case.target.situation in card.forbidden:
        reasons.append("forbidden")
    counterexamples = [f for f in case.failures if f.revision == revision]
    if counterexamples:
        reasons.append("withdrawn")
    if any(f.revision != revision for f in case.failures):
        reasons.append("unresolved_revision")
    line_items = []
    lines = ["适用岗位：" + card.job]
    for field, label in LABELS.items():
        safe, spans = mask(getattr(card, field), case.aliases)
        if any(unicodedata.category(c) in {"Cc", "Cs", "Zl", "Zp"} for c in safe):
            raise ValueError("multiline_field")
        line_items.extend(
            {"field": field, "start": a, "end": b, "category": cat}
            for a, b, cat in spans
        )
        lines.append(label + "：" + safe)
    result = {
        "fingerprint": version,
        "revision": revision,
        "review_pool": "held" if reasons else "awaiting_review",
        "checks": list(PATTERNS),
        "redactions": line_items,
        "failure_trace": [
            {
                "revision": f.revision,
                "reason": f.reason,
                "record_fingerprint": fingerprint([case.space, f.record]),
            }
            for f in case.failures
        ],
        "failure_reasons": [f.reason for f in counterexamples],
        "conditions": {
            "role": card.job,
            "scale": card.scale,
            "industry": card.industry,
            "forbidden": card.forbidden,
        },
        "blockers": reasons,
        "external_write": False,
    }
    if confirm is not None:
        if confirm != version or reasons or sorted(checked) != sorted(PATTERNS):
            raise ValueError("review_not_current")
        result.update(review_pool="reviewed_locally", content="\n".join(lines))
    return result


def example_case():
    return {
        "space": "demo",
        "procedure": {
            "card": "demo-p3",
            "revision": 1,
            "author": "a",
            "industry": "software",
            "scale": "medium",
            "job": "售前",
            "forbidden": ["expired", "changedlot"],
            "condition": "经办人李示例，云示例有限公司的合作资质核查。",
            "question": "先确认合作方和标包。",
            "steps": "在 DEMO-004 逐条核对授权书及产品范围。",
            "stop": "授权主体不符时退回。",
            "handoff": "剔除报价 ¥1500 后移交清单。",
            "verify": "有效期是否覆盖投标截止日？",
        },
        "target": {
            "job": "售前",
            "scale": "medium",
            "industry": "software",
            "situation": "first_check",
        },
        "grants": [
            {
                "id": "g1",
                "person": "b",
                "deputy_for": "c",
                "job": "售前",
                "start": "2020-01-01T00:00:00Z",
                "end": "2040-01-01T00:00:00Z",
                "revoked": False,
            }
        ],
        "reviewer_grant": "g1",
        "aliases": {
            "customer": ["云示例有限公司"],
            "person": ["李示例"],
            "project": ["DEMO-004"],
            "quote": ["1500"],
        },
    }
