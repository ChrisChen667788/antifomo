from test_r5_commercial_journey import team


def test_bid_clock_reads_both_chinese_hour_markers_from_procurement_notices():
    from datetime import datetime
    import pytest
    from fastapi import HTTPException
    from app.services.commercial_bid import corrected_deadline

    new_time = datetime.fromisoformat("2026-11-13T09:30:00+08:00")
    old_time = datetime.fromisoformat("2026-11-06T09:30:00+08:00")
    for separator in ("点", "时"):
        quote = f"投标截止时间由2026年11月06日09点30分更正为2026年11月13日09{separator}30分（北京时间）"
        assert corrected_deadline(quote, new_time) == new_time.isoformat()
        with pytest.raises(HTTPException):
            corrected_deadline(quote, old_time)


def test_packages_review_corrections_and_frozen_export(team):
    req, ids = team
    path = "/api/intelligence/sources"
    src = req(
        "admin",
        "POST",
        path,
        {
            "space_id": ids["space"],
            "name": "标书",
            "entry_url": "https://rfp.example/",
            "approved_domains": ["rfp.example"],
            "authorization_ref": "synthetic",
            "kind": "procurement",
            "status": "active",
            "idempotency_key": "source",
        },
    ).json()

    def notice(pkg, label, suffix, text):
        raw = "采购人：示例单位\n项目编号：PROJECT-X\n包号：" + pkg + "\n" + text
        res = req(
            "admin",
            "POST",
            path + "/" + src["id"] + "/imports",
            {
                "title": label,
                "url": "https://rfp.example/" + suffix,
                "body": raw,
                "authorization_ref": "synthetic",
                "idempotency_key": suffix,
            },
        )
        assert res.status_code == 200, res.text
        return res.json()["signals"][0]

    def ref(n, needle):
        span = next(s for s in n["spans"] if needle in s["text"])
        return {
            "signal_id": n["id"],
            "revision_id": n["revision_id"],
            "span_id": span["id"],
            "quote": span["text"],
        }

    original = notice(
        "A", "招标公告", "alpha", "资格要求：提供基础资料\n评分要求：验证数据质量\n提交要求：提供应答文件"
    )
    other = notice("B", "招标公告", "beta", "提交要求：提供运维文档")
    akun = req(
        "admin",
        "POST",
        "/api/commercial/accounts",
        {"space_id": ids["space"], "name": "客户", "signal_ids": [original["id"]], "idempotency_key": "acc"},
    ).json()
    opp = req(
        "admin",
        "POST",
        "/api/commercial/opportunities",
        {
            "space_id": ids["space"],
            "account_id": akun["id"],
            "signal_id": original["id"],
            "title": "采购项目",
            "owner_id": ids["admin"],
            "next_action": "评估资格",
            "reason": "公告",
            "idempotency_key": "opp",
        },
    ).json()
    base = "/api/commercial/opportunities/" + opp["id"] + "/bids"

    def bid(key):
        return req(
            "admin", "POST", base, {"package_key": key, "title": "包 " + key, "idempotency_key": key}
        ).json()

    a, b = bid("A"), bid("B")

    def add(pkg, notice, needle, kind):
        evidence = ref(notice, needle)
        out = req(
            "admin",
            "POST",
            base + "/" + pkg["id"] + "/requirements",
            {
                "label": needle,
                "category": "document",
                "quote": needle,
                "evidence": evidence,
                "deadline_kind": kind,
                "owner_id": ids["editor"],
                "reviewer_id": ids["admin"],
                "expected_revision": pkg["revision"],
                "idempotency_key": needle,
            },
        )
        return out

    assert add(b, original, "应答文件", "submission").status_code == 422
    b = add(b, other, "运维文档", "submission").json()
    a = add(a, original, "数据质量", "question").json()
    a = add(a, original, "应答文件", "submission").json()

    def freeze(data):
        return req(
            "admin",
            "POST",
            base + "/" + data["id"] + "/decision",
            {
                "purpose": "bid_response",
                "decision": "freeze",
                "reason": "定稿",
                "expected_revision": data["revision"],
                "idempotency_key": "freeze" + str(data["revision"]),
            },
        )

    assert freeze(a).status_code == 409
    for r in a["data"]["rows"]:
        addr = base + "/" + a["id"] + "/requirements/" + r["id"]
        s = req(
            "editor",
            "POST",
            addr,
            {
                "action": "submit",
                "response": "已核查文件",
                "expected_revision": a["revision"],
                "idempotency_key": "submit" + r["id"],
            },
        )
        assert s.status_code == 200, s.text
        a = s.json()
        cmd = {
            "action": "approve",
            "expected_revision": a["revision"],
            "idempotency_key": "approve" + r["id"],
        }
        assert req("editor", "POST", addr, cmd).status_code == 409
        a = req("admin", "POST", addr, cmd).json()
    a = freeze(a).json()
    export = base + "/" + a["id"] + "/export?purpose=bid_response&revision=" + str(a["revision"])
    signed = req("admin", "GET", export).json()
    assert signed["current_signature"] and signed["data"] == a["data"]
    correction = notice(
        "A",
        "更正公告",
        "corrected",
        "澄清截止时间由2030年11月28日 12:00更正为2030年11月30日 12:00（北京时间）",
    )
    when = ref(correction, "澄清截止")
    event = {
        "kind": "question",
        "evidence": when,
        "raw_text": when["quote"],
        "at": "2030-11-30T04:00:00Z",
        "expected_revision": a["revision"],
        "idempotency_key": "received",
    }
    addr = base + "/" + a["id"] + "/corrections"
    assert (
        req(
            "admin",
            "POST",
            base + "/" + b["id"] + "/corrections",
            {**event, "expected_revision": b["revision"]},
        ).status_code
        == 422
    )
    old_time = req("admin", "POST", addr, {**event, "at": "2030-11-28T12:00:00+08:00"})
    assert old_time.status_code == 422
    # The visible excerpt may be shortened, but the source still contains a replacement.
    historical = when["quote"].split("更正为")[0]
    clipped = {**event, "raw_text": historical, "evidence": {**when, "quote": historical},
               "at": "2030-11-28T12:00:00+08:00", "idempotency_key": "old-excerpt"}
    assert req("admin", "POST", addr, clipped).status_code == 422
    assert req("admin", "POST", addr, {**event, "at": None}).status_code == 422
    change = req("admin", "POST", addr, event)
    assert change.status_code == 200, change.text
    changed = change.json()
    assert changed["data"]["deadlines"]["question"]["at"] == "2030-11-30T12:00:00+08:00"
    assert [(r["deadline_kind"], r["status"]) for r in changed["data"]["rows"]] == [
        ("question", "needs_review"),
        ("submission", "approved"),
    ]
    assert changed["data"]["approvals"]["bid_response"]["status"] == "needs_review"
    assert req("editor", "GET", export).json()["current_signature"] is False
    retry = req(
        "admin",
        "POST",
        addr,
        {**event, "idempotency_key": "duplicate-pull", "at": "2030-11-30T12:00:00+08:00"},
    ).json()
    assert retry["revision"] == changed["revision"] and len(retry["data"]["reminders"]) == 2
    assert req("external", "GET", export).status_code == 403
    ended = notice("A", "终止公告", "end", "采购终止：需求已取消")
    ev = ref(ended, "采购终止")
    stopped = req(
        "admin",
        "POST",
        addr,
        {
            "kind": "termination",
            "evidence": ev,
            "raw_text": ev["quote"],
            "expected_revision": changed["revision"],
            "idempotency_key": "end",
        },
    )
    assert stopped.json()["data"]["terminated"]
    assert freeze(stopped.json()).status_code == 409


def test_policy_dates_do_not_partially_match_one_another():
    from datetime import date
    from app.api.commercial_policy import date_in_text

    assert date_in_text(date(2030, 1, 30), "受理至2030/01/30")
    assert not date_in_text(date(2030, 1, 3), "受理至2030/1/30")
