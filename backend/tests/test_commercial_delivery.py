import base64
from datetime import UTC, datetime, timedelta
from uuid import UUID
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session
from app.models.commercial_business import CommercialOpportunity
from test_r5_commercial_journey import team, sample_opportunity


def test_won_handoff_customer_receipt_and_scoped_export(team, tmp_path, monkeypatch):
    req, ids = team
    signal, opp = sample_opportunity(team)
    space = ids["space"]
    root = "/api/commercial/opportunities/" + opp["id"]
    base = root + "/delivery-projects"
    create = {"delivery_owner_id": ids["admin"], "title": "项目交接", "idempotency_key": "open"}
    assert req("editor", "POST", base, create).status_code == 409
    # Start with a synthetic proposal-stage account in the disposable DB. The won transition and all subsequent operations use HTTP.
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    with Session(engine) as db:
        db.execute(
            update(CommercialOpportunity)
            .where(CommercialOpportunity.id == UUID(opp["id"]))
            .values(stage="proposal")
        )
        db.commit()
    engine.dispose()
    span = signal["spans"][-1]
    ref = {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "span_id": span["id"],
        "quote": span["text"],
    }
    won = req(
        "editor",
        "POST",
        root + "/stage",
        {
            "expected_revision": opp["revision"],
            "stage": "won",
            "reason": "已赢单，等待交付接收",
            "exit_evidence": [ref],
            "idempotency_key": "win",
        },
    )
    assert won.status_code == 200, won.text
    auto = req("admin", "GET", base).json()["items"]
    assert len(auto) == 1 and auto[0]["data"]["status"] == "pending" and auto[0]["data"]["items"] == []
    project = req("admin", "POST", base, create).json()
    assert project["id"] == auto[0]["id"] and req("admin", "POST", base, create).json()["id"] == project["id"]
    path = base + "/" + project["id"]
    body = "提供测试环境的接口联调记录。"
    entry = req(
        "admin",
        "POST",
        "/api/commercial/knowledge-entries",
        {
            "space_id": space,
            "usage_scope": "space",
            "title": "承诺",
            "body": body,
            "scenario": "测试",
            "product_version": "1",
            "owner_id": ids["admin"],
            "sources": [ref],
            "expires_at": (datetime.now(UTC) + timedelta(days=10)).isoformat(),
            "idempotency_key": "promise",
            "expected_revision": 0,
        },
    ).json()
    src = {"entry_id": entry["id"], "entry_revision": 1}
    hand = {
        "title": "接口联调",
        "deliverable": body,
        "owner_id": ids["admin"],
        "prerequisites": "客户提供环境",
        "exclusions": "生产切换",
        "acceptance_criteria": "脱敏环境成功读取十条数据",
        "source": src,
        "audience": "customer",
        "expected_revision": project["revision"],
        "idempotency_key": "add",
    }
    assert req("editor", "POST", path + "/handoffs", hand).status_code == 409
    approved = req(
        "editor",
        "POST",
        f"/api/commercial/knowledge-entries/{entry['id']}/review",
        {
            "space_id": space,
            "decision": "approve",
            "reason": "核实承诺",
            "expected_revision": 1,
            "idempotency_key": "approved",
        },
    ).json()
    hand["source"] = {"entry_id": entry["id"], "entry_revision": approved["revision"]}
    latest = req("editor", "POST", path + "/handoffs", hand)
    assert latest.status_code == 200, latest.text
    project = latest.json()
    item = project["data"]["items"][0]
    iid = item["id"]

    def action(actor, endpoint, data, expected_code=200):
        nonlocal project
        p = {
            **data,
            "expected_revision": project["revision"],
            "idempotency_key": data.get("idempotency_key", endpoint + str(project["revision"])),
        }
        p["idempotency_key"] = p["idempotency_key"][-120:]
        response = req(actor, "POST", path + endpoint, p)
        assert response.status_code == expected_code, response.text
        if expected_code == 200:
            project = response.json()
        return response

    recpath = "/handoffs/" + iid
    action("admin", recpath + "/review", {"decision": "return", "reason": "缺样本"})
    action(
        "editor",
        recpath + "/resubmit",
        {**hand, "prerequisites": "已提供脱敏样本", "idempotency_key": "resubmit"},
    )
    assert project["data"]["items"][0]["id"] == iid
    action("admin", recpath + "/review", {"decision": "accept", "reason": "材料已齐"})
    action(
        "editor",
        "/changes",
        {
            "item_id": iid,
            "field": "acceptance_criteria",
            "new_value": "十条脱敏数据均返回成功",
            "impact": "复测同一批输入",
        },
    )
    cid = project["data"]["changes"][0]["id"]
    action(
        "editor",
        "/changes",
        {
            "item_id": iid,
            "field": "acceptance_criteria",
            "new_value": "三十条样本完成二次验证",
            "impact": "扩大范围",
        },
    )
    competing = project["data"]["changes"][1]["id"]
    action("admin", "/changes/" + cid + "/review", {"decision": "approve", "reason": "同意变更"})
    assert project["data"]["changes"][0]["old_value"] == hand["acceptance_criteria"]
    action("admin", "/changes/" + competing + "/review", {"decision": "approve", "reason": "过期范围"}, 409)
    action("admin", "/changes/" + competing + "/review", {"decision": "return", "reason": "按新基线重新提请"})
    assert project["data"]["changes"][1]["status"] == "returned"
    old = project["data"]["items"][0]["status"]
    acceptance = "/acceptance/" + iid
    action(
        "editor",
        acceptance + "/tests",
        {"environment": "合成预生产环境", "observed": "10/10 返回", "outcome": "pass", "evidence": ref},
    )
    assert old == project["data"]["items"][0]["status"] == "accepted"
    # The source is explicitly licensed for attachments. Scope restricts both original bytes and derived receipt reads.
    src_url = "/api/intelligence/sources"
    source = req("admin", "GET", src_url + "?space_id=" + space).json()[0]
    resp = req(
        "admin",
        "PATCH",
        src_url + "/" + source["id"],
        {
            **source["config"],
            "readable_scope": "body_and_attachments",
            "expected_revision": source["revision"],
        },
    )
    assert resp.status_code == 200, resp.text
    quote = "客户代表刘工确认接口联调验收通过。"
    asset = req(
        "admin",
        "POST",
        "/api/intelligence/signals/" + signal["id"] + "/attachments",
        {
            "revision_id": signal["revision_id"],
            "url": "https://rfp.example/receipt.txt",
            "filename": "receipt.txt",
            "expected_version": 0,
            "reader_ids": [ids["editor"]],
            "content_base64": base64.b64encode(quote.encode()).decode(),
        },
    ).json()
    receipt = {
        "signer_name": "刘工",
        "channel": "signed_document",
        "attachment_id": asset["id"],
        "quote": "销售声称通过",
        "confirmed_at": datetime.now(UTC).isoformat(),
    }
    action("editor", acceptance + "/receipts", receipt, 422)
    action("editor", acceptance + "/receipts", {**receipt, "quote": quote})
    r = project["data"]["acceptance"][iid]["receipts"][0]
    route = acceptance + "/receipts/" + r["id"] + "/review"
    action("editor", route, {"decision": "approve", "reason": "自己确认"}, 403)
    assert project["data"]["items"][0]["status"] == "accepted"
    action("admin", route, {"decision": "approve", "reason": "验收文件与客户签认及本次测试相符"})
    assert project["data"]["items"][0]["status"] == "signed"
    assert (
        project["data"]["acceptance"][iid]["active_confirmation"]["method"]
        == "independently_verified_external_receipt"
    )
    action(
        "editor",
        "/handoffs",
        {**hand, "title": "内部联调脚本", "audience": "internal", "idempotency_key": "private"},
    )
    action("admin", "/freeze", {"purpose": "customer", "reason": "交付客户可见范围"})
    snap = req("admin", "GET", path + "/snapshots/" + str(project["revision"]) + "?purpose=customer")
    assert snap.status_code == 200, snap.text
    customer_snapshot_url = path + "/snapshots/" + str(project["revision"]) + "?purpose=customer"
    assert [i["title"] for i in snap.json()["items"]] == ["接口联调"] and "内部联调脚本" not in snap.text
    outsider = req("external", "GET", "/api/me").json()["user_id"]
    assert req(
        "admin", "PUT", "/api/commercial/spaces/" + space + "/members/" + outsider, {"role": "viewer"}
    ).is_success
    assert req("external", "GET", "/api/intelligence/attachments/" + asset["id"]).status_code == 403
    assert "刘工" not in req("external", "GET", base).text

    assert (
        req(
            "external", "GET", path + "/snapshots/" + str(project["revision"]) + "?purpose=customer"
        ).status_code
        == 403
    )
    # Independently generated synthetic customer key tests the optional cryptographic receipt.
    import shutil
    import subprocess

    ssh = shutil.which("ssh-keygen")
    if ssh:
        private = tmp_path / "synthetic-customer"
        subprocess.run(
            [ssh, "-q", "-t", "ed25519", "-N", "", "-f", str(private)], check=True, capture_output=True
        )
        trust = tmp_path / "scoped-signers"
        trust.write_text(space + ":" + opp["id"] + ":customer-qa " + private.with_suffix(".pub").read_text())
        monkeypatch.setenv("COMMERCIAL_DELIVERY_SIGNERS_FILE", str(trust))
        item2 = next(r for r in project["data"]["items"] if r["audience"] == "internal")
        action("admin", "/handoffs/" + item2["id"] + "/review", {"decision": "accept", "reason": "接收脚本"})
        target = "/acceptance/" + item2["id"]
        action(
            "editor",
            target + "/tests",
            {"environment": "隔离环境", "observed": "10 条通过", "outcome": "pass", "evidence": ref},
        )
        challenge = req("editor", "GET", path + target + "/challenge?signer_id=customer-qa")
        assert challenge.status_code == 200, challenge.text
        action("editor", target + "/confirm", {"signer_id": "customer-qa", "signature": "invalid"}, 422)
        statement = tmp_path / "statement"
        statement.write_bytes(challenge.json()["statement"].encode())
        subprocess.run(
            [ssh, "-Y", "sign", "-f", str(private), "-n", "antifomo-delivery-v1", str(statement)],
            check=True,
            capture_output=True,
        )
        action(
            "editor",
            target + "/confirm",
            {"signer_id": "customer-qa", "signature": statement.with_suffix(".sig").read_text()},
        )
        signed = project["data"]["acceptance"][item2["id"]]["active_confirmation"]
        assert signed["method"] == "verified_customer_signature" and signed["signer_id"] == "customer-qa"

    action("admin", "/freeze", {"purpose": "service", "reason": "交服务人员"})
    service_project = project["revision"]
    pack = req(
        "admin",
        "POST",
        root + "/service-packs",
        {
            "idempotency_key": "service-purpose",
            "purpose": "service",
            "delivery_id": project["id"],
            "delivery_revision": service_project,
            "rollback": "恢复到上一版",
            "open_issues": [],
            "attachments": [],
        },
    )
    assert pack.status_code == 200, pack.text
    base_export = root + "/service-packs/" + pack.json()["id"] + "/export?revision=1&format="
    md = req("admin", "GET", base_export + "markdown")
    word = req("admin", "GET", base_export + "docx")
    assert md.is_success and word.is_success
    from zipfile import ZipFile
    from io import BytesIO
    from xml.etree.ElementTree import fromstring

    document_text = "".join(fromstring(ZipFile(BytesIO(word.content)).read("word/document.xml")).itertext())
    assert md.headers["X-Content-Digest"] == word.headers["X-Content-Digest"]
    assert "外部签收凭据已独立复核" in md.text and "外部签收凭据已独立复核" in document_text
    if ssh:
        assert "客户签名已验证" in md.text and "客户签名已验证" in document_text

    kinds = {
        "solution": ("技术路线与取舍", "路线与依据待补", "验收测试与签认"),
        "poc": ("验证设计与指标实测", "实测结果待补", "运维范围与负责人"),
        "acceptance": ("验收测试与签认", "外部签收凭据已独立复核", "技术路线与取舍"),
        "operations": ("运维范围与负责人", "恢复到上一版", "验收测试与签认"),
    }
    document_digests = set()
    for kind, (heading, expected, excluded) in kinds.items():
        for fmt in ("markdown", "docx"):
            url = base_export + fmt + "&document=" + kind
            res = req("editor", "GET", url)
            assert res.is_success, res.text
            body = res.text if fmt == "markdown" else "".join(
                fromstring(ZipFile(BytesIO(res.content)).read("word/document.xml")).itertext()
            )
            assert heading in body and expected in body and excluded not in body
            assert "附件清单" in body and "恢复到上一版" in body
            assert res.headers["X-Snapshot-Digest"] == pack.json()["content_digest"]
            assert res.headers["X-Snapshot-Digest"] in body and res.headers["X-Content-Digest"] in body
            assert kind + "-" + pack.json()["id"] + "-r1" in res.headers["Content-Disposition"]
            document_digests.add(res.headers["X-Content-Digest"])
            assert req("admin", "GET", url).content == res.content
            assert req("external", "GET", url).status_code == 403
    assert len(document_digests) == 4 and pack.json()["content_digest"] not in document_digests
    for fmt, legacy in (("markdown", md), ("docx", word)):
        explicit = req("admin", "GET", base_export + fmt + "&document=full")
        assert legacy.content == explicit.content
        assert legacy.headers["X-Content-Digest"] == explicit.headers["X-Content-Digest"] == pack.json()["content_digest"]
        assert legacy.headers["Content-Disposition"] == explicit.headers["Content-Disposition"]
    assert req("admin", "GET", base_export + "markdown&document=other").status_code == 422
    assert req("admin", "GET", base_export.replace("revision=1", "revision=999") + "docx&document=poc").status_code == 404

    customer_pack = req("admin", "POST", root + "/service-packs", {
        "idempotency_key": "customer-purpose",
        "purpose": "customer",
        "delivery_id": project["id"],
        "delivery_revision": snap.json()["revision"],
    })
    assert customer_pack.is_success, customer_pack.text
    customer_export = root + "/service-packs/" + customer_pack.json()["id"] + "/export?revision=1&format=markdown"
    for kind in kinds:
        res = req("admin", "GET", customer_export + "&document=" + kind)
        assert res.is_success, res.text
        assert "客户材料" in res.text and "内部联调脚本" not in res.text and "合成预生产环境" not in res.text
        assert "客户可见的冻结版本未收录回退步骤" in res.text
        if kind == "acceptance":
            assert "外部签收凭据已独立复核" in res.text and "10/10 返回" not in res.text

    # With an unchanged frozen acceptance receipt, revoking only a supplemental file
    # hides that package while another package on the same project stays readable.
    attachment_url = "/api/intelligence/signals/" + signal["id"] + "/attachments"
    supplement = {
        "revision_id": signal["revision_id"], "url": "https://rfp.example/manual.txt",
        "filename": "manual.txt", "expected_version": 0, "reader_ids": [ids["editor"]],
        "content_base64": base64.b64encode("隔离演练的运维手册".encode()).decode(),
    }
    manual = req("admin", "POST", attachment_url, supplement)
    assert manual.is_success, manual.text
    private_pack = req("admin", "POST", root + "/service-packs", {
        "idempotency_key": "operations-with-manual", "purpose": "service", "delivery_id": project["id"],
        "delivery_revision": service_project, "rollback": "恢复到上一版",
        "attachments": [{"id": manual.json()["id"], "title": "运维手册"}],
    })
    assert private_pack.is_success, private_pack.text
    manual_export = root + "/service-packs/" + private_pack.json()["id"] + "/export?revision=1&format=markdown&document=operations"
    assert "manual.txt" in req("editor", "GET", manual_export).text
    assert req("admin", "POST", attachment_url, {**supplement, "expected_version": 1, "reader_ids": [ids["admin"]]}).is_success
    locked = req("editor", "GET", manual_export)
    assert locked.status_code == 403 and locked.json()["detail"] == {"code": "commercial_service_pack_source_revoked"}
    assert req("editor", "GET", base_export + "markdown&document=operations").is_success
    assert private_pack.json()["id"] not in [p["id"] for p in req("editor", "GET", root + "/service-packs").json()["items"]]

    redacted = req(
        "admin",
        "POST",
        "/api/intelligence/signals/" + signal["id"] + "/attachments",
        {
            "revision_id": signal["revision_id"],
            "url": "https://rfp.example/receipt.txt",
            "filename": "receipt.txt",
            "expected_version": 1,
            "reader_ids": [ids["admin"]],
            "content_base64": base64.b64encode(quote.encode()).decode(),
        },
    )
    assert redacted.status_code == 200, redacted.text
    assert req("editor", "GET", "/api/intelligence/attachments/" + asset["id"]).status_code == 403
    assert not req("editor", "GET", "/api/intelligence/signals/" + signal["id"] + "/attachments").json()[
        "items"
    ]
    for kind in kinds:
        expired = req("editor", "GET", base_export + "markdown&document=" + kind)
        assert expired.status_code == 403
        assert expired.json()["detail"] == {"code": "commercial_service_pack_source_revoked"}
        assert req("admin", "GET", base_export + "markdown&document=" + kind).is_success
    assert req("editor", "GET", customer_snapshot_url).status_code == 403
    assert "刘工" not in req("editor", "GET", base).text
    assert "刘工" not in req("editor", "GET", path + "/revisions").text
    assert req("admin", "GET", customer_snapshot_url).status_code == 200
    config = req("admin", "GET", src_url + "?space_id=" + space).json()[0]
    narrower = req("admin", "PATCH", src_url + "/" + config["id"], {
        **config["config"], "entry_url": "https://rfp.example/package-a",
        "path_prefixes": ["/package-a", "/receipt.txt"], "expected_revision": config["revision"],
    })
    assert narrower.is_success, narrower.text
    remaining = req("admin", "GET", attachment_url).json()["items"]
    assert {item["filename"] for item in remaining} == {"receipt.txt"}
    assert req("admin", "GET", "/api/intelligence/attachments/" + manual.json()["id"]).status_code == 403
    restricted = req("admin", "GET", manual_export)
    assert restricted.status_code == 403 and restricted.json()["detail"]["code"] == "commercial_service_pack_source_revoked"
    assert req("admin", "GET", base_export + "markdown&document=operations").is_success
    assert req("admin", "DELETE", "/api/commercial/spaces/" + space + "/members/" + ids["editor"]).is_success
    removed = req("editor", "GET", base_export + "markdown&document=operations")
    assert removed.status_code == 403
    assert removed.json()["detail"] != {"code": "commercial_service_pack_source_revoked"}



