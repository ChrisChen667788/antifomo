# ruff: noqa: F811
from uuid import uuid4

from test_r5_commercial_journey import team, sample_opportunity  # noqa: F401
from test_commercial_r7_radar import project, source, capture, ok
from test_commercial_r8_portfolio import second_signal, portfolio_archive
from test_r15_demand_events import request, objection


def test_project_only_replies_live_draft_and_split(team):
    req, ids = team
    sid = ids["space"]
    projects = "/api/commercial/opportunities/"
    demands = f"/api/commercial/spaces/{sid}/portfolio/demands"
    signal, one = sample_opportunity(team)
    two = ok(
        req(
            "editor",
            "POST",
            projects[:-1],
            dict(
                space_id=sid,
                account_id=one["account_id"],
                signal_id=second_signal(req, signal),
                title="项目二",
                owner_id=ids["editor"],
                next_action="组团",
                reason="试用",
                idempotency_key="another",
            ),
        )
    )
    src = source(team, "procurement")
    three = project(
        team, capture(req, src, "演练", "old", "采购人：演练甲方。项目编号：X-A。")
    )
    entries = []
    for i, (opp, actor) in enumerate(
        [(one, "editor"), (one, "admin"), (two, "editor"), (three, "editor")]
    ):
        oid = opp["id"]
        obj = objection(req, oid)
        url = projects + oid + "/citations"
        body = request(ids, "competitor_objection", obj["id"], 1, actual=f"现场{i}")
        row = ok(req(actor, "POST", url, body))
        entries.append((url, row["id"], actor))
    group = ok(req("admin", "GET", demands))["items"][0]
    assert [group[k] for k in ["accounts", "projects", "occurrences"]] == [2, 3, 4]
    dest = demands + "/" + group["key"]
    choice = dict(
        idempotency_key="decision",
        choice="schedule",
        expected_revision=0,
        reason="PRIVATE_DECISION",
        review_on="2031-02-14",
        basis=group["basis"],
        alternative="验证文件列名",
        verify="同条件重复十次",
    )
    assert req("admin", "POST", dest, choice).status_code == 422
    choice["checked_accounts"] = [one["account_id"], three["account_id"]]
    decision = ok(req("admin", "POST", dest, choice))
    assert ok(req("admin", "POST", dest, choice)) == decision

    def tasks(actor, url):
        rows = ok(req(actor, "GET", url + "?updates=true"))["items"]
        return {r["id"]: r["callback"] for r in rows if r.get("callback")}

    for i, (url, cid, actor) in enumerate(entries):
        own = tasks(actor, url)
        assert list(own) == [cid]
        assert "PRIVATE_DECISION" not in str(own) and "现场" not in str(own)
        assert own[cid]["alternative"] == choice["alternative"]
        if i > 1:
            continue
        payload = dict(
            idempotency_key=uuid4().hex,
            decision_id=decision["id"],
            decision_revision=1,
            citation_revision=1,
            solved=i == 0,
            observation="通过" if i == 0 else "仍需核对",
        )
        check = url + "/" + cid + "/verification"
        assert (
            req(
                "admin" if actor == "editor" else "editor", "POST", check, payload
            ).status_code
            == 403
        )
        received = ok(req(actor, "POST", check, payload))
        assert ok(req(actor, "POST", check, payload)) == received
    record = portfolio_archive(req, ids)[decision["id"]]
    assert record["verified"] == 1 and len(record["callbacks"]) == 4
    assert sorted(r["status"] for r in record["callbacks"].values()) == [
        "pending",
        "pending",
        "reopen",
        "verified",
    ]
    draft = dict(
        citation_id=entries[0][1],
        basis=group["basis"],
        expected_revision=1,
        idempotency_key="method",
        role="售前",
        applies="离线映射核对",
        stop="样本许可不明即停",
        steps="对照文件列名",
        handoff="异常行号",
        counterexample="在线导入",
    )
    assert (
        req(
            "admin", "POST", dest + "/draft", draft | {"citation_id": entries[1][1]}
        ).status_code
        == 409
    )
    card = ok(req("admin", "POST", dest + "/draft", draft))
    assert card["status"] == "candidate"
    scope = "?project_id=" + one["id"]
    base = f"/api/commercial/spaces/{sid}/memories"

    def recall():
        return ok(
            req(
                "editor",
                "POST",
                base + "/recall" + scope,
                {"query": "离线映射核对", "limit": 8},
            )
        )["items"]

    assert not recall()
    path = "/api/reviews/" + card["review_id"] + "/decision"
    approved = dict(
        expected_revision=card["review_revision"],
        expected_digest=card["review_digest"],
        decision="approved",
        reason="独立审核适用边界",
    )
    assert req("admin", "POST", path, approved).status_code == 403
    ok(req("editor", "POST", path, approved))
    ok(
        req(
            "admin",
            "POST",
            base + "/" + card["id"] + "/approve" + scope,
            dict(
                expected_digest=card["content_digest"],
                expected_revision=1,
                review_id=card["review_id"],
            ),
        )
    )
    assert len(recall()) == 1
    url, cid, _ = entries[-1]
    ok(
        req(
            "admin",
            "POST",
            url + "/" + cid + "/review",
            dict(
                expected_revision=1,
                idempotency_key="separate",
                separate=True,
                group="拆分",
                follow_up="环境不同需要另审",
                owner_id=ids["editor"],
            ),
        )
    )
    assert len(ok(req("admin", "GET", demands))["items"]) == 2
    assert not recall()
    ok(
        req(
            "admin",
            "PATCH",
            "/api/intelligence/sources/" + src["id"],
            {
                **src["config"],
                "entry_url": "https://procurement.example/new/",
                "path_prefixes": ["/new/"],
                "expected_revision": src["revision"],
            },
        )
    )
    assert (
        req(
            "admin",
            "POST",
            dest,
            choice | {"expected_revision": 1, "idempotency_key": "retry"},
        ).status_code
        == 409
    )
    assert tasks("editor", entries[0][0]) == {}
    assert not recall()
    assert decision["id"] not in portfolio_archive(req, ids)
