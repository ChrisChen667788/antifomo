"""Separate permission to test from an internal decision and the measured result."""

from datetime import datetime, UTC
from typing import Literal, Annotated
from uuid import UUID
from fastapi import HTTPException
from pydantic import AwareDatetime, Field, model_serializer
from app.services import commercial_deal_council as council
from app.schemas.commercial_workspace import StrictModel
from app.schemas.commercial_business import EvidenceRef
from app.services import commercial_work_record as records
from app.services.commercial_verification import require_draft
from app.services.commercial_business import _owner, validate_ref
from app.services.commercial_runtime import digest

ROLES = {"sales", "sa", "delivery", "service"}
Text = Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]


class Basis(StrictModel):
    verification_id: UUID
    verification_revision: int = Field(ge=1)
    fingerprint: Text
    poc_id: UUID
    poc_revision: int = Field(ge=1)
    forbidden: Literal["no_delivery_promise"]
    strategy: council.Options | None = None

    @model_serializer(mode="wrap")
    def keep_legacy_basis(self, handler):
        data = handler(self)
        if self.strategy is None:
            data.pop("strategy", None)
        return data


def reviewers(basis):
    return set(council.ROLES) if basis.get("strategy") else ROLES


def bind(db, actor, opp, basis):
    verification = require_draft(
        db, actor, opp, basis.verification_id, basis.verification_revision, basis.fingerprint
    )
    record, poc = records.lookup(db, actor, opp.space_id, "poc", basis.poc_id, opp.id, basis.poc_revision)
    if (
        poc.data["scope"] != "customer"
        or poc.data.get("start_poc_revision")
        or any(m.get("observed") is not None for m in poc.data["measurements"])
    ):
        raise HTTPException(409, "请选择未开始实测的客户提案")
    if record.revision != basis.poc_revision:
        _, current = records.lookup(db, actor, opp.space_id, "poc", basis.poc_id, opp.id)
        if current.data.get("start_poc_revision") != basis.poc_revision:
            raise HTTPException(409, "客户提案已换版")
    data = verification["data"]
    if any(
        r["sample"] != poc.data["sample"] or r["environment"] != poc.data["environment"]
        for r in data.get("rows", [])
    ):
        raise HTTPException(409, "请对齐核实单与提案的样本和环境")
    return {
        "basis": basis.model_dump(mode="json"),
        **({"comparison_plan": council.compare(basis.strategy, data, poc.data)} if basis.strategy else {}),
        "sample_digest": digest(poc.data["sample"]),
        "question": data["question"],
        "review_preview": verification["preview"],
        "prohibition": "未经授权不得承诺交期",
        "origin_id": data["origin_id"],
        "origin_rev": data["origin_rev"],
    }


def live(db, actor, opp, data):
    if data.get("basis"):
        values = bind(db, actor, opp, Basis.model_validate(data["basis"]))
        if any(data.get(k) != v for k, v in values.items()) or data.get("basis_digest") != digest(values):
            raise HTTPException(409, "评审内容变化，请重新会审")


class Start(StrictModel):
    expected_revision: int = Field(ge=0)
    idempotency_key: Text
    review_id: UUID
    review_revision: int = Field(ge=1)
    basis_digest: Text
    poc_revision: int = Field(ge=1)
    purpose: Text
    permission: EvidenceRef
    resources: EvidenceRef
    expires_at: AwareDatetime
    customer_owner: Text
    customer_input: Text
    owner_id: UUID
    acceptor: Text
    cap_fen: int = Field(gt=0)
    requested_fen: int = Field(gt=0)
    spent_fen: int = Field(default=0, ge=0)
    exit_at: AwareDatetime
    success: Text
    failure: Text
    status: Literal["ready", "running", "paused", "exited"]


