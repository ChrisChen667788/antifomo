"""Build an approved delivery only through public endpoints with an actual synthetic attachment."""

from base64 import b64encode

from app.services.commercial_r12_success import business_date


def accept_lot(roles, step):
    call, _, _, _, signal = roles
    conditions = {
        "sample_ids": ["control-1"],
        "environment": "隔离联测",
        "script_version": "1.0",
    }
    step(
        "editor",
        "protocol",
        population="接口全检",
        sample_size=1,
        minimum_percent=100,
        sample_name="合成工单队列",
        route="process",
        baseline_minutes=8,
        **conditions,
    )
    step(
        "delivery",
        "sample",
        tested=1,
        passed=1,
        workflow_minutes=6,
        proof="工单 1",
        **conditions,
    )
    step(
        "service",
        "verify_sample",
        tested=1,
        passed=1,
        workflow_minutes=6,
        proof="复验 1",
        **conditions,
    )
    active = step("delivery", "seal")["packets"][-1]["digest"]
    call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + signal["source_id"],
        {
            "name": "隔离采购样本",
            "entry_url": "https://rfp.example",
            "approved_domains": ["rfp.example"],
            "authorization_ref": "owned-sample",
            "kind": "company",
            "status": "active",
            "expected_revision": 1,
            "readable_scope": "body_and_attachments",
        },
    )
    attachment = call(
        "admin",
        "POST",
        "/api/intelligence/signals/" + signal["id"] + "/attachments",
        {
            "revision_id": signal["revision_id"],
            "url": "https://rfp.example/" + active + ".txt",
            "filename": "回执.txt",
            "expected_version": 0,
            "content_base64": b64encode(
                ("模拟代表确认签收。证据包 SHA-256 " + active).encode()
            ).decode(),
        },
    )
    step(
        "admin",
        "receipt",
        contact="模拟代表",
        received_on=str(business_date()),
        attachment_id=attachment["id"],
        file_hash=attachment["sha256"],
        packet_digest=active,
        locator="模拟档案",
        note="隔离签收",
        decision="accepted",
    )
    step(
        "editor",
        "verify_receipt",
        file_hash=attachment["sha256"],
        packet_digest=active,
        finding="核对签收件",
    )
    step(
        "delivery", "drill", rollback_steps="回切备份", result="ready", proof="演练回执"
    )
    step("service", "takeover", runbook="值班记录")
