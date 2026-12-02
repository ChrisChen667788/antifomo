from datetime import date, timedelta
from uuid import uuid4

from app.services.commercial_r12_success import business_date, window
from test_commercial_r8_revenue import roles  # noqa: F401
from test_commercial_service_cases import service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401


def setup_plan(actors):
    call, _, ticket_url, case, _ = actors
    root = ticket_url.replace("service-cases", "success-plans")
    ticket = call(
        "editor",
        "POST",
        ticket_url,
        {**case, "idempotency_key": "case", "title": "已上线数据接口"},
    )
    source = {"id": ticket["id"], "revision": ticket["revision"]}
    cmd = {
        "ticket": source,
        "expected_revision": 0,
        "idempotency_key": "success-plan",
        "title": "接口采用与合同续期",
        "commitments": ["全员可登录", "请求稳定"],
    }
    call("external", "GET", root, code=403)
    call("admin", "POST", root, cmd, 403)
    call("service", "POST", root, {**cmd, "commitments": ["重复", "重复"]}, 422)
    call(
        "service",
        "POST",
        root,
        {**cmd, "ticket": {"id": str(uuid4()), "revision": 1}},
        404,
    )
    row = call("service", "POST", root, cmd)
    assert call("service", "POST", root, cmd) == row
    assert len(row["renewal_checklist"]) == 3 and row["delivery_outcomes"] == []
    return root, row