def validate(db, actor, opp, pid, cmd):
    from app.api.commercial_advisory import readable

    row, rev = records.lookup(db, actor, opp.space_id, "decision_review", cmd.review_id, opp.id)
    basis = rev.data.get("basis") or {}
    if (
        str(pid) != basis.get("poc_id")
        or cmd.poc_revision != basis.get("poc_revision")
        or row.revision != cmd.review_revision
        or rev.data.get("basis_digest") != cmd.basis_digest
        or (rev.data.get("decision") or {}).get("choice") != "adopt"
        or not rev.data.get("independent_round")
        or {r["role"] for r in rev.data["opinions"]} != reviewers(basis)
    ):
        raise HTTPException(409, "需四岗会审采纳同一提案与核实单")
    readable(db, actor, opp, records.output(row, rev))
    _, proposal = records.lookup(db, actor, opp.space_id, "poc", pid, opp.id, cmd.poc_revision)
    p = proposal.data
    if str(cmd.owner_id) != p["owner_id"]:
        raise HTTPException(409, "启动责任人须与提案相同")
    _owner(db, actor, opp.space_id, cmd.owner_id)
    if not datetime.now(UTC) < cmd.exit_at <= cmd.expires_at:
        raise HTTPException(409, "退出日或样本许可期限已失效")
    if not cmd.spent_fen <= cmd.requested_fen <= cmd.cap_fen:
        raise HTTPException(409, "已耗或申请投入超限")
    if cmd.success.strip() == cmd.failure.strip():
        raise HTTPException(422, "分别说明通过和终止标准")
    for proof, expected in (
        (cmd.permission, "授权使用样本：" + p["sample"]),
        (cmd.resources, "环境已就绪：" + p["environment"]),
    ):
        source = validate_ref(db, actor, opp.space_id, proof)
        span = next(s for s in source["spans"] if str(s["id"]) == str(proof.span_id))
        if span["text"].strip() != expected or proof.quote.strip() != expected:
            raise HTTPException(422, "请核对独立凭据全文 " + expected)
    return rev.data


def credential(db, actor, opp, pid):
    result = records.documents(db, actor, opp.space_id, "poc_start", opp.id, object_key=str(pid))
    return result[0] if result else None


def current(db, actor, opp, pid):
    item = credential(db, actor, opp, pid)
    if not item:
        return None
    d = item["data"]
    try:
        cmd = Start.model_validate(
            {
                **{k: d[k] for k in Start.model_fields if k in d},
                "idempotency_key": "read",
                "expected_revision": item["revision"],
            }
        )
        rev = validate(db, actor, opp, pid, cmd)
        if rev["sample_digest"] != d["sample_digest"]:
            raise HTTPException(409, "样本变更")
        return item
    except HTTPException as exc:
        if exc.status_code not in (403, 404, 409, 422):
            raise
        return {
            **item,
            "data": {
                "status": "paused",
                "blocked": True,
                "spent_fen": d["spent_fen"],
                "exit_at": d["exit_at"],
            },
        }


def require_start(db, actor, opp, poc_id: UUID, poc_revision: int):
    item = current(db, actor, opp, poc_id)
    if not item or item["data"]["status"] != "running" or item["data"]["poc_revision"] != poc_revision:
        raise HTTPException(409, "客户验证尚未获准执行或已暂停")
    return item


def apply(db, actor, opp, pid, cmd):
    rev = validate(db, actor, opp, pid, cmd)
    if rev["decision_owner_id"] != str(actor.user_id):
        raise HTTPException(403, "请由裁决人确认是否投入")

    def change(_id, old):
        status = (old or {}).get("status")
        if cmd.status not in {
            None: ("ready",),
            "ready": ("running", "exited"),
            "running": ("paused", "exited", "running"),
            "paused": ("ready", "exited"),
        }.get(status, ()):
            raise HTTPException(409, "先确认条件齐备，再启动或退出")
        data = cmd.model_dump(mode="json", exclude={"expected_revision", "idempotency_key"})
        if old and (
            data["spent_fen"] < old["spent_fen"]
            or (
                cmd.status != "ready"
                and any(old[k] != v for k, v in data.items() if k not in ("status", "spent_fen"))
            )
        ):
            raise HTTPException(409, "投入记录不可倒退，改变条件前请暂停复核")
        return {**data, "poc_id": str(pid), "sample_digest": rev["sample_digest"]}

    item = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=opp.id,
        kind="poc_start",
        object_key=str(pid),
        expected=cmd.expected_revision,
        command=cmd,
        create_data=change,
    )
    return current(db, actor, opp, pid)
