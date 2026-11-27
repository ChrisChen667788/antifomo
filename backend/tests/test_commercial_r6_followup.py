from test_r5_commercial_journey import team  # noqa: F401
from test_commercial_pilot import checked


def test_manual_order_cannot_cross_qualification_and_expires_on_new_evidence(team):
    req, ids = team
    sid = ids["space"]

    def post(path, key, **body):
        return checked(req("admin", "POST", path, {"idempotency_key": key, **body}))

    source = post(
        "/api/intelligence/sources",
        "config",
        space_id=sid,
        name="采购",
        kind="company",
        entry_url="https://r6.invalid",
        approved_domains=["r6.invalid"],
        authorization_ref="隔离测试",
        status="active",
        readable_scope="body_and_attachments",
        audience="space",
    )

    def ingest(key, title):
        return post(
            f"/api/intelligence/sources/{source['id']}/imports",
            key,
            title=title,
            body="本项目计划改造企业采购流程，资格尚待确认。",
            url="https://r6.invalid/" + key,
            authorization_ref="测试",
        )["signals"][0]

    signal = ingest("one", "企业数字化")
    account = post(
        "/api/commercial/accounts",
        "account",
        space_id=sid,
        name="企业",
        signal_ids=[signal["id"]],
    )

    def project(key, sig):
        return post(
            "/api/commercial/opportunities",
            key,
            space_id=sid,
            account_id=account["id"],
            signal_id=sig["id"],
            title=key,
            owner_id=ids["admin"],
            next_action="核实资格",
            reason="模拟测试",
        )

    opp = project("项目一", signal)
    other = project("项目二", ingest("two", "第二期企业采购"))
    path = "/api/commercial/opportunities/" + opp["id"] + "/followup-priority"

    def readgroup():
        board = checked(req("admin", "GET", f"/api/commercial/today?space_id={sid}"))
        assert not board["actionable"]
        for item in board["evidence_needed"]:
            assert item["queue_context"] == {"package_number": None, "account_name": "企业"}
        return board["evidence_needed"]

    before = next(i for i in readgroup() if i["id"] == opp["id"])["followup_priority"]
    assert before["customer_fit"] == "unknown" and before["qualification"] == "unknown"
    cmd = {
        "expected_revision": 0,
        "basis": before["basis"],
        "preference": "first",
        "reason": "先找采购核实资格",
        "idempotency_key": "rank",
    }
    saved = checked(req("admin", "POST", path, cmd))
    assert (
        checked(req("admin", "POST", path, cmd))["revision"] == 1 == saved["revision"]
    )
    assert (
        readgroup()[0]["id"] == opp["id"]
        and readgroup()[0]["followup_priority"]["reason"] == cmd["reason"]
    )
    assert req("external", "POST", path, cmd).status_code == 403
    assert (
        req(
            "admin",
            "POST",
            path,
            {**cmd, "idempotency_key": "stale", "reason": "changed"},
        ).status_code
        == 409
    )
    changed = req(
        "admin",
        "PATCH",
        "/api/commercial/opportunities/" + opp["id"],
        {"expected_revision": opp["revision"], "next_action": "改为核实预算"},
    )
    assert changed.is_success, changed.text
    rows = readgroup()
    current = next(i for i in rows if i["id"] == opp["id"])["followup_priority"]
    assert (
        current["requires_review"]
        and current["preference"] == "normal"
        and current["reason"] == ""
    )
    assert (
        req(
            "admin",
            "POST",
            path,
            {**cmd, "idempotency_key": "old-basis", "expected_revision": 1},
        ).status_code
        == 409
    )
    assert other["id"] != opp["id"]
    due = checked(req("admin", "PATCH", "/api/commercial/opportunities/" + other["id"], {
        "expected_revision": other["revision"], "deadline": "2030-01-12T09:00:00+08:00",
    }))
    assert due["deadline"] == "2030-01-12T01:00:00+00:00"
    assert next(i for i in readgroup() if i["id"] == other["id"])["deadline"] == due["deadline"]