def test_poc_measurement_matches_number_and_unit_as_a_pair():
    import pytest
    from pydantic import ValidationError
    from uuid import uuid4
    from app.api.commercial_poc import Measurement

    original = "接口延迟（ms）：89.5，吞吐量 25 条/秒；另一个批次的延迟为 0.8 秒。"
    evidence = {"signal_id": uuid4(), "revision_id": uuid4(), "span_id": uuid4(), "quote": original}
    values = dict(metric="接口延迟", threshold=100, evidence=evidence)
    assert Measurement(unit="ms", observed=89.5, **values).observed == 89.5
    assert Measurement(unit="秒", observed=0.8, **values).observed == 0.8
    with pytest.raises(ValidationError):
        Measurement(unit="ms", observed=0.8, **values)
    with pytest.raises(ValidationError):
        Measurement(unit="条", observed=25, **values)


def test_poc_can_record_results_after_planning_without_changing_the_approved_revision(team):
    req, ids = team
    signal, deal = sample_opportunity(team)
    path = "/api/commercial/opportunities/" + deal["id"] + "/pocs"
    original = req(
        "editor",
        "POST",
        path,
        {
            "idempotency_key": "plan",
            "title": "同样本验证",
            "sample": "A组",
            "environment": "预发环境",
            "data_scale": "十条记录",
            "interfaces": "内部查询",
            "compute": "CPU",
            "network": "内网",
            "acceptance": "复测查询时长",
            "rollback": "退回人工核对",
            "owner_id": ids["editor"],
            "scope": "internal",
            "routes": [
                {"route": r, "decision": "deferred", "reason": "待复测"} for r in ("process", "data", "ai")
            ],
            "measurements": [{"metric": "延迟", "threshold": 100, "unit": "ms"}],
        },
    )
    assert original.is_success, original.text
    pid = original.json()["id"]
    review = path + "/" + pid + "/review"
    approved = req(
        "admin", "POST", review, {"expected_revision": 1, "idempotency_key": "review", "reason": "方案已同意"}
    ).json()
    notice = req(
        "admin",
        "POST",
        "/api/intelligence/sources/" + signal["source_id"] + "/imports",
        {
            "idempotency_key": "test-record",
            "url": "https://rfp.example/measure",
            "title": "预发实测回执",
            "body": "同样本延迟为 89.5 ms。",
            "authorization_ref": "owned-sample",
        },
    ).json()["signals"][0]
    part = notice["spans"][0]
    ref = {
        "signal_id": notice["id"],
        "revision_id": notice["revision_id"],
        "span_id": part["id"],
        "quote": part["text"],
    }
    cmd = {
        "metric_index": 0,
        "observed": 89.5,
        "evidence": ref,
        "expected_revision": 2,
        "idempotency_key": "measure",
    }
    endpoint = path + "/" + pid + "/measurements"
    assert req("editor", "POST", endpoint, {**cmd, "observed": 42}).status_code == 422
    saved = req("editor", "POST", endpoint, cmd)
    assert saved.status_code == 200, saved.text
    assert saved.json()["id"] == pid and saved.json()["revision"] == 3
    assert saved.json()["data"]["measurements"][0]["observed"] == 89.5
    assert saved.json()["data"]["status"] == "draft" and "reviewer_id" not in saved.json()["data"]
    assert req("editor", "POST", endpoint, cmd).json()["revision"] == 3
    assert req("editor", "POST", endpoint, {**cmd, "idempotency_key": "stale"}).status_code == 409
    assert approved["revision"] == 2 and approved["data"]["measurements"][0]["observed"] is None
    again = {"expected_revision": 3, "idempotency_key": "review-result", "reason": "实测原文已核"}
    assert req("editor", "POST", review, again).status_code == 403
    assert req("admin", "POST", review, again).json()["data"]["status"] == "approved"
