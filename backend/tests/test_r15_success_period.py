"""Synthetic registered contracts, versioned observations and independent review."""

from datetime import timedelta
from uuid import uuid4

from app.services.commercial_r12_success import business_date
from app.services.commercial_success_period import counts
from test_commercial_r8_revenue import roles  # noqa: F401
from test_commercial_service_cases import service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401


def day(offset=0):
    return (business_date() + timedelta(days=offset)).isoformat()


def fixture(roles, name="合同一"):
    call, ids, path, case, _ = roles
    contract = call(
        "editor",
        "POST",
        path.replace("service-cases", "service-contracts"),
        {
            "contract_ref": name,
            "calendar": "24x7",
            "sla_minutes": 60,
            "expected_revision": 0,
            "idempotency_key": "contract-" + name,
        },
    )
    pin = {"id": contract["id"], "revision": 1}
    ticket = call(
        "editor",
        "POST",
        path,
        {
            **case,
            "contract": pin,
            "idempotency_key": "case-" + name,
            "title": "未结-" + name,
        },
    )
    root = path.replace("service-cases", "success-plans")
    plan = call(
        "service",
        "POST",
        root,
        dict(
            ticket={"id": ticket["id"], "revision": 1},
            title=name,
            expected_revision=0,
            idempotency_key="plan-" + name,
            commitments=["授权可读", "请求稳定", "培训"],
        ),
    )
    endpoint = root + "/" + plan["id"]
    url = endpoint + "/periods"

    def view(start=-2, end=1, revision=None, as_role="service", code=200):
        return call(
            as_role,
            "GET",
            url
            + f"?period_start={day(start)}&period_end={day(end)}"
            + (f"&revision={revision}" if revision else ""),
            code=code,
        )

    def publish(record, code=200, as_role="service", **fields):
        p = record["preview"]
        cmd = dict(
            period_start=p["period_start"],
            period_end=p["period_end"],
            basis=record["basis"],
            plan_revision=p["plan_revision"],
            expected_revision=(record["latest"] or {}).get("revision", 0),
            idempotency_key=uuid4().hex,
            note="先核实使用下降原因，缺口交我补证",
            sales_id=ids["admin"],
            next_check=day(3),
        )
        return call(as_role, "POST", url, cmd | fields, code)

    return plan, ticket, endpoint, view, publish


def test_contract_isolation_duplicate_and_missing_headcounts(roles):
    call, ids, *_ = roles
    plan, ticket, endpoint, view, publish = fixture(roles)
    fixture(roles, "合同二")
    stale = view()
    for i, status in enumerate(["met", "gap"]):
        call(
            "service",
            "POST",
            endpoint,
            dict(
                action="check",
                item=plan["data"]["commitments"][i]["id"],
                finding=status,
                evidence="合成复核单" + status,
                expected_revision=i + 1,
                idempotency_key=status,
            ),
        )
    publish(stale, 409)
    current = view()
    point = {
        "observed_on": day(-1),
        "active": 8,
        "eligible": 10,
        "evidence": "授权使用日报",
    }
    publish(current, 403, as_role="admin")
    publish(current, 422, sales_id=ids["editor"])
    saved = publish(current, adjustments=[point, point])
    body = saved["data"]
    assert (
        body["usage_diagnostics"]["duplicate"] == 1
        and body["usage_diagnostics"]["received"] == 2
    )
    assert len(body["usage"]) == 1 and body["usage"][0]["active"] == 8
    assert (
        body["missing_days"] == [day(-2), day()] and body["owner_id"] == ids["service"]
    )
    assert (
        body["totals"] == {"met": 1, "gap": 1, "unknown": 1} and body["amount"] is None
    )
    assert len(body["tickets"]) == 1 and body["tickets"][0]["id"] == ticket["id"]
    assert "合同二" not in str(body) and body["outcomes"] == []
    assert view(as_role="admin")["latest"] == saved
    trace = call("service", "GET", roles[2] + "/" + ticket["id"] + "?trace_revision=1")
    assert trace["applies"] and trace["recognized_revenue"] is None
    assert len(trace["periods"]) == 1 and len(trace["periods"][0]["issues"]) == 2
    assert trace["periods"][0]["totals"] == body["totals"]
    assert "合同二" not in str(trace) and trace["periods"][0]["choice"] == "pending"
    view(as_role="external", code=403)


