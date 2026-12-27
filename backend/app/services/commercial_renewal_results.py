"""Customer choice, internal handoff and service receipt are three distinct records."""

from datetime import date
import re
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field

from app.schemas.commercial_workspace import StrictModel
from app.services import (
    commercial_business as business,
    commercial_success_period as period,
)
from app.services import (
    commercial_r7_service as service,
    commercial_service_cases as cases,
)
from app.services import (
    commercial_signal_evidence as files,
    commercial_work_record as records,
)
from app.services.commercial_r12_bid import latest_attachment
from app.services.commercial_runtime import digest
from app.services.commercial_identity import Principal
from app.services.commercial_success_period import require

KIND = "r15_renewal_result"
RECEIPT = "r15_renewal_receipt"
CHOICES = {"renew": "已签原范围续约", "adjust": "已签范围调整", "lost": "确认不续约"}


class Command(StrictModel):
    action: Literal["accept", "return", "result", "ack"]
    expected_revision: int = Field(ge=0)
    handoff_rev: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)
    note: str = Field(min_length=1, max_length=800)
    choice: Literal["renew", "adjust", "lost", "pending"] | None = None
    decided_on: date | None = None
    proof_ref: UUID | None = None
    scope_delta: str = Field(default="", max_length=500)
    next_check: date | None = None
    expansion_id: UUID | None = None
    user_view: str = Field(default="", max_length=500)
    payer_view: str = Field(default="", max_length=500)


def proof(db, actor, opp, p, choice, aid, when, delta):
    doc = files.attachment(db, actor, UUID(str(aid)), with_content=False)
    require(
        doc["signal_id"] == str(opp.signal_id)
        and latest_attachment(db, actor, str(aid))["id"] == str(aid),
        "回执并非当前项目的有效原件",
    )
    text = doc["text"]
    lines = {s.strip() for s in text.splitlines() if s.strip()}
    require(
        f"合同 {p['contract_ref']} 期间 {p['period_start']} 至 {p['period_end']}"
        in lines
        and {s for s in lines if s.startswith("客户决定")}
        == {f"客户决定 {CHOICES[choice]} {when}"}
        and not re.search("未签|待签|未确认|拟签|尚未|作废|撤销|草案|拟议|待谈", text),
        "请核对合同、所属期间、明确结论及决定日期",
        422,
    )
    if choice == "adjust":
        require(delta and "范围变化 " + delta in lines, "须逐字核对已签调整范围", 422)
    else:
        require(not delta, "非调整类结果不可填变更", 422)
    values = re.findall(r"(?m)^已签金额 (CNY|USD|EUR) (\d+(?:\.\d{1,2})?)\s*$", text)
    amount = None
    if len(values) == 1 and choice != "lost":
        amount = {"currency": values[0][0], "value": values[0][1]}
    return {"id": str(aid), "sha256": doc["sha256"], "version": doc["version"]}, amount


def expansions(db, actor, opp, p):
    linked = {}
    for row in cases.cases(db, actor, opp.space_id, opp.id):
        data = row["data"]
        if (data.get("contract") or {}).get("id") != p["contract_id"]:
            continue
        for c in data["expansions"]:
            if (
                c["kind"] != "expansion"
                or c["status"] != "accepted"
                or not c.get("opportunity_id")
            ):
                continue
            try:
                project = business._opportunity(db, actor, UUID(c["opportunity_id"]))
            except HTTPException as exc:
                if exc.status_code in service.HIDDEN:
                    continue
                raise
            if (
                project.space_id == opp.space_id
                and project.account_id == opp.account_id
                and project.id != opp.id
            ):
                linked[str(project.id)] = project.title
    return linked


def validate(db, actor, opp, p, state):
    period.authorized(db, actor, opp, p)
    if state.get("expansion_id"):
        require(
            state["expansion_id"] in expansions(db, actor, opp, p),
            "扩展商机已失效",
            403,
        )
    if pin := state.get("proof_ref"):
        actual, _ = proof(
            db,
            actor,
            opp,
            p,
            state["choice"],
            pin["id"],
            state["decided_on"],
            state["scope_delta"],
        )
        require(pin == actual, "请核对最新回执")


def lookup(db, actor, opp, hid):
    record, revision = records.lookup(db, actor, opp.space_id, period.KIND, hid, opp.id)
    p = revision.data
    period.authorized(db, actor, opp, p)
    key = digest([str(hid), record.revision])
    existing = records.documents(db, actor, opp.space_id, KIND, opp.id, object_key=key)
    result = existing[0] if existing else None
    return p, record.revision, key, result


def receipt_key(result, p):
    return digest([result["id"], result["revision"], p["owner_id"]])


def archive_item(db, actor, sid, row, item):
    opp = business._opportunity(db, actor, row.opportunity_id)
    require(sid == opp.space_id, "不在当前空间", 403)
    data = item["data"]
    if row.kind == RECEIPT:
        _, result = records.lookup(
            db,
            actor,
            sid,
            KIND,
            UUID(data["result_id"]),
            opp.id,
            data["result_revision"],
        )
        data = result.data
    _, rev = records.lookup(
        db,
        actor,
        sid,
        period.KIND,
        UUID(data["handoff_id"]),
        opp.id,
        data["handoff_rev"],
    )
    validate(db, actor, opp, rev.data, data)
    return item


