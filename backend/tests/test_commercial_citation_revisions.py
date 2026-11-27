from test_r5_commercial_journey import sample_opportunity, team


def test_project_field_can_be_corrected_without_duplicating_its_gap(team):
    request, ids = team
    _signal, opp = sample_opportunity(team)
    root = f"/api/commercial/opportunities/{opp['id']}/citations"
    gap = {
        "field": "接口条件",
        "disposition": "missing",
        "reason": "缺少接口说明",
        "owner_id": ids["editor"],
        "idempotency_key": "new",
    }
    created = request("editor", "POST", root, gap)
    assert created.status_code == 200
    cid = created.json()["id"]
    endpoint = f"{root}/{cid}/revisions"
    change = {
        **gap,
        "disposition": "not_applicable",
        "reason": "确认本期范围不含该接口",
        "expected_revision": 1,
        "idempotency_key": "correct",
    }
    saved = request("editor", "POST", endpoint, change)
    assert saved.status_code == 200, saved.text
    assert saved.json()["id"] == cid and saved.json()["revision"] == 2
    assert request("editor", "POST", endpoint, change).json() == saved.json()
    assert (
        request(
            "editor", "POST", endpoint, {**change, "reason": "过期修改", "idempotency_key": "stale"}
        ).status_code
        == 409
    )
    rows = request("admin", "GET", root).json()["items"]
    assert len(rows) == 1 and rows[0]["data"]["disposition"] == "not_applicable"
    assert (
        request("admin", "GET", "/api/commercial/product-gaps?space_id=" + ids["space"]).json()["items"] == []
    )


def test_revision_pin_obeys_membership_changes_and_current_source_withdrawal(team):
    req, ids = team
    signal, opp = sample_opportunity(team)
    space = ids["space"]
    base = "/api/commercial/knowledge-entries"
    span = signal["spans"][0]
    answer = {
        "space_id": space,
        "opportunity_id": opp["id"],
        "expected_revision": 0,
        "idempotency_key": "k",
        "title": "项目内复核结论",
        "body": "已核客户授权样本",
        "scenario": "联调",
        "product_version": "1.0",
        "usage_scope": "project",
        "expires_at": "2099-01-01T00:00:00Z",
        "sources": [
            {
                "signal_id": signal["id"],
                "revision_id": signal["revision_id"],
                "span_id": span["id"],
                "quote": span["text"],
            }
        ],
    }
    eid = req("editor", "POST", base, answer).json()["id"]
    approval = {
        "space_id": space,
        "opportunity_id": opp["id"],
        "expected_revision": 1,
        "idempotency_key": "approve",
        "decision": "approve",
        "reason": "审过授权",
    }
    assert req("admin", "POST", f"{base}/{eid}/review", approval).is_success
    path = f"/api/commercial/opportunities/{opp['id']}/citations"
    gap = {
        "field": "样本授权",
        "disposition": "missing",
        "reason": "待确认",
        "owner_id": ids["editor"],
        "idempotency_key": "gap",
    }
    cid = req("editor", "POST", path, gap).json()["id"]
    revise = {
        **gap,
        "expected_revision": 1,
        "disposition": "adopted",
        "reason": "核实完成",
        "entry_id": eid,
        "entry_revision": 2,
        "idempotency_key": "adopt",
    }
    assert req("editor", "POST", f"{path}/{cid}/revisions", revise).json()["source"]["revision"] == 2
    member = f"/api/commercial/spaces/{space}/members/{ids['editor']}"
    assert req("admin", "DELETE", member).is_success
    assert req("editor", "GET", path).status_code == 403
    assert req("editor", "POST", f"{path}/{cid}/revisions", revise).status_code == 403
    assert req("admin", "GET", path).json()["items"][0]["source"]["data"]["body"] == answer["body"]
    assert req(
        "admin",
        "POST",
        f"{base}/{eid}/review",
        {**approval, "expected_revision": 2, "decision": "revoke", "idempotency_key": "withdraw"},
    ).is_success
    assert req("admin", "GET", path).json()["items"] == []


def test_approved_case_or_candidate_does_not_satisfy_a_bid_qualification(team):
    req, ids = team
    from test_commercial_meeting_guide import deal

    _, signal, project = deal(
        team,
        "procurement",
        "项目编号：Q-02\n包号：A\n资格要求：提供有效接口授权\n实施案例：已接入上一客户\n资格凭据：合成授权证书 QZ-02",
        "接口采购演练",
        "核实证书",
    )
    space_id, oid = ids["space"], project.rsplit("/", 1)[1]

    def source(phrase):
        span = next(span for span in signal["spans"] if phrase in span["text"])
        return {
            "signal_id": signal["id"],
            "revision_id": signal["revision_id"],
            "span_id": span["id"],
            "quote": span["text"],
        }

    pin = source("资格要求")
    root = "/api/commercial"
    base = f"{root}/opportunities/{oid}/bids"
    bid = req(
        "admin", "POST", base, {"package_key": "A", "title": "测试资格复核", "idempotency_key": "package"}
    ).json()
    row = req(
        "admin",
        "POST",
        f"{base}/{bid['id']}/requirements",
        {
            "expected_revision": 1,
            "idempotency_key": "requirement",
            "label": "项目授权证明",
            "category": "hard_gate",
            "evidence": pin,
            "quote": pin["quote"],
            "owner_id": ids["editor"],
            "reviewer_id": ids["admin"],
        },
    )
    assert row.is_success, row.text
    edit_path = f"{base}/{bid['id']}/requirements/{row.json()['data']['rows'][0]['id']}"
    for label, kind, dtype, ctype in [
        ("历史案例", "knowledge-entries", "case", None),
        ("候选伙伴", "capability-claims", "credential", "candidate"),
        ("已查验证明", "knowledge-entries", "credential", None),
    ]:
        data = {
            "space_id": space_id,
            "opportunity_id": oid,
            "expected_revision": 0,
            "idempotency_key": label,
            "title": label,
            "body": "样本证明来源已核实",
            "usage_scope": "project",
            "scenario": "采购资格",
            "product_version": "1.0",
            "sources": [source("实施案例" if dtype == "case" else "资格凭据")],
            "expires_at": "2099-01-01T00:00:00Z",
            "evidence_type": dtype,
        }
        if ctype:
            data.update(
                subject_name="候选伙伴甲",
                subject_type="partner",
                claim_type=ctype,
                verification_step="核实授权范围",
            )
        entry = req("editor", "POST", f"{root}/{kind}", data)
        assert entry.is_success, entry.text
        eid = entry.json()["id"]
        review = req(
            "admin",
            "POST",
            f"{root}/knowledge-entries/{eid}/review",
            {
                "space_id": space_id,
                "opportunity_id": oid,
                "expected_revision": 1,
                "idempotency_key": "approve",
                "decision": "approve",
                "reason": "核对所列证据类型",
            },
        )
        assert review.is_success, review.text
        result = req(
            "editor",
            "POST",
            edit_path,
            {
                "action": "submit",
                "entry_id": eid,
                "entry_revision": 2,
                "response": "按原件审阅",
                "expected_revision": row.json()["revision"],
                "idempotency_key": label,
            },
        )
        assert result.status_code == (200 if label == "已查验证明" else 422), result.text