def test_boundary_and_corrected_period(roles):
    call, ids, *_ = roles
    _, _, endpoint, view, publish = fixture(roles)
    call(
        "service",
        "POST",
        endpoint,
        dict(
            action="targets",
            expected_revision=1,
            idempotency_key="target",
            adoption=80,
            reliability=95,
        ),
    )
    for i, n in enumerate((-2, -1, 0)):
        call(
            "service",
            "POST",
            endpoint,
            dict(
                action="observe",
                expected_revision=2 + i,
                idempotency_key="day" + str(i),
                observed_on=day(n),
                active=9 - i,
                eligible=10,
                requests=20,
                successful=17,
                evidence="隔离观测",
            ),
        )
    original = view(end=0)
    first = publish(original)
    assert (
        first["data"]["decline"]
        and first["data"]["usage_diagnostics"]["outside_period"] == 1
    )
    assert [r["active"] for r in first["data"]["usage"]] == [9, 8]
    correction = {
        "observed_on": day(-1),
        "active": 0,
        "eligible": 10,
        "evidence": "补发零使用日报",
    }
    updated = view(end=0)
    publish(updated, 422, adjustments=[dict(correction, observed_on=day())])
    publish(updated, 409, adjustments=[correction, dict(correction, active=5)])
    second = publish(updated, adjustments=[correction])
    assert second["id"] == first["id"] and second["revision"] == 2
    assert [r["active"] for r in second["data"]["usage"]] == [9, 0]
    assert view(end=0, revision=1) == first and view(end=0, revision=2) == second
    assert view(start=0, end=1)["preview"]["usage"][0]["active"] == 7
    points, diag = counts(
        [{"observed_on": day(), "active": 1, "eligible": 2, "unit": "devices"}, {}],
        business_date(),
        business_date() + timedelta(days=1),
    )
    assert not points and diag["invalid"] == diag["undated"] == 1


def test_unreviewed_outcome_and_wrong_day_not_credited(roles):
    call, _, path, _, _ = roles
    _, ticket, _, view, _ = fixture(roles)
    ledger = path.replace("service-cases", "acceptance-ledger")
    raw = ticket["data"]
    scope = dict(
        delivery_id=raw["delivery_id"],
        revision=raw["delivery_revision"],
        purpose=raw["purpose"],
        item_id=raw["item_id"],
    )
    row = call(
        "delivery",
        "POST",
        ledger,
        dict(
            scope=scope,
            title="服务回放",
            boundary="本合同",
            expected_revision=0,
            idempotency_key="lot",
        ),
    )

    def step(role, action, **fields):
        nonlocal row
        row = call(
            role,
            "POST",
            ledger + "/" + row["id"],
            dict(
                action=action,
                expected_revision=row["revision"],
                idempotency_key=action,
                **fields,
            ),
        )

        return row["data"]

    from r15_contract_lot import accept_lot

    accept_lot(roles, step)
    step(
        "service",
        "watch",
        ticket={"id": ticket["id"], "revision": 1},
        target_minutes=30,
    )
    step(
        "delivery",
        "outcome",
        metric="响应时间",
        unit="秒",
        before=20,
        after=9,
        direction="lower",
        baseline_on=day(-2),
        observed_on=day(),
        proof="同口径",
    )
    assert not view()["preview"]["outcomes"]
    step("editor", "review_outcome", decision="confirm", finding="已核对")
    assert view()["preview"]["outcomes"][0]["after"] == 9
    assert not view(end=0)["preview"]["outcomes"]
    assert view()["preview"]["totals"]["met"] == 0