def board(db, actor, oid):
    opp = business._opportunity(db, actor, oid)
    items = []
    totals = {"renew": 0, "adjust": 0, "lost": 0, "pending": 0, "known": 0}
    for handoff in records.documents(db, actor, opp.space_id, period.KIND, oid):
        try:
            p, rev, _, result = lookup(db, actor, opp, UUID(handoff["id"]))
            state = result["data"] if result else {}
            validate(db, actor, opp, p, state)
        except HTTPException as exc:
            if exc.status_code in (*service.HIDDEN, 422):
                continue
            raise
        status = state.get("status", "waiting")
        choice = state.get("choice", "pending")
        totals[choice] += 1
        totals["known"] += int(choice != "pending")
        receipt = None
        if status == "reported":
            found = records.documents(
                db, actor, opp.space_id, RECEIPT, oid, object_key=receipt_key(result, p)
            )
            receipt = found[0] if found else None
        who = str(actor.user_id)
        actions = []
        if p["sales_id"] == who and actor.persona == "sales":
            if status == "waiting":
                actions = ["accept", "return"]
            elif status in {"accepted", "reported"}:
                actions = ["result"]
        if (
            status == "reported"
            and not receipt
            and who == p["owner_id"]
            and actor.persona in period.plans.SERVICE
        ):
            actions = ["ack"]
        items.append(
            {
                "handoff_id": handoff["id"],
                "handoff_rev": rev,
                "period": p,
                "actions": actions,
                "revision": result["revision"] if result else 0,
                "status": status,
                "result": state,
                "receipt": receipt,
                "expansions": expansions(db, actor, opp, p),
            }
        )
    docs = (
        files.list_attachments(db, actor, opp.signal_id)["items"]
        if any("result" in i["actions"] for i in items)
        else []
    )
    return {
        "items": items,
        "totals": totals,
        "proofs": [{k: f[k] for k in ("id", "filename", "version")} for f in docs],
    }


def act(db, actor, oid, hid, cmd):
    opp = service.writable(db, actor, oid)
    p, rev, key, result = lookup(db, actor, opp, hid)
    require(cmd.handoff_rev == rev, "交接已补发，请读取最新版本")
    who = str(actor.user_id)
    if cmd.action == "ack":
        require(
            who == p["owner_id"] and actor.persona in period.plans.SERVICE,
            "须由原交接人确认读回",
            403,
        )
        require(
            result
            and result["revision"] == cmd.expected_revision
            and result["data"]["status"] == "reported",
            "请核对客户结果修订",
        )
        validate(db, actor, opp, p, result["data"])
        return records.write(
            db,
            actor,
            space_id=opp.space_id,
            opportunity_id=oid,
            kind=RECEIPT,
            object_key=receipt_key(result, p),
            command=cmd,
            expected=0,
            create_data=lambda *_: {
                "result_id": result["id"],
                "result_revision": result["revision"],
                "recipient_id": who,
                "note": cmd.note,
            },
        )
    require(actor.persona == "sales" and p["sales_id"] == who, "须由指定销售办理", 403)

    def save(_id, old):
        if cmd.action in ("accept", "return"):
            require(not old, "该版本已办理")
            return {
                "handoff_id": str(hid),
                "handoff_rev": rev,
                "status": "accepted" if cmd.action == "accept" else "returned",
                "sales_id": who,
                "accept_note": cmd.note,
            }
        require(old.get("status") in ("accepted", "reported"), "请先接收当前交接版本")
        require(
            cmd.choice and cmd.user_view and cmd.payer_view,
            "请分别记录使用方和出资方的意见",
            422,
        )
        today = period.plans.business_date()
        pin = amount = None
        if cmd.choice == "pending":
            require(
                not cmd.decided_on
                and not cmd.proof_ref
                and cmd.next_check
                and cmd.next_check >= today,
                "待谈事项只登记下一次确认日期",
                422,
            )
        else:
            require(
                cmd.decided_on
                and date.fromisoformat(p["period_start"]) <= cmd.decided_on <= today
                and cmd.proof_ref
                and not cmd.next_check,
                "终局需登记有效原件及决定日",
                422,
            )
            pin, amount = proof(
                db,
                actor,
                opp,
                p,
                cmd.choice,
                cmd.proof_ref,
                cmd.decided_on,
                cmd.scope_delta,
            )
        if cmd.expansion_id:
            require(
                str(cmd.expansion_id) in expansions(db, actor, opp, p),
                "请选择本合同已接收的独立扩展商机",
                422,
            )
        saved = {
            **old,
            **cmd.model_dump(
                mode="json",
                include={
                    "choice",
                    "decided_on",
                    "scope_delta",
                    "next_check",
                    "expansion_id",
                    "user_view",
                    "payer_view",
                    "note",
                },
            ),
            "status": "reported",
            "proof_ref": pin,
            "signed_amount": amount,
            "income": None,
        }
        validate(db, Principal(UUID(p["owner_id"])), opp, p, saved)
        return saved

    saved = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=key,
        command=cmd,
        expected=cmd.expected_revision,
        create_data=save,
    )
    validate(db, actor, opp, p, saved["data"])
    return saved
