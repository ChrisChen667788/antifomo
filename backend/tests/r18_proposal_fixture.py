"""Synthetic, project-scoped RFP and independently reviewed competitive evidence."""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from test_commercial_r7_radar import capture, ok, project, ref, source


def scenario(team):
    req, ids = team
    tender, evidence = source(team, "procurement"), source(team, "policy")
    now = datetime.now(UTC)
    cutoff = (now + timedelta(days=8)).strftime("%Y年%m月%d日")
    lines = [
        ("检索响应", "技术要求：必须提供检索服务，P95响应时间不超过200毫秒。"),
        ("离线运行", "技术要求：可选离线检索，本项满分12分。"),
        ("审计导出", "技术要求：可选审计导出，本项满分8分。"),
        ("权限比对", "技术要求：可选权限比对，本项满分7分。"),
    ]
    text = ("采购人：示例单位\n统一社会信用代码：91310000000000020X\n项目编号：2026-EXERCISE\n包号：01\n"
            + "\n".join(line for _, line in lines) + f"\n投标截止时间：{cutoff}10:00（北京时间）")
    notice = capture(req, tender, "采购招标公告", "notice-exercise", text)
    report = capture(req, evidence, "样本测试记录", "local-result", "合成环境已完成检索验证与审计导出。")
    deal = project(team, notice)
    oid, sid = deal["id"], ids["space"]
    endpoint = "/api/commercial/opportunities/" + oid
    packet = ok(req("admin", "POST", endpoint+"/bids", {
        "package_key": "01", "title": "企业检索服务", "idempotency_key": "demo",
    }))
    package = endpoint+"/bids/"+packet["id"]
    url = endpoint+"/response-book/"+packet["id"]

    def change(path, who="admin", **values):
        nonlocal packet
        packet = ok(req(who, "POST", package+path, dict(
            **values, expected_revision=packet["revision"], idempotency_key=str(uuid4()))))

    def read():
        return ok(req("admin", "GET", url))

    def send(action, actor="editor", expected=200, **values):
        view = read()
        body = dict(action=action, bid_revision=view["bid_revision"], expected_revision=view["revision"],
                    idempotency_key=str(uuid4()))
        body.update(values)
        res = req(actor, "POST", url, body)
        assert res.status_code == expected, res.text[:260]
        return res.json()

    for i, (title, quote) in enumerate(lines):
        change("/requirements", label=title, category="scoring" if i else "hard_gate", quote=quote,
               evidence=ref(notice, quote), owner_id=ids["editor"], reviewer_id=ids["admin"])
        key = "/requirements/" + packet["data"]["rows"][i]["id"]
        change(key, "editor", action="submit", response="已有合成测评报告", proof_evidence=ref(report, "检索验证"))
        change(key, action="approve")
    change("/decision", decision="freeze", purpose="bid_response", reason="独立核读")
    rows = read()["rows"]
    targets = []
    for i, (title, quote) in enumerate(lines):
        out = send("split", row_id=rows[i]["id"], source_key=rows[i]["source_keys"][0],
                   quote=quote, obligation="optional" if i else "required", check=title)
        targets.append(out["criteria"][-1]["id"])
    send("assess", target=targets[0], result="full", note="可按实测范围复核", use_row_proof=True)
    send("review", "admin", target=targets[0], decision="accept", reason="已核验原文")
    send("paragraph", heading="检索性能", wording="样本环境 P95 响应时间不超过 0.25 秒。", criteria=[targets[0]])
    send("paragraph", heading="验收方法", wording="按复测记录验收，P95 响应时间不超过 180 毫秒。", criteria=[targets[0]])
    return dict(req=req, targets=targets, read=read, send=send, url=url, deal=deal, ids=ids, source=evidence)


def claim(w, title="离线检索说明", body="支持离线检索。", days=10, approved=True, version="3.1"):
    sid, oid = w["ids"]["space"], w["deal"]["id"]
    req = w["req"]
    source_doc = capture(req, w["source"], title, "compare-"+str(uuid4()), "实验环境：" + body)
    entry = ok(req("editor", "POST", "/api/commercial/capability-claims", {
        "space_id": sid, "opportunity_id": oid, "expected_revision": 0,
        "idempotency_key": str(uuid4()), "title": title, "body": body,
        "scenario": "离线检索", "usage_scope": "project", "product_version": version,
        "expires_at": (datetime.now(UTC) + timedelta(days=days)).isoformat(),
        "sources": [ref(source_doc, body)], "subject_type": "competitor",
        "subject_name": "合成厂商", "claim_type": "public_fact", "limitations": "仅适用于样本环境",
    }))
    if approved:
        ok(req("admin", "POST", "/api/commercial/knowledge-entries/"+entry["id"]+"/review", {
            "space_id": sid, "opportunity_id": oid, "expected_revision": 1, "idempotency_key": str(uuid4()),
            "decision": "approve", "reason": "独立核读了本版适用范围",
        }))
    return entry["id"]
