"""Authenticated review of procurement/policy text, revisions and attachment scopes."""

import base64

from test_r5_commercial_journey import team as team  # noqa: F401


def create_material(team, kind, text):
    req, ids = team
    root = "/api/intelligence/sources"
    src = req(
        "admin",
        "POST",
        root,
        {
            "space_id": ids["space"],
            "name": "来源",
            "entry_url": "https://review.example/",
            "approved_domains": ["review.example"],
            "authorization_ref": "合成演练",
            "kind": kind,
            "status": "active",
            "readable_scope": "body_and_attachments",
            "idempotency_key": "source-" + kind,
        },
    )
    assert src.is_success, src.text

    def ingest(body, key, path="a", title="材料"):
        response = req(
            "admin",
            "POST",
            root + "/" + src.json()["id"] + "/imports",
            {
                "title": title,
                "url": "https://review.example/" + path,
                "body": body,
                "authorization_ref": "合成演练",
                "idempotency_key": key,
            },
        )
        assert response.is_success, response.text
        return response.json()["signals"][0]

    orig = ingest(text, "one")
    account = req(
        "admin",
        "POST",
        "/api/commercial/accounts",
        {"space_id": ids["space"], "name": "客户", "signal_ids": [orig["id"]], "idempotency_key": "acc"},
    ).json()
    opp = req(
        "admin",
        "POST",
        "/api/commercial/opportunities",
        {
            "space_id": ids["space"],
            "account_id": account["id"],
            "signal_id": orig["id"],
            "title": "复核项目",
            "owner_id": ids["admin"],
            "next_action": "核对",
            "reason": "材料",
            "idempotency_key": "opp",
        },
    )
    assert opp.is_success, opp.text
    return req, ids, "/api/commercial/opportunities/" + opp.json()["id"], orig, ingest


def ref(signal, text):
    segment = next(s for s in signal["spans"] if text in s["text"])
    return {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "span_id": segment["id"],
        "quote": segment["text"],
    }


def bid_row(req, ids, project, signal, clause, attachment=None):
    res = req(
        "admin", "POST", project + "/bids", {"title": "甲包", "package_key": "A", "idempotency_key": "bid"}
    )
    assert res.is_success, res.text
    bid = res.json()
    source = (
        {"attachment_id": attachment["id"], "page_no": attachment["page_no"]}
        if attachment
        else {"evidence": ref(signal, clause)}
    )
    res = req(
        "admin",
        "POST",
        project + "/bids/" + bid["id"] + "/requirements",
        {
            "label": "验收",
            "quote": clause,
            "category": "document",
            "deadline_kind": "none",
            "owner_id": ids["editor"],
            "reviewer_id": ids["admin"],
            "expected_revision": bid["revision"],
            "idempotency_key": "row",
            **source,
        },
    )
    assert res.is_success, res.text
    row = res.json()["data"]["rows"][0]
    return res.json(), row, project + "/field-checks/bid/" + bid["id"] + "/" + row["id"]


def answer(req, url, value, phrase, field="amount"):
    board = req("admin", "GET", url).json()
    seg = req("admin", "GET", url + "/segments").json()["items"]
    source = next(s for s in seg if phrase in s["text"])
    cmd = {
        "expected_revision": board["revision"],
        "basis_token": board["basis_token"],
        "idempotency_key": "field-" + str(board["revision"]),
        "status": "confirmed",
        "segment_id": source["id"],
        "start": source["start"] + source["text"].index(phrase),
        "quote": phrase,
        "value": value,
    }
    return cmd


