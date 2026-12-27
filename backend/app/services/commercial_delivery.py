"""Post-sale handoff, change control and independently verifiable customer receipts."""

from copy import deepcopy
from datetime import UTC, datetime
from functools import cache
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_bid as bids
from app.services import commercial_business as business
from app.services import commercial_delivery_measure as measure
from app.services import commercial_knowledge as knowledge
from app.services import commercial_intelligence as intelligence
from app.services import commercial_signal_evidence as evidence
from app.services import commercial_signed_handoff as signed
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

KIND = "delivery_project"


class FrozenSourceAccessChanged(HTTPException):
    """A frozen item or its supporting evidence is no longer readable in this scope."""

    def __init__(self, detail: str):
        super().__init__(403, detail)


def now():
    return datetime.now(UTC).isoformat()


def empty(title, owner=None):
    return {
        "title": title,
        "delivery_owner_id": str(owner) if owner else None,
        "status": "pending",
        "items": [],
        "changes": [],
        "acceptance": {},
        "open_issues": [],
        "freezes": {},
    }


def on_win(db, actor, opp):
    """Call before the won-stage transaction commits. No transfer or customer confirmation is inferred."""
    row = WorkRecord(
        id=uuid4(),
        space_id=opp.space_id,
        opportunity_id=opp.id,
        kind=KIND,
        object_key=str(opp.id),
        revision=1,
    )
    db.add(row)
    db.flush()
    db.add(
        WorkRecordRevision(
            record_id=row.id,
            revision=1,
            actor_id=actor.user_id,
            request_key="won-initial-handoff",
            request_digest=digest(["won", str(opp.id)]),
            data=empty(opp.title),
        )
    )


def lookup(db, actor, opp, did, version=None):
    return records.lookup(db, actor, opp.space_id, KIND, did, opp.id, version)


def eligible(db, actor, opp, person):
    business._owner(db, actor, opp.space_id, person)


def lead(db, actor, opp, data):
    if data["delivery_owner_id"] != str(actor.user_id):
        require_role(db, opp.space_id, actor, "owner")


def basis(db, actor, opp, ref, for_use=True):
    if "receipt_id" in ref:
        return signed.resolve(db, actor, opp, ref)["wording"]
    if "entry_id" in ref:
        entry = knowledge.pinned(
            db,
            actor,
            opp.space_id,
            UUID(ref["entry_id"]),
            ref["entry_revision"],
            opportunity_id=opp.id,
            for_use=for_use,
        )
        if entry["data"]["approval"] != "approved":
            raise HTTPException(409, "Handoff requires a reviewed source version")
        return entry["data"]["body"]
    bid = bids.frozen(db, actor, opp.id, UUID(ref["bid_id"]), ref["bid_revision"], for_use=for_use)
    row = next((r for r in bid["data"]["rows"] if r["id"] == ref["row_id"]), None)
    if row is None or row["status"] != "approved":
        raise HTTPException(409, "Select an approved requirement in the frozen package")
    return row["response"]


def item_for(data, iid):
    row = next((r for r in data["items"] if r["id"] == str(iid)), None)
    if not row:
        raise HTTPException(404, "Delivery item not found")
    return row


def basis_visible(db, actor, opp, source):
    try:
        basis(db, actor, opp, source, False)
    except HTTPException as exc:
        if exc.status_code in (403, 404, 409, 410):
            return False
        raise
    return True


def frozen_basis_reader(db, actor, opp):
    """One authenticated project read; each full source pin and audience has its own decision."""

    @cache
    def signed_pins(bid_id):
        try:
            return signed.current_options(db, actor, opp, UUID(bid_id))
        except HTTPException as exc:
            if exc.status_code in (403, 404, 409, 410):
                return {}
            raise

    @cache
    def visible(purpose, pin):
        source = dict(pin)
        if "receipt_id" in source:
            return pin in signed_pins(source["bid_id"])
        return basis_visible(db, actor, opp, source)

    def read(purpose, source):
        return visible(purpose, tuple(sorted(source.items())))

    return read


