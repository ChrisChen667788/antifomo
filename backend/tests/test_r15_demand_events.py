# ruff: noqa: F811
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

from test_commercial_r8_revenue import roles  # noqa: F401
from test_commercial_service_cases import service_basis  # noqa: F401
from test_r5_commercial_journey import team, sample_opportunity  # noqa: F401
from test_commercial_r12_bid import build_workflow
from test_commercial_r7_radar import ok


def request(ids, kind, eid, rev, **kw):
    data = dict(
        source_kind=kind,
        event_id=eid,
        event_rev=rev,
        issue_key="审计输出",
        cause="product",
        reason="结果缺失",
        blocked_at="联调",
        conditions="离线导入",
        input="十条",
        expected="十条输出",
        actual="仅有九条",
        workaround="人工比对",
        counterexample="在线导入未失败",
        hypothesis="离线映射遗漏空值",
        owner_id=ids["editor"],
        due_on="2031-02-02",
        idempotency_key=uuid4().hex,
    )
    return data | kw


def failed(roles):
    call, ids, path, *_ = roles
    root = path.replace("service-cases", "acceptance-ledger")
    item = call("admin", "GET", root)["unmapped"][0]
    pin = {k: item[k] for k in ("delivery_id", "revision", "purpose", "item_id")}
    row = call(
        "editor",
        "POST",
        root,
        dict(
            scope=pin,
            title="失败批次",
            boundary="沙箱",
            expected_revision=0,
            idempotency_key="lot",
        ),
    )

    def step(action, **kw):
        nonlocal row
        row = call(
            "editor" if action == "dependency" else "delivery",
            "POST",
            root + "/" + row["id"],
            dict(
                action=action,
                idempotency_key=uuid4().hex,
                expected_revision=row["revision"],
                **kw,
            ),
        )

    step("dependency", requirement="核对登录", owner_id=ids["delivery"])
    step(
        "verify_dependency",
        dependency_id=row["data"]["dependencies"][0]["id"],
        proof="日志",
    )
    conditions = dict(
        sample_ids=[str(i) for i in range(10)],
        environment="沙箱甲",
        script_version="3.2",
    )
    step(
        "protocol",
        **conditions,
        sample_name="接口样本",
        baseline_minutes=8,
        route="process",
        population="联合验收的十条调用",
        sample_size=10,
        minimum_percent=90,
    )
    step(
        "sample",
        **conditions,
        tested=10,
        passed=8,
        workflow_minutes=9,
        proof="日志第十行",
    )
    return row


def objection(req, oid):
    return ok(
        req(
            "editor",
            "POST",
            "/api/commercial/opportunities/" + oid + "/sales-development/objections",
            dict(
                objection="结果缺失",
                unresolved="复现哪条输入",
                idempotency_key=uuid4().hex,
            ),
        )
    )


def archive(req, ids):
    path = f"/api/commercial/spaces/{ids['space']}/pilot/archive"
    response = req("admin", "GET", path)
    assert response.is_success, response.text[:300]
    with ZipFile(BytesIO(response.content)) as f:
        return b"".join(f.read(name) for name in f.namelist())


def test_four_origins_one_duplicate_and_withdrawn_book(roles, team):
    call, ids, path, inp, _ = roles
    req, _ = team
    oid = path.split("/")[-2]
    url = path.replace("service-cases", "citations")
    demands = "/api/commercial/spaces/" + ids["space"] + "/portfolio/demands"
    ticket = call(
        "editor",
        "POST",
        path,
        {**inp, "title": "服务工单", "idempotency_key": "ticket"},
    )
    lot = failed(roles)
    obj = objection(req, oid)
    w = build_workflow(team)
    book = w["send"]("split", **w["clause"])
    bid_url = w["url"].split("/response-book")[0] + "/citations"
    bid = request(
        ids,
        "r12_bid_book",
        w["url"].split("/")[-1],
        book["revision"],
        actual="WITHDRAWN-ONLY",
    )
    first = call("editor", "POST", bid_url, bid)
    assert "WITHDRAWN-ONLY" in str(first)
    assert call("editor", "POST", bid_url, bid | {"idempotency_key": "repeat"}) == first
    assert first["data"]["loss_amount"] is None
    call("editor", "POST", bid_url, bid | {"loss_amount": 999}, 422)
    for kind, row in [
        ("service_case", ticket),
        ("r11_acceptance_lot", lot),
        ("competitor_objection", obj),
    ]:
        cmd = request(ids, kind, row["id"], row["revision"])
        old = call("editor", "POST", url, cmd)
    assert call("admin", "GET", demands)["items"][0]["occurrences"] == 4
    assert b"WITHDRAWN-ONLY" in archive(req, ids)
    src = w["src"]
    call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + src["id"],
        {
            **src["config"],
            "expected_revision": src["revision"],
            "entry_url": "https://procurement.example/new/",
            "path_prefixes": ["/new/"],
        },
    )
    call("admin", "GET", bid_url, code=403)
    call(
        "editor",
        "POST",
        url.replace("/citations", "/sales-development/objections/" + obj["id"]),
        dict(
            objection="变更样本",
            unresolved="复查",
            expected_revision=1,
            idempotency_key="changed",
        ),
    )
    call("editor", "POST", url, cmd, 409)
    new = call("editor", "POST", url, cmd | {"event_rev": 2, "idempotency_key": "new"})
    assert new["revision"] == 2 and new["id"] == old["id"]
    rows = call("admin", "GET", demands)["items"]
    assert rows[0]["occurrences"] == 3 and "WITHDRAWN-ONLY" not in str(rows)
    assert b"WITHDRAWN-ONLY" not in archive(req, ids)


def test_equal_question_different_route_and_missing_evidence(team):
    req, ids = team
    _, opp = sample_opportunity(team)
    oid = opp["id"]
    url = "/api/commercial/opportunities/" + oid + "/citations"
    for cause in ("config", "product"):
        cmd = request(
            ids, "competitor_objection", objection(req, oid)["id"], 1, cause=cause
        )
        row = ok(req("editor", "POST", url, cmd))
    groups = ok(
        req(
            "admin",
            "GET",
            "/api/commercial/spaces/" + ids["space"] + "/portfolio/demands",
        )
    )["items"]
    assert (
        len({g["key"] for g in groups}) == 2
        and len({g["question"] for g in groups}) == 1
    )
    review = dict(
        group="缺失",
        follow_up="补交环境参数",
        expected_revision=1,
        idempotency_key="review",
        owner_id=ids["editor"],
    )
    ok(req("admin", "POST", url + "/" + row["id"] + "/review", review))
    assert "补交环境参数" in str(ok(req("editor", "GET", url)))
