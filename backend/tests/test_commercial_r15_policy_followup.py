"""Policy follow-ups must remain a single sales assignment, never a fabricated sale."""

from test_commercial_r15_policy import policy_case
from test_commercial_r7_radar import capture, ok, ref, restrict, source
from test_r5_commercial_journey import team as team


def setup_case(team, monkeypatch):
    req, people, url, actions, clock, packet, _, proof, supplier, law, policy = policy_case(
        team, monkeypatch
    )
    clock[0] = clock[0].replace(hour=12, minute=0)

    def fresh(i=1, cutoff=None):
        text = "\n".join(s["text"] for s in policy["spans"]) + "\n专项支持额30万元"
        if cutoff:
            text = text.replace("至 2027-02-01", "至 2027-02-01 " + cutoff)
        notice = capture(req, law, f"专项{i}", f"period-{i}", text)
        body = {
            **packet(),
            "signal_id": notice["id"],
            "revision_id": notice["revision_id"],
            "window_end_time": cutoff,
            "valid_span_id": ref(notice, "有效")["span_id"],
            "idempotency_key": f"check-{i}",
        }
        for c in body["criteria"]:
            current = ref(notice, c["quote"])
            c.update(span_id=current["span_id"], quote=current["quote"])
        check = ok(req("editor", "POST", url, body))
        return dict(
            check_id=check["id"],
            owner_id=people["admin"],
            check_revision=check["revision"],
            step="assign",
            disposition="investigate",
            action_kind="qualification",
            due_on="2027-02-01",
            amounts=[dict(kind="support", value="300000", source=ref(notice, "专项支持额"))],
            next_step="请确认是否有采购计划及预算归口",
            expected_revision=0,
            idempotency_key=f"assign-{i}",
        )

    def act(body, step, rev, actor="admin", **fields):
        return req(
            actor,
            "POST",
            actions,
            dict(
                check_id=body["check_id"],
                owner_id=body["owner_id"],
                step=step,
                next_step="记录回访与核实进度",
                disposition="archive" if step == "abandon" else "investigate",
                check_revision=1,
                expected_revision=rev,
                idempotency_key=step + body["check_id"],
                **fields,
            ),
        )

    return req, people, url, actions, clock, fresh, act, proof, supplier


def get_ticket(data, body):
    row = next(x for x in data["items"] if x["check_id"] == body["check_id"])
    return row["decision"]["data"]["followup"]


def test_assignment_retries_receipt_and_transaction_rollback(team, monkeypatch):
    req, people, url, actions, _, fresh, act, _, _ = setup_case(team, monkeypatch)
    body = fresh()
    listing = url.replace("/policy-checks", "/assignments")
    bad = {**body, "amounts": [{**body["amounts"][0], "kind": "won"}]}
    assert req("editor", "POST", actions, bad).status_code == 422
    assert not ok(req("admin", "GET", listing))["items"]
    for i in range(3):
        received = get_ticket(
            ok(req("editor", "POST", actions, {**body, "idempotency_key": f"retry-{i}"})), body
        )
        assert received["status"] == "pending"
    tasks = ok(req("admin", "GET", listing))["items"]
    assert len(tasks) == 1 and tasks[0]["id"] == received["assignment_id"] and tasks[0]["due_at"]
    assert (
        req(
            "admin",
            "PATCH",
            "/api/commercial/assignments/" + tasks[0]["id"],
            dict(action="complete", expected_revision=1, idempotency_key="shortcut"),
        ).status_code
        == 409
    )
    assert act(body, "accept", 1, actor="editor").status_code == 403
    ticket = get_ticket(ok(act(body, "accept", 1)), body)
    assert ticket["status"] == "active" and ticket["accepted_by"] == people["admin"]
    assert len(ticket["events"]) == 2 and ticket["due_on"] == "2027-02-01"
    assert ticket["amounts"]["support"]["value"] == "300000"
    assert all(ticket["amounts"][k] is None for k in ("budget", "forecast", "won", "intent"))
    assert req("external", "GET", actions).status_code == 403


