"""Freeze comparable test conditions and keep internal runs apart from customer assent."""

from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException

from app.models.commercial_identity import CommercialCredential
from app.services import commercial_business as business
from app.services import commercial_delivery as delivery
from app.services import commercial_poc_start as starts
from app.services import commercial_signal_evidence as files
from app.services import commercial_work_record as records
from app.services.commercial_runtime import digest


def require(condition, message, code=409):
    if not condition:
        raise HTTPException(code, message)


def candidates(db, actor, opp):
    return records.documents(db, actor, opp.space_id, "poc_start", opp.id)


def poc_basis(db, actor, opp, pin):
    pid = pin.get("poc_id")
    version = pin.get("poc_revision")
    if not pid:
        require(
            not version and not candidates(db, actor, opp),
            "本项目已有客户验证，请核对样本许可及执行版本",
        )
        return None
    require(version, "请选择客户验证版次", 422)
    current = starts.require_start(db, actor, opp, UUID(pid), version)
    _, poc = records.lookup(db, actor, opp.space_id, "poc", UUID(pid), opp.id, version)
    data = poc.data
    require(
        data["scope"] == "customer"
        and current["data"]["sample_digest"] == digest(pin["sample_name"])
        and data["environment"] == pin["environment"],
        "授权样本或测试环境已变化，请按原条件复验或新建批次",
    )
    require(
        any(
            r["route"] == pin["route"] and r["decision"] == "selected"
            for r in data["routes"]
        ),
        "请选择提案已采用的比较方法",
    )
    return {
        "start_id": current["id"],
        "start_revision": current["revision"],
        "sample_digest": current["data"]["sample_digest"],
        "success": current["data"]["success"],
        "acceptance": data["acceptance"],
        "targets": digest(data["measurements"]),
    }


def options(db, actor, opp):
    items = []
    for row in candidates(db, actor, opp):
        d = row["data"]
        active = starts.current(db, actor, opp, UUID(d["poc_id"]))
        if not active or active["data"]["status"] != "running":
            continue
        _, poc = records.lookup(
            db, actor, opp.space_id, "poc", UUID(d["poc_id"]), opp.id, d["poc_revision"]
        )
        items.append(
            {
                "id": d["poc_id"],
                "revision": d["poc_revision"],
                "title": poc.data["title"],
                "sample": poc.data["sample"],
                "environment": poc.data["environment"],
                "success": d["success"],
            }
        )
    return items


def conditions(values):
    return digest(
        [sorted(values["sample_ids"]), values["environment"], values["script_version"]]
    )


def bind(db, actor, opp, data, values):
    require(
        len(values["sample_ids"]) == values["sample_size"],
        "样本清单数量与申请不符",
        422,
    )
    scope = data["scope"]
    _, revision = delivery.lookup(
        db, actor, opp, UUID(scope["delivery_id"]), scope["revision"]
    )
    item = delivery.item_for(revision.data, scope["item_id"])
    plan = item.get("measurement")
    if plan:
        require(
            values["sample_name"] == plan["sample"]
            and values["environment"] == plan["environment"],
            "请核对签发项的样本与环境",
        )
    basis = {
        **values,
        "conditions_digest": conditions(values),
        "poc": poc_basis(db, actor, opp, values),
        "target_digest": digest([item["acceptance_criteria"], plan]),
        "item_revision": item["revision"],
    }
    return {**basis, "basis_digest": digest([data["scope_digest"], basis])}


def live(db, actor, opp, data):
    scope = data["scope"]
    _, rev = delivery.lookup(db, actor, opp, UUID(scope["delivery_id"]))
    item = delivery.item_for(rev.data, scope["item_id"])
    current = rev.data["freezes"].get(scope["purpose"])
    require(
        current
        and current["revision"] == scope["revision"]
        and item["status"] in ("accepted", "signed"),
        "范围已变化，请先核对最新版交付项",
    )
    plan = data.get("protocol")
    if plan:
        require(plan.get("basis_digest"), "旧批次缺运行摘要，仅保留历史")
        require(
            item["revision"] == plan["item_revision"]
            and digest([item["acceptance_criteria"], item.get("measurement")])
            == plan["target_digest"],
            "验收条件变化，请另建批次",
        )
        require(
            plan["poc"] == poc_basis(db, actor, opp, plan),
            "客户验证授权或启动版次已变化",
        )