def test_bid_fields_honour_reviewer_and_reopen_after_correction(team):
    prefix = "采购人：验收单位\n项目编号：T-100\n包号：A\n"
    req, ids, project, orig, ingest = create_material(team, "procurement", prefix + "最高限价：人民币18万元")
    bid, row, url = bid_row(req, ids, project, orig, "最高限价：人民币18万元")
    first = req("admin", "GET", url).json()
    assert [f["status"] for f in first["fields"]] == ["unreviewed"] * 5
    assert first["candidates"][0]["value"] == "人民币18万元"
    cmd = answer(req, url, "18", "人民币18万元")
    assert req("editor", "POST", url + "/amount", cmd).status_code == 403
    assert req("external", "GET", url + "/segments").status_code in (403, 404)
    assert req("admin", "POST", url + "/amount", {**cmd, "value": "98"}).status_code == 422
    assert req("admin", "POST", url + "/amount", {**cmd, "start": 0}).status_code == 422
    saved = req("admin", "POST", url + "/amount", cmd)
    assert saved.is_success, saved.text
    matched = next(f for f in saved.json()["fields"] if f["key"] == "amount")
    assert (
        matched["status"] == "confirmed"
        and matched["value"] == "18"
        and matched["citation"]["paragraph"] == 4
    )
    assert req("admin", "POST", url + "/amount", cmd).json()["revision"] == 1
    assert req("admin", "POST", url + "/subject", cmd).status_code == 409
    assert req("admin", "GET", project + "/field-checks/summary").json()["confirmed"] == 1
    correction = ingest(prefix + "更正后最高限价为人民币15万元。", "two", "corrected", "更正公告")
    c = ref(correction, "15万元")
    res = req(
        "admin",
        "POST",
        project + "/bids/" + bid["id"] + "/corrections",
        {
            "kind": "requirements",
            "evidence": c,
            "raw_text": c["quote"],
            "affected_row_ids": [row["id"]],
            "expected_revision": bid["revision"],
            "idempotency_key": "correction",
        },
    )
    assert res.is_success, res.text
    revised = req("admin", "GET", url).json()
    old = next(f for f in revised["fields"] if f["key"] == "amount")
    assert old["status"] == "stale" and old["basis"]["revision_id"] == orig["revision_id"]
    assert revised["basis"]["signal_id"] == correction["id"]
    assert req("admin", "POST", url + "/amount", cmd).status_code == 409
    update = answer(req, url, "15", "人民币15万元")
    assert req("admin", "POST", url + "/amount", update).is_success
    missing = {
        "status": "needs_evidence",
        "note": "现行条款尚未列出签署自然人",
        "idempotency_key": "gap",
        "basis_token": revised["basis_token"],
        "expected_revision": 2,
    }
    assert req("editor", "POST", url + "/subject", missing).is_success
    assert req("admin", "GET", project + "/field-checks/summary").json() == {
        "confirmed": 1,
        "stale": 0,
        "needs_evidence": 1,
        "checked_fields": 2,
    }


def test_policy_electronic_signature_and_compound_units_survive_manual_verification(team):
    body = "适用主体：园区企业\n— 18 —\n二期客户签署人林禾已用个人数字证书完成签名。\n折算口径为每标准立方米34.6兆焦。"
    req, _, project, orig, ingest = create_material(team, "policy", body)
    dimensions = ["region", "subject", "industry", "window", "materials"]
    res = req(
        "admin",
        "POST",
        project + "/policy-checks",
        {
            "idempotency_key": "policy",
            "signal_id": orig["id"],
            "revision_id": orig["revision_id"],
            "subject": "申报人",
            "region": "本地",
            "industry": "软件",
            "as_of": "2026-11-19",
            "criteria": [{"dimension": d, "state": "unknown", "reason": "待核"} for d in dimensions],
        },
    )
    assert res.is_success, res.text
    url = project + "/field-checks/policy/" + res.json()["id"] + "/subject"
    for field, value in [("subject", "林禾"), ("unit", "每标准立方米34.6兆焦")]:
        cmd = answer(req, url, value, value, field)
        data = req("admin", "POST", url + "/" + field, cmd)
        assert data.is_success, data.text
        stamped = next(f for f in data.json()["fields"] if f["key"] == field)
        assert stamped["citation"]["page"] == 18 and stamped["citation"]["page_basis"] == "printed"
    changed = ingest(body.replace("34.6", "35.1"), "two")
    assert orig["id"] == changed["id"] and orig["revision_id"] != changed["revision_id"]
    board = req("editor", "GET", url).json()
    assert len([f for f in board["fields"] if f["status"] == "stale"]) == 2
    assert req("external", "GET", url).status_code in (403, 404)


