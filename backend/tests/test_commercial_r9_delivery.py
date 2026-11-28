import io
import json
from uuid import uuid4
from zipfile import ZipFile

from test_commercial_r8_revenue import roles
from test_commercial_service_cases import service_basis
from test_r5_commercial_journey import team


def command(rev=0, **fields):
    return dict(expected_revision=rev, idempotency_key=str(uuid4()), **fields)


def scope(inp):
    return {
        **{k: inp[k] for k in ("delivery_id", "item_id", "purpose")},
        "revision": inp["delivery_revision"],
    }


def test_frozen_change_and_risk_checks(roles):
    call, ids, path, inp, _ = roles
    root = path.replace("service-cases", "delivery-control/")
    url = root + "scope-change"
    cmd = command(
        scope=scope(inp),
        field="deliverable",
        proposed="兼容新版接口",
        impact="新增两日联调",
    )
    call("external", "GET", url, code=403)
    call("service", "POST", url, cmd, 403)
    row = call("editor", "POST", url, cmd)
    assert row["data"]["before"] == "测试接口"
    assert call("editor", "POST", url, cmd) == row
    call("editor", "POST", url, {**cmd, "impact": "不同的请求"}, 409)
    path_row = url + "/" + row["id"]
    ret = command(1, action="return", boundary="补充排除范围")
    call("editor", "POST", path_row, ret, 403)
    returned = call("delivery", "POST", path_row, ret)
    assert returned["data"]["history"][-1]["actor_id"] == ids["delivery"]
    amend = command(2, action="resubmit", proposed="只升级沙箱接口", impact="延期一天")
    call("editor", "POST", path_row, {**amend, "expected_revision": 1}, 409)
    call("editor", "POST", path_row, amend)
    accepted = call(
        "delivery",
        "POST",
        path_row,
        command(3, action="approve", boundary="限沙箱，生产另行评估"),
    )
    assert (
        accepted["data"]["state"] == "approved"
        and accepted["basis"]["digest"] == row["basis"]["digest"]
    )
    conflict = call("editor", "POST", url, {**cmd, "idempotency_key": str(uuid4())})
    call(
        "delivery",
        "POST",
        url + "/" + conflict["id"],
        command(1, action="approve", boundary="同项竞争申请"),
        409,
    )
    assert call("admin", "GET", url)["choices"][0]["deliverable"] == "测试接口"

    url = root + "risk"
    risk = command(
        title="现场环境未交付",
        owner_id=ids["delivery"],
        probability=4,
        impact=5,
        mitigation="核对网络配置后安排两次试连",
        due_on="2030-05-06",
    )
    call("editor", "POST", url, {**risk, "owner_id": ids["admin"]}, 422)
    call("editor", "POST", url, {**risk, "impact": 7}, 422)
    row = call("editor", "POST", url, risk)
    assert row["data"]["priority"] == "high" and row["data"]["score"] == 20
    path_row = url + "/" + row["id"]
    ev = command(
        1, action="submit", scope=scope(inp), result="联调第 3 页，双向流量复验"
    )
    call("editor", "POST", path_row, ev, 403)
    call("delivery", "POST", path_row, ev)
    ret = command(2, action="return", finding="补交第二次复验的原始日志")
    call("delivery", "POST", path_row, ret, 403)
    call("editor", "POST", path_row, ret)
    call(
        "delivery",
        "POST",
        path_row,
        {
            **ev,
            "expected_revision": 3,
            "result": "日志编号 T-206",
            "idempotency_key": "risk-fix",
        },
    )
    close = command(4, action="close", finding="已核对两次试连日志")
    finished = call("editor", "POST", path_row, close)
    assert call("editor", "POST", path_row, close) == finished
    assert (
        finished["data"]["state"] == "closed"
        and len(finished["basis"]["evidence"]) == 2
    )


def test_recurrence_observation_archive_and_revocation(roles, team):
    call, ids, path, inp, source = roles
    raw, _ = team
    ticket_ids = [
        call(
            "editor",
            "POST",
            path,
            {**inp, "title": "中断-" + str(i), "idempotency_key": str(i)},
        )["id"]
        for i in range(3)
    ]
    pins = [{"id": i, "revision": 1} for i in ticket_ids]
    root = path.replace("service-cases", "delivery-control/")
    url = root + "recurrence"
    form = command(
        title="偶发中断",
        cause="超时重试风暴",
        corrective_action="增加退避",
        unknowns="高峰时段待观察",
        cases=pins[:2],
    )
    call("service", "POST", url, {**form, "cases": pins[:1] * 2}, 422)
    call(
        "service",
        "POST",
        url,
        {**form, "cases": [pins[0], {**pins[1], "revision": 2}]},
        404,
    )
    call("editor", "POST", url, form, 403)
    row = call("service", "POST", url, form)
    assert len(row["basis"]["cases"]) == 2
    record = url + "/" + row["id"]
    obs = command(
        1,
        action="observe",
        start_on="2025-01-05",
        end_on="2025-01-12",
        criterion="全周期无中断",
    )
    call("service", "POST", record, {**obs, "start_on": "2025-02-15"}, 422)
    call("service", "POST", record, obs)
    call(
        "service",
        "POST",
        record,
        command(2, action="verified", observed_on="2025-01-10", finding="窗口未结束"),
        422,
    )
    event = command(
        2,
        action="recurred",
        observed_on="2025-01-09",
        finding="发现新中断",
        case=pins[2],
    )
    call("service", "POST", record, {**event, "case": pins[0]}, 422)
    renewed = call("service", "POST", record, event)
    assert len(renewed["basis"]["cases"]) == 3
    call(
        "service",
        "POST",
        record,
        {
            **obs,
            "expected_revision": 3,
            "idempotency_key": "second-window",
            "start_on": "2025-01-10",
        },
    )
    final = call(
        "service",
        "POST",
        record,
        command(
            4, action="verified", observed_on="2025-01-12", finding="已核对整段监控"
        ),
    )
    assert final["data"]["state"] == "verified"

    def archived_ids():
        resp = raw(
            "admin", "GET", f"/api/commercial/spaces/{ids['space']}/pilot/archive"
        )
        assert resp.is_success, resp.text[:130]
        with ZipFile(io.BytesIO(resp.content)) as bundle:
            return {
                o["id"] for o in json.loads(bundle.read("manifest.json"))["objects"]
            }

    assert row["id"] in archived_ids()
    entry = call(
        "admin", "GET", "/api/commercial/knowledge-entries?space_id=" + ids["space"]
    )["items"][0]
    call(
        "admin",
        "POST",
        f"/api/commercial/knowledge-entries/{entry['id']}/review",
        command(
            entry["revision"],
            decision="revoke",
            reason="原实施清单撤回",
            space_id=ids["space"],
        ),
    )
    after = call("service", "GET", url)
    assert after["items"] == [] and after["choices"] == []
    assert row["id"] not in archived_ids()
    info = call("admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"])[0]
    call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + source["source_id"],
        {
            **info["config"],
            "expected_revision": info["revision"],
            "access_revoked": True,
        },
    )
    assert (
        call("service", "GET", url, code=403)["detail"]["code"]
        == "source_access_denied"
    )
    assert row["id"] not in archived_ids()
