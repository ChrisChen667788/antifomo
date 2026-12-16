"""Evidence and decisions for optional capabilities inside a signed commercial pilot."""

from secrets import randbelow
from uuid import UUID, uuid4

from fastapi import HTTPException

from app.services import commercial_business as business
from app.services import commercial_knowledge as knowledge
from app.services import commercial_pilot as pilot

PROVIDERS = {"memos", "memmy", "harness"}


def checked_case(db, actor, sid, data, oid):
    if str(oid) not in {c["opportunity_id"] for c in data["cases"]}:
        raise HTTPException(422, "项目不在本次试点范围")
    opp = business._opportunity(db, actor, oid)
    if opp.space_id != sid:
        raise HTTPException(403, "项目不在当前空间")
    return opp


def readable_comparisons(db, actor, sid, data):
    result = []
    for comp in data.get("option_comparisons", []):
        try:
            knowledge.authorize_sources(db, actor, sid, [comp["source"]])
        except HTTPException as exc:
            if exc.status_code in (403, 404, 409, 410, 422):
                continue
            raise
        complete = len(comp["votes"]) == 2
        public = {
            k: comp[k]
            for k in (
                "id",
                "customer",
                "opportunity_id",
                "question",
                "source",
                "outputs",
                "provenance",
            )
        }
        public["task_role"] = comp.get("task_role", "unrecorded")
        public["completed"] = complete
        public["my_vote"] = any(
            v["member"] == str(actor.user_id) for v in comp["votes"]
        )
        public["can_vote"] = (
            not complete
            and data["participants"].get(actor.persona) == str(actor.user_id)
            and not public["my_vote"]
            and comp["creator"] != str(actor.user_id)
        )
        public["votes_received"] = len(comp["votes"])
        if complete:
            public.update(
                methods=comp["methods"],
                measurements=comp["measurements"],
                votes=comp["votes"],
            )
        result.append(public)
    return result


def comparison_report(comparisons):
    """Count only completed and currently readable pairs. Votes and measurements have different denominators."""
    groups = {}
    for pair in comparisons:
        if not pair["completed"]:
            continue
        provider = next(
            method for method in pair["methods"].values() if method != "current"
        )
        key = pair["customer"], provider, pair["provenance"], pair["task_role"]
        row = groups.setdefault(
            key,
            {
                "customer": key[0],
                "provider": provider,
                "provenance": key[2],
                "task_role": key[3],
                "opportunities": [],
                "pairs": 0,
                "arms": {},
            },
        )
        row["pairs"] += 1
        if pair["opportunity_id"] not in row["opportunities"]:
            row["opportunities"].append(pair["opportunity_id"])
        for side, method in pair["methods"].items():
            arm = row["arms"].setdefault(
                method,
                {
                    "votes": 0,
                    "correct": 0,
                    "wrong": 0,
                    "insufficient": 0,
                    "cost_fen": {"total": 0, "known": 0},
                    "latency_ms": {"total": 0, "known": 0},
                },
            )
            for vote in pair["votes"]:
                arm["votes"] += 1
                arm[vote[side]] += 1
            for metric in ("cost_fen", "latency_ms"):
                value = pair["measurements"][side][metric]
                if value is not None:
                    arm[metric]["known"] += 1
                    arm[metric]["total"] += value
    return list(groups.values())


def readable_decisions(db, actor, data, visible_ids):
    from app.services import commercial_service_cases as cases

    result = []
    for item in data.get("option_decisions", []):
        if not set(item["comparison_ids"]) <= visible_ids:
            continue
        if item.get("crm_case_id"):
            try:
                cases.get(
                    db, actor, UUID(item["opportunity_id"]), UUID(item["crm_case_id"])
                )
            except HTTPException as exc:
                if exc.status_code in (403, 404, 409, 410):
                    continue
                raise
        result.append(item)
    return result


def compare(db, actor, sid, pid, cmd):
    def apply(_id, data):
        if data["status"] != "active":
            raise HTTPException(409, "四岗确认后才能开始对照")
        reviewer_role = pilot.role_for(actor, data)
        opp = checked_case(db, actor, sid, data, cmd.opportunity_id)
        ref = cmd.source.model_dump(mode="json")
        if ref["signal_id"] != str(opp.signal_id):
            raise HTTPException(422, "须使用该项目本身的授权来源")
        knowledge.authorize_sources(db, actor, sid, [ref])
        if cmd.provenance == "observed" and (
            data["environment"] == "rehearsal"
            or any(
                data["confirmations"].get(r, {}).get("attestation") != "participant"
                for r in pilot.ROLES
            )
        ):
            raise HTTPException(422, "需四岗确认实际试点才能登记实际测量")
        sides = [(cmd.capability, cmd.candidate), ("current", cmd.baseline)]
        if randbelow(2):
            sides.reverse()
        comp = {
            "id": str(uuid4()),
            "creator": str(actor.user_id),
            "customer": str(opp.account_id),
            "opportunity_id": str(opp.id),
            "task_role": cmd.task_role or reviewer_role,
            "source": ref,
            "question": cmd.question,
            "provenance": cmd.provenance,
            "votes": [],
            "at": pilot.now(),
            "methods": {},
            "measurements": {},
            "outputs": {},
        }
        for letter, (method, sample) in zip(("A", "B"), sides):
            comp["methods"][letter] = method
            comp["outputs"][letter] = sample.answer
            comp["measurements"][letter] = {
                "latency_ms": sample.latency_ms,
                "cost_fen": sample.cost_fen,
            }
        return {
            **data,
            "option_comparisons": [*data.get("option_comparisons", []), comp],
        }

    return pilot.change(db, actor, sid, pid, cmd, apply)