def test_attachment_revision_reopens_fields_and_revocation_hides_them(team):
    req, ids, project, orig, _ = create_material(
        team, "procurement", "采购人：甲方\n项目编号：T-101\n包号：A"
    )
    addr = "/api/intelligence/signals/" + orig["id"] + "/attachments"

    def file(text, idx, authorized=None):
        body = {
            "revision_id": orig["revision_id"],
            "url": "https://review.example/spec.txt",
            "filename": "spec.txt",
            "page_no": 2,
            "content_base64": base64.b64encode(("封皮\f" + text).encode()).decode(),
            "expected_version": idx,
        }
        if authorized:
            body["reader_ids"] = authorized
        res = req("admin", "POST", addr, body)
        assert res.is_success, res.text
        return res.json()

    first = file("资格要求：提交证书\n计量单位：kg/t", 0)
    _, _, url = bid_row(req, ids, project, orig, "资格要求：提交证书", first)
    cmd = answer(req, url, "kg/t", "计量单位：kg/t")
    assert req("admin", "POST", url + "/unit", cmd).is_success
    second = file("资格要求：提交证书\n计量单位：g/t", 1)
    board = req("editor", "GET", url).json()
    unit = next(f for f in board["fields"] if f["key"] == "unit")
    assert (
        unit["status"] == "stale"
        and unit["citation"]["page"] == 2
        and board["basis"]["attachment_id"] == second["id"]
    )
    file("资格要求：提交证书\n计量单位：mg/t", 2, [ids["admin"]])
    denied = req("editor", "GET", url)
    assert denied.status_code in (403, 404) and "kg/t" not in denied.text
    assert req("editor", "GET", project + "/field-checks/summary").json()["checked_fields"] == 0


def test_policy_replaced_and_withdrawn_at_distinct_addresses(team):
    req, _, project, original, ingest = create_material(
        team, "policy", "通知文号：示政〔2026〕12号\n申报主体：注册企业"
    )
    res = req(
        "admin",
        "POST",
        project + "/policy-checks",
        {
            "idempotency_key": "policy",
            "signal_id": original["id"],
            "revision_id": original["revision_id"],
            "subject": "申报人",
            "region": "本地",
            "industry": "软件",
            "as_of": "2026-11-19",
            "criteria": [
                {"dimension": d, "state": "unknown", "reason": "待核"}
                for d in ["region", "subject", "industry", "window", "materials"]
            ],
        },
    )
    assert res.is_success, res.text
    pid = res.json()["id"]
    path = project + "/field-checks/policy-source/" + pid
    fields = project + "/field-checks/policy/" + pid + "/subject"
    cmd = answer(req, fields, "注册企业", "申报主体：注册企业")
    assert req("admin", "POST", fields + "/subject", cmd).is_success
    new = ingest(
        "发文机关：示例办公室\n现行计划文本\n自发布之日起更正示政〔2026〕12号，申报主体调整为本市企业。\n是否废止示政〔2026〕12号仍待讨论。",
        "new",
        "new",
        "申报条件更正公告",
    )

    def replacement(src, text, prev, rev, withdrawn=False):
        return {
            "idempotency_key": "link" + str(rev) + str(withdrawn),
            "expected_revision": rev,
            "prior_revision_id": prev["revision_id"],
            "evidence": ref(src, text),
            "reason": "比对正式修订文本",
            "withdrawn": withdrawn,
        }

    ambiguous = req("admin", "POST", path, replacement(new, "是否废止", original, 0, True))
    assert ambiguous.status_code == 422, ambiguous.text
    link = replacement(new, "自发布之日", original, 0)
    saved = req("admin", "POST", path, link)
    assert saved.is_success, saved.text
    board = req("admin", "GET", fields).json()
    assert board["basis"]["signal_id"] == new["id"] and board["fields"][0]["status"] == "stale"
    assert req("editor", "GET", project + "/policy-checks").json()["items"][0]["needs_source_review"]
    withdrawn = ingest(
        "发文机关：示例办公室\n自今日起废止《申报条件更正公告》，停止原申报安排。",
        "end",
        "end",
        "申报政策废止决定",
    )
    wrong = ingest(
        "发文机关：异地档案处\n自今日起废止《申报条件更正公告》。", "other-office", "mismatched", "同名文件"
    )
    assert req("admin", "POST", path, replacement(wrong, "自今日起", new, 1, True)).status_code == 422
    assert req("admin", "POST", path, replacement(withdrawn, "自今日起", new, 1, True)).is_success
    closed = req("admin", "GET", fields).json()
    assert closed["closed"] and not closed["can_confirm"]
    assert req("admin", "POST", fields + "/subject", answer(req, fields, "废止", "废止")).status_code == 409
    assert req("external", "GET", path).status_code in (403, 404)


