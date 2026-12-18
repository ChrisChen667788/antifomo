"""Eligibility checks for duty transfer. A case can always be received without a contract."""

import re
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException

from app.services import commercial_acceptance_runs as runs
from app.services import commercial_business as business
from app.services import commercial_delivery as delivery
from app.services import commercial_signal_evidence as files
from app.services import commercial_work_record as records
from app.services.commercial_service_clocks import ZONE


def terms(db, actor, opp, pin, *, latest):
    record, version = records.lookup(
        db,
        actor,
        opp.space_id,
        "service_contract",
        UUID(pin["id"]),
        opp.id,
        pin["revision"],
    )
    if version.data.get("account_id", str(opp.account_id)) != str(opp.account_id):
        raise HTTPException(404, "合同范围不匹配")
    if latest and record.revision != pin["revision"]:
        raise HTTPException(409, "请核对当前合同版本")
    return version.data


def link(db, actor, opp, data, pin):
    contract = terms(db, actor, opp, pin, latest=True)
    data.update(
        contract=pin,
        contract_terms=contract,
        contract_origin="registered",
        **{
            k: contract[k]
            for k in ("contract_ref", "sla_minutes", "calendar", "pause_while_waiting")
        },
    )
    data.pop("shift", None)


def checked_lot(db, actor, opp, data, readback, *, current):
    """Only read the signed lot, never its linked tickets (they can include this case)."""
    lot = readback["lot"]
    record, fixed = records.lookup(
        db,
        actor,
        opp.space_id,
        "r11_acceptance_lot",
        UUID(lot["id"]),
        opp.id,
        lot["revision"],
    )
    if current and record.revision != lot["revision"]:
        raise HTTPException(409, "请核对最新版接管记录")
    _, latest = records.lookup(
        db, actor, opp.space_id, "r11_acceptance_lot", record.id, opp.id
    )
    scope = {
        "delivery_id": data["delivery_id"],
        "revision": data["delivery_revision"],
        "item_id": data["item_id"],
        "purpose": data["purpose"],
    }
    if (
        fixed.data["scope"] != scope
        or latest.data["scope"] != scope
        or readback["delivery_revision"] != scope["revision"]
    ):
        raise HTTPException(409, "请核对交付条目与接管批次")
    _, project = delivery.lookup(db, actor, opp, UUID(scope["delivery_id"]))
    if (
        project.data["freezes"].get(scope["purpose"], {}).get("revision")
        != scope["revision"]
    ):
        raise HTTPException(409, "交付范围已换版")
    item = delivery.item_for(project.data, scope["item_id"])
    _, frozen = delivery.lookup(
        db, actor, opp, UUID(scope["delivery_id"]), scope["revision"]
    )
    if item["revision"] != delivery.item_for(frozen.data, scope["item_id"])["revision"]:
        raise HTTPException(409, "交付项已换版")
    for state in (fixed.data, latest.data):
        if not state.get("packets"):
            raise HTTPException(409, "未签收")
        packet = state["packets"][-1]
        receipt = packet.get("receipt") or {}
        if not (
            packet.get("customer_report")
            and receipt.get("checked")
            and receipt.get("decision") == "accepted"
            and not packet.get("withdrawn")
            and state.get("drill", {}).get("result") == "ready"
            and state.get("takeover")
            and state["state"] == "operating"
        ):
            raise HTTPException(409, "请先复核客户签收、回退演练与上线接管")
    if fixed.data["packets"][-1]["digest"] != latest.data["packets"][-1]["digest"]:
        raise HTTPException(409, "签收包已变化")
    runs.check_receipt(db, actor, opp, packet, receipt, current=True)
    return packet["digest"]


def window(db, actor, opp, data, readback):
    from app.services.commercial_r12_bid import latest_attachment

    aid = readback["window_attachment_id"]
    file = files.attachment(db, actor, UUID(aid), with_content=False)
    if (
        file["signal_id"] != str(opp.signal_id)
        or latest_attachment(db, actor, aid)["id"] != aid
    ):
        raise HTTPException(409, "维护窗口批件已更新")
    text = file["text"]

    def local(k):
        return (
            datetime.fromisoformat(readback[k])
            .astimezone(ZONE)
            .strftime("%Y-%m-%d %H:%M")
        )

    line = f"合同 {data['contract_ref']} 同意维护 {local('window_start')} 至 {local('window_end')}"
    if line not in text.splitlines() or re.search(
        "撤销|作废|暂缓|禁止维护|不同意维护", text
    ):
        raise HTTPException(422, "请核对维护批复原文和时间")
    return "允许回退" in text.splitlines() and not re.search(
        "禁止回退|不允许回退", text
    )