def readable(db, actor, opp, data, purpose="internal", *, read_basis=None):
    out = deepcopy(data)
    read_basis = read_basis or frozen_basis_reader(db, actor, opp)
    denied = {change["item_id"] for change in out["changes"] if not measure.evidence_visible(db, actor, change)}
    visible = []
    for item in out["items"]:
        if item["id"] in denied:
            continue
        if item["status"] == "excluded":
            continue
        if purpose == "customer" and item["audience"] != "customer":
            continue
        source = item["source"]
        allowed = read_basis(purpose, source)
        if allowed:
            if item.get("site_checks"):
                checked = []
                for check in item["site_checks"]:
                    if check.get("evidence"):
                        try:
                            knowledge.authorize_sources(db, actor, opp.space_id, [check["evidence"]], allow_historical=True)
                        except HTTPException as exc:
                            if exc.status_code in (403, 404, 409, 410):
                                continue
                            raise
                    checked.append(check)
                item["site_checks"] = checked
            visible.append(item)
    ids = {r["id"] for r in visible}
    out["items"] = visible
    out["changes"] = [c for c in out["changes"] if c["item_id"] in ids]
    out["acceptance"] = {k: v for k, v in out["acceptance"].items() if k in ids}
    for item_id, rec in out["acceptance"].items():
        tests = []
        for test in rec.get("tests", []):
            try:
                knowledge.authorize_sources(
                    db, actor, opp.space_id, [test["evidence"]], allow_historical=True
                )
                if test.get("poc_metric"):
                    _test_poc(db, actor, opp, test["poc_metric"], purpose)
                tests.append(test)
            except HTTPException as exc:
                if exc.status_code not in (403, 404, 409, 410):
                    raise
        test_ids = {t["id"] for t in tests}
        rec["tests"] = tests
        receipts = []
        for receipt in rec.get("receipts", []):
            if receipt["test_id"] not in test_ids:
                continue
            try:
                evidence.attachment(db, actor, UUID(receipt["attachment_id"]))
            except HTTPException as exc:
                if exc.status_code in (403, 404):
                    continue
                raise
            receipts.append(receipt)
        rec["receipts"] = receipts
        confirmation = rec.get("active_confirmation")
        if confirmation:
            if confirmation["method"] == "verified_customer_signature":
                supported = json.loads(confirmation["statement"])["test_id"] in test_ids
            else:
                supported = any(receipt["id"] == confirmation.get("receipt_id") for receipt in receipts)
            if not supported:
                rec["active_confirmation"] = None
                item_for(out, item_id)["status"] = "accepted"
                if out["status"] == "accepted":
                    out["status"] = "in_progress"
        if purpose == "customer":
            # Customer package contains accepted facts. Reviewer notes, private excerpts and internal test logs stay with the team.
            rec["tests"] = [{"id": t["id"], "outcome": t["outcome"], "at": t["at"]} for t in tests]
            rec["receipts"] = [
                {
                    "id": r["id"],
                    "signer_name": r["signer_name"],
                    "confirmed_at": r["confirmed_at"],
                    "state": r["state"],
                }
                for r in receipts
                if r["state"] == "verified"
            ]
    out["open_issues"] = [
        {"item_id": r["id"], "title": r["title"], "status": r["status"], "owner_id": r["owner_id"]}
        for r in visible
        if r["status"] != "signed"
    ]
    if purpose == "customer":
        out["changes"] = [
            {k: c[k] for k in ("item_id", "field", "old_value", "new_value", "status")}
            for c in out["changes"]
            if c["status"] == "effective"
        ]
        for row in visible:
            for key in ("source", "source_quote", "review_reason", "previous_submissions", "signed_commitment", "measurement", "site_checks"):
                row.pop(key, None)
        out.pop("freezes", None)
    return out


def projects(db, actor, oid):
    opp = business._opportunity(db, actor, oid)
    return {
        "items": [
            {**v, "data": readable(db, actor, opp, v["data"])}
            for v in records.documents(db, actor, opp.space_id, KIND, oid)
        ]
    }


def create(db, actor, oid, cmd):
    opp = business._opportunity(db, actor, oid, "reviewer")
    if opp.stage != "won":
        raise HTTPException(409, "Win the deal before opening the delivery handoff")
    if actor.user_id not in (opp.owner_id, cmd.delivery_owner_id):
        require_role(db, opp.space_id, actor, "owner")
    eligible(db, actor, opp, cmd.delivery_owner_id)
    existing = db.scalar(
        select(WorkRecord).where(
            WorkRecord.space_id == opp.space_id, WorkRecord.opportunity_id == oid, WorkRecord.kind == KIND
        )
    )
    if existing:
        _, version = lookup(db, actor, opp, existing.id)
        if version.data["delivery_owner_id"]:
            if (version.data["delivery_owner_id"], version.data["title"]) != (
                str(cmd.delivery_owner_id),
                cmd.title,
            ):
                raise HTTPException(409, "The handoff already has a designated delivery lead")
            return {**records.output(existing, version), "data": readable(db, actor, opp, version.data)}
    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=str(oid),
        command=cmd,
        expected=existing.revision if existing else 0,
        create_data=lambda _id, old: empty(cmd.title, cmd.delivery_owner_id),
    )


