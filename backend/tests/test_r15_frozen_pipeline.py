"""No public requests or customer data. Only approved synthetic source paths."""

from datetime import datetime, timedelta
from urllib.parse import urlencode

from app.api import commercial_r8_portfolio as api
from test_r5_commercial_journey import sample_opportunity, team  # noqa: F401
from test_commercial_r8_portfolio import ok, portfolio_archive


def fixture(team):
    req, ids = team
    initial, a = sample_opportunity(team)
    sid = ids["space"]
    root = f"/api/commercial/spaces/{sid}/portfolio"
    source = initial["source_id"]

    def add(name, text, subpath="new"):
        signal = ok(
            req(
                "admin",
                "POST",
                f"/api/intelligence/sources/{source}/imports",
                {
                    "title": name,
                    "url": f"https://rfp.example/{subpath}/{name}",
                    "body": text,
                    "authorization_ref": "owned-sample",
                    "idempotency_key": "source-" + name,
                },
            )
        )["signals"][0]
        acct = ok(
            req(
                "admin",
                "POST",
                "/api/commercial/accounts",
                {
                    "space_id": sid,
                    "name": name + "单位",
                    "signal_ids": [signal["id"]],
                    "idempotency_key": "account-" + name,
                },
            )
        )
        return ok(
            req(
                "admin",
                "POST",
                "/api/commercial/opportunities",
                {
                    "space_id": sid,
                    "account_id": acct["id"],
                    "title": name,
                    "signal_id": signal["id"],
                    "owner_id": ids["editor"],
                    "reason": "核实商机",
                    "next_action": "访谈",
                    "idempotency_key": "project-" + name,
                },
            )
        )

    def snapshot(name, *facts):
        return req(
            "admin",
            "POST",
            root + "/checkpoints",
            {"idempotency_key": name, "facts": list(facts)},
        )

    def fact(deal, kind, match, **fields):
        data = ok(req("admin", "GET", root + "/pipeline?basis_for=" + deal["id"]))
        ref = next(s for s in data["sources"] if match in s["quote"])
        return dict(
            opportunity_id=deal["id"],
            expected_revision=data["revision"],
            kind=kind,
            reason="核定" + match,
            as_of=api.datetime.now(api.ZONE).date().isoformat(),
            evidence=ref,
            **fields,
        )

    def compare(first, second):
        query = urlencode(dict(from_checkpoint=first, to_checkpoint=second))
        return req("admin", "GET", root + f"/checkpoints/{first}?" + query)

    return root, source, a, add, snapshot, fact, compare


