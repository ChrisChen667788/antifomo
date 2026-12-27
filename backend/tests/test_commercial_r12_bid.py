"""A migrated scratch team edits an actual bid row and signs bytes through the ordinary HTTP entry points."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
import test_r5_commercial_journey as journey
from test_commercial_r7_radar import capture, ok, project, ref, restrict, source

team = journey.team


@pytest.fixture
def workflow(request):
    return build_workflow(request.getfixturevalue("team"))


def build_workflow(context):
    req, people = context
    src = source(context, "procurement")
    supplier = source(context, "policy")
    header = "采购人：示例单位\n统一社会信用代码：91310000000000020X\n项目编号：2026-BOOK\n包号：A\n"
    text = "技术要求：必须提供权限审计报告。"
    cutoff = (datetime.now(UTC) + timedelta(days=10)).strftime("%Y年%m月%d日")
    notice = capture(
        req,
        src,
        "采购招标公告",
        "main",
        header + text + f"\n投标截止时间：{cutoff}10:00（北京时间）",
    )
    proof = capture(
        req,
        supplier,
        "独立测评材料",
        "report",
        "隔离测评：已实测审计和回放，内部资料保密",
    )
    opp = project(context, notice)
    project_url = "/api/commercial/opportunities/" + opp["id"]
    package = ok(
        req(
            "admin",
            "POST",
            project_url + "/bids",
            {"package_key": "A", "title": "审计服务", "idempotency_key": "pkg"},
        )
    )
    bid_url = project_url + "/bids/" + package["id"]
    book_url = project_url + "/response-book/" + package["id"]
    obj = {
        "req": req,
        "people": people,
        "src": src,
        "supplier": supplier,
        "notice": notice,
        "proof": proof,
        "url": book_url,
        "header": header,
        "text": text,
        "op": opp,
    }

    def change_bid(path, body, actor="admin"):
        nonlocal package
        package = ok(
            req(
                actor,
                "POST",
                bid_url + path,
                {
                    **body,
                    "expected_revision": package["revision"],
                    "idempotency_key": str(uuid4()),
                },
            )
        )
        return package

    def read():
        return ok(req("admin", "GET", book_url))

    def send(action, actor="editor", expected=200, **fields):
        v = read()
        body = {
            "action": action,
            "expected_revision": v["revision"],
            "bid_revision": v["bid_revision"],
            "idempotency_key": str(uuid4()),
            **fields,
        }
        response = req(actor, "POST", book_url, body)
        assert response.status_code == expected, response.text
        return response.json()

    obj.update(change_bid=change_bid, read=read, send=send)
    assert read()["coverage"][0]["rows"] == []
    b = change_bid(
        "/requirements",
        {
            "label": "审计材料",
            "category": "hard_gate",
            "quote": text,
            "evidence": ref(notice, text),
            "owner_id": people["editor"],
            "reviewer_id": people["admin"],
        },
    )
    row = b["data"]["rows"][0]["id"]
    row_url = "/requirements/" + row
    change_bid(
        row_url,
        {
            "action": "submit",
            "response": "已提供审计报告",
            "proof_evidence": ref(proof, "已实测"),
        },
        "editor",
    )
    change_bid(row_url, {"action": "approve"})
    change_bid(
        "/decision",
        {"decision": "freeze", "purpose": "bid_response", "reason": "原矩阵已复核"},
    )
    v = read()
    assert v["coverage"][0]["rows"] == [row]
    fields = {
        "row_id": row,
        "source_key": v["rows"][0]["source_keys"][0],
        "quote": text,
        "check": "核实审计",
        "obligation": "required",
    }
    obj.update(row=row, clause=fields)
    return obj


def split_and_review(w):
    send = w["send"]
    cid = send("split", **w["clause"])["criteria"][0]["id"]
    send("assess", target=cid, result="full", note="内评保密", use_row_proof=True)
    send("review", actor="admin", target=cid, decision="accept", reason="复核材料一致")
    return cid


def signed(w):
    send = w["send"]
    cid = split_and_review(w)
    v = send(
        "paragraph",
        criteria=[cid],
        heading="技术响应",
        wording="提交可核验的审计报告。",
    )
    assert v["blockers"] == [], v["blockers"]
    v = send("sign", actor="admin", expected_sha256=v["sha256"])
    return cid, v["receipts"][-1]


def test_clause_gap_clarification_paragraphs_order_and_signed_bytes(workflow):
    w = workflow
    send, req = w["send"], w["req"]
    send("split", expected=422, **{**w["clause"], "quote": "伪造依据"})
    send("split", expected=422, **{**w["clause"], "obligation": "optional"})
    v = send("split", **w["clause"])
    cid = v["criteria"][0]["id"]
    assert v["criteria"][0]["status"] == "unassessed"
    send("assess", target=cid, result="full", note="没有独立证据", expected=422)
    v = send("assess", target=cid, result="partial", note="未验证回放")
    assert any(b["code"] == "partial" for b in v["blockers"])
    send(
        "assign",
        actor="admin",
        target=cid,
        owner_id=w["people"]["editor"],
        due_at=(datetime.now(UTC) - timedelta(hours=1)).isoformat(),
        reason="补送实测记录",
    )
    assert w["read"]()["queue"][0]["overdue"]
    send(
        "remedy",
        actor="admin",
        target=cid,
        result="full",
        note="尝试代办",
        use_row_proof=True,
        expected=403,
    )
    v = send(
        "remedy",
        target=cid,
        result="full",
        note="绝不对外复制的内评备注",
        use_row_proof=True,
    )
    send("review", target=cid, decision="accept", reason="自审", expected=409)
    v = send("review", actor="admin", target=cid, decision="accept", reason="通过")
    assert v["criteria"][0]["ready"] and not v["queue"]
    q = send("ask", target=cid, question="是否接受电子报告？")["questions"][0]
    capture(
        req,
        w["src"],
        "采购更正公告",
        "answer",
        w["header"] + "采购人答复：接受电子报告。",
    )
    v = w["read"]()
    # Only a published, same-lot reply can close the purchaser question.
    send(
        "reply",
        target=q["id"],
        source_key=w["clause"]["source_key"],
        quote=w["text"],
        expected=422,
    )
    key = next(k for k in v["reply_keys"] if "接受电子" in v["sources"][k]["quote"])
    send("reply", target=q["id"], source_key=key, quote="接受电子报告")
    s1 = send(
        "paragraph", criteria=[cid], heading="实施方案", wording="提供审计报告。"
    )["sections"][0]["id"]
    v = send("paragraph", criteria=[cid], heading="交付材料", wording="交付电子报告。")
    s2 = v["sections"][1]["id"]
    send("order", sections=[s1, s1], expected=422)
    v = send("order", sections=[s2, s1])
    assert v["document"].index("交付材料") < v["document"].index("实施方案")
    assert v["citation_count"] == 2 and not v["blockers"], v["blockers"]
    send("sign", expected_sha256=v["sha256"], expected=403)
    send("sign", actor="admin", expected_sha256="0" * 64, expected=409)
    v = send("sign", actor="admin", expected_sha256=v["sha256"])
    receipt = v["receipts"][0]
    assert receipt["valid"]
    path = w["url"] + "/download?receipt_id=" + receipt["id"]
    file = req("editor", "GET", path)
    assert (
        file.status_code == 200 and "attachment" in file.headers["content-disposition"]
    )
    assert (
        sha256(file.content).hexdigest()
        == file.headers["X-Content-SHA256"]
        == receipt["sha256"]
    )
    assert (
        "绝不对外复制" not in file.text
        and "内部资料保密" not in file.text
        and "补送实测" not in file.text
    )
    assert "《采购招标公告》第 1 版，正文第 5 段" in file.text
    assert "《采购更正公告》第 1 版" in file.text
    for private_value in (
        w["notice"]["id"],
        w["notice"]["revision_id"],
        w["notice"]["url"],
        w["proof"]["id"],
        w["proof"]["url"],
        "独立测评材料",
    ):
        assert private_value not in file.text
    assert ok(req("editor", "GET", w["url"] + "/verify/" + receipt["id"]))["valid"]
    assert req("external", "GET", path).status_code == 403
    send("recall", actor="admin", reason="签发撤回")
    assert req("editor", "GET", path).status_code == 409
    assert not ok(req("editor", "GET", w["url"] + "/verify/" + receipt["id"]))["valid"]


def test_rebind_amended_clause_invalidates_review_and_export(workflow):
    w = workflow
    cid, receipt = signed(w)
    notice = capture(
        w["req"],
        w["src"],
        "采购更正公告",
        "change",
        w["header"] + "原要求为必须提供权限审计报告，更正为必须提供第三方签章。",
    )
    pin = ref(notice, "第三方签章")
    w["change_bid"](
        "/corrections",
        {
            "kind": "requirements",
            "raw_text": pin["quote"],
            "evidence": pin,
            "affected_row_ids": [w["row"]],
        },
    )
    v = w["read"]()
    assert v["criteria"][0]["status"] == "changed"
    assert not ok(w["req"]("admin", "GET", w["url"] + "/verify/" + receipt["id"]))[
        "valid"
    ]
    assert (
        w["req"](
            "editor", "GET", w["url"] + "/download?receipt_id=" + receipt["id"]
        ).status_code
        == 409
    )
    w["send"]("rebase", actor="admin", target=cid, **w["clause"], expected=422)
    w["send"](
        "rebase",
        actor="admin",
        target=cid,
        **{
            **w["clause"],
            "source_key": v["rows"][0]["source_keys"][0],
            "quote": "提供权限审计报告",
        },
        expected=422,
    )
    v = w["send"](
        "rebase",
        actor="admin",
        target=cid,
        **{
            **w["clause"],
            "source_key": v["rows"][0]["source_keys"][0],
            "quote": "必须提供第三方签章",
            "check": "核对第三方签字",
        },
    )
    assert v["criteria"][0]["status"] == "unassessed" and any(
        b["code"] == "section_stale" for b in v["blockers"]
    )


def test_replay_foreign_book_and_revoked_proof(workflow):
    w = workflow
    req = w["req"]
    v = w["read"]()
    body = {
        **w["clause"],
        "action": "split",
        "bid_revision": v["bid_revision"],
        "expected_revision": 0,
        "idempotency_key": "same",
    }
    assert ok(req("editor", "POST", w["url"], body))["revision"] == 1
    assert ok(req("editor", "POST", w["url"], body))["revision"] == 1
    assert req("editor", "POST", w["url"], {**body, "check": "改写"}).status_code == 409
    assert (
        req(
            "editor", "POST", w["url"], {**body, "idempotency_key": "another"}
        ).status_code
        == 409
    )
    random = w["url"].rsplit("/", 1)[0] + "/" + str(uuid4())
    assert req("editor", "GET", random).status_code == 404
    restrict(req, w["supplier"])
    assert req("editor", "GET", w["url"]).status_code == 403
    assert req("editor", "POST", w["url"], body).status_code == 403


def test_select_independent_reply_reject_other_lot_and_deadline_sentence(workflow):
    w = workflow
    send = w["send"]
    cid = send("split", **w["clause"])["criteria"][0]["id"]
    q = send("ask", target=cid, question="是否可线上提交")["questions"][0]
    other = capture(
        w["req"],
        w["src"],
        "独立答疑公告",
        "other-lot",
        w["header"].replace("包号：A", "包号：B") + "采购人答复：接受线上提交。",
    )
    right = capture(
        w["req"],
        w["src"],
        "独立答疑公告",
        "this-lot",
        w["header"] + "答疑截止时间：2030年11月30日10:00\n采购人答复：接受线上提交。",
    )
    send(
        "reply",
        target=q["id"],
        evidence=ref(other, "接受线上"),
        quote="接受线上提交",
        expected=422,
    )
    send(
        "reply",
        target=q["id"],
        evidence=ref(right, "答疑截止"),
        quote="答疑截止时间",
        expected=422,
    )
    v = send(
        "reply", target=q["id"], evidence=ref(right, "接受线上"), quote="接受线上提交"
    )
    assert v["questions"][0]["reply"]["revision_id"] == right["revision_id"]


def test_receipt_expires_at_exact_submission_cutoff(workflow, monkeypatch):
    from app.services import commercial_r12_bid as svc

    w = workflow
    _, receipt = signed(w)
    cutoff = datetime.fromisoformat(w["read"]()["clock"])

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cutoff.astimezone(tz)

    monkeypatch.setattr(svc, "datetime", Clock)
    assert not ok(w["req"]("editor", "GET", w["url"] + "/verify/" + receipt["id"]))[
        "valid"
    ]
    assert (
        w["req"](
            "editor", "GET", w["url"] + "/download?receipt_id=" + receipt["id"]
        ).status_code
        == 409
    )


def test_retirement_needs_explicit_row_scoped_amendment(workflow):
    w = workflow
    cid = split_and_review(w)
    w["send"](
        "retire",
        actor="admin",
        target=cid,
        removed_term="权限审计报告",
        source_key=w["clause"]["source_key"],
        quote=w["text"],
        expected=409,
    )
    notice = capture(
        w["req"],
        w["src"],
        "采购更正公告",
        "remove",
        w["header"] + "更正内容：取消提供权限审计报告的要求。",
    )
    pin = ref(notice, "取消提供")
    w["change_bid"](
        "/corrections",
        {
            "kind": "requirements",
            "raw_text": pin["quote"],
            "evidence": pin,
            "affected_row_ids": [w["row"]],
        },
    )
    key = w["read"]()["rows"][0]["source_keys"][0]
    w["send"](
        "retire",
        actor="admin",
        target=cid,
        removed_term="权限审计报告",
        source_key=key,
        quote="权限审计报告",
        expected=422,
    )
    v = w["send"](
        "retire",
        actor="admin",
        target=cid,
        removed_term="权限审计报告",
        source_key=key,
        quote="取消提供权限审计报告的要求",
    )
    assert v["criteria"][0]["status"] == "retired" and not v["criteria"][0]["ready"]
    assert v["sections"] == [] and any(
        b["code"] == "no_sections" for b in v["blockers"]
    )


def test_attachment_second_edition_requires_rebinding_even_if_text_agrees(workflow):
    import base64

    w = workflow
    req, src, signal = w["req"], w["src"], w["notice"]
    ok(
        req(
            "admin",
            "PATCH",
            "/api/intelligence/sources/" + src["id"],
            {
                **src["config"],
                "readable_scope": "body_and_attachments",
                "expected_revision": src["revision"],
            },
        )
    )
    text = "交付明细：需提供验收表。"
    body = {
        "revision_id": signal["revision_id"],
        "url": src["config"]["entry_url"] + "response.txt",
        "filename": "response.txt",
        "expected_version": 0,
        "page_no": 2,
        "content_base64": base64.b64encode(("首页\f" + text).encode()).decode(),
    }
    path = "/api/intelligence/signals/" + signal["id"] + "/attachments"
    file = ok(req("admin", "POST", path, body))
    pkg = w["change_bid"](
        "/requirements",
        {
            "label": "交付明细",
            "category": "document",
            "quote": text,
            "attachment_id": file["id"],
            "page_no": 2,
        },
    )
    rid = pkg["data"]["rows"][-1]["id"]
    v = w["read"]()
    key = next(r for r in v["rows"] if r["id"] == rid)["source_keys"][0]
    fields = {
        "row_id": rid,
        "source_key": key,
        "quote": "提供验收表",
        "check": "准备验收表",
        "obligation": "required",
    }
    c = w["send"]("split", **fields)["criteria"][0]
    assert c["pin"]["attachment_id"] == file["id"] and c["pin"]["page_no"] == 2
    revised = ok(
        req(
            "admin",
            "POST",
            path,
            {
                **body,
                "expected_version": 1,
                "content_base64": base64.b64encode(
                    ("首页\f" + text + " 附负责人签字。").encode()
                ).decode(),
            },
        )
    )
    v = w["read"]()
    assert v["criteria"][0]["status"] == "changed"
    key = next(r for r in v["rows"] if r["id"] == rid)["source_keys"][0]
    c = w["send"](
        "rebase", actor="admin", target=c["id"], **{**fields, "source_key": key}
    )["criteria"][0]
    assert c["pin"]["attachment_id"] == revised["id"] and c["pin"]["version"] == 2
    w["change_bid"](
        "/requirements/" + rid,
        {
            "action": "edit",
            "owner_id": w["people"]["editor"],
            "reviewer_id": w["people"]["admin"],
            "proof_evidence": ref(w["proof"], "已实测"),
        },
    )
    w["send"](
        "assess", target=c["id"], result="full", note="仅限内部复核", use_row_proof=True
    )
    w["send"](
        "review", actor="admin", target=c["id"], decision="accept", reason="有证明"
    )
    doc = w["send"](
        "paragraph", criteria=[c["id"]], heading="交付应答", wording="提供验收表。"
    )["document"]
    assert "《采购招标公告》采购条款附件，附件第 2 版，第 2 页" in doc
    assert (
        revised["id"] not in doc
        and body["filename"] not in doc
        and body["url"] not in doc
    )


def test_withdrawn_knowledge_seals_old_book_and_restarts_from_authorized_package(
    workflow,
):
    w = workflow
    req, send = w["req"], w["send"]
    cid = send("split", **w["clause"])["criteria"][0]["id"]
    root = "/api/commercial/knowledge-entries"
    common = {"space_id": w["people"]["space"], "opportunity_id": w["op"]["id"]}

    def approved(source, needle):
        entry = ok(
            req(
                "editor",
                "POST",
                root,
                {
                    **common,
                    "expected_revision": 0,
                    "idempotency_key": str(uuid4()),
                    "title": "可审计能力",
                    "scenario": "售前选型",
                    "body": "提供验收样张",
                    "product_version": "合成版本",
                    "usage_scope": "project",
                    "expires_at": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
                    "sources": [ref(source, needle)],
                },
            )
        )
        return ok(
            req(
                "admin",
                "POST",
                root + "/" + entry["id"] + "/review",
                {
                    **common,
                    "expected_revision": entry["revision"],
                    "idempotency_key": str(uuid4()),
                    "decision": "approve",
                    "reason": "完成资料核对",
                },
            )
        )

    echoed = approved(w["notice"], "必须提供")
    send(
        "assess",
        target=cid,
        result="full",
        note="引用投标要求",
        entry_id=echoed["id"],
        entry_revision=echoed["revision"],
        expected=422,
    )
    measured = approved(w["proof"], "已实测")
    v = send(
        "assess",
        target=cid,
        result="full",
        note="附验收样张",
        entry_id=measured["id"],
        entry_revision=measured["revision"],
    )
    assert v["criteria"][0]["status"] == "submitted"
    send("review", actor="admin", target=cid, decision="accept", reason="核验")
    prepared = send(
        "paragraph",
        criteria=[cid],
        heading="旧响应",
        wording="此私密措辞只属于已撤回的旧稿",
    )
    receipt = send("sign", actor="admin", expected_sha256=prepared["sha256"])[
        "receipts"
    ][-1]
    recovery_url = w["url"] + "?recovery=true"
    assert not ok(req("editor", "GET", recovery_url))["restart_available"]
    ok(
        req(
            "admin",
            "POST",
            root + "/" + measured["id"] + "/review",
            {
                **common,
                "expected_revision": measured["revision"],
                "idempotency_key": "withdraw",
                "decision": "revoke",
                "reason": "测评材料已撤回",
            },
        )
    )
    assert req("editor", "GET", w["url"]).status_code == 403
    assert (
        req(
            "editor", "GET", w["url"] + "/download?receipt_id=" + receipt["id"]
        ).status_code
        == 403
    )
    eligibility = ok(req("editor", "GET", recovery_url))
    assert (
        set(eligibility) == {"restart_available", "revision", "bid_revision"}
        and eligibility["restart_available"]
    )
    body = {
        "action": "restart",
        "reason": "撤回后重新准备审核材料",
        "confirmation": "封存旧稿并重新建稿",
        "idempotency_key": "restart",
        "expected_revision": eligibility["revision"],
        "bid_revision": eligibility["bid_revision"],
    }
    member = (
        "/api/commercial/spaces/"
        + w["people"]["space"]
        + "/members/"
        + w["people"]["editor"]
    )
    ok(req("admin", "PUT", member, {"role": "reviewer"}))
    assert (
        req("editor", "GET", recovery_url).status_code == 403
        and req("editor", "POST", w["url"], body).status_code == 403
    )
    ok(req("admin", "PUT", member, {"role": "editor"}))
    assert req("external", "GET", recovery_url).status_code == 403
    assert (
        req("editor", "POST", w["url"], {**body, "confirmation": "是"}).status_code
        == 422
    )
    assert req("editor", "POST", w["url"], {**body, "reason": ""}).status_code == 422
    assert (
        req("editor", "POST", w["url"], {**body, "expected_revision": 1}).status_code
        == 409
    )
    assert (
        req("editor", "POST", w["url"], {**body, "bid_revision": 1}).status_code == 409
    )
    fresh = ok(req("editor", "POST", w["url"], body))
    assert (
        fresh["revision"] == eligibility["revision"] + 1
        and fresh["bid_revision"] == eligibility["bid_revision"]
    )
    assert (
        fresh["restart"]["sealed_through"] == eligibility["revision"]
        and fresh["restart"]["by"] == w["people"]["editor"]
    )
    assert fresh["restart"]["reason"] == body["reason"]
    assert (
        fresh["criteria"]
        == fresh["sections"]
        == fresh["questions"]
        == fresh["receipts"]
        == []
    )
    assert measured["id"] not in str(fresh) and receipt["id"] not in str(fresh)
    assert ok(req("editor", "POST", w["url"], body))["revision"] == fresh["revision"]
    for url in (
        w["url"] + "/verify/" + receipt["id"],
        w["url"] + "/download?receipt_id=" + receipt["id"],
    ):
        assert req("admin", "GET", url).status_code == 404
    _, new_receipt = signed(w)
    assert new_receipt["valid"] and new_receipt["id"] != receipt["id"]
    from io import BytesIO
    from zipfile import ZipFile

    archive = req(
        "admin",
        "GET",
        "/api/commercial/spaces/" + w["people"]["space"] + "/pilot/archive",
    )
    assert archive.status_code == 200, archive.text
    with ZipFile(BytesIO(archive.content)) as zipped:
        content = b" ".join(zipped.read(name) for name in zipped.namelist())
    assert (
        receipt["id"].encode() not in content
        and "此私密措辞只属于已撤回的旧稿".encode() not in content
    )
    assert new_receipt["id"].encode() in content
    # A lost underlying source is independently enforced even for a replay of an approved restart.
    restrict(req, w["src"])
    assert req("editor", "GET", recovery_url).status_code == 403
    assert req("editor", "POST", w["url"], body).status_code == 403


def test_old_machine_locator_receipt_lapses_when_external_format_changes(
    workflow, monkeypatch
):
    from app.services import commercial_r12_bid as book

    w = workflow
    with monkeypatch.context() as old:
        old.setattr(book, "DOCUMENT_FORMAT", 1)
        old.setattr(
            book,
            "citation_label",
            lambda ctx, p: (
                f"原文 {p['signal_id']} / 版本 {p['revision_id']} / 段落 {p['span_id']}"
            ),
        )
        _, receipt = signed(w)
        old_file = w["req"](
            "editor", "GET", w["url"] + "/download?receipt_id=" + receipt["id"]
        )
        assert (
            old_file.status_code == 200 and w["notice"]["revision_id"] in old_file.text
        )
    verify = ok(w["req"]("editor", "GET", w["url"] + "/verify/" + receipt["id"]))
    assert not verify["valid"] and verify["sha256"] == receipt["sha256"]
    assert (
        w["req"](
            "editor", "GET", w["url"] + "/download?receipt_id=" + receipt["id"]
        ).status_code
        == 409
    )
    current = w["read"]()
    assert (
        "《采购招标公告》" in current["document"]
        and current["sha256"] != receipt["sha256"]
    )
    fresh = w["send"]("sign", actor="admin", expected_sha256=current["sha256"])[
        "receipts"
    ][-1]
    new_file = w["req"](
        "editor", "GET", w["url"] + "/download?receipt_id=" + fresh["id"]
    )
    assert (
        sha256(new_file.content).hexdigest() == fresh["sha256"]
        and w["notice"]["id"] not in new_file.text
    )