def mutate(db, actor, oid, did, cmd, apply, *, skill_target=None):
    opp = business._opportunity(db, actor, oid, "reviewer")
    current, _ = lookup(db, actor, opp, did)

    def change(_id, old):
        if not old["delivery_owner_id"]:
            raise HTTPException(409, "Assign the delivery lead first")
        data = deepcopy(old)
        result = apply(opp, data)
        return result

    saved = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=current.object_key,
        command=cmd,
        expected=cmd.expected_revision,
        create_data=change,
        skill_target=skill_target,
    )
    return {**saved, "data": readable(db, actor, opp, saved["data"])}


def signed_candidates(db, actor, oid, did, *, summary=False, after=None, limit=25, detail_key=None):
    from app.services.commercial_list_scope import project_list

    with project_list(db, actor, oid) as window:
        _, version = lookup(db, actor, window.opp, did)
        window.watch(did, version.revision)
        result = signed.list_for_project(db, actor, window.opp, version.data, window=window)
        if summary:
            result["delivery_owner_id"] = version.data["delivery_owner_id"]
        return signed.page(
            result,
            window.scope,
            did,
            version.revision,
            summary=summary,
            after=after,
            limit=limit,
            detail_key=detail_key,
        )


def add_item(db, actor, oid, did, cmd, iid=None):
    def add(opp, data):
        eligible(db, actor, opp, cmd.owner_id)
        if str(actor.user_id) not in (data["delivery_owner_id"], str(opp.owner_id)):
            require_role(db, opp.space_id, actor, "editor")
        ref = cmd.source.model_dump(mode="json")
        replace_id = iid
        if not cmd.acceptance_criteria.strip():
            raise HTTPException(422, "请填写可以实际核对的验收条件")
        if "receipt_id" in ref:
            candidate = signed.resolve(db, actor, opp, ref)
            existing = next((row for row in data["items"] if row["source"] == ref), None)
            if existing and existing["id"] != str(iid):
                if iid or existing["status"] != "excluded":
                    raise HTTPException(409, "这条签发承诺已在交付清单中，请打开原交接项")
                lead(db, actor, opp, data)
                replace_id = existing["id"]
            supplied = getattr(cmd, "expected_sha256", None)
            if supplied and supplied != candidate["sha256"]:
                raise HTTPException(409, "签发稿摘要已变化，请重新核对")
            source = candidate["wording"]
            data_row = {
                "title": candidate["criterion"], "deliverable": source, "owner_id": str(cmd.owner_id),
                "acceptance_criteria": cmd.acceptance_criteria.strip(), "source": ref, "audience": cmd.audience,
                "prerequisites": "", "exclusions": "", "milestone": "", "due_at": None,
                "signed_commitment": {key: candidate[key] for key in
                    ("heading", "requirement_quote", "package_key", "sha256", "signed_at")},
            }
            if cmd.measurement:
                data_row["measurement"] = measure.metric_binding(ref, candidate["sha256"], cmd.measurement)
            quote = source
        else:
            source = basis(db, actor, opp, ref)
            if cmd.source_quote and cmd.source_quote not in source:
                raise HTTPException(422, "The quoted commitment is absent from the reviewed source version")
            if cmd.measurement:
                raise HTTPException(422, "测量方案须关联有效的签发条款")
            data_row = cmd.model_dump(mode="json", exclude={"idempotency_key", "expected_revision", "measurement"})
            quote = cmd.source_quote or source[:2000]
        data_row.update(
            source_quote=quote,
            status="pending",
            revision=1,
            review_reason="",
            submitted_by=str(actor.user_id),
            previous_submissions=[],
        )
        if replace_id:
            prev = item_for(data, replace_id)
            basis(db, actor, opp, prev["source"], False)
            if "receipt_id" in prev["source"] and prev["source"] != ref:
                raise HTTPException(409, "修正交接时须保留原签发子项")
            if prev.get("measurement") and "measurement" not in data_row:
                data_row["measurement"] = prev["measurement"]
            statuses = {"returned"} if iid else {"excluded"}
            if prev["status"] not in statuses:
                raise HTTPException(409, "Only a returned item can be resubmitted")
            data_row.update(
                id=str(replace_id),
                revision=prev["revision"] + 1,
                previous_submissions=[*prev["previous_submissions"], prev["revision"]],
            )
            data["items"][data["items"].index(prev)] = data_row
            if prev["status"] == "excluded":
                data["acceptance"][prev["id"]] = {"tests": [], "receipts": [], "active_confirmation": None}
        else:
            data_row["id"] = str(uuid4())
            if any(r["source"] == ref and r["title"] == cmd.title for r in data["items"]):
                raise HTTPException(409, "An item already maps this promise; edit or resubmit that item")
            data["items"].append(data_row)
            data["acceptance"][data_row["id"]] = {"tests": [], "receipts": [], "active_confirmation": None}
        data["status"] = "in_progress"
        return data

    return mutate(db, actor, oid, did, cmd, add)


