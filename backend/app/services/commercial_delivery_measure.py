"""Field observations and the evidence for a customer-confirmed scope revision."""

import re
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError

from app.services import commercial_business as business
from app.services import commercial_signal_evidence as attachments
from app.services.commercial_runtime import digest


def metric_binding(source, checksum, plan):
    value = plan.model_dump(mode="json")
    return {**value, "digest": digest([source, checksum, value])}


def assessment(db, actor, opp, plan, cmd):
    from app.api.commercial_poc import Measurement

    if cmd.evidence is None:
        return "proof_required", None
    business.validate_ref(db, actor, opp.space_id, cmd.evidence)
    value = cmd.observed_value
    try:
        Measurement(
            metric=plan["metric"],
            threshold=plan["threshold"],
            unit=plan["unit"],
            comparison=plan["comparison"],
            observed=value,
            evidence=cmd.evidence,
        )
    except ValidationError as exc:
        raise HTTPException(422, "实测值与单位须在原文同时出现") from exc
    if (
        cmd.environment.strip() != plan["environment"].strip()
        or cmd.sample.strip() != plan["sample"].strip()
    ):
        return "rebaseline", None
    if cmd.statistic != plan["statistic"]:
        return "incomparable", None
    delta = value - plan["threshold"]
    met = {"at_most": delta <= 0, "at_least": delta >= 0, "equal": delta == 0}[
        plan["comparison"]
    ]
    return "pass" if met else "fail", delta


def contains_quantity(quote, amount, unit):
    terms = re.findall(
        r"(?<![.\d+\-])([+\-]?\d+(?:\.\d+)?)\s*" + re.escape(unit) + r"(?![a-zA-Z0-9])",
        quote,
    )
    return any(float(term) == amount for term in terms)


def scope_evidence(db, actor, opp, change, row, cmd):
    from app.services.commercial_r12_bid import latest_attachment

    raw = attachments.attachment(db, actor, cmd.attachment_id)
    item = latest_attachment(db, actor, str(cmd.attachment_id))
    if item["id"] != str(cmd.attachment_id) or raw["signal_id"] != str(opp.signal_id):
        raise HTTPException(409, "请使用当前项目最新的变更确认件")
    q = cmd.quote
    if (
        q not in raw["text"]
        or cmd.signer_name not in q
        or row["title"] not in q
        or change["new_value"] not in q
        or cmd.confirmed_at > datetime.now(UTC)
        or not re.search(r"同意变更|确认变更|同意新增|确认新增", q)
        or re.search(
            r"未确认|待确认|未同意|不同意|不予|暂缓|不确认|不可|拒绝|暂不|尚未", q
        )
    ):
        raise HTTPException(422, "原件须载明确认人、交付项、变更后的约定和明确同意")
    if cmd.confirmed_at < datetime.fromisoformat(change["reviewed_at"]):
        raise HTTPException(422, "请核对本次内部批准后的客户确认时间")
    if row.get("signed_commitment"):
        package = re.escape(row["signed_commitment"]["package_key"])
        if not re.search(r"标包\s*" + package + r"(?![a-zA-Z0-9_-])", q):
            raise HTTPException(422, "原件须标明所确认的标包")
    for key, unit in (("additional_cost", "元"), ("delay_days", "天")):
        if not (amount := change.get(key)):
            continue
        if not contains_quantity(q, amount, unit):
            raise HTTPException(422, "原件须列明本次新增费用及延期")
    plan = cmd.measurement
    if plan and (
        not contains_quantity(q, plan.threshold, plan.unit) or plan.metric not in q
    ):
        raise HTTPException(422, "请核对本次确认所含的指标、阈值和单位")
    return {
        "attachment_id": str(cmd.attachment_id),
        "version": raw["version"],
        "signer_name": cmd.signer_name,
        "confirmed_at": cmd.confirmed_at.isoformat(),
        "quote": q,
        "scope_digest": digest(
            [change["id"], cmd.item_revision, row["source"], change["new_value"], q]
        ),
    }


def evidence_visible(db, actor, change):
    ref = change.get("confirmation")
    if not ref:
        return True
    try:
        raw = attachments.attachment(
            db, actor, UUID(ref["attachment_id"]), with_content=False
        )
        return raw["version"] == ref["version"] and ref["quote"] in raw["text"]
    except HTTPException as exc:
        if exc.status_code in (403, 404, 409, 410):
            return False
        raise


def approved_scope(db, actor, opp, did, row, cmd):
    """Use the existing independent R9 decision, without a second approval loop."""
    from app.services import commercial_delivery as delivery
    from app.services import commercial_r9_delivery as r9
    from app.services import commercial_work_record as records

    _, version = records.lookup(
        db, actor, opp.space_id, r9.KINDS["scope-change"], cmd.scope_record_id, opp.id
    )
    record = version.data
    scope = record["scope"]
    # The enclosing write has reserved the next delivery revision but not inserted it yet.
    # Read the exact frozen version instead of asking for that in-flight head.
    _, original = delivery.lookup(
        db, actor, opp, UUID(scope["delivery_id"]), scope["revision"]
    )
    frozen = delivery.checked_snapshot(
        db,
        actor,
        opp,
        UUID(scope["delivery_id"]),
        scope["revision"],
        scope["purpose"],
        original.data,
        cmd.expected_revision,
        None,
    )
    source = next((v for v in frozen["items"] if v["id"] == row["id"]), None)
    if (
        scope["delivery_id"] != str(did)
        or scope["item_id"] != row["id"]
        or frozen["content_digest"] != record["scope_digest"]
        or not source
        or source["revision"] != row["revision"]
        or record["impact"] != cmd.impact
        or record["state"] != "approved"
        or record["proposed"] != cmd.new_value
        or record["field"] != cmd.field
        or record["before"] != row[cmd.field]
    ):
        raise HTTPException(409, "内部范围决定与当前变更不匹配")
    review = record["history"][-1]
    return {
        "status": "approved",
        "requester_id": record["author"],
        "reviewer_id": review["actor_id"],
        "reviewed_at": review["at"],
        "review_reason": record["boundary"],
        "scope_record_id": str(cmd.scope_record_id),
        "scope_revision": version.revision,
    }