def journey(actors, peer=None):
    """Runs on both isolated SQLite and PostgreSQL through the signed-in team's API."""
    call, ids, *_ = actors
    root, row = setup_plan(actors)
    url = root + "/" + row["id"]
    rev = row["revision"]
    today = business_date()

    def step(name, action, code=200, **args):
        nonlocal rev
        cmd = {
            **args,
            "action": action,
            "idempotency_key": str(uuid4()),
            "expected_revision": rev,
        }
        updated = call(name, "POST", url, cmd, code)
        if code == 200:
            assert call(name, "POST", url, cmd) == updated
            rev += 1
            assert updated["revision"] == rev
            return updated

    a, b = row["data"]["commitments"]
    for item, finding in ((a, "gap"), (b, "met")):
        step(
            "delivery",
            "check",
            item=item["id"],
            finding=finding,
            evidence="隔离核对记录",
        )
    step("service", "targets", adoption=80, reliability=95)

    def observe(day, active, success):
        return {
            "observed_on": str(today - timedelta(days=day)),
            "active": active,
            "eligible": 10,
            "successful": success,
            "requests": 100,
            "evidence": "同一租户按日统计",
        }

    step("service", "observe", 422, **{**observe(3, 5, 96), "eligible": 0})
    p = step("service", "observe", **observe(4, 6, 95))
    assert p["data"]["observations"][-1]["health"] == "red"
    p = step("service", "observe", **observe(3, 7, 96))
    assert p["data"]["observations"][-1]["health"] == "amber"
    step("service", "observe", 422, **observe(3, 8, 99))
    p = step("service", "observe", **observe(2, 8, 99))
    assert p["data"]["observations"][-1]["health"] == "green"
    cal = {
        "expires_on": str(today + timedelta(days=30)),
        "lead_days": 14,
        "notice_days": 30,
        "reference": "隔离合同第八条",
    }
    p = step("admin", "calendar", **cal)
    assert p["window"]["status"] == "open" and p["window"]["days_left"] == 0
    step("delivery", "notice", evidence="已交接到合同到期工作队列")
    step("admin", "acknowledge", evidence="已安排双方确认技术范围")
    p = step(
        "admin",
        "calendar",
        **{**cal, "notice_days": 25, "reference": "隔离合同补充条款"},
    )
    assert "notice" not in p["data"] and p["window"]["days_left"] == 5
    step("service", "notice", evidence="补充条款已同步内部")
    step("admin", "acknowledge", evidence="销售已更新联系计划")
    p = step(
        "service",
        "intervention",
        issue="新增用户未激活",
        measure="发送分岗培训材料",
        owner_id=ids["delivery"],
        due_on=str(today),
    )
    iid = p["data"]["interventions"][0]["id"]
    step("service", "complete", 409, item=iid, result="代填", evidence="无")
    step(
        "service",
        "reassign",
        item=iid,
        owner_id=ids["editor"],
        reason="交付轮岗，转给负责培训的售前",
    )
    step("editor", "complete", item=iid, result="发放材料", evidence="课程列表")
    step("editor", "verify", 409, item=iid, verdict="confirm", reason="自验")
    p = step("service", "verify", item=iid, verdict="return", reason="补充客户练习签到")
    assert p["data"]["interventions"][0]["status"] == "returned"
    step("editor", "complete", item=iid, result="补充签到", evidence="签到表第4页")
    p = step("service", "verify", item=iid, verdict="confirm", reason="已逐项核对")
    assert len(p["data"]["interventions"][0]["attempts"]) == 2
    p = step("delivery", "value", conclusion="同一租户采用增加，请求成功率稳定")
    assert (
        p["data"]["value"]["adoption_change"] == 20
        and p["data"]["value"]["reliability_change"] == 4
    )
    step("editor", "review_value", verdict="return", reason="补充采用范围")
    step("delivery", "value", conclusion="范围为本批十个可用席位")
    step("editor", "review_value", verdict="confirm", reason="对照相同总体")
    p = step("service", "observe", **observe(1, 9, 98))
    assert (
        p["data"]["value"]["status"] == "superseded" and "propose" not in p["actions"]
    )
    step("delivery", "value", conclusion="新观察纳入比较")
    step("editor", "review_value", verdict="confirm", reason="新一期已纳入")
    step("admin", "propose", 409, choice="renew", reason="仍有承诺缺口")
    step("admin", "propose", choice="adjust", reason="建议调整账号开通条件")
    step("service", "review_decision", verdict="return", reason="需要更清楚的范围")
    step("admin", "propose", choice="adjust", reason="明确新账号激活时间与责任")
    p = step("delivery", "review_decision", verdict="confirm", reason="可进入内部交接")
    assert p["data"]["stage"] == "decided"
    step(
        "delivery",
        "handoff",
        422,
        owner_id=ids["delivery"],
        checklist=["交接客户窗口"],
        scenario="用户激活率下滑",
    )
    p = step(
        "delivery",
        "handoff",
        owner_id=ids["editor"],
        checklist=["交接客户窗口", "交接培训承诺"],
        scenario="用户激活率再次下滑如何跟进",
    )
    h = p["data"]["handoff"]
    step("editor", "answer", 409, response="尚未接收")
    step("editor", "receive", item=h["checklist"][0]["id"], evidence="窗口移交记录")
    p = step(
        "delivery",
        "reassign",
        item=h["id"],
        owner_id=ids["admin"],
        reason="售前转岗，销售接手",
    )
    assert not p["data"]["handoff"]["checklist"][0].get("evidence")
    for part in h["checklist"]:
        step("admin", "receive", item=part["id"], evidence="已接手并核对清单")
    step("admin", "answer", response="联系项目管理员")
    if peer:
        step(peer, "coach", 403, verdict="confirm", reason="同岗位但不是交接导师")
    step("service", "coach", 403, verdict="confirm", reason="非指定导师")
    step(
        "service",
        "delegate_coach",
        403,
        owner_id=ids["service"],
        reason="不可自行领走评阅",
    )
    step("delivery", "coach", verdict="return", reason="补充指标阈值与升级路径")
    step("admin", "answer", response="先核查采用率目标 80%，再拉服务经理核对未激活席位")
    moved = step(
        "admin",
        "delegate_coach",
        owner_id=ids["service"],
        reason="交付导师轮岗，由服务带教接续",
    )
    (assignment,) = moved["data"]["handoff"]["coach_changes"]
    assert assignment == {
        "from": ids["delivery"],
        "to": ids["service"],
        "by": ids["admin"],
        "reason": "交付导师轮岗，由服务带教接续",
        "revision": moved["revision"],
    }
    step("delivery", "coach", 403, verdict="confirm", reason="改派后原导师不可代评")
    p = step("service", "coach", verdict="confirm", reason="已覆盖风险阈值和下一步")
    assert p["actions"] == [] and p["data"]["stage"] == "completed"
    assert len(p["data"]["handoff"]["attempts"]) == 2
    assert call("delivery", "GET", root)["items"][0]["revision"] == rev
    call(
        "service",
        "POST",
        url,
        {
            "action": "targets",
            "adoption": 50,
            "reliability": 50,
            "expected_revision": 1,
            "idempotency_key": "stale",
        },
        409,
    )
    return {
        "id": p["id"],
        "revisions": rev,
        "outcome": p["data"]["decision"]["choice"],
        "stage": p["data"]["stage"],
    }