def exclude_changed(db, actor, oid, did, iid, cmd):
    def exclude(opp, data):
        lead(db, actor, opp, data)
        row = item_for(data, iid)
        if "receipt_id" not in row["source"] or row["status"] == "excluded":
            raise HTTPException(409, "只能处理待复核的签发承诺")
        if basis_visible(db, actor, opp, row["source"]):
            raise HTTPException(409, "签发依据仍然有效，请在原交接项逐项核对")
        row.update(status="excluded", review_reason=cmd.reason, receiver_id=str(actor.user_id),
                   received_at=now(), revision=row["revision"] + 1)
        return data
    return mutate(db, actor, oid, did, cmd, exclude)


def receive(db, actor, oid, did, iid, cmd):
    def review(opp, data):
        row = item_for(data, iid)
        if str(actor.user_id) != row["owner_id"]:
            lead(db, actor, opp, data)
        basis(db, actor, opp, row["source"])
        if row["status"] != "pending" or cmd.decision not in {"return", "accept"}:
            raise HTTPException(409, "Only pending promises can be accepted or returned")
        row.update(
            status="accepted" if cmd.decision == "accept" else "returned",
            review_reason=cmd.reason,
            receiver_id=str(actor.user_id),
            received_at=now(),
            revision=row["revision"] + 1,
        )
        return data

    return mutate(db, actor, oid, did, cmd, review, skill_target=iid)


def require_scope_evidence(db, actor, data, row):
    if any(c["item_id"] == row["id"] and not measure.evidence_visible(db, actor, c)
           for c in data["changes"]):
        raise HTTPException(409, "范围确认件不可读取，请重新核对")


def change_request(db, actor, oid, did, cmd):
    def propose(opp, data):
        row = item_for(data, cmd.item_id)
        basis(db, actor, opp, row["source"], False)
        if row["status"] not in {"accepted", "signed"} or row[cmd.field] == cmd.new_value:
            raise HTTPException(409, "Choose a changed field in an accepted item")
        require_scope_evidence(db, actor, data, row)
        scope = measure.approved_scope(db, actor, opp, did, row, cmd) if cmd.scope_record_id else {}
        if any(c["item_id"] == row["id"] and c["status"] == "approved"
               and c["item_revision"] == row["revision"] for c in data["changes"]):
            raise HTTPException(409, "已有待客户确认的内部决定")
        data["changes"].append(
            {
                "id": str(uuid4()),
                "item_id": row["id"],
                "field": cmd.field,
                "old_value": row[cmd.field],
                "new_value": cmd.new_value,
                "impact": cmd.impact,
                **{k: getattr(cmd,k) for k in ("effort_days","additional_cost","delay_days","dependencies","acceptance_impact")},
                "requester_id": str(actor.user_id),
                "item_revision": row["revision"],
                "status": "pending",
                "at": now(),
                **scope,
            }
        )
        return data

    return mutate(db, actor, oid, did, cmd, propose)


def decide_change(db, actor, oid, did, cid, cmd):
    def review(opp, data):
        lead(db, actor, opp, data)
        change = next((c for c in data["changes"] if c["id"] == str(cid)), None)
        if not change or change["status"] != "pending" or cmd.decision not in {"approve", "return"}:
            raise HTTPException(409, "Select an open change")
        if change["requester_id"] == str(actor.user_id):
            raise HTTPException(403, "An independent lead must review the change")
        row = item_for(data, change["item_id"])
        require_scope_evidence(db, actor, data, row)
        basis(db, actor, opp, row["source"], False)
        if cmd.decision == "approve" and (row["revision"] != change["item_revision"] or any(
                prior["item_id"]==row["id"] and prior["status"]=="approved"
                and prior["item_revision"]==row["revision"] for prior in data["changes"])):
            raise HTTPException(409, "Baseline changed; review the change against the current item")
        change.update(
            status="approved" if cmd.decision == "approve" else "returned",
            reviewer_id=str(actor.user_id),
            review_reason=cmd.reason,
            reviewed_at=now(),
        )
        return data

    return mutate(db, actor, oid, did, cmd, review)