def effective(db, actor, opp, pin, at):
    contract = terms(db, actor, opp, pin, latest=True)
    start = contract.get("effective_at")
    if start and datetime.fromisoformat(start) > at:
        raise HTTPException(409, "登记合同尚未生效")


def assess(db, actor, opp, data, readback, at, *, submitting=False):
    missing = []
    if readback["contract"] != data.get("contract"):
        if submitting:
            raise HTTPException(409, "登记合同与接班核对版本不同")
        return ["登记合同已变化，请重新核对接班"]
    try:
        effective(db, actor, opp, readback["contract"], at)
    except HTTPException:
        if submitting:
            raise
        missing.append("合同版本待核")
    try:
        checked_lot(db, actor, opp, data, readback, current=submitting)
    except HTTPException:
        if submitting:
            raise
        missing.append("签收与回退演练待核")
    try:
        allowed = window(db, actor, opp, data, readback)
    except HTTPException:
        if submitting:
            raise
        allowed = False
        missing.append("批件失效或无权查看")
    if not readback["rollback_allowed"] or not allowed:
        missing.append("回退权限待核")
    if (
        not datetime.fromisoformat(readback["window_start"])
        <= at
        < datetime.fromisoformat(readback["window_end"])
    ):
        missing.append("维护窗口无效或已过期")
    return missing


def status(db, actor, opp, data, at):
    item = data.get("shift")
    missing = []
    can_promise = bool(data.get("contract"))
    if not can_promise:
        missing.append("合同待核")
    else:
        try:
            effective(db, actor, opp, data["contract"], at)
        except HTTPException as error:
            if error.status_code not in (403, 404, 409, 410):
                raise
            can_promise = False
            missing.append("登记合同尚未生效" if error.detail == "登记合同尚未生效" else "合同版本待核")
    if item:
        if str(item.get("receiver_id", data["owner_id"])) != data["owner_id"]:
            missing.append("当班人已变化，请重新核对")
        missing.extend(assess(db, actor, opp, data, item["readback"], at))
        if not item["received"]:
            missing.extend(item["missing"])
    else:
        missing.append("接班人尚未核对")
    duty = data.get("temporary_owner_id", data["owner_id"]) if missing else data["owner_id"]
    for candidate in ({data["owner_id"], duty} if item or duty != data["owner_id"] else set()):
        try:
            business._owner(db, actor, opp.space_id, UUID(candidate))
        except HTTPException as error:
            if error.status_code != 422:
                raise
            missing.append("当班成员权限已变化，请重新指派")
            if candidate == duty:
                duty = ""
    return {
        "state": "pending" if missing else "accepted",
        "can_promise": can_promise,
        "missing": list(dict.fromkeys(missing)),
        "on_duty": duty,
    }


def apply(db, actor, opp, data, cmd):
    if data["state"] == "closed":
        raise HTTPException(409, "关闭工单不能办理接班")
    who = str(actor.user_id)
    if cmd.action == "link_contract":
        pin = cmd.contract_pin.model_dump(mode="json")
        if data.get("contract") and data["contract"]["id"] != pin["id"]:
            raise HTTPException(409, "请沿用本单登记的合同")
        if data.get("contract") == pin:
            raise HTTPException(409, "本单已关联该合同版本")
        link(db, actor, opp, data, pin)
        return
    if cmd.action == "return_shift":
        business._owner(db, actor, opp.space_id, cmd.proof_owner_id)
        data["proof_owner_id"] = str(cmd.proof_owner_id)
        data.pop("shift", None)
        return
    if who != data["owner_id"] or actor.persona != "service":
        raise HTTPException(403, "由接班服务人员本人确认")
    handover = cmd.readback.model_dump(mode="json")
    at = datetime.now(UTC)
    if cmd.readback.first_inspection <= at or cmd.readback.next_visit_at <= at:
        raise HTTPException(422, "请安排未来的首检与回访")
    if data.get("shift") and status(db, actor, opp, data, at)["state"] == "accepted":
        raise HTTPException(409, "本次交接已完成")
    missing = assess(db, actor, opp, data, handover, at, submitting=True)
    data["shift"] = {
        "readback": handover,
        "case_revision": cmd.expected_revision,
        "receiver_id": who,
        "received": not missing,
        "missing": missing,
        "at": at.isoformat(),
        "previous_owner_id": data.get("temporary_owner_id"),
    }
    if not missing:
        data.pop("proof_owner_id", None)
