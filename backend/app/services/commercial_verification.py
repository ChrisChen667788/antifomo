"""Product verification tied to a specific meeting or objection, separate from sign-off."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID
import re
import unicodedata

from fastapi import HTTPException
from pydantic import AwareDatetime, Field, model_validator

from app.schemas.commercial_business import EvidenceRef
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_r7_sales as sales
from app.services import commercial_work_record as records
from app.services.commercial_business import validate_ref
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

KIND = "capability_verification"
Text = Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]
COMPARE = ("environment", "sample", "load", "metric", "statistic", "unit")
STATES = dict(
    supported="现版支持",
    configured="配置后可用",
    custom="需定制",
    planned="规划中",
    pending="待核",
    unsupported="当前不支持",
)


class Option(StrictModel):
    side: Literal["current", "competitor", "ours"]
    version: Text
    sample: Text
    environment: Text
    load: Text
    metric: Text
    statistic: Literal["p95", "mean", "peak", "rate", "other"]
    unit: Text
    value: Text
    evidence: EvidenceRef
    counter: EvidenceRef | None = None
    proof: Literal["measurement", "promotion", "statement"]
    audience: Literal["internal", "customer"]
    expires_at: AwareDatetime


class Answer(StrictModel):
    status: Literal["supported", "configured", "custom", "planned", "pending", "unsupported"]
    version: Text
    environment: Text
    alternative: Text
    prerequisites: str = Field(default="", max_length=500)
    evidence: EvidenceRef | None = None
    expires_at: AwareDatetime
    audience: Literal["internal", "customer"] = "internal"


class Verification(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120)
    expected_revision: int = Field(ge=0)
    origin_kind: Literal["meeting", "competitor_objection"]
    origin_id: UUID
    origin_rev: int = Field(ge=1)
    question: Text
    input: Text
    expected: Text
    counterexample: Text
    decide_by: AwareDatetime
    rows: list[Option] = Field(default_factory=list, max_length=3)
    answer: Answer | None = None

    @model_validator(mode="after")
    def unique_sides(self):
        if len({r.side for r in self.rows}) != len(self.rows):
            raise ValueError("同一方案只填一行")
        return self


def origin(db, actor, opp, data):
    head, rev = records.lookup(db, actor, opp.space_id, data["origin_kind"], UUID(data["origin_id"]), opp.id)
    if head.revision != data["origin_rev"]:
        raise HTTPException(409, "请重新核实首访或异议的最新修订")
    if head.kind == sales.OBJECTION:
        item = sales.objection_view(db, actor, opp, records.output(head, rev))
        if item["data"]["state"] == "needs_review":
            raise HTTPException(409, "异议依据已变化")


def stamp(db, actor, opp, data):
    origin(db, actor, opp, data)
    sources = []
    for item in [*data["rows"], data.get("answer")]:
        if not item:
            continue
        if datetime.fromisoformat(item["expires_at"]) <= datetime.now(UTC):
            raise HTTPException(409, "依据或产品答复已到期")
        for key in ("evidence", "counter"):
            if ref := item.get(key):
                signal = validate_ref(db, actor, opp.space_id, EvidenceRef(**ref))
                sources.append([ref, signal["content_sha256"]])
    return digest(sources)


def conditions(data):
    rows = data["rows"]
    answer = data.get("answer")
    reasons, differences = [], []
    if rows:
        if len(rows) < 2 or not any(r["side"] == "ours" for r in rows):
            reasons.append("补齐本方和对照组")
        differences = [key for key in COMPARE if len({r[key].strip() for r in rows}) > 1]
        if differences:
            reasons.append("统一样本、环境、负载与统计口径")
        if len({r["evidence"]["revision_id"] for r in rows}) != len(rows):
            reasons.append("需要独立实测报告")
        for row in rows:
            quote = row["evidence"]["quote"].casefold()
            if row["proof"] != "measurement" or row["statistic"] == "other":
                reasons.append("补充同口径实测")
            if row.get("counter"):
                reasons.append("解释相反证据并重新核验")
            if row["audience"] != "customer":
                reasons.append("确认向该受众披露的授权")
            term = {"p95": "p95", "mean": "均值", "peak": "峰值", "rate": "比例", "other": "其他"}[
                row["statistic"]
            ]
            if not all(
                str(t).casefold() in quote
                for t in (row["version"], row["metric"], term, row["sample"], row["environment"], row["load"])
            ):
                reasons.append("核对报告中的版本与实测条件")
            measurement = re.escape(row["value"].strip()) + r"\s*" + re.escape(row["unit"].strip())
            if not re.search(r"(?<![\d.])" + measurement, quote, re.I):
                reasons.append("核对原文中的数值和单位")
    if answer:
        if not answer.get("evidence") or answer["audience"] != "customer":
            reasons.append("产品答复需附有效证据与披露范围")
        elif not all(answer[k] in answer["evidence"]["quote"] for k in ("version", "environment")):
            reasons.append("核对产品版本与适用环境")
        if answer["status"] == "configured" and not answer["prerequisites"].strip():
            reasons.append("补齐配置前提")
        if answer["status"] in ("custom", "pending", "planned"):
            reasons.append(
                {"custom": "定制需独立估工", "pending": "等待核实", "planned": "规划不承诺交期"}[
                    answer["status"]
                ]
            )
    elif not rows:
        reasons.append("待产品验证")
    return list(dict.fromkeys(reasons)), differences


def view(db, actor, opp, item):
    data = item["data"]
    try:
        if stamp(db, actor, opp, data) != data["source_digest"]:
            raise HTTPException(409)
    except HTTPException as exc:
        if exc.status_code not in (403, 404, 409, 410, 422):
            raise
        return {
            "id": item["id"],
            "revision": item["revision"],
            "state": "stale",
            "blockers": ["原件、授权或有效期变化，请重新取证"],
            "preview": None,
        }
    reasons, differences = conditions(data)
    answer = data.get("answer")
    preview = None
    if not reasons:
        labels = {"competitor": "竞品", "current": "现状", "ours": "本方"}
        lines = [
            f"{labels[r['side']]} {r['version']} · {r['metric']} {r['statistic']} {r['value']}{r['unit']}"
            for r in data["rows"]
        ]
        if answer:
            lines.append(
                " · ".join(
                    [
                        answer["version"],
                        answer["environment"],
                        STATES[answer["status"]],
                        answer["prerequisites"],
                        answer["alternative"],
                    ]
                )
            )
        preview = "\n".join(lines)
    return dict(
        id=item["id"],
        revision=item["revision"],
        state="verify" if reasons else "draft",
        blockers=reasons,
        differences=differences,
        data=data,
        preview=preview,
        signed=False,
        current_support=bool(not reasons and answer and answer["status"] == "supported"),
        fingerprint=digest([item["id"], item["revision"], data, preview]),
    )


def save(db, actor, opp, cmd):
    sales.require_open_space(db, opp.space_id)
    if cmd.answer:
        require_role(db, opp.space_id, actor, "editor")
    key = re.sub(r"[\s？?。]+", "", unicodedata.normalize("NFKC", cmd.question).casefold())
    if not key:
        raise HTTPException(422, "请输入可复核的问题")

    def create(_, prior):
        data = cmd.model_dump(mode="json", exclude={"expected_revision", "idempotency_key"})
        if prior.get("answer") and not cmd.answer:
            require_role(db, opp.space_id, actor, "editor")
        data["source_digest"] = stamp(db, actor, opp, data)
        data["verified_by"] = str(actor.user_id) if cmd.answer else None
        data["verified_at"] = datetime.now(UTC).isoformat() if cmd.answer else None
        return data

    item = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=opp.id,
        kind=KIND,
        object_key=digest([str(opp.id), cmd.origin_kind, str(cmd.origin_id), cmd.origin_rev, key]),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=create,
    )
    return view(db, actor, opp, item)


def require_draft(db, actor, opp, vid, revision, fingerprint):
    row, version = records.lookup(db, actor, opp.space_id, KIND, vid, opp.id)
    result = view(db, actor, opp, records.output(row, version))
    if result["state"] != "draft" or result["revision"] != revision or result["fingerprint"] != fingerprint:
        raise HTTPException(409, "核实单或对客草稿已变化，请重新会审")
    return result