def confirm_change(db, actor, oid, did, cid, cmd):
    def confirm(opp, data):
        lead(db, actor, opp, data)
        change = next((v for v in data["changes"] if v["id"] == str(cid)), None)
        if not change or change["status"] != "approved":
            raise HTTPException(409, "请先核对本次内部审批")
        row = item_for(data, change["item_id"])
        require_scope_evidence(db, actor, data, row)
        basis(db, actor, opp, row["source"])
        if row["revision"] != change["item_revision"] or cmd.item_revision != row["revision"]:
            raise HTTPException(409, "原范围修订已变化")
        if change["field"] == "acceptance_criteria" and row.get("measurement") and not cmd.measurement:
            raise HTTPException(422, "改变验收条件须同时核对测量方案")
        ref = measure.scope_evidence(db, actor, opp, change, row, cmd)
        if any(c.get("confirmation", {}).get("attachment_id") == ref["attachment_id"]
               and c["item_id"] == row["id"] for c in data["changes"]):
            raise HTTPException(409, "确认件已用于本项的其他修订")
        if cmd.measurement:
            if not row.get("signed_commitment") or change["field"] != "acceptance_criteria":
                raise HTTPException(422, "测量变更须关联签发项验收条件")
            row["measurement"] = measure.metric_binding(row["source"], row["signed_commitment"]["sha256"], cmd.measurement)
        row.update({change["field"]:change["new_value"], "revision":row["revision"]+1, "status":"accepted"})
        change.update(status="effective", confirmation=ref, effective_revision=row["revision"],
                      recorded_by=str(actor.user_id),effective_at=now())
        data["acceptance"][row["id"]]["active_confirmation"] = None
        data["status"]="in_progress"
        return data
    return mutate(db, actor, oid, did, cmd, confirm)


def observe_metric(db, actor, oid, did, iid, cmd):
    def observe(opp, data):
        row=item_for(data, iid)
        basis(db, actor, opp, row["source"])
        if row["status"]!="accepted" or not row.get("measurement"):
            raise HTTPException(409,"请先接收带测量方案的签发项")
        require_scope_evidence(db, actor, data, row)
        plan=row["measurement"]
        status, delta=measure.assessment(db, actor, opp, plan, cmd)
        check={"id":str(uuid4()), "actor_id":str(actor.user_id), "at":now(), "item_revision":row["revision"],
               "environment":cmd.environment, "sample":cmd.sample, "statistic":cmd.statistic,
               "unit":plan["unit"], "observed_value":cmd.observed_value,
               "evidence":cmd.evidence.model_dump(mode="json") if cmd.evidence else None,
               "plan_digest":plan["digest"], "outcome":status, "delta":delta}
        row.setdefault("site_checks",[]).append(check)
        if status in ("pass","fail"):
            data["acceptance"][row["id"]]["tests"].append({
                **check, "environment":cmd.environment, "evidence":cmd.evidence.model_dump(mode="json"),
                "observed":f"{cmd.observed_value:g} {plan['unit']}", "statistic":cmd.statistic})
        return data
    return mutate(db, actor, oid, did, cmd, observe)


def _test_poc(db, actor, opp, pin, purpose):
    from app.api.commercial_poc import pinned_poc

    plan = pinned_poc(db, actor, opp, UUID(str(pin["poc_id"])), pin["revision"], purpose)
    if pin["metric_index"] >= len(plan["measurements"]):
        raise HTTPException(422, "POC metric index is outside that revision")
    return plan, plan["measurements"][pin["metric_index"]]