def test_success_plan_journey(roles, team, tmp_path):  # noqa: F811
    import json
    from io import BytesIO
    from uuid import UUID
    from zipfile import ZipFile

    from app.main import app
    from app.services.commercial_identity import bootstrap_identity
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    call, ids, *rest = roles
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    password = str(uuid4())
    try:
        with Session(engine) as db:
            bootstrap_identity(
                db,
                username="r12.peer",
                password=password,
                name="另一位交付同事",
                persona="delivery",
                role="reviewer",
                space_id=UUID(ids["space"]),
            )
    finally:
        engine.dispose()
    with TestClient(app) as client:
        token = client.post(
            "/api/commercial/auth/login",
            json={"username": "r12.peer", "password": password},
        ).json()["access_token"]

        def peer_call(name, method, url, body=None, code=200):
            if name != "peer":
                return call(name, method, url, body, code)
            res = client.request(
                method, url, json=body, headers={"Authorization": "Bearer " + token}
            )
            assert res.status_code == code, res.text
            return res.json()

        receipt = journey((peer_call, ids, *rest), peer="peer")
    assert receipt["stage"] == "completed"
    request, _ = team
    response = request(
        "admin", "GET", f"/api/commercial/spaces/{ids['space']}/pilot/archive"
    )
    assert response.is_success
    with ZipFile(BytesIO(response.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        current = next(
            o
            for o in manifest["objects"]
            if o["id"] == receipt["id"] and o["revision"] == receipt["revisions"]
        )
        final = json.loads(archive.read("blobs/" + current["views"][ids["admin"]]))[
            "data"
        ]["handoff"]
        (change,) = final["coach_changes"]
        assert (
            final["by"] == change["from"] == ids["delivery"]
            and final["coach_id"] == change["to"] == ids["service"]
        )
        assert (
            change["by"] == ids["admin"]
            and change["reason"] == "交付导师轮岗，由服务带教接续"
        )
        previous = next(
            o
            for o in manifest["objects"]
            if o["id"] == receipt["id"] and o["revision"] == change["revision"] - 1
        )
        assert (
            json.loads(archive.read("blobs/" + previous["views"][ids["admin"]]))[
                "data"
            ]["handoff"]["coach_id"]
            == ids["delivery"]
        )
        assert final["exercise"]["reviewer"] == ids["service"]


def test_calendar_boundaries():
    cal = {"expires_on": "2030-02-28", "notice_days": 28, "lead_days": 10}
    for day, expected in (
        ("2030-01-20", "upcoming"),
        ("2030-01-21", "open"),
        ("2030-01-31", "open"),
        ("2030-02-01", "missed"),
        ("2030-02-28", "missed"),
        ("2030-03-01", "expired"),
    ):
        assert window(cal, date.fromisoformat(day))["status"] == expected


def test_revoked_case_blocks_success_and_archive(roles, team):  # noqa: F811
    import json
    from io import BytesIO
    from zipfile import ZipFile

    call, ids, *_ = roles
    path, row = setup_plan(roles)
    request, _ = team

    def archived():
        raw = request(
            "admin", "GET", f"/api/commercial/spaces/{ids['space']}/pilot/archive"
        )
        assert raw.status_code == 200
        with ZipFile(BytesIO(raw.content)) as archive:
            return {
                i["id"] for i in json.loads(archive.read("manifest.json"))["objects"]
            }

    assert row["id"] in archived()
    entries = call(
        "admin", "GET", "/api/commercial/knowledge-entries?space_id=" + ids["space"]
    )
    source = entries[0] if isinstance(entries, list) else entries["items"][0]
    cmd = {
        "space_id": ids["space"],
        "decision": "revoke",
        "expected_revision": source["revision"],
        "reason": "原授权撤回",
        "idempotency_key": "revoked",
    }
    call(
        "admin", "POST", f"/api/commercial/knowledge-entries/{source['id']}/review", cmd
    )
    assert call("service", "GET", path)["items"] == [] and row["id"] not in archived()
    res = request(
        "admin",
        "POST",
        path + "/" + row["id"],
        {
            "action": "calendar",
            "expires_on": "2030-01-01",
            "notice_days": 2,
            "lead_days": 5,
            "reference": "旧条款",
            "expected_revision": 1,
            "idempotency_key": "after",
        },
    )
    assert res.status_code in (403, 404, 409, 410)


def test_success_links_only_independently_verified_delivery_results(roles):  # noqa: F811
    call, _, ticket_url, _, _ = roles
    root, _ = setup_plan(roles)
    ledger = ticket_url.replace("service-cases", "acceptance-ledger")
    scope = call("delivery", "GET", ledger)["unmapped"][0]
    pin = {k: scope[k] for k in ("delivery_id", "revision", "purpose", "item_id")}
    lot = call(
        "delivery",
        "POST",
        ledger,
        {
            "scope": pin,
            "title": "接口交付",
            "boundary": "隔离场景",
            "expected_revision": 0,
            "idempotency_key": "r12basis",
        },
    )
    path = ledger + "/" + lot["id"]
    rev = 1

    def step(who, action, **values):
        nonlocal rev
        receipt = call(
            who,
            "POST",
            path,
            {
                **values,
                "action": action,
                "expected_revision": rev,
                "idempotency_key": str(uuid4()),
            },
        )
        rev = receipt["revision"]

    today = business_date()
    step(
        "editor", "protocol", population="接口全检", sample_size=1, minimum_percent=100
    )
    step("delivery", "sample", tested=1, passed=1, proof="隔离记录")
    step("delivery", "seal")
    step(
        "admin",
        "receipt",
        contact="模拟客户代表",
        received_on=str(today),
        file_hash="a" * 64,
        locator="模拟档案",
        note="隔离回执",
        decision="accepted",
    )
    step("editor", "verify_receipt", file_hash="a" * 64, finding="人工对照")
    step(
        "delivery", "drill", rollback_steps="回切备份", result="ready", proof="演练回执"
    )
    step("service", "takeover", runbook="值守清单")
    step(
        "delivery",
        "outcome",
        metric="处理时长",
        unit="秒",
        before=20,
        after=18,
        direction="lower",
        baseline_on=str(today - timedelta(days=1)),
        observed_on=str(today),
        proof="同一口径",
    )
    assert call("service", "GET", root)["items"][0]["delivery_outcomes"] == []
    step("editor", "review_outcome", decision="confirm", finding="已核实采样口径")
    (result,) = call("service", "GET", root)["items"][0]["delivery_outcomes"]
    assert result == {
        "title": "接口交付",
        "revision": rev,
        "metric": "处理时长",
        "before": 20,
        "after": 18,
        "unit": "秒",
    }