def test_intent_budget_denial_and_stale_notice(team, monkeypatch):
    req, people, _, actions, _, fresh, act, proof, supplier = setup_case(team, monkeypatch)
    src = source(team, "procurement")
    notice = capture(req, src, "采购意向", "intent", "采购人：合成工厂\n项目编号：RFP-1\n采购预算：100万元")
    link = "/api/commercial/spaces/" + people["space"] + "/radar-operations/intent-links"
    pin = ref(notice, "100万元")
    body = {
        **fresh(),
        "action_kind": "procurement",
        "intent_ref": pin,
        "amounts": [dict(kind="intent", value="1000000", source=pin)],
    }
    assert req("editor", "POST", actions, body).status_code == 409
    ok(
        req(
            "editor",
            "POST",
            link,
            dict(
                intent_revision=notice["revision_id"],
                decision="track",
                expected_revision=0,
                idempotency_key="track",
            ),
        )
    )
    ok(req("editor", "POST", actions, body))
    ok(act(body, "accept", 1))
    negative = capture(
        req, supplier, "回访确认", "defer", "申报主体：合成工厂\n客户确认预算尚未获批，暂缓采购。"
    )
    counter = ref(negative, "预算")
    ok(act(body, "supplement", 2, budget_counter=counter))
    ticket = get_ticket(ok(req("admin", "GET", actions)), body)
    assert ticket["intent"]["ref"] == pin and ticket["budget_state"] == "needs_verification"
    assert ticket["amounts"]["intent"]["value"] == "1000000" and ticket["amounts"]["budget"] is None
    assert ticket["amounts"]["won"] is None and ticket["events"][-1]["budget_counter"] == counter
    assert (
        act(
            body,
            "complete",
            3,
            reply=ref(proof["合成工厂"], "软件服务"),
            amounts=[dict(kind="budget", source=pin, value=1000000)],
        ).status_code
        == 422
    )
    capture(req, src, "采购意向", "intent", "采购人：合成工厂\n项目编号：RFP-1\n采购预算：80万元", "new")
    assert act(body, "complete", 3, reply=ref(proof["合成工厂"], "软件服务")).status_code == 409
    response = req("admin", "GET", actions)
    assert "100万元" not in response.text and "尚未获批" not in response.text
    restrict(req, src)
    assert "100万元" not in req("editor", "GET", actions).text


def test_due_receiver_totals_include_closed_and_supplement(team, monkeypatch):
    req, _, url, actions, clock, fresh, act, _, supplier = setup_case(team, monkeypatch)
    a, b, c = fresh(), fresh(2, "13:00"), fresh(3)
    for body in (a, b, c):
        ok(req("editor", "POST", actions, body))
        ok(act(body, "accept", 1))
    clock[0] = clock[0].replace(hour=14)
    reply = capture(
        req, supplier, "回访记录", "confirmed", "申报主体：合成工厂\n客户确认现阶段暂不启动采购。"
    )
    evidence = ref(reply, "暂不启动")
    assert act(b, "complete", 2, reply=evidence).status_code == 409
    ok(act(b, "abandon", 2))
    ok(act(a, "complete", 2, reply=evidence))
    result = ok(act(c, "supplement", 2))
    assert result["due"] == dict(due=3, on_time=1, abandoned=1, supplement=1, pending=0, late=0)
    assert ok(req("editor", "GET", actions))["due"]["due"] == 0
    tasks = ok(req("admin", "GET", url.replace("/policy-checks", "/assignments")))["items"]
    assert sorted(t["status"] for t in tasks) == ["completed", "open", "returned"]
    assert act(a, "supplement", 3).status_code == 409


def test_reevaluation_returns_open_task_and_allows_fresh_dispatch(team, monkeypatch):
    req, people, url, actions, _, fresh, _, _, _ = setup_case(team, monkeypatch)
    body = fresh()
    ok(req("editor", "POST", actions, body))
    old = ok(req("editor", "GET", url))["items"][0]
    from app.api.commercial_policy import PolicyCheck, Criterion

    new = {key: value for key, value in old["data"].items() if key in PolicyCheck.model_fields}
    new["criteria"] = [
        {**{field: v for field, v in c.items() if field in Criterion.model_fields}, "reconfirmed": True}
        for c in new["criteria"]
    ]
    revised = ok(req("editor", "POST", url, {**new, "idempotency_key": "second", "expected_revision": 1}))
    assert revised["revision"] == 2
    jobs = url.replace("/policy-checks", "/assignments")
    assert ok(req("admin", "GET", jobs))["items"][0]["status"] == "returned"
    assert req("editor", "POST", actions, body).status_code == 409
    amended = {**body, "check_revision": 2, "expected_revision": 1, "idempotency_key": "new-dispatch"}
    result = ok(req("editor", "POST", actions, amended))
    assert get_ticket(result, amended)["status"] == "pending"
    assert len([r for r in ok(req("admin", "GET", jobs))["items"] if r["status"] == "open"]) == 1


def test_signed_amount_requires_contract_and_preserves_other_columns(team, monkeypatch):
    req, _, _, actions, _, fresh, act, _, supplier = setup_case(team, monkeypatch)
    body = fresh()
    ok(req("editor", "POST", actions, body))
    ok(act(body, "accept", 1))
    advice = capture(
        req,
        supplier,
        "回访单据",
        "amounts",
        "申报主体：合成工厂\n合同草案，尚未正式签订，合同金额8万元。\n预算批复12万元。\n预计收入7万元。\n双方已签署合同，合同金额8万元。",
    )
    value = lambda kind, amount, anchor: dict(kind=kind, value=amount, source=ref(advice, anchor))
    reply = ref(advice, "预算批复")
    assert act(body, "complete", 2, reply=reply, amounts=[value("won", 80000, "草案")]).status_code == 422
    result = ok(
        act(
            body,
            "complete",
            2,
            reply=reply,
            amounts=[
                value("budget", 120000, "预算批复"),
                value("forecast", 70000, "预计收入"),
                value("won", 80000, "双方已签署"),
            ],
        )
    )
    ticket = get_ticket(result, body)
    assert ticket["amounts"]["intent"] is None
    assert [ticket["amounts"][k]["value"] for k in ("support", "budget", "forecast", "won")] == [
        "300000",
        "120000",
        "70000",
        "80000",
    ]