def field_measurement(db, actor, opp, cmd):
    from app.api.commercial_poc import Measurement
    from pydantic import ValidationError

    pin = cmd.poc_metric.model_dump(mode="json")
    plan, metric = _test_poc(db, actor, opp, pin, "internal")
    value = pin["observed_value"]
    if metric.get("comparison") and metric["comparison"] != pin["comparison"]:
        raise HTTPException(422, "使用已获批准的 POC 指标判定方向")
    try:
        Measurement.model_validate({**metric, "observed": value, "evidence": cmd.evidence})
    except ValidationError as exc:
        raise HTTPException(422, "现场实测值和 POC 单位须共同出现在引用原文中") from exc
    target = metric["threshold"]
    met = {"at_least": value >= target, "at_most": value <= target, "equal": value == target}[
        pin["comparison"]
    ]
    if (cmd.outcome == "pass") != met:
        raise HTTPException(422, "现场判定与所选方向、目标值和实测值不符")
    return {
        **pin,
        "metric": metric["metric"],
        "target": target,
        "unit": metric["unit"],
        "poc_environment": plan["environment"],
        "poc_observed": metric.get("observed"),
        "reviewer_id": plan["reviewer_id"],
        "poc_title": plan["title"],
    }


def test_item(db, actor, oid, did, iid, cmd):
    def save(opp, data):
        row = item_for(data, iid)
        basis(db, actor, opp, row["source"], False)
        if row.get("measurement"):
            raise HTTPException(409, "请按本次承诺的测量方案录入实测值")
        if row["status"] != "accepted":
            raise HTTPException(409, "Accept the scope before recording a test")
        business.validate_ref(db, actor, opp.space_id, cmd.evidence)
        test = cmd.model_dump(mode="json", exclude={"expected_revision", "idempotency_key", "poc_metric"})
        if cmd.poc_metric:
            measured = field_measurement(db, actor, opp, cmd)
            test["poc_metric"] = measured
            value = measured["observed_value"]
            test["observed"] = f"{int(value) if value.is_integer() else value} {measured['unit']}"
        rec = data["acceptance"][row["id"]]
        rec["tests"].append(
            {
                "id": str(uuid4()),
                "actor_id": str(actor.user_id),
                "at": now(),
                "item_revision": row["revision"],
                **test,
            }
        )
        return data

    return mutate(db, actor, oid, did, cmd, save)


def confirmable(db, actor, opp, data, iid):
    item = item_for(data, iid)
    require_scope_evidence(db, actor, data, item)
    basis(db, actor, opp, item["source"], False)
    tests = [t for t in data["acceptance"][item["id"]]["tests"] if t["item_revision"] == item["revision"]]
    if item.get("measurement") and (not tests or not item.get("site_checks")
            or item["site_checks"][-1]["id"] != tests[-1]["id"]
            or item["measurement"]["digest"] != tests[-1].get("plan_digest")):
        raise HTTPException(409,"请先核对当前测量基线及最新待补证项")
    if item["status"] != "accepted" or not tests or tests[-1]["outcome"] != "pass":
        raise HTTPException(409, "The current baseline requires a passing measured test")
    knowledge.authorize_sources(db, actor, opp.space_id, [tests[-1]["evidence"]], allow_historical=True)
    if tests[-1].get("poc_metric"):
        _test_poc(db, actor, opp, tests[-1]["poc_metric"], "internal")
    return item, tests[-1]


def sign_item(data, row, confirmation):
    row["status"] = "signed"
    data["acceptance"][row["id"]]["active_confirmation"] = confirmation
    if data["items"] and all(i["status"] == "signed" for i in data["items"]):
        data["status"] = "accepted"


