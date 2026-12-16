import pytest
from datetime import UTC, datetime, timedelta
from test_commercial_pilot import trial, prepare, checked
from test_commercial_r7_radar import source, ref, capture, restrict


@pytest.mark.parametrize("trial", ["original", "council"], indirect=True)
def test_four_signatures_do_not_grant_sample_use(trial):
    req, ids, sid, *_ = trial
    _, oids = prepare(trial)

    def proxy(user, *args):
        return req("sales" if user == "admin" else user, *args)

    root = "/api/commercial/opportunities/" + oids[0]

    def post(url, data, role="sales"):
        return checked(req(role, "POST", root + url, data))

    src = source((proxy, {"space": sid}), "policy")

    def proof(key, text):
        return ref(capture(proxy, src, key, key, text), text)

    later = (datetime.now(UTC) + timedelta(days=14)).isoformat()
    issue = post(
        "/sales-development/objections",
        dict(objection="效果", unresolved="未知", idempotency_key="objection"),
    )
    v = post(
        "/sales-development/verifications",
        dict(
            origin_kind="competitor_objection",
            origin_id=issue["id"],
            origin_rev=1,
            question="能开测吗",
            input="样本甲",
            expected="响应",
            counterexample="输入缺失",
            decide_by=later,
            expected_revision=0,
            idempotency_key="v",
            rows=[
                dict(
                    side=side,
                    version="V3",
                    environment="环境甲",
                    sample="样本甲",
                    load="100 并发",
                    metric="响应",
                    statistic="p95",
                    unit="ms",
                    value="90",
                    proof="measurement",
                    audience="customer",
                    expires_at=later,
                    evidence=proof(side, "V3 环境甲 样本甲 100 并发 响应 P95 90ms"),
                )
                for side in ["ours", "competitor"]
            ],
        ),
    )
    proposal = dict(
        title="合成",
        sample="样本甲",
        environment="环境甲",
        data_scale="10",
        interfaces="模拟",
        compute="CPU",
        network="离线",
        acceptance="实测",
        rollback="停止",
        owner_id=ids["sales"],
        scope="customer",
        routes=[dict(route=r, decision="selected", reason="试算") for r in ("process", "data", "ai")],
        measurements=[dict(metric="响应", threshold=95, unit="ms")],
        idempotency_key="poc",
    )
    pid = post("/pocs", proposal)["id"]
    basis = dict(
        verification_id=v["id"],
        verification_revision=1,
        fingerprint=v["fingerprint"],
        poc_id=pid,
        poc_revision=1,
        forbidden="no_delivery_promise",
    )
    roles = ["sales", "sa", "delivery", "service"]
    if "product" in ids:
        roles[-1] = "product"
        basis["strategy"] = dict(preferred="ai",fallback="process",cost_basis="月度含算力及运维",primary_fen=320000,alternative_fen=960000)
    topic = dict(
        question="能开测吗",
        requested_roles=roles,
        independent_round=True,
        idempotency_key="review",
        basis=basis,
    )
    path = "/decision-reviews"
    assert (
        req("sales", "POST", root + path, dict(topic, basis=dict(basis, forbidden="promise"))).status_code
        == 422
    )
    if "strategy" in basis:
        strategy=basis["strategy"]
        assert req("sales","POST",root+path,dict(topic,basis=dict(basis,strategy=dict(strategy,fallback="ai")))).status_code==422
        assert req("sales","POST",root+path,dict(topic,requested_roles=["sales","sa","service","delivery"])).status_code==422
    review = post(path, topic)
    detail = path + "/" + review["id"]
    for i, role in enumerate(roles, 1):
        result = post(
            detail + "/opinions",
            dict(
                role=role,
                position="oppose" if i == 3 else "support",
                gap="未定",
                reason="需授权",
                expected_revision=i,
                idempotency_key="op",
            ),
            role,
        )
        assert len(result["data"]["opinions"]) == (1 if i < 4 else 4)
        if "strategy" in basis:
            plan=result["data"]["council"]
            assert sum(bool(x["judgment"]) for x in plan["roles"]) == (1 if i < 4 else 4)
            assert not plan["launch_authorized"] and plan["comparison"]["statistic"]=="p95"
            assert plan["methods"][1]["route"]=="process"
        else:
            assert "council" not in result["data"]
    dec = dict(
        choice="adopt",
        reason="有条件",
        next_action="核实授权",
        action_owner_id=ids["sa"],
        due_at=later,
        expected_revision=5,
        idempotency_key="decision",
        dissent_resolution="禁止承诺交期",
    )
    decision = post(detail + "/decision", dec)
    assert decision == post(detail + "/decision", dec)
    if "strategy" in basis:
        assert decision["data"]["council"]["stage"]=="check_permissions"
    target = "/pocs/" + pid
    start = dict(
        poc_revision=1,
        review_id=review["id"],
        review_revision=6,
        basis_digest=review["data"]["basis_digest"],
        purpose="是否投入下一阶段",
        customer_owner="甲",
        customer_input="模拟",
        acceptor="乙",
        owner_id=ids["sales"],
        permission=proof("license", "授权使用样本：样本甲"),
        resources=proof("env", "环境已就绪：环境甲"),
        cap_fen=500,
        requested_fen=400,
        expires_at=later,
        exit_at=later,
        success="响应达标",
        failure="停测",
        expected_revision=0,
        idempotency_key="ready",
        status="ready",
    )
    measurement = dict(
        metric_index=0,
        observed=90,
        evidence=proof("report", "实测 90ms"),
        expected_revision=1,
        idempotency_key="observed",
    )
    for change in [
        dict(permission=None),
        dict(resources=None),
        dict(acceptor=" "),
        dict(requested_fen=600),
        dict(basis_digest="fake"),
        dict(expires_at="2020-01-01T00:00:00Z"),
    ]:
        assert req("sales", "POST", root + target + "/start", dict(start, **change)).status_code in (409, 422)
    other = post("/pocs", dict(proposal, sample="样本乙", idempotency_key="other"))
    assert req("sales", "POST", root + "/pocs/" + other["id"] + "/start", start).status_code == 409
    ready = post(target + "/start", start)
    assert req("sales", "POST", root + target + "/measurements", measurement).status_code == 409
    running = post(
        target + "/start", dict(start, status="running", expected_revision=1, idempotency_key="begin")
    )
    assert running["id"] == ready["id"] and running["revision"] == 2
    assert post(target + "/measurements", measurement)["data"]["status"] == "draft"
    restrict(proxy, src)
    paused = checked(req("sa", "GET", root + target + "/start"))["item"]["data"]
    assert paused["status"] == "paused" and "样本甲" not in str(paused)