def excluded(data):
    return {
        data["samples"][-1]["author"],
        *(row["author"] for row in data["corrections"]),
    }


def assign(db, actor, opp, data, cmd, who, at):
    business._owner(db, actor, opp.space_id, cmd.verifier_id)
    person = db.get(CommercialCredential, cmd.verifier_id)
    target = str(cmd.verifier_id)
    prev = data.get("verifier_id")
    require(
        person
        and person.is_active
        and person.persona in ("sa", "delivery", "service")
        and target not in {prev, who, *excluded(data)},
        "请选择其他在岗且未参与本轮整改和重跑的复验人",
        422,
    )
    data.setdefault("assignments", []).append(
        {
            "previous": prev,
            "to": target,
            "reason": cmd.reason,
            "at": at.isoformat(),
            "actor_id": who,
            "run_id": data["samples"][-1]["run_id"],
        }
    )
    data["verifier_id"] = target
    return cmd.reason


def run(data, cmd, who, at):
    verify = cmd.action == "verify_sample"
    if verify:
        require(
            who not in excluded(data) and data.get("verifier_id", who) == who,
            "整改、重跑人不能自验，已改派的任务由新复验人处理",
            403,
        )
    plan = data["protocol"]
    require(
        cmd.tested == plan["sample_size"] == len(cmd.sample_ids),
        "检查数与清单数量不符",
        422,
    )
    require(
        conditions(cmd.model_dump()) == plan["conditions_digest"],
        "样本、环境或脚本版本变化，须另建批次",
    )
    ok = cmd.passed * 100 >= cmd.tested * plan["minimum_percent"]
    previous = data["samples"][-1] if data["samples"] else None
    run_id = str(uuid4())
    data["samples"].append(
        {
            "run_id": run_id,
            "kind": cmd.action,
            "parent_run": previous["run_id"] if previous else None,
            "trace_id": previous["trace_id"] if previous else run_id,
            "at": at.isoformat(),
            "author": who,
            "percent": round(100 * cmd.passed / cmd.tested, 2),
            "meets": ok,
            "basis_digest": plan["basis_digest"],
            "conditions_digest": plan["conditions_digest"],
            "tested": cmd.tested,
            "passed": cmd.passed,
            "proof": cmd.proof,
            "workflow_minutes": cmd.workflow_minutes,
            "minutes_saved": float(
                Decimal(str(plan["baseline_minutes"]))
                - Decimal(str(cmd.workflow_minutes))
            ),
        }
    )
    data.pop("verifier_id", None)
    data["state"] = (
        "failed" if not ok else "passed" if verify else "verification_pending"
    )
    return cmd.proof


def check_receipt(db, actor, opp, packet, receipt, *, current):
    from app.services.commercial_r12_bid import latest_attachment

    original = files.attachment(
        db, actor, UUID(receipt["attachment_id"]), with_content=False
    )
    if current:
        require(
            latest_attachment(db, actor, receipt["attachment_id"])["id"]
            == receipt["attachment_id"],
            "请选择本版最新回执",
        )
    require(
        receipt["packet_digest"] == packet["digest"]
        and receipt["file_hash"] == original["sha256"]
        and original["signal_id"] == str(opp.signal_id)
        and packet["digest"] in original["text"],
        "回执原件、项目或证据包摘要不匹配",
    )
    import re

    text = original["text"]
    require(
        receipt["contact"] in text
        and (
            receipt["decision"] != "accepted"
            or (
                re.search("同意验收|验收通过|确认签收", text)
                and not re.search(
                    "不同意|不予|未通过|不通过|未确认|未同意|尚未|拒绝|退回|待核", text
                )
            )
        ),
        "回执须列明反馈人和明确认可结论",
        422,
    )


def report(packet):
    """Allow only aggregate observations, never case IDs, proofs or personnel."""
    body = packet["contents"]
    return {
        "packet_digest": packet["digest"],
        "revision": packet["revision"],
        "minimum_percent": body["protocol"]["minimum_percent"],
        "runs": [
            {key: r[key] for key in ("kind", "tested", "passed", "percent", "meets")}
            for r in body["samples"]
        ],
    }