def test_replay_two_weeks_after_late_finance_and_revocation(team, monkeypatch):
    req, ids = team
    root, source, a, add, snapshot, fact, compare = fixture(team)
    b = add("已签项目", "已签金额 80 CNY。")
    c = add("暂缓决定", "评审会议延期，需另行通知。")
    now = datetime.now(api.ZONE)

    class Clock:
        week = 1

        @classmethod
        def now(cls, zone):
            return now - timedelta(days=7 * (3 - cls.week))

    monkeypatch.setattr(api, "datetime", Clock)
    w1 = ok(snapshot("week-one"))["id"]
    Clock.week = 2
    d = add("新增商机", "预计签约额 53 EUR。")
    path = "/api/commercial/opportunities/" + a["id"] + "/meetings"
    for n in range(2):
        note = ok(
            req(
                "editor",
                "POST",
                path,
                dict(
                    role="sa",
                    customer_facts="决策会时间尚未确认",
                    next_action="提交技术材料",
                    owner_id=ids["editor"],
                    idempotency_key="meeting" + str(n),
                ),
            )
        )
        if n == 0:
            ok(
                req(
                    "admin",
                    "POST",
                    root + "/weekly/" + note["data"]["assignment_id"],
                    dict(
                        expected_revision=1,
                        action="finish",
                        proof="方案提交回执",
                        reason="内部工作完成",
                        idempotency_key="proof",
                    ),
                )
            )
    # Second action: incumbent -> manager proposal -> explicit acceptance -> internal delay.
    target = root + "/weekly/" + note["data"]["assignment_id"]
    for rev, action, fields in [
        (
            1,
            "propose",
            {
                "assignee_id": ids["admin"],
                "follow_up_on": (now.date() + timedelta(days=2)).isoformat(),
            },
        ),
        (2, "accept", {}),
        (3, "postpone", {"follow_up_on": (now.date() + timedelta(days=6)).isoformat()}),
    ]:
        ok(
            req(
                "admin",
                "POST",
                target,
                {
                    "expected_revision": rev,
                    "idempotency_key": "move-" + action,
                    "action": action,
                    "reason": "核实内部决定",
                    **fields,
                },
            )
        )
    signature = fact(b, "signed", "已签金额", currency="CNY", value="80")
    delayed = fact(c, "deferred", "延期", confidence="unlikely")
    w2 = ok(snapshot("week-two", signature, delayed))["id"]
    before = ok(compare(w1, w2))
    assert compare(w2, w1).status_code == 422
    counts = before["counts"]
    assert [
        counts[k]
        for k in ("matched", "added", "known", "signed", "pending", "deferred")
    ] == [3, 1, 1, 1, 1, 1]
    assert counts["internal_done"] == 1 and counts["external_updates"] == 2
    rows = {entry["opportunity_id"]: entry for entry in before["items"]}
    assert rows[a["id"]]["meetings"] == 2 and rows[a["id"]]["outcome"] == "unknown"
    assert rows[a["id"]]["stage"] == rows[a["id"]]["before"]["stage"]
    assert rows[a["id"]]["actions"][0]["title"] == "提交技术材料"
    move = next(
        item["coordination"]
        for item in rows[a["id"]]["actions"]
        if item["id"] == note["data"]["assignment_id"]
    )
    assert (
        move["last_transfer"]["assignee_id"] == ids["admin"]
        and move["action"] == "postpone"
    )
    assert rows[b["id"]]["amounts"]["income"] is None
    assert (
        before["totals"]["signed"] == {"CNY": "80"} and before["totals"]["income"] == {}
    )
    assert rows[d["id"]]["change"] == "added"
    Clock.week = 3
    revised = ok(
        req(
            "admin",
            "POST",
            f"/api/intelligence/sources/{source}/imports",
            {
                "title": "已签项目",
                "url": "https://rfp.example/new/已签项目",
                "body": "财务确认收入 30 CNY。",
                "authorization_ref": "owned-sample",
                "idempotency_key": "third-week-receipt",
            },
        )
    )["signals"][0]
    assert revised["id"] == signature["evidence"]["signal_id"]
    finance = fact(b, "income", "财务确认收入", currency="CNY", value="30")
    w3 = ok(snapshot("week-three", finance))["id"]
    assert ok(compare(w2, w3))["totals"]["income"] == {"CNY": "30"}
    assert ok(compare(w1, w2)) == before
    owner = next(
        s
        for s in ok(
            req("admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"])
        )
        if s["id"] == source
    )
    ok(
        req(
            "admin",
            "PATCH",
            "/api/intelligence/sources/" + source,
            {
                **owner["config"],
                "entry_url": "https://rfp.example/new/",
                "path_prefixes": ["/new/"],
                "expected_revision": owner["revision"],
            },
        )
    )
    replay = ok(compare(w1, w2))
    archive = portfolio_archive(req, ids)
    for result in (replay, archive[w1], archive[w2]):
        assert (
            a["id"] not in str(result)
            and a["title"] not in str(result)
            and "提交技术材料" not in str(result)
        )
    assert replay["counts"]["matched"] == 2
    assert replay["totals"] == before["totals"]
    assert all(item == rows[item["opportunity_id"]] for item in replay["items"])


def test_unknown_and_unsupported_amounts_must_not_be_upgraded(team):
    req, ids = team
    root, _, a, add, snapshot, fact, compare = fixture(team)
    b = add("甲合同", "意向预算 100 CNY。")
    c = add("乙合同", "意向预算 99 USD。")
    d = add("第三单", "未签署金额 80 CNY。")
    first = ok(snapshot("base"))["id"]
    budget = fact(
        b, "intent", "意向预算", currency="CNY", value="100", confidence="uncertain"
    )
    assert snapshot("wrong-currency", {**budget, "currency": "USD"}).status_code == 422
    assert snapshot("future", {**budget, "as_of": "2099-01-01"}).status_code == 422
    assert (
        snapshot("different", {**budget, "opportunity_id": a["id"]}).status_code == 422
    )
    assert snapshot("income", {**budget, "kind": "income"}).status_code == 422
    assert (
        snapshot(
            "unverified", fact(d, "signed", "未签", currency="CNY", value="80")
        ).status_code
        == 422
    )
    assert snapshot("stale", {**budget, "expected_revision": 9999}).status_code == 409
    second = ok(
        snapshot(
            "two", budget, fact(c, "intent", "意向预算", currency="USD", value="99")
        )
    )["id"]
    assert snapshot("confidence", {**budget, "confidence": "likely"}).status_code == 409
    report = ok(compare(first, second))
    assert report["totals"]["intent"] == {"CNY": "100", "USD": "99"}
    assert report["counts"]["known"] == 0 and report["totals"]["income"] == {}
    assert (
        req("editor", "GET", root + "/pipeline?basis_for=" + a["id"]).status_code == 403
    )
