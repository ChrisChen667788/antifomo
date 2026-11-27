"""Review selected source passages and run bounded role-specific project advice."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.collector_evidence_entities import CollectorSourceSpan
from app.models.commercial_intelligence import IntelligenceSignal, SourceRegistration
from app.schemas.commercial_intelligence import ManualImport
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_intelligence as intel
from app.services import commercial_material_intake as intake
from app.services import commercial_playbook as plans
from app.services import commercial_work_record as records
from app.services.commercial_business import _opportunity
from app.services.commercial_identity import Principal, current_principal
from app.services.commercial_r7_radar import readable_revision
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

router = APIRouter(tags=["commercial-materials-and-advice"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
SOURCE = "/api/intelligence/sources/{source_id}"
RUNS = "/api/commercial/opportunities/{oid}/advice-runs"
KIND = "r8_project_advice"
Text = Annotated[str, Field(min_length=1, max_length=400)]
Key = Annotated[str, Field(min_length=1, max_length=120)]


class FileInput(StrictModel):
    filename: str = Field(min_length=1, max_length=250)
    content_base64: str = Field(min_length=4, max_length=174764)


class Selected(FileInput):
    expected_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    expected_source_revision: int = Field(ge=1)
    selected: list[Annotated[int, Field(gt=0, le=250)]] = Field(
        min_length=1, max_length=250
    )
    title: Text
    url: str = Field(min_length=1, max_length=2000)
    authorization_ref: Text


def available_source(db, actor, source_id):
    source = intel.source_for(db, actor, source_id, "editor")
    if (
        source.status == "draft"
        or source.config.get("collection_method") == "registered_http"
    ):
        raise HTTPException(403, "此来源未开放授权补录")
    return source


@router.post(SOURCE + "/material-preview")
def preview(source_id: UUID, cmd: FileInput, db: DB, actor: Actor):
    source = available_source(db, actor, source_id)
    return {
        **intake.parse(cmd.filename, cmd.content_base64),
        "source_revision": source.revision,
    }


@router.post(SOURCE + "/material-import")
def import_selection(source_id: UUID, cmd: Selected, db: DB, actor: Actor):
    src = available_source(db, actor, source_id)
    require_open_space(db, src.space_id)
    src = available_source(db, actor, source_id)
    parsed = intake.parse(cmd.filename, cmd.content_base64)
    if (
        parsed["sha256"] != cmd.expected_sha256
        or src.revision != cmd.expected_source_revision
    ):
        raise HTTPException(409, "文件或来源已变化，请重新预览")
    selected = set(cmd.selected)
    if len(selected) != len(cmd.selected) or max(selected) > len(parsed["segments"]):
        raise HTTPException(422, "选段索引无效")
    sections = [s for s in parsed["segments"] if s["index"] in selected]
    body = "\n".join(f"【{s['locator']}】 {s['text']}" for s in sections)
    if len(body.encode()) > src.config["max_bytes"]:
        raise HTTPException(422, "已选正文超过来源字节上限")
    key = digest(
        [
            str(actor.user_id),
            parsed["sha256"],
            sorted(selected),
            cmd.title,
            cmd.url,
            cmd.authorization_ref,
        ]
    )
    entry = ManualImport(
        title=cmd.title,
        body=body,
        url=cmd.url,
        native_id="material:" + parsed["sha256"],
        authorization_ref=cmd.authorization_ref,
        idempotency_key="material:" + key,
    )
    receipt = intel.manual_import(
        db,
        actor,
        source_id,
        entry,
        expected_source_revision=cmd.expected_source_revision,
        pin_provenance=True,
    )
    signal = receipt["signals"][0]
    return {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "version": signal["version"],
        "captured": receipt["captured"],
        "selected": sorted(selected),
        "sha256": parsed["sha256"],
    }


Role = Literal["sales", "sa", "service", "delivery", "product"]


class Run(StrictModel):
    role: Role
    max_steps: int = Field(ge=1, le=2)
    idempotency_key: Key


class Decision(StrictModel):
    expected_revision: int = Field(ge=1)
    action: Literal["adopt", "cancel"]
    reason: Text
    due_at: AwareDatetime | None = None
    idempotency_key: Key


PROFILES = {
    "sales": (
        ("截止", "采购", "报名", "预算"),
        "向采购经办人确认本包的时间安排和参与条件",
    ),
    "sa": (
        ("资格", "授权", "接口", "技术"),
        "逐项核对本包技术及资格条件，记录待补材料",
    ),
    "delivery": (
        ("验收", "交付", "联调", "指标"),
        "同交付负责人复核验收条件和实施边界",
    ),
    "service": (("服务", "维保", "响应", "工单"), "核查服务范围和合同约定的响应条件"),
    "product": (
        ("需求", "功能", "平台", "范围"),
        "向产品负责人确认现有能力与采购要求的差距",
    ),
}

FOLLOWUPS = {
    "sales": (
        ("预算", "核对本包预算口径并确认采购方负责部门"),
        ("截止", "向采购经办人确认本包截止时间与递交安排"),
    ),
    "sa": (
        ("授权", "逐项核对授权主体、产品范围和有效期"),
        ("接口", "整理原文中的接口依赖并约定联调条件"),
    ),
    "delivery": (
        ("验收", "向客户核实验收指标、单位与签认人"),
        ("联调", "核对联调环境和双方可投入的人员"),
    ),
    "service": (
        ("维保", "确认维保起止时间、服务范围与跟进人"),
        ("响应", "核对本次服务响应时限与合同日历"),
    ),
    "product": (
        ("功能", "核实现有功能覆盖和待确认的差距"),
        ("范围", "核实产品范围以及需另行交付的条件"),
    ),
}


def execute(db, actor, opp, cmd):
    steps = [{"tool": "opportunity", "revision": opp.revision, "status": "read"}]
    ref = None
    action = PROFILES[cmd.role][1]
    if cmd.max_steps >= 2:
        source = intel.get_signal(db, actor, opp.signal_id)
        terms = PROFILES[cmd.role][0]
        spans = [s for s in source["spans"] if any(term in s["text"] for term in terms)]
        if spans:
            span = max(spans, key=lambda s: sum(word in s["text"] for word in terms))
            ref = {
                "signal_id": source["id"],
                "revision_id": source["revision_id"],
                "span_id": span["id"],
            }
            action = next(
                (text for term, text in FOLLOWUPS[cmd.role] if term in span["text"]),
                action,
            )
        steps.append(
            {"tool": "role_clause", "status": "located" if ref else "no_match"}
        )
    return {
        "owner_id": str(actor.user_id),
        "role": cmd.role,
        "status": "pending",
        "max_steps": cmd.max_steps,
        "opportunity_revision": opp.revision,
        "steps": steps,
        "external_cost_fen": 0,
        "reference": ref,
        "action_title": action,
    }


def present(db, actor, row, opp, source):
    data = row["data"]
    ref = data["reference"]
    quote = None
    if (
        ref
        and source
        and source["id"] == ref["signal_id"]
        and source["revision_id"] == ref["revision_id"]
    ):
        quote = next(
            (s["text"] for s in source["spans"] if s["id"] == ref["span_id"]), None
        )
    current = bool(quote) and opp.revision == data["opportunity_revision"]
    if ref and not quote and data["status"] == "adopted":
        quote = pinned_quote(db, actor, opp, data)
    if ref and not quote:
        data = {**data, "action_title": "原文已变化，请重新核对岗位条款", "reference": None}
        for field in ("reason", "assignment_id", "due_at"):
            data.pop(field, None)
        row = {**row, "data": data}
    return {**row, "quote": quote, "can_adopt": data["status"] == "pending" and current}


def pinned_quote(db, actor, opp, data):
    ref = data.get("reference") or {}
    if ref.get("signal_id") != str(opp.signal_id):
        return None
    try:
        readable_revision(db, actor, opp.space_id, ref["signal_id"], ref["revision_id"])
    except HTTPException as exc:
        if exc.status_code not in (403, 404, 422):
            raise
        return None
    return db.scalar(
        select(CollectorSourceSpan.text).where(
            CollectorSourceSpan.id == UUID(ref["span_id"]),
            CollectorSourceSpan.revision_id == UUID(ref["revision_id"]),
        )
    )


def can_read_pin(db, actor, opp, data):
    return pinned_quote(db, actor, opp, data) is not None


def archive_item(db, actor, space_id, row, item):
    """An adopted task is exportable by its author only while its exact source remains readable."""
    data = item["data"]
    if row.kind != KIND or row.space_id != space_id or data.get("status") != "adopted":
        return None
    if data.get("owner_id") != str(actor.user_id) or data.get("decided_by") != str(
        actor.user_id
    ):
        return None
    opp = _opportunity(db, actor, row.opportunity_id)
    if opp.space_id == space_id and can_read_pin(db, actor, opp, data):
        return item
    return None


@router.get(RUNS)
def list_runs(oid: UUID, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    rows = [
        row
        for row in records.documents(db, actor, opp.space_id, KIND, oid)
        if row["data"]["owner_id"] == str(actor.user_id)
    ]
    source = intel.get_signal(db, actor, opp.signal_id) if rows else None
    return {"items": [present(db, actor, row, opp, source) for row in rows]}


@router.post(RUNS)
def run(oid: UUID, cmd: Run, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    require_open_space(db, opp.space_id)
    opp = plans.locked_opp(db, actor, oid)
    if cmd.role != actor.persona:
        raise HTTPException(403, "仅可批办本人岗位的建议")
    row = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=records.new_object_key(oid, actor, cmd.idempotency_key),
        command=cmd,
        expected=0,
        create_data=lambda _id, _old: execute(db, actor, opp, cmd),
    )
    record, latest = records.lookup(db, actor, opp.space_id, KIND, UUID(row["id"]), oid)
    row = records.output(record, latest)
    return present(
        db,
        actor,
        row,
        opp,
        intel.get_signal(db, actor, opp.signal_id)
        if row["data"]["reference"]
        else None,
    )


@router.post(RUNS + "/{rid}/decision")
def decide(oid: UUID, rid: UUID, cmd: Decision, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    require_open_space(db, opp.space_id)
    opp = plans.locked_opp(db, actor, oid)
    rec, version = records.lookup(db, actor, opp.space_id, KIND, rid, oid)
    if (
        version.data["owner_id"] != str(actor.user_id)
        or version.data["role"] != actor.persona
    ):
        raise HTTPException(403, "仅申请人可处理该建议")
    # Hold the source registration until the same transaction commits the task.
    db.execute(
        select(SourceRegistration)
        .join(IntelligenceSignal, IntelligenceSignal.source_id == SourceRegistration.id)
        .where(IntelligenceSignal.id == opp.signal_id)
        .with_for_update(of=SourceRegistration)
    )
    source = intel.get_signal(db, actor, opp.signal_id)

    def apply(_id, old):
        if old["status"] != "pending":
            raise HTTPException(409, "建议已处理")
        result = {
            **old,
            "status": "cancelled" if cmd.action == "cancel" else "adopted",
            "reason": cmd.reason,
            "decided_by": str(actor.user_id),
        }
        if cmd.action == "adopt":
            if not present(db, actor, {"data": old}, opp, source)["can_adopt"]:
                raise HTTPException(409, "商机或引用待重新核对")
            if not cmd.due_at:
                raise HTTPException(422, "采纳时须指定办理期限")
            task = plans.add_assignment(
                db,
                actor,
                oid,
                origin_key=f"advice:{rid}",
                title=old["action_title"],
                owner_id=actor.user_id,
                due_at=cmd.due_at,
            )
            result.update(assignment_id=str(task.id), due_at=cmd.due_at.isoformat())
        return result

    row = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=rec.object_key,
        expected=cmd.expected_revision,
        command=cmd,
        create_data=apply,
    )
    return present(db, actor, row, opp, source)
