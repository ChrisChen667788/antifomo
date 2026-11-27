from test_commercial_business import ctx
from test_r5_commercial_journey import team, sample_opportunity


def test_role_evidence_adoption_and_scoped_practice_over_http(team):
    req, ids = team
    sig, opp = sample_opportunity(team)
    path = "/api/commercial/opportunities/" + opp["id"]
    case = {
        "question": "是否投入接口 POC？",
        "requested_roles": ["manager", "sa"],
        "idempotency_key": "question",
    }
    review = req("admin", "POST", path + "/decision-reviews", case)
    assert review.status_code == 200, review.text
    rid = review.json()["id"]
    endpoint = path + "/decision-reviews/" + rid
    assert (
        req(
            "admin",
            "POST",
            path + "/decision-reviews",
            {**case, "question": "是否投入接口 POC?", "idempotency_key": "other"},
        ).status_code
        == 409
    )
    visit = req(
        "admin",
        "POST",
        path + "/meetings",
        {
            "role": "sales",
            "customer_facts": "客户允许在测试环境联调。",
            "unconfirmed": "接口版本待核",
            "next_action": "索取样例",
            "owner_id": ids["editor"],
            "idempotency_key": "meeting",
        },
    ).json()
    opinion = {
        "role": "sa",
        "position": "support",
        "reason": "已有测试授权",
        "references": [{"meeting_id": visit["id"], "meeting_revision": 1}],
        "expected_revision": 1,
        "idempotency_key": "technical",
    }
    first = req("editor", "POST", endpoint + "/opinions", opinion)
    assert first.status_code == 200 and not first.json()["data"]["show_discussion"]
    assert first.json()["data"]["opinions"][0]["evidence_excerpts"] == [
        {"label": "拜访记录 · 第 1 版", "quote": "客户允许在测试环境联调。"}
    ]
    assert (
        req("admin", "POST", endpoint + "/opinions", {**opinion, "expected_revision": 2}).status_code == 403
    )
    decision = {
        "choice": "adopt",
        "reason": "先测试只读接口",
        "next_action": "由架构师与客户复核一份样本",
        "expected_revision": 2,
        "idempotency_key": "adopt",
    }
    assert req("admin", "POST", endpoint + "/decision", decision).status_code == 409
    second = req(
        "admin",
        "POST",
        endpoint + "/opinions",
        {
            "role": "manager",
            "position": "defer",
            "reason": "确认采购窗口后投入",
            "gap": "尚缺明确日期",
            "next_action": "核验采购公开信息",
            "expected_revision": 2,
            "idempotency_key": "manager",
        },
    )
    assert second.status_code == 200 and second.json()["data"]["show_discussion"]
    assert (
        req("editor", "POST", endpoint + "/decision", {**decision, "expected_revision": 3}).status_code == 403
    )
    decision["expected_revision"] = 3
    accepted = req("admin", "POST", endpoint + "/decision", decision)
    assert accepted.status_code == 200, accepted.text
    draft_id = accepted.json()["data"]["decision"]["draft_id"]
    assert (
        req("admin", "POST", endpoint + "/decision", decision).json()["data"]["decision"]["draft_id"]
        == draft_id
    )
    assert [d["id"] for d in req("editor", "GET", path + "/decision-drafts").json()["items"]] == [draft_id]
    assert req("editor", "GET", path + "/playbooks").json()["items"] == []
    assert req("external", "GET", path + "/decision-drafts").status_code == 403
    before = req("admin", "GET", path + "/coaching?role=sales&scenario=first_meeting").json()
    guide = req(
        "editor", "GET", path + "/coaching?role=sa&scenario=objection&meeting_id=" + visit["id"]
    ).json()
    assert before["targets"] != guide["targets"] and guide["meeting_context"]["unconfirmed"] == "接口版本待核"
    result = req(
        "editor",
        "POST",
        path + "/coaching",
        {
            "role": "sa",
            "scenario": "objection",
            "meeting_id": visit["id"],
            "answers": {"data": "已确认测试样本"},
            "idempotency_key": "test",
        },
    ).json()
    assert [v["key"] for v in result["data"]["gaps"]] == ["interface", "acceptance"]
    comment = req(
        "admin",
        "POST",
        path + "/coaching/" + result["id"] + "/comments",
        {
            "field": "interface",
            "comment": "核实 API 版本",
            "expected_revision": 1,
            "idempotency_key": "review",
        },
    )
    assert (
        comment.status_code == 200
        and comment.json()["data"]["manager_comments"][-1]["comment"] == "核实 API 版本"
    )
    assert req("editor", "GET", path + "/coaching/sessions").json()["items"][0]["revision"] == 2


def test_adopted_review_retains_the_original_plan_and_checks_its_source(ctx):
    from uuid import UUID
    from app.api import commercial_advisory as advisory
    from app.schemas.commercial_playbook import PlaybookSave
    from app.services import commercial_playbook as plans, commercial_migration
    from test_commercial_business import opportunity
    from test_commercial_playbook import imported

    db, _space, (owner, sales, *_), *_ = ctx
    deal, *_ = opportunity(ctx)
    oid = UUID(deal["id"])
    batch, item = imported(ctx, "formal-report.json")
    plan = plans.save(
        db, sales, oid, PlaybookSave(migration_item_id=item, expected_revision=0, idempotency_key="original")
    )
    review = advisory.open_review(
        oid,
        advisory.NewReview(
            question="是否调整原计划",
            requested_roles=["manager"],
            base_playbook_id=plan["id"],
            idempotency_key="question",
        ),
        db,
        owner,
    )
    rid = UUID(review["id"])
    advisory.opinion(
        oid,
        rid,
        advisory.Opinion(
            expected_revision=1,
            idempotency_key="opinion",
            role="manager",
            position="support",
            reason="先做样本授权",
            gap="待补样本",
        ),
        db,
        owner,
    )
    decision = advisory.decide(
        oid,
        rid,
        advisory.Decision(
            expected_revision=2,
            idempotency_key="decision",
            choice="adopt",
            reason="已明确负责人",
            next_action="预约授权确认",
        ),
        db,
        owner,
    )
    assert decision["data"]["decision"]["draft_id"] == advisory.drafts(oid, db, owner)["items"][0]["id"]
    draft = advisory.drafts(oid, db, owner)["items"][0]["data"]
    assert draft["base_playbook_id"] == plan["id"] and draft["decision_revision"] == 3
    assert plans.list_plans(db, sales, oid)["items"] == [plan]
    commercial_migration.withdraw(db, owner, batch)
    assert (
        advisory.drafts(oid, db, owner)["items"] == [] and advisory.review_list(oid, db, owner)["items"] == []
    )
