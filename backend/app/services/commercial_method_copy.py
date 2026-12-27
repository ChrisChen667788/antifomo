"""A source-side sealed reference and a separately approved, closed-vocabulary target projection."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4
from fastapi import HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy import select, and_
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.models.commercial_intelligence import SourceRegistration
from app.schemas.commercial_business import EvidenceRef
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_work_record as records
from app.services.commercial_business import validate_ref
from app.services.commercial_identity import Principal, require_role
from app.services.commercial_runtime import digest

CARDS = {
    "visit": [
        "首次接洽",
        "谁决定是否继续？请约下一次验证。",
        "复述业务指标并请对方纠正。",
        "登记尚未确定的接口及负责人。",
        "确认故障接收人与值班窗口。",
        "未约验证人时只保留跟进。",
        "已约验证负责人及时间",
        "只有转发的演示邀请",
    ],
    "validation": [
        "可比验证",
        "通过后客户将作何决定？",
        "对齐负载、样本、环境和统计量。",
        "固定资源上限和退出日。",
        "逐项确认失败回退与联系人。",
        "无授权不得投入，不将演示记作实测。",
        "只拿到未经授权的截图",
        "许可有效且全部条件对齐",
    ],
    "handover": [
        "变更交接",
        "范围或费用是否变化？",
        "逐条标出条件和未支持项。",
        "锁定签字版本后对比范围、成本和工期。",
        "核对接手的服务边界和升级路径。",
        "缺少客户确认，不能按新范围交接。",
        "变更单已确认且交接齐备",
        "只有内部口头承诺",
    ],
    "service": [
        "接班核查",
        "谁能确认恢复并安排复查？",
        "复现问题时保留环境差异。",
        "向接班人列出遗留项与回退人。",
        "按合同核实计时窗口和暂停依据。",
        "未获确认只记录技术恢复。",
        "监控恢复，尚未收到确认",
        "确认人已签收且遗留项已移交",
    ],
}


class Base(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120)


class Offer(Base):
    target: UUID
    evidence: EvidenceRef
    channel: Literal["web", "upload", "digest", "transcript", "skill"]
    method: Literal["visit", "validation", "handover", "service"]
    purpose: Literal["approved_internal_training"]
    expires_at: AwareDatetime


class Audit(Base):
    outcome: Literal["approve", "return"]
    answers: list[Literal["proceed", "hold"]] = Field(default_factory=list, max_length=2)
    expected_revision: int = Field(ge=0)


class Use(Base):
    copy_id: UUID
    revision: int = Field(ge=1)
    role: Literal["sales", "sa", "delivery", "service"]
    action: Literal["apply", "export"]
    task: UUID


def verify(db, actor, space, ref):
    require_role(db, space, actor, "editor")
    signal = validate_ref(db, actor, space, ref)
    src = db.get(SourceRegistration, UUID(str(signal["source_id"])), populate_existing=True)
    if (
        src.access_revoked
        or src.status != "active"
        or src.config.get("audience") == "owner"
        or not src.config.get("authorization_ref")
    ):
        raise HTTPException(403, "仅授权团队材料可整理")
    return src.revision


def offer(db, actor, space, cmd):
    require_role(db, space, actor, "owner")
    if space == cmd.target or cmd.expires_at <= datetime.now(UTC):
        raise HTTPException(422, "需另一接收空间和未来失效日")
    revision = verify(db, actor, space, cmd.evidence)
    key = (
        str(cmd.target)
        + ":"
        + digest([str(cmd.evidence.revision_id), str(cmd.evidence.span_id), cmd.method, revision])
    )
    data = cmd.model_dump(mode="json", exclude={"idempotency_key"})
    data.update(source_revision=revision, card_digest=digest(CARDS[cmd.method]))
    existing = records.documents(db, actor, space, "method_offer", object_key=key)
    if existing:
        if existing[0]["data"]["expires_at"] != data["expires_at"]:
            raise HTTPException(409, "已投递，不能覆盖有效期")
        return {"copy_id": existing[0]["data"]["copy_id"]}
    saved = records.write(
        db,
        actor,
        space_id=space,
        opportunity_id=None,
        kind="method_offer",
        object_key=key,
        command=cmd,
        expected=0,
        role="owner",
        create_data=lambda *_: {**data, "copy_id": str(uuid4())},
    )
    return {"copy_id": saved["data"]["copy_id"]}


def incoming(db, actor, space, only=None):
    require_role(db, space, actor)
    audits = {a["data"]["copy_id"]: a for a in records.documents(db, actor, space, "method_audit")}
    rows = db.execute(
        select(WorkRecord, WorkRecordRevision)
        .join(
            WorkRecordRevision,
            and_(
                WorkRecord.id == WorkRecordRevision.record_id,
                WorkRecord.revision == WorkRecordRevision.revision,
            ),
        )
        .where(WorkRecord.kind == "method_offer", WorkRecord.object_key.startswith(str(space) + ":"))
    )
    for rec, v in rows:
        d = v.data
        if d["target"] != str(space) or (only and d["copy_id"] != str(only)):
            continue
        a = audits.get(d["copy_id"])
        valid = datetime.fromisoformat(d["expires_at"]) > datetime.now(UTC)
        try:
            valid = (
                valid
                and d["card_digest"] == digest(CARDS[d["method"]])
                and d["source_revision"]
                == verify(db, Principal(v.actor_id), rec.space_id, EvidenceRef.model_validate(d["evidence"]))
            )
            if a:
                require_role(db, space, Principal(UUID(a["actor_id"])), "editor")
        except HTTPException as exc:
            if exc.status_code not in (401, 403, 404, 409, 422):
                raise
            valid = False
        status = "disabled" if not valid else a["data"]["outcome"] if a else "pending"
        projection = {"copy_id": d["copy_id"], "revision": a["revision"] if a else 0, "status": status}
        if valid:
            title, *actions, stop, first, second = CARDS[d["method"]]
            projection.update(
                title=title,
                steps=dict(zip(("sales", "sa", "delivery", "service"), actions)),
                stop=stop,
                expires_at=d["expires_at"],
                questions=[first, second],
            )
        yield projection, v.actor_id, d["method"]


def one(db, actor, space, cid):
    result = next(incoming(db, actor, space, cid), None)
    if not result:
        raise HTTPException(404, "副本不存在")
    return result


def audit(db, actor, space, cid, cmd):
    require_role(db, space, actor, "editor")
    entry, author, method = one(db, actor, space, cid)
    if author == actor.user_id:
        raise HTTPException(403, "两侧须独立复核")
    if entry["status"] == "disabled":
        raise HTTPException(409, "来源已变化")
    expected = ["proceed", "hold"] if method in ("visit", "handover") else ["hold", "proceed"]
    if cmd.outcome == "approve" and cmd.answers != expected:
        raise HTTPException(422, "请复核停止条件，或退回补反例")
    records.write(
        db,
        actor,
        space_id=space,
        opportunity_id=None,
        kind="method_audit",
        object_key=str(cid),
        command=cmd,
        expected=cmd.expected_revision,
        role="editor",
        create_data=lambda *_: {"copy_id": str(cid), "outcome": cmd.outcome, "answers": cmd.answers},
    )
    return one(db, actor, space, cid)[0]


def use(db, actor, space, cmd):
    entry, _, _ = one(db, actor, space, cmd.copy_id)
    if entry["status"] != "approve" or entry["revision"] != cmd.revision:
        raise HTTPException(409, "副本待重新复核")
    if actor.persona != cmd.role:
        raise HTTPException(403, "请选择本人岗位")
    out = records.write(
        db,
        actor,
        space_id=space,
        opportunity_id=None,
        kind="method_use",
        object_key=digest([str(cmd.task), str(cmd.copy_id), cmd.revision, cmd.action, str(actor.user_id)]),
        command=cmd,
        expected=0,
        create_data=lambda *_: cmd.model_dump(mode="json", exclude={"idempotency_key"}),
    )
    return {
        "receipt": out["id"],
        "step": entry["steps"][cmd.role],
        "stop": entry["stop"],
        "scope": "internal_only",
    }


def listing(db, actor, space, review):
    if review:
        require_role(db, space, actor, "editor")
    entries = {x["copy_id"]: x for x, _, _ in incoming(db, actor, space)}
    uses = []
    for r in records.documents(db, actor, space, "method_use"):
        data = r["data"]
        if r["actor_id"] != str(actor.user_id):
            continue
        entry = entries.get(data["copy_id"])
        valid = entry and entry["status"] == "approve" and entry["revision"] == data["revision"]
        uses.append({"receipt": r["id"], "task": data["task"], "status": "active" if valid else "recheck"})
    return {"items": [e for e in entries.values() if e["status"] == "approve" or review], "uses": uses}
