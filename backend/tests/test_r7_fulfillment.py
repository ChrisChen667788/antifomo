"""Authenticated, isolated 2.33–2.35 delivery, contract and sales hand-off scenarios."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.services.commercial_r7_service import advance, diagnosis
from test_commercial_service_cases import post, service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401
from test_r6_service_delivery import source_ref, withdraw


def metric_input(inp):
    return {
        "scope": {
            "delivery_id": inp["delivery_id"],
            "revision": inp["delivery_revision"],
            "purpose": "service",
            "item_id": inp["item_id"],
        },
        "metric": "端到端时延",
        "unit": "ms",
        "target": 20.5,
        "comparison": "at_most",
        "expected_revision": 0,
        "idempotency_key": "target",
    }


def test_233_pinned_threshold_retest_independent_signature_revocation_and_replay(service_basis):
    call, ids, path, inp, _ = service_basis
    board = path.replace("service-cases", "fulfillment")
    target = metric_input(inp)
    cfg, ref = source_ref(call, ids["space"], "field-latency", "现场测量使用同一数据与负载")
    call("external", "GET", board, code=403)
    assert call("editor", "GET", board)["scopes"][0]["item_id"] == inp["item_id"]
    call("editor", "POST", board + "/metrics", target, 403)
    metric = call("admin", "POST", board + "/metrics", target)
    assert call("admin", "POST", board + "/metrics", target) == metric
    call("admin", "POST", board + "/metrics", {**target, "unit": "秒"}, 409)
    p = board + "/metrics/" + metric["id"]
    sample = {
        "environment": "现场集群，同一组样本",
        "measured_at": datetime.now(UTC).isoformat(),
        "evidence": ref,
    }
    post(
        call,
        "admin",
        p + "/measurements",
        metric,
        {**sample, "observed": 17, "measured_at": (datetime.now(UTC) + timedelta(days=1)).isoformat()},
        422,
    )
    failed = post(call, "admin", p + "/measurements", metric, {**sample, "observed": 22})
    assert failed["data"]["state"] == "retest" and failed["data"]["sample"]["delta"] == 1.5
    decision = {"decision": "confirm", "reason": "按约定负载复核"}
    post(call, "editor", p + "/verification", failed, decision, 409)
    post(call, "admin", p + "/measurements", metric, {**sample, "observed": 20}, 409)
    good = post(call, "admin", p + "/measurements", failed, {**sample, "observed": 20.5})
    assert good["data"]["state"] == "awaiting_review" and good["data"]["sample"]["delta"] == 0
    post(call, "admin", p + "/verification", good, decision, 403)
    done = post(call, "editor", p + "/verification", good, decision)
    assert done["data"]["state"] == "confirmed" and done["data"]["review"]["actor"] == ids["editor"]
    assert call("editor", "GET", board)["metrics"][0]["revision"] == 4
    history = call("editor", "GET", p + "/history")["items"]
    assert [version["data"]["state"] for version in history] == [
        "awaiting_sample",
        "retest",
        "awaiting_review",
        "confirmed",
    ]

    update = call(
        "admin",
        "POST",
        f"/api/intelligence/sources/{cfg['id']}/imports",
        {
            "url": "https://service.example/field-latency",
            "title": "field-latency",
            "body": "改用新的现场负载采集实测",
            "authorization_ref": "local-synthetic",
            "idempotency_key": "field-latency-v2",
        },
    )["signals"][0]
    assert update["id"] == ref["signal_id"] and update["revision_id"] != ref["revision_id"]
    assert call("editor", "GET", board)["metrics"][0]["sample_current"] is False
    fresh = {
        "signal_id": update["id"],
        "revision_id": update["revision_id"],
        "span_id": update["spans"][0]["id"],
        "quote": update["spans"][0]["text"],
    }
    row = post(call, "admin", p + "/measurements", done, {**sample, "observed": 19, "evidence": fresh})
    assert row["sample_current"] is True and row["data"]["review"] is None
    withdraw(call, cfg)
    assert call("editor", "GET", board)["metrics"] == []
    call("editor", "GET", p + "/history", code=403)
    post(call, "editor", p + "/verification", row, decision, 403)


def test_234_contract_deadline_across_holiday_makeup_and_customer_wait():
    dt = datetime.fromisoformat
    terms = {
        "opens": "09:00",
        "closes": "18:00",
        "weekdays": list(range(5)),
        "holidays": ["2026-11-13"],
        "work_dates": ["2026-11-14"],
    }

    def entry(action, state, stamp):
        return {"action": action, "state": state, "at": stamp + ":00+08:00"}

    opened = entry("open", "open", "2026-11-12T17:30")
    waiting = entry("wait", "waiting", "2026-11-14T09:30")
    resumed = entry("resume", "open", "2026-11-14T10:30")
    data = {
        "calendar": "custom",
        "contract_terms": terms,
        "sla_minutes": 120,
        "pause_while_waiting": True,
        "state": "waiting",
        "events": [opened, waiting],
    }
    paused = diagnosis(data, dt("2026-11-14T10:00:00+08:00"))
    assert (paused["state"], paused["due_at"], paused["remaining_minutes"]) == ("paused", None, 60)
    active = {**data, "state": "open", "events": [opened, waiting, resumed]}
    now = dt("2026-11-14T10:40:00+08:00")
    result = diagnosis(active, now)
    assert (result["state"], result["due_at"], result["remaining_minutes"]) == (
        "running",
        "2026-11-14T11:30:00+08:00",
        50,
    )
    assert diagnosis(active, dt("2026-11-14T11:31:00+08:00"))["state"] == "overdue"
    close = entry("verify", "closed", "2026-11-14T11:33")
    assert (
        diagnosis(
            {**active, "events": [*active["events"], close], "state": "closed"}, now + timedelta(days=1)
        )["state"]
        == "closed_late"
    )
    assert diagnosis({**data, "sla_minutes": None}, now)["state"] == "no_terms"
    assert advance(now, 50000, {**data, "contract_terms": {**terms, "weekdays": []}}) is None
    assert advance(now, 10, {**data, "calendar": "24x7"}) == now + timedelta(minutes=10)


def test_234_contract_action_reply_and_exit_gate(service_basis):
    call, ids, path, inp, _ = service_basis
    board = path.replace("service-cases", "fulfillment")
    contracts = path.replace("service-cases", "service-contracts")
    contract = call(
        "editor",
        "POST",
        contracts,
        {
            "contract_ref": "支持协议 234",
            "calendar": "custom",
            "opens": "09:00",
            "closes": "18:00",
            "weekdays": [0, 1, 2, 3, 4],
            "sla_minutes": 90,
            "expected_revision": 0,
            "idempotency_key": "terms",
        },
    )
    row = call("editor", "POST", path, {**inp, "contract": {"id": contract["id"], "revision": 1}})
    detail = board + "/cases/" + row["id"]
    action = {
        "reason": "等待客户现场验机",
        "action": "约客户远程复验",
        "due_on": "2026-12-01",
        "idempotency_key": "plan",
    }
    assert call("editor", "GET", board)["cases"][0]["diagnosis"]["due_at"]
    pending = post(call, "editor", detail + "/followups", row, action)
    assert post(call, "editor", detail + "/followups", row, action) == pending
    assert pending["data"]["r7_followup"]["clock_at_open"]["state"] == "running"
    post(call, "editor", detail + "/followups", pending, {**action, "idempotency_key": "another"}, 409)
    reply = {"conversation": "工单电话 12", "feedback": "现场已复验并认可结果"}
    post(call, "editor", detail + "/replies", row, reply, 409)
    completed = post(call, "editor", detail + "/replies", pending, reply)
    assert completed["data"]["r7_followup"]["reply_id"] == completed["data"]["r7_replies"][0]["id"]
    assert completed["data"]["r7_followup"]["status"] == "completed"
    call(
        "admin",
        "POST",
        f"/api/commercial/spaces/{ids['space']}/pilot/exit",
        {
            "reason": "结束本次试点",
            "reconciliation_owner_id": ids["editor"],
            "idempotency_key": "exit",
        },
    )
    post(call, "editor", detail + "/replies", completed, reply, 409)
    call("admin", "POST", board + "/metrics", metric_input(inp), 409)


def test_235_customer_reply_sales_return_accept_then_verified_lost_and_source_revocation(service_basis):
    call, ids, path, inp, _ = service_basis
    board = path.replace("service-cases", "fulfillment")
    cfg, ref = source_ref(call, ids["space"], "renewal-interest", "生产部确认希望讨论延长现场服务")
    row = call("editor", "POST", path, inp)
    detail = board + "/cases/" + row["id"]
    assert call("admin", "GET", board)["funnel"]["won_per_accepted"] is None
    body = {
        "action": "suggest",
        "kind": "renewal",
        "department": "生产部",
        "owner_id": ids["admin"],
        "value": "希望延续服务",
        "counterevidence": "预算待批",
        "next_step": "核准预算",
        "evidence": ref,
    }
    post(call, "editor", detail + "/expansions", row, body, 422)
    post(call, "editor", detail + "/expansions", row, {**body, "reply_id": str(uuid4())}, 404)
    row = post(
        call,
        "editor",
        detail + "/replies",
        row,
        {"conversation": "回访会议 1", "feedback": "希望明年继续合作"},
    )
    reply_id = row["data"]["r7_replies"][0]["id"]
    row = post(call, "editor", detail + "/expansions", row, {**body, "reply_id": reply_id})
    candidate = row["data"]["expansions"][0]
    assert candidate["reply_id"] == reply_id
    decline = {"action": "return", "candidate_id": candidate["id"], "decision_reason": "需补充范围"}
    post(call, "editor", detail + "/expansions", row, decline, 403)
    row = post(call, "admin", detail + "/expansions", row, decline)
    row = post(call, "editor", detail + "/expansions", row, {**body, "reply_id": reply_id})
    cid = row["data"]["expansions"][-1]["id"]
    row = post(
        call,
        "admin",
        detail + "/expansions",
        row,
        {"action": "accept", "candidate_id": cid, "decision_reason": "已补充联系人，由我核实"},
    )
    linked = row["data"]["expansions"][-1]["opportunity_id"]
    funnel = call("admin", "GET", board)["funnel"]
    assert (
        funnel["accepted"],
        funnel["returned"],
        funnel["won"],
        funnel["lost"],
        funnel["won_per_accepted"],
    ) == (1, 1, 0, 0, 0)
    closure = {"candidate_id": cid, "reply_id": reply_id, "outcome": "lost", "reason": "客户通知本年度不续约"}
    post(call, "admin", detail + "/outcomes", row, closure, 409)
    terminal = call(
        "admin",
        "POST",
        "/api/commercial/opportunities/" + linked + "/stage",
        {
            "expected_revision": 1,
            "stage": "lost",
            "reason": "合成客户未通过续约预算",
            "exit_evidence": [ref],
            "idempotency_key": "close",
        },
    )
    post(call, "editor", detail + "/outcomes", row, closure, 403)
    post(call, "admin", detail + "/outcomes", row, {**closure, "reply_id": str(uuid4())}, 404)
    post(call, "admin", detail + "/outcomes", row, {**closure, "outcome": "won"}, 409)
    done = post(call, "admin", detail + "/outcomes", row, {**closure, "idempotency_key": "result"})
    assert done["data"]["expansions"][-1]["r7_outcome"]["opportunity_revision"] == terminal["revision"]
    assert (
        post(call, "admin", detail + "/outcomes", row, {**closure, "idempotency_key": "result"})["revision"]
        == done["revision"]
    )
    assert call("editor", "GET", board)["funnel"]["lost"] == 1
    withdraw(call, cfg)
    hidden = call("admin", "GET", board)
    assert hidden["cases"][0]["data"]["expansions"] == []
    assert hidden["funnel"]["lost"] == 0 and hidden["funnel"]["won_per_accepted"] is None


def test_235_won_conversion_requires_winning_the_linked_opportunity(service_basis):
    call, ids, path, inp, _ = service_basis
    board = path.replace("service-cases", "fulfillment")
    _, customer = source_ref(
        call, ids["space"], "renewal-contract", "合成客户确认扩容需求、预算窗口与数据授权"
    )
    _, fit = source_ref(call, ids["space"], "renewal-fit", "合成验收确认当前产品覆盖扩容所需能力")
    case = call("editor", "POST", path, inp)
    detail = board + "/cases/" + case["id"]
    case = post(
        call,
        "editor",
        detail + "/replies",
        case,
        {"conversation": "回访邀请 7", "feedback": "核实扩容需求及经费"},
    )
    reply = case["data"]["r7_replies"][0]["id"]
    case = post(
        call,
        "editor",
        detail + "/expansions",
        case,
        {
            "action": "suggest",
            "kind": "renewal",
            "department": "运维部",
            "owner_id": ids["admin"],
            "value": "延续现有服务",
            "counterevidence": "采购尚未签署",
            "next_step": "确认续约报价",
            "evidence": customer,
            "reply_id": reply,
        },
    )
    cid = case["data"]["expansions"][0]["id"]
    case = post(
        call,
        "admin",
        detail + "/expansions",
        case,
        {"action": "accept", "candidate_id": cid, "decision_reason": "启动续约销售"},
    )
    linked = "/api/commercial/opportunities/" + case["data"]["expansions"][0]["opportunity_id"]
    draft = call(
        "editor",
        "POST",
        "/api/commercial/drafts",
        {
            "space_id": ids["space"],
            "title": "扩容能力",
            "kind": "capability",
            "content": {"evidence": fit},
            "idempotency_key": "renew-cap",
        },
        201,
    )
    review = call("admin", "POST", "/api/reviews", {"draft_id": draft["id"], "expected_revision": 1}, 201)
    call(
        "admin",
        "POST",
        f"/api/reviews/{review['id']}/decision",
        {
            "expected_revision": 1,
            "expected_digest": draft["content_digest"],
            "decision": "approved",
            "reason": "核对合成验收记录",
        },
    )
    facts = {
        key: {"value": "yes", "evidence": [customer]}
        for key in ["pain_value", "data_authorized", "stakeholder_path", "timing"]
    }
    facts["capability_fit"] = {"value": "yes", "evidence": [fit]}
    for stage in ("discovery", "qualified", "solution", "proposal", "won"):
        deal = call("admin", "GET", linked)
        if stage != "won":
            call(
                "admin",
                "POST",
                linked + "/assessments",
                {
                    "expected_revision": deal["revision"],
                    "idempotency_key": "assess-" + stage,
                    "problem": "核准服务续约范围",
                    "problem_type": "process",
                    "facts": facts,
                    "capability_review_id": review["id"],
                },
                201,
            )
            deal = call("admin", "GET", linked)
        call(
            "admin",
            "POST",
            linked + "/stage",
            {
                "expected_revision": deal["revision"],
                "stage": stage,
                "reason": "本阶段证据已核准",
                "exit_evidence": [customer],
                "idempotency_key": "move-" + stage,
            },
        )
    post(
        call,
        "admin",
        detail + "/outcomes",
        case,
        {"candidate_id": cid, "reply_id": reply, "outcome": "won", "reason": "已签约续期"},
    )
    totals = call("admin", "GET", board)["funnel"]
    assert totals["accepted"] == totals["won"] == 1 and totals["won_per_accepted"] == 1.0


def test_2362_customer_visit_is_independent_of_contract_and_replays(service_basis, monkeypatch):
    call, ids, path, inp, _ = service_basis
    board = path.replace("service-cases", "fulfillment")
    row = call("editor", "POST", path, inp)
    followups = board + "/cases/" + row["id"] + "/followups"
    action = {"reason": "核对项目适用的合同修订", "action": "与客户核实合同编号", "due_on": "2000-01-01"}
    post(call, "editor", followups, row, action, 409)
    post(call, "editor", followups, row, {**action, "plan": "reschedule"}, 409)
    first = post(call, "editor", followups, row, {**action, "plan": "schedule"})
    assert first["next_visit_status"] == "overdue"
    assert first["data"]["r7_followup"]["clock_at_open"] is None
    next_visit = (datetime.now(UTC).date() + timedelta(days=2)).isoformat()
    update = {**action, "due_on": next_visit, "plan": "reschedule", "idempotency_key": "replan"}
    moved = post(call, "editor", followups, first, update)
    # A retry on a later day must return the same receipt while the live case keeps accruing work.
    from app.services import commercial_service_cases, commercial_service_clocks

    future = datetime.now(UTC) + timedelta(days=4)

    class LaterClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return future.astimezone(tz) if tz else future.replace(tzinfo=None)

    monkeypatch.setattr(commercial_service_cases, "datetime", LaterClock)
    monkeypatch.setattr(commercial_service_clocks, "datetime", LaterClock)
    assert moved == post(call, "editor", followups, first, update)
    live = call("editor", "GET", path + "/" + row["id"])
    assert live["clocks"]["work_minutes"] > moved["clocks"]["work_minutes"]
    assert live["next_visit_status"] == "overdue"
    assert moved["next_visit_status"] == "pending"
    previous = moved["data"]["r7_followup_history"]
    assert [(r["status"], r["due_on"]) for r in previous] == [("rescheduled", "2000-01-01")]
    assert moved["data"]["r7_followup"]["due_on"] == next_visit
    assert moved["data"]["events"] == first["data"]["events"]
    call("external", "GET", board, code=403)
    assert call("editor", "GET", board)["cases"][0]["diagnosis"]["state"] == "no_terms"
    assert call("editor", "GET", f"/api/commercial/spaces/{ids['space']}/service-cases?view=contract_overdue")["items"] == []
    post(call, "editor", followups, first, {**update, "idempotency_key": "stale"}, 409)


def test_2362_rescheduling_changes_only_the_visit_on_a_paused_case(service_basis):
    call, ids, path, inp, _ = service_basis
    board = path.replace("service-cases", "fulfillment")
    contract = call("editor", "POST", path.replace("service-cases", "service-contracts"), {
        "contract_ref": "暂停试验条款", "calendar": "24x7", "pause_while_waiting": True, "pause_rule": "contract",
        "sla_minutes": 380, "expected_revision": 0, "idempotency_key": "2362-clock",
    })
    row = call("editor", "POST", path, {**inp, "contract": {"id": contract["id"], "revision": 1}})
    paused = post(call, "editor", path + "/" + row["id"] + "/events", row, {"action": "wait", "note": "等待联调窗口"})
    followups = board + "/cases/" + row["id"] + "/followups"
    action = {"reason": "客户等待复验", "action": "确认联调窗口", "due_on": "2100-11-30"}
    first = post(call, "editor", followups, paused, {**action, "plan": "schedule"})
    moved = post(call, "editor", followups, first, {**action, "plan": "reschedule", "due_on": "2100-12-02"})
    assert moved["clocks"]["remaining_minutes"] == paused["clocks"]["remaining_minutes"]
    ticket = call("editor", "GET", board)["cases"][0]
    assert ticket["diagnosis"]["state"] == "paused" and ticket["diagnosis"]["due_at"] is None
    assert ticket["data"]["r7_followup"]["due_on"] == "2100-12-02"
    assert ticket["data"]["owner_id"] == ids["editor"]
