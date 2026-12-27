import os
from base64 import b64encode
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from test_commercial_r8_revenue import roles  # noqa: F401
from test_commercial_service_cases import service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401


def test_acceptance_lot_to_field_lesson(roles, team):  # noqa: F811
    call, ids, ticket_path, inp, signal = roles
    root = ticket_path.replace("service-cases", "acceptance-ledger")
    ticket = call(
        "editor",
        "POST",
        ticket_path,
        {**inp, "title": "客户报告连接超时", "idempotency_key": "response"},
    )
    call("external", "GET", root, code=403)
    board = call("admin", "GET", root)
    assert len(board["unmapped"]) == 1 and len(board["tickets"]) == 1
    selected = board["unmapped"][0]
    pin = {
        key: selected[key] for key in ("delivery_id", "revision", "purpose", "item_id")
    }
    create = {
        "scope": pin,
        "title": "联调批次",
        "boundary": "仅沙箱接口",
        "expected_revision": 0,
        "idempotency_key": "lot",
    }
    call("admin", "POST", root, create, 403)
    created = call("editor", "POST", root, create)
    assert call("editor", "POST", root, create) == created
    assert call("admin", "GET", root)["unmapped"] == []
    url = root + "/" + created["id"]
    rev = 1

    def step(name, action, code=200, **params):
        nonlocal rev
        command = dict(
            expected_revision=rev, action=action, idempotency_key=str(uuid4()), **params
        )
        response = call(name, "POST", url, command, code)
        if code == 200:
            assert call(name, "POST", url, command) == response
            rev += 1
            assert rev == response["revision"]
            return response["data"]

    conditions = {
        "sample_ids": [f"S-{i}" for i in range(10)],
        "environment": "沙箱甲",
        "script_version": "3.2",
    }
    values = {**conditions, "tested": 10, "passed": 9, "workflow_minutes": 9}
    args = {
        **conditions,
        "sample_name": "接口样本",
        "baseline_minutes": 8,
        "route": "process",
        "population": "联合验收的十条调用",
        "sample_size": 10,
        "minimum_percent": 90,
    }
    step("editor", "dependency", 422, requirement="账户可登录", owner_id=ids["editor"])
    dep = step(
        "editor", "dependency", requirement="账户可登录", owner_id=ids["delivery"]
    )["dependencies"][0]
    step("editor", "protocol", 409, **args)
    step("editor", "verify_dependency", 403, dependency_id=dep["id"], proof="自行确认")
    step("delivery", "verify_dependency", dependency_id=dep["id"], proof="准入清单§2")
    step("delivery", "protocol", **args)
    step("delivery", "sample", 422, proof="数量不符", **{**values, "tested": 9})
    s = step("delivery", "sample", proof="日志 A 第3行", **{**values, "passed": 8})
    assert s["samples"][0]["percent"] == 80 and s["state"] == "failed"
    step("editor", "seal", 409)
    step("delivery", "correct", cause="并发校验配置", fix="修改连接池")
    pending = step("editor", "retest", proof="日志 B 第3行", **values)
    assert pending["state"] == "verification_pending"
    step("delivery", "verify_sample", 403, proof="整改人自验", **values)
    step("editor", "verify_sample", 403, proof="重跑人自验", **values)
    for patch in (
        {"sample_ids": [*conditions["sample_ids"][:-1], "替换样本"]},
        {"environment": "沙箱乙"},
        {"script_version": "旧版"},
    ):
        step("service", "verify_sample", 409, proof="基线变化", **{**values, **patch})
    step("editor", "seal", 409)
    step(
        "delivery",
        "assign_verifier",
        422,
        verifier_id=ids["editor"],
        reason="重跑人不能复验",
    )
    step(
        "delivery", "assign_verifier", verifier_id=ids["service"], reason="交由服务复验"
    )
    checked = step("service", "verify_sample", proof="服务复验记录", **values)
    assert checked["state"] == "passed" and [
        v["passed"] for v in checked["samples"]
    ] == [8, 9, 9]
    assert checked["samples"][-1]["minutes_saved"] == -1
    sealed = step("delivery", "seal")
    packet = sealed["packets"][0]
    trace_path = ticket_path + "/" + ticket["id"] + "?trace_revision=1"
    trace = call("service", "GET", trace_path)
    runs = trace["batches"][0]["runs"]
    assert len(runs) == 3 and runs[0]["repair_owner"] == ids["delivery"]
    assert [x["independent_pass"] for x in runs] == [False, False, True]
    assert runs[0]["trace_id"] == runs[-1]["trace_id"]
    assert not trace["applies"] and trace["charged_minutes"] is None
    call("external", "GET", trace_path, code=403)
    call("service", "GET", trace_path + "9", code=409)
    original = packet["digest"]
    assert packet["contents"]["samples"][-1]["percent"] == 90
    assert "author" not in str(packet["customer_report"]) and "日志" not in str(
        packet["customer_report"]
    )
    step("delivery", "withdraw", reason="登记原卷撤回")
    step("editor", "protocol", **{**args, "route": "data"})
    step("delivery", "sample", proof="撤回后重新抽验", **{**values, "passed": 10})
    step("delivery", "assign_verifier", verifier_id=ids["editor"], reason="售前核实")
    reassigned = step(
        "delivery", "assign_verifier", verifier_id=ids["service"], reason="原复验人离岗"
    )
    assert reassigned["assignments"][-1]["previous"] == ids["editor"]
    step("editor", "verify_sample", 403, proof="已改派", **values)
    step("service", "verify_sample", proof="接手复验", **values)
    s = step("editor", "seal")
    assert (
        len(s["packets"]) == 2
        and s["packets"][0]["withdrawn"]["actor"] == ids["delivery"]
    )
    active = s["packets"][-1]["digest"]
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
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

    def upload(pin):
        text = "演练项目代表确认签收。证据包 SHA-256 " + pin
        row = call(
            "admin",
            "POST",
            "/api/intelligence/signals/" + signal["id"] + "/attachments",
            {
                "revision_id": signal["revision_id"],
                "url": "https://rfp.example/" + pin + ".txt",
                "filename": "回执.txt",
                "expected_version": 0,
                "content_base64": b64encode(text.encode()).decode(),
            },
        )
        return {
            "attachment_id": row["id"],
            "file_hash": row["sha256"],
            "packet_digest": pin,
            "contact": "演练项目代表",
            "received_on": str(today),
            "locator": "档案演练-03",
            "note": "接口修订后反馈",
            "decision": "accepted",
        }

    old = upload(original)
    step("admin", "receipt", 409, **old)
    step("admin", "receipt", 409, **{**old, "packet_digest": active})
    valid = upload(active)
    awaiting = step("admin", "receipt", **valid)
    assert (
        awaiting["state"] == "receipt_pending"
        and "checked" not in awaiting["packets"][-1]["receipt"]
    )
    file_hash = valid["file_hash"]
    step(
        "editor",
        "verify_receipt",
        409,
        file_hash=file_hash,
        packet_digest=original,
        finding="错包",
    )
    step(
        "editor",
        "verify_receipt",
        422,
        file_hash="0" * 64,
        packet_digest=active,
        finding="错误文件",
    )
    signed = step(
        "editor",
        "verify_receipt",
        file_hash=file_hash,
        packet_digest=active,
        finding="档案原件与本批对应",
    )
    assert signed["state"] == "receipt_checked"
    if out := os.environ.get("AF_RUN_RECEIPT"):
        import json as data_json

        Path(out).write_text(
            data_json.dumps(
                {
                    "runs": checked["samples"],
                    "reassignment": reassigned["assignments"][-1],
                    "current": signed["packets"][-1]["customer_report"],
                    "receipt": signed["packets"][-1]["receipt"],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
    step("service", "takeover", 409, runbook="值守 §2")
    step(
        "delivery",
        "drill",
        rollback_steps="切回旧连接池",
        result="failed",
        proof="切换失败",
    )
    step(
        "delivery",
        "drill",
        rollback_steps="切回旧连接池",
        result="ready",
        proof="切换成功",
    )
    step("service", "takeover", runbook="值守 §2")
    from test_commercial_service_shift import exercise_shift

    exercise_shift(call, ids, ticket_path, inp, signal, {"id": created["id"], "revision": rev})
    step(
        "service",
        "watch",
        ticket={"id": ticket["id"], "revision": 1},
        target_minutes=30,
    )
    opened = ticket["data"]["events"][0]["at"]
    step(
        "service",
        "reply",
        422,
        ticket_id=ticket["id"],
        responded_at=(
            datetime.fromisoformat(opened) - timedelta(seconds=1)
        ).isoformat(),
        proof="时序错误",
    )
    r = step(
        "service",
        "reply",
        ticket_id=ticket["id"],
        responded_at=opened,
        proof="隔离通话记录",
    )
    assert r["watches"][0]["response"]["within_target"]
    obs = {
        "metric": "平均等待",
        "unit": "秒",
        "before": 20,
        "after": 15,
        "direction": "lower",
        "baseline_on": str(today - timedelta(days=8)),
        "observed_on": str(today),
        "proof": "相同端口统计",
    }
    step(
        "delivery",
        "outcome",
        422,
        **{**obs, "observed_on": str(today - timedelta(days=1))},
    )
    assert step("delivery", "outcome", **obs)["outcome"]["relative_percent"] == 25
    step("delivery", "review_outcome", 403, decision="confirm", finding="自评")
    step("editor", "review_outcome", decision="return", finding="补充样本说明")
    zero = step("delivery", "outcome", **{**obs, "before": 0})
    assert zero["outcome"]["relative_percent"] is None
    step("editor", "review_outcome", decision="confirm", finding="复核采样表")
    step(
        "editor",
        "lesson",
        question="第一次拜访应确认哪些边界？",
        rubric="隐藏评分答案-场景、范围和负载",
    )
    learner_board = call("admin", "GET", root)
    assert "隐藏评分答案" not in str(learner_board)
    step("admin", "answer", answer="仅沙箱接口")
    step(
        "editor",
        "coach",
        learner_id=ids["admin"],
        decision="retry",
        feedback="补充负载",
    )
    step("admin", "answer", answer="仅沙箱接口；附并发范围")
    coached = step(
        "editor",
        "coach",
        learner_id=ids["admin"],
        decision="mastered",
        feedback="达到目标",
    )
    assert coached["lesson"]["answers"][-1]["decision"] == "mastered"
    others = call("delivery", "GET", root)["items"][0]["data"]["lesson"]
    assert others["answers"] == [] and "rubric" not in others
    history = call("delivery", "GET", url)
    assert len(history["items"]) == rev and "隐藏评分答案" not in str(history)
    call("external", "GET", url, code=403)
    call(
        "editor",
        "POST",
        url,
        {"action": "seal", "expected_revision": 1, "idempotency_key": "outdated"},
        409,
    )

    def exported_ids():
        import json
        from io import BytesIO
        from zipfile import ZipFile

        raw, _ = team
        response = raw(
            "admin", "GET", f"/api/commercial/spaces/{ids['space']}/pilot/archive"
        )
        assert response.is_success
        with ZipFile(BytesIO(response.content)) as archive:
            manifest = archive.read("manifest.json")
            assert "隐藏评分答案" not in manifest.decode()
            return {obj["id"] for obj in json.loads(manifest)["objects"]}

    assert created["id"] in exported_ids()
    rows = call(
        "admin", "GET", "/api/commercial/knowledge-entries?space_id=" + ids["space"]
    )
    entry = rows[0] if isinstance(rows, list) else rows["items"][0]
    call(
        "admin",
        "POST",
        f"/api/commercial/knowledge-entries/{entry['id']}/review",
        {
            "space_id": ids["space"],
            "decision": "revoke",
            "expected_revision": entry["revision"],
            "reason": "原始凭据作废",
            "idempotency_key": "revoked",
        },
    )
    assert call("service", "GET", root)["items"] == []
    assert created["id"] not in exported_ids()
    raw, _ = team
    assert raw("admin", "GET", url).status_code in (403, 404, 409, 410)


def test_reassign_departed_verifier_preserves_audit_and_independence(roles, tmp_path):  # noqa: F811
    from uuid import UUID

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.models.commercial_identity import CommercialCredential

    call, ids, ticket_path, _, _ = roles
    base = ticket_path.replace("service-cases", "acceptance-ledger")
    scope = call("admin", "GET", base)["unmapped"][0]
    pin = {key: scope[key] for key in ("delivery_id", "revision", "purpose", "item_id")}
    lot = call(
        "editor",
        "POST",
        base,
        {
            "expected_revision": 0,
            "idempotency_key": "lot",
            "scope": pin,
            "title": "现场验收",
            "boundary": "接口",
        },
    )
    url = base + "/" + lot["id"]
    assigned = call(
        "editor",
        "POST",
        url,
        {
            "expected_revision": 1,
            "idempotency_key": "dep",
            "action": "dependency",
            "requirement": "客户开通测试账号",
            "owner_id": ids["delivery"],
        },
    )
    dep = assigned["data"]["dependencies"][0]
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        with Session(engine) as db:
            db.get(CommercialCredential, UUID(ids["delivery"])).is_active = False
            db.commit()
    finally:
        engine.dispose()

    def post(actor, rev, action, code=200, **fields):
        return call(
            actor,
            "POST",
            url,
            dict(
                expected_revision=rev,
                idempotency_key=str(uuid4()),
                action=action,
                **fields,
            ),
            code,
        )

    proof = {"dependency_id": dep["id"], "proof": "隔离环境核对记录"}
    protocol = {
        "population": "本批接口全检",
        "sample_size": 3,
        "minimum_percent": 100,
        "sample_ids": ["一", "二", "三"],
        "sample_name": "三项",
        "environment": "隔离",
        "script_version": "v1",
        "route": "ai",
        "baseline_minutes": 8,
    }
    change = {
        "dependency_id": dep["id"],
        "owner_id": ids["service"],
        "reason": "原核实人已停用，由服务接口人接手",
    }
    post("editor", 2, "protocol", 409, **protocol)
    post("service", 2, "verify_dependency", 403, **proof)
    post("service", 2, "reassign_dependency", 403, **change)
    post("external", 2, "reassign_dependency", 403, **change)
    post("editor", 2, "reassign_dependency", 422, **{**change, "reason": " "})
    for name in ("editor", "delivery", "admin"):
        post(
            "admin", 2, "reassign_dependency", 422, **{**change, "owner_id": ids[name]}
        )
    post("admin", 1, "reassign_dependency", 409, **change)
    command = dict(
        expected_revision=2,
        action="reassign_dependency",
        idempotency_key="replacement",
        **change,
    )
    transferred = call("admin", "POST", url, command)
    assert transferred == call("admin", "POST", url, command)
    new_dep = transferred["data"]["dependencies"][0]
    assert new_dep["owner_id"] == ids["service"] and new_dep["author"] == ids["editor"]
    assert "proof" not in new_dep
    (entry,) = new_dep["reassignments"]
    assert entry == {
        "from_owner_id": ids["delivery"],
        "from_owner_name": "岗位delivery",
        "to_owner_id": ids["service"],
        "to_owner_name": "岗位service",
        "reason": change["reason"],
        "actor_id": ids["admin"],
        "at": entry["at"],
    }
    assert datetime.fromisoformat(entry["at"]).tzinfo
    event = call("editor", "GET", url)["items"][-1]
    assert (
        event["revision"] == 3
        and event["note"] == change["reason"]
        and event["actor_id"] == ids["admin"]
    )
    post("editor", 3, "verify_dependency", 403, **proof)
    post("editor", 3, "protocol", 409, **protocol)
    verified = post("service", 3, "verify_dependency", **proof)
    assert verified["data"]["dependencies"][0]["verifier"] == ids["service"]
    post("admin", 4, "reassign_dependency", 409, **change)
    assert post("editor", 4, "protocol", **protocol)["data"]["state"] == "planned"