def test_unseen_field_registration_on_authentic_http_routes(team):
    import json
    import os
    from pathlib import Path

    docs = json.loads(
        (Path(__file__).parent / "fixtures/commercial_procurement/field-check-independent.json").read_text()
    )
    outcomes = []
    for i, doc in enumerate(docs):
        # Create a new case and notice without prescribing an answer to the retrieval system.
        req, ids = team
        path = "/api/intelligence/sources"
        src = req(
            "admin",
            "POST",
            path,
            {
                "space_id": ids["space"],
                "name": doc["doc"],
                "entry_url": "https://audit.example/",
                "approved_domains": ["audit.example"],
                "authorization_ref": "虚构材料",
                "kind": "procurement",
                "status": "active",
                "idempotency_key": doc["doc"],
            },
        ).json()
        srcaddr = path + "/" + src["id"] + "/imports"
        notice = req(
            "admin",
            "POST",
            srcaddr,
            {
                "title": doc["title"],
                "body": doc["body"],
                "url": "https://audit.example/" + doc["doc"],
                "idempotency_key": doc["doc"],
                "authorization_ref": "虚构材料",
            },
        ).json()["signals"][0]
        acc = req(
            "admin",
            "POST",
            "/api/commercial/accounts",
            {
                "space_id": ids["space"],
                "name": doc["doc"],
                "signal_ids": [notice["id"]],
                "idempotency_key": doc["doc"],
            },
        ).json()
        op = req(
            "admin",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": ids["space"],
                "account_id": acc["id"],
                "signal_id": notice["id"],
                "title": doc["title"],
                "owner_id": ids["admin"],
                "next_action": "阅读附件",
                "reason": "内测",
                "idempotency_key": doc["doc"],
            },
        ).json()
        project = "/api/commercial/opportunities/" + op["id"]
        bid = req(
            "admin",
            "POST",
            project + "/bids",
            {"package_key": "A", "title": doc["title"], "idempotency_key": "bid"},
        ).json()
        for n, job in enumerate(doc["cases"]):
            initial_basis = notice["spans"][0]["text"]
            resp = req(
                "admin",
                "POST",
                project + "/bids/" + bid["id"] + "/requirements",
                {
                    "label": job["question"],
                    "quote": initial_basis,
                    "category": "document",
                    "deadline_kind": "none",
                    "owner_id": ids["editor"],
                    "reviewer_id": ids["admin"],
                    "expected_revision": bid["revision"],
                    "idempotency_key": "row" + str(n),
                    "evidence": ref(notice, initial_basis),
                },
            )
            assert resp.is_success, resp.text
            bid = resp.json()
            row = bid["data"]["rows"][-1]
            url = project + "/field-checks/bid/" + bid["id"] + "/" + row["id"]
            board = req("admin", "GET", url).json()
            assert all(f["status"] == "unreviewed" for f in board["fields"])
            if job["value"] is not None:
                paragraph = next(
                    s
                    for s in req("admin", "GET", url + "/segments").json()["items"]
                    if job["anchor"] in s["text"] and job["value"] in s["text"]
                )
                quote = paragraph["text"]
                cmd = {
                    "status": "confirmed",
                    "expected_revision": 0,
                    "basis_token": board["basis_token"],
                    "idempotency_key": "review",
                    "segment_id": paragraph["id"],
                    "start": paragraph["start"],
                    "quote": quote,
                    "value": job["value"],
                }
            else:
                cmd = {
                    "status": "needs_evidence",
                    "expected_revision": 0,
                    "basis_token": board["basis_token"],
                    "idempotency_key": "gap",
                    "note": "材料未提供与本题主体和口径同时相符的依据",
                }
            saved = req("admin", "POST", url + "/" + job["field"], cmd)
            assert saved.is_success, saved.text
            field = next(f for f in req("editor", "GET", url).json()["fields"] if f["key"] == job["field"])
            assert field["status"] == cmd["status"]
            if job["value"] is not None:
                pin = field["citation"]
                assert doc["body"][pin["start"] : pin["end"]] == pin["quote"] and job["value"] in pin["quote"]
            outcomes.append(
                {
                    "case": doc["doc"] + "-" + str(n + 1),
                    "status": field["status"],
                    "expected_answerable": job["value"] is not None,
                }
            )
    if os.environ.get("AF223_CONTROL_RECEIPT"):
        Path(os.environ["AF223_CONTROL_RECEIPT"]).write_text(
            json.dumps(
                {
                    "status": "passed",
                    "method": "Signed HTTP workflow; scripted reviewer receives manual gold labels, not an automatic answer score.",
                    "cases": outcomes,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