def receipt(db, actor, oid, did, iid, cmd):
    def add(opp, data):
        item, test = confirmable(db, actor, opp, data, iid)
        attached = evidence.attachment(db, actor, cmd.attachment_id)
        associated = evidence.check_signal(db, actor, UUID(attached["signal_id"]))[0]
        if associated.space_id != opp.space_id or cmd.confirmed_at > datetime.now(UTC):
            raise HTTPException(422, "Receipt must belong to this space and have a past confirmation date")
        if associated.id != opp.signal_id:
            source_notice = intelligence.get_signal(db, actor, associated.id)
            project_notice = intelligence.get_signal(db, actor, opp.signal_id)
            for key in ("buyer", "project_number"):
                source_value = source_notice["facts"].get(key, {}).get("value")
                if not source_value or source_value != project_notice["facts"].get(key, {}).get("value"):
                    raise HTTPException(422, "Receipt belongs to a different customer or project")
        if (
            cmd.quote not in attached["text"]
            or cmd.signer_name not in cmd.quote
            or not any(value in cmd.quote for value in (item["title"], item["deliverable"]))
            or not any(
                word in cmd.quote.casefold()
                for word in (
                    "验收通过",
                    "同意验收",
                    "确认接收",
                    "验收合格",
                    "签收确认",
                    "accepted",
                    "acceptance confirmed",
                )
            )
            or re.search(
                r"未(?:予)?(?:通过|验收|同意|确认)|不同意|不(?:予)?通过|暂缓|not accepted|rejected",
                cmd.quote,
                re.I,
            )
        ):
            raise HTTPException(
                422, "Quote the signer, item and affirmative acceptance from the original bytes"
            )
        rec = data["acceptance"][item["id"]]
        if any(
            r["attachment_id"] == str(cmd.attachment_id)
            and r["quote"] == cmd.quote
            and r["state"] != "returned"
            and r["test_id"] == test["id"]
            for r in rec["receipts"]
        ):
            raise HTTPException(409, "This receipt is already registered")
        rec["receipts"].append(
            {
                "id": str(uuid4()),
                "submitted_by": str(actor.user_id),
                "item_revision": item["revision"],
                "test_id": test["id"],
                "sha256": attached["sha256"],
                "state": "pending_verification",
                **cmd.model_dump(mode="json", exclude={"expected_revision", "idempotency_key"}),
            }
        )
        return data

    return mutate(db, actor, oid, did, cmd, add)


def verify_receipt(db, actor, oid, did, iid, rid, cmd):
    def verify(opp, data):
        require_role(db, opp.space_id, actor, "editor")
        lead(db, actor, opp, data)
        item, test = confirmable(db, actor, opp, data, iid)
        rec = data["acceptance"][item["id"]]
        found = next((r for r in rec["receipts"] if r["id"] == str(rid)), None)
        if (
            not found
            or found["state"] != "pending_verification"
            or cmd.decision not in {"approve", "return"}
        ):
            raise HTTPException(409, "Only a pending receipt can be verified")
        if found["submitted_by"] == str(actor.user_id):
            raise HTTPException(403, "The person recording a receipt cannot independently verify it")
        if test.get("poc_metric") and test["actor_id"] == str(actor.user_id):
            raise HTTPException(403, "An independent colleague must verify this field measurement")
        original = evidence.attachment(db, actor, UUID(found["attachment_id"]))
        if (found["item_revision"], found["test_id"], found["sha256"]) != (
            item["revision"],
            test["id"],
            original["sha256"],
        ):
            raise HTTPException(409, "The receipt was recorded against an older baseline or test")
        found.update(
            state="verified" if cmd.decision == "approve" else "returned",
            verified_by=str(actor.user_id),
            verified_at=now(),
            verification_reason=cmd.reason,
        )
        if cmd.decision == "approve":
            sign_item(
                data,
                item,
                {
                    "method": "independently_verified_external_receipt",
                    "receipt_id": found["id"],
                    "verified_at": found["verified_at"],
                },
            )
        return data

    return mutate(db, actor, oid, did, cmd, verify)


def signer_ids(opp):
    configured = os.environ.get("COMMERCIAL_DELIVERY_SIGNERS_FILE")
    if not configured or not Path(configured).is_file():
        return []
    prefix = f"{opp.space_id}:{opp.id}:"
    result = []
    for line in Path(configured).read_text().splitlines():
        fields = line.strip().split()
        if fields and fields[0].startswith(prefix):
            name = fields[0][len(prefix) :]
            if re.fullmatch(r"[A-Za-z0-9._@-]{1,100}", name):
                result.append(name)
    return sorted(set(result))