def vote(db, actor, sid, pid, cmd):
    def apply(_id, data):
        if data["status"] != "active":
            raise HTTPException(409, "试点未在办理中")
        role = pilot.role_for(actor, data)
        comparisons = data.get("option_comparisons", [])
        comp = next((c for c in comparisons if c["id"] == str(cmd.comparison_id)), None)
        if not comp:
            raise HTTPException(404, "此对照不存在")
        knowledge.authorize_sources(db, actor, sid, [comp["source"]])
        uid = str(actor.user_id)
        if comp["creator"] == uid or any(v["member"] == uid for v in comp["votes"]):
            raise HTTPException(403, "须由另一位参试成员独立复核")
        if len(comp["votes"]) >= 2:
            raise HTTPException(409, "两人已独立评完")
        ballot = {
            "member": uid,
            "role": role,
            "A": cmd.a,
            "B": cmd.b,
            "reason": cmd.reason,
        }
        updated = {**comp, "votes": [*comp["votes"], ballot]}
        return {
            **data,
            "option_comparisons": [
                updated if c["id"] == comp["id"] else c for c in comparisons
            ],
        }

    return pilot.change(db, actor, sid, pid, cmd, apply)


def decision(db, actor, sid, pid, cmd):
    def apply(_id, data):
        if data["status"] == "closed":
            raise HTTPException(409, "试点已结束")
        opp = checked_case(db, actor, sid, data, cmd.opportunity_id)
        comparable = []
        for c in readable_comparisons(db, actor, sid, data):
            if (
                c["completed"]
                and c["customer"] == str(opp.account_id)
                and cmd.capability in c["methods"].values()
            ):
                comparable.append(c)
        outcome = cmd.choice
        evidence = cmd.mobile_evidence
        if evidence and (cmd.capability != "mobile_offline" or outcome != "scoped_trial"):
            raise HTTPException(422, "仅在跨设备试用申请中登记本人授权与丢稿证据")
        if outcome == "scoped_trial":
            if (
                data["status"] != "active"
                or data["environment"] == "rehearsal"
                or any(
                    data["confirmations"].get(role, {}).get("attestation")
                    != "participant"
                    for role in pilot.ROLES
                )
            ):
                raise HTTPException(422, "限域试用须有真实项目及四岗确认")
            if not cmd.authorization.strip() or cmd.measured_loss_minutes is None:
                raise HTTPException(422, "缺少授权依据或实测损失")
            if cmd.capability == "crm":
                from app.services import commercial_service_cases as cases
                from app.services.commercial_service_sync import verified_lookup

                if not (
                    cmd.measured_loss_minutes
                    and cmd.crm_case_id
                    and cmd.field_map.strip()
                ):
                    raise HTTPException(
                        422, "须记录重复录入耗时、沙箱字段映射和本项目的对账工单"
                    )
                case = cases.get(db, actor, opp.id, cmd.crm_case_id)
                crm = case["data"].get("crm") or {}
                intent = crm.get("intent") or {}
                if not (
                    verified_lookup(crm)
                    and intent.get("field") == "case_status"
                    and intent.get("request_id") == cmd.idempotency_receipt.strip()
                    and intent.get("receipt_id") == cmd.reconciliation_receipt.strip()
                ):
                    raise HTTPException(
                        422, "幂等请求号与已核销沙箱回执须能在本项目工单上核对"
                    )
            if cmd.capability == "mobile_offline" and (
                not cmd.measured_loss_minutes or not evidence
                or len(set(evidence.fields)) != len(evidence.fields)
            ):
                raise HTTPException(422, "请补齐现场丢稿次数、重录人分钟、损失凭据、本人同意、唯一字段及期限")
            if cmd.capability in PROVIDERS:
                usable = [c for c in comparable if c["provenance"] == "observed"]
                if not any(c["opportunity_id"] == str(opp.id) for c in usable) or any(
                    m["cost_fen"] is None or m["latency_ms"] is None
                    for c in usable
                    for m in c["measurements"].values()
                ):
                    raise HTTPException(422, "该项目缺少真实成本、耗时或两次独立评审")
                for c in usable:
                    letter = next(
                        k for k, v in c["methods"].items() if v == cmd.capability
                    )
                    if any(v[letter] == "wrong" for v in c["votes"]):
                        raise HTTPException(422, "候选仍有错引，须先修订或暂缓")
                if not any(
                    all(
                        v[k] == "correct" and v["B" if k == "A" else "A"] != "correct"
                        for v in c["votes"]
                    )
                    for c in usable
                    if c["opportunity_id"] == str(opp.id)
                    for k, m in c["methods"].items()
                    if m == cmd.capability
                ):
                    raise HTTPException(422, "尚未观察到两位评审一致确认的增益")
        entry = cmd.model_dump(
            mode="json", exclude={"expected_revision", "idempotency_key"}
        )
        if not evidence:
            entry.pop("mobile_evidence", None)
        entry.update(
            actor_id=str(actor.user_id),
            at=pilot.now(),
            comparison_ids=[c["id"] for c in comparable],
            runtime_enabled=False,
        )
        return {**data, "option_decisions": [*data.get("option_decisions", []), entry]}

    return pilot.change(db, actor, sid, pid, cmd, apply, role="owner")