def challenge(db, actor, opp, did, data, iid, signer):
    if signer not in signer_ids(opp):
        raise HTTPException(404, "Customer signer is not registered for this project")
    item, test = confirmable(db, actor, opp, data, iid)
    principal = f"{opp.space_id}:{opp.id}:{signer}"
    statement = json.dumps(
        {
            "action": "accept_delivery",
            "namespace": "antifomo-delivery-v1",
            "project": str(did),
            "item": item["id"],
            "item_revision": item["revision"],
            "criteria": item["acceptance_criteria"],
            "deliverable": item["deliverable"],
            "test_id": test["id"],
            "signer_principal": principal,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return {"signer_principal": principal, "statement": statement, "namespace": "antifomo-delivery-v1"}


def verify_signature(db, actor, oid, did, iid, cmd):
    def verify(opp, data):
        expected = challenge(db, actor, opp, did, data, iid, cmd.signer_id)
        ssh = shutil.which("ssh-keygen")
        if not ssh:
            raise HTTPException(503, "Detached-signature verification unavailable")
        with TemporaryDirectory(prefix="antifomo-signature-") as tmp:
            sig = Path(tmp) / "signature"
            sig.write_text(cmd.signature)
            try:
                result = subprocess.run(
                    [
                        ssh,
                        "-Y",
                        "verify",
                        "-f",
                        os.environ["COMMERCIAL_DELIVERY_SIGNERS_FILE"],
                        "-I",
                        expected["signer_principal"],
                        "-n",
                        expected["namespace"],
                        "-s",
                        str(sig),
                    ],
                    input=expected["statement"].encode(),
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise HTTPException(503, "Signature verification unavailable") from exc
        if result.returncode:
            raise HTTPException(422, "Customer signature does not match this item, test and baseline")
        item = item_for(data, iid)
        sign_item(
            data,
            item,
            {
                "method": "verified_customer_signature",
                "signer_id": cmd.signer_id,
                "verified_at": now(),
                "signature": cmd.signature,
                "statement": expected["statement"],
            },
        )
        return data

    return mutate(db, actor, oid, did, cmd, verify)


def freeze(db, actor, oid, did, cmd):
    def create_freeze(opp, data):
        lead(db, actor, opp, data)
        out = readable(db, actor, opp, data, cmd.purpose)
        included = {item["id"] for item in out["items"]}
        if any("receipt_id" in item["source"] and item["status"] != "excluded"
               and (cmd.purpose != "customer" or item["audience"] == "customer")
               and item["id"] not in included for item in data["items"]):
            raise HTTPException(409, "有签发依据已变化的交接项，请交付负责人先复核处置")
        if cmd.purpose in {"customer", "service"} and any(
                "receipt_id" in item["source"] and item["id"] in included and item["status"] not in {"accepted", "signed"}
                for item in data["items"]):
            raise HTTPException(409, "签发承诺仍待交付接收或已退回，请先完成逐项复核")
        if not out["items"]:
            raise HTTPException(409, "No visible delivery items for this purpose")
        if any(
            c["status"] == "pending" and c["item_id"] in {r["id"] for r in out["items"]}
            for c in data["changes"]
        ):
            raise HTTPException(409, "Review pending scope changes before freezing")
        frozen_content = {k: out[k] for k in ("title", "items", "acceptance", "open_issues", "changes")}
        data["freezes"][cmd.purpose] = {
            "revision": cmd.expected_revision + 1,
            "reason": cmd.reason,
            "actor_id": str(actor.user_id),
            "at": now(),
            "item_ids": [r["id"] for r in out["items"]],
            "content_digest": digest(frozen_content),
        }
        return data

    return mutate(db, actor, oid, did, cmd, create_freeze)


def frozen_delivery(db, actor, oid, delivery_id, revision, purpose):
    opp = business._opportunity(db, actor, oid)
    return frozen_for_opportunity(db, actor, opp, delivery_id, revision, purpose)


def frozen_for_opportunity(db, actor, opp, delivery_id, revision, purpose, *, read_basis=None):
    """The caller has read this opportunity with its inherited account and signal permissions."""
    _, saved = lookup(db, actor, opp, delivery_id, revision)
    _, latest = lookup(db, actor, opp, delivery_id)
    return checked_snapshot(
        db, actor, opp, delivery_id, revision, purpose, saved.data, latest.revision, read_basis
    )


def checked_snapshot(db, actor, opp, delivery_id, revision, purpose, data, current_revision, read_basis):
    signature = data["freezes"].get(purpose)
    if not signature or signature["revision"] != revision:
        raise HTTPException(409, "No freeze for this revision and purpose")
    visible = readable(db, actor, opp, data, purpose, read_basis=read_basis)
    if set(signature["item_ids"]) != {r["id"] for r in visible["items"]}:
        raise FrozenSourceAccessChanged("Access to an item in the frozen scope has changed")
    contents = {k: visible[k] for k in ("title", "items", "acceptance", "open_issues", "changes")}
    content_hash = digest(contents)
    if signature.get("content_digest") != content_hash:
        raise FrozenSourceAccessChanged("Access to evidence or receipts in the frozen version has changed")
    return {
        "id": str(delivery_id),
        "opportunity_id": str(opp.id),
        "revision": revision,
        "purpose": purpose,
        "status": "frozen",
        "current": current_revision == revision,
        "content_digest": content_hash,
        **contents,
    }
