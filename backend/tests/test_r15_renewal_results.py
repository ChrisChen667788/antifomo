"""Office renewal decisions do not mutate the signed contract or recognize income."""

from base64 import b64encode
from uuid import uuid4

from fastapi import HTTPException

from app.services import commercial_renewal_results as service
from test_commercial_r8_revenue import roles  # noqa: F401
from test_commercial_service_cases import post, service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401
from test_r15_success_period import fixture, day


def source(roles):
    call, _, _, _, signal = roles
    call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + signal["source_id"],
        {
            "name": "隔离采购样本",
            "entry_url": "https://rfp.example",
            "approved_domains": ["rfp.example"],
            "authorization_ref": "owned-sample",
            "kind": "company",
            "status": "active",
            "expected_revision": 1,
            "readable_scope": "body_and_attachments",
        },
    )

    def upload(name, choice, delta="", extra=""):
        content = f"合同 {name} 期间 {day(-2)} 至 {day(1)}\n客户决定 {service.CHOICES[choice]} {day()}"
        if choice != "lost":
            content += "\n已签金额 CNY 80"
        if delta:
            content += "\n范围变化 " + delta
        content += extra
        return call(
            "admin",
            "POST",
            "/api/intelligence/signals/" + signal["id"] + "/attachments",
            {
                "revision_id": signal["revision_id"],
                "url": "https://rfp.example/" + uuid4().hex + ".txt",
                "filename": "续约回执.txt",
                "expected_version": 0,
                "content_base64": b64encode(content.encode()).decode(),
            },
        )["id"]

    return upload


def base(roles):
    call, _, ticket_url, *_ = roles
    url = ticket_url.replace("service-cases", "fulfillment/renewals")

    def submit(item, action, expected, actor="admin", code=200, **fields):
        body = dict(
            action=action,
            handoff_rev=item["revision"],
            expected_revision=expected,
            idempotency_key=uuid4().hex,
            note="已确认转交实录",
        )
        if action == "result":
            body.update(user_view="使用率下降", payer_view="待确认预算")
        return call(actor, "POST", url + "/" + item["id"], body | fields, code)

    def get(actor="service"):
        return call(actor, "GET", url)

    return submit, get


def test_three_formal_receipts_and_one_pending(roles):
    upload = source(roles)
    submit, get = base(roles)
    for index, kind in enumerate(["renew", "adjust", "lost", "pending"]):
        name = "合成合同" + str(index)
        *_, read, publish = fixture(roles, name)
        item = publish(read())
        submit(item, "accept", 0, "editor", 403)
        submit(item, "accept", 0)
        delta = "减一条接入" if kind == "adjust" else ""
        if kind == "pending":
            submit(item, "result", 1, code=422, choice=kind, decided_on=day())
            cmd = dict(choice=kind, next_check=day(4), scope_delta="讨论扩容")
        else:
            cmd = dict(choice=kind, decided_on=day(), scope_delta=delta)
            submit(item, "result", 1, code=422, **cmd)
            if kind == "renew":
                submit(
                    item,
                    "result",
                    1,
                    code=422,
                    **cmd,
                    proof_ref=upload("其他合同", kind),
                )
                submit(
                    item,
                    "result",
                    1,
                    code=422,
                    **cmd,
                    proof_ref=upload(name, kind, extra="\n草案"),
                )
            cmd["proof_ref"] = upload(name, kind, delta)
        result = submit(item, "result", 1, **cmd)
        assert result["data"]["income"] is None
        if kind == "renew":
            assert result["data"]["signed_amount"] == {"currency": "CNY", "value": "80"}
        submit(item, "ack", 2, "service")
    board = get()
    assert board["totals"] == dict(known=3, renew=1, adjust=1, lost=1, pending=1)
    assert all(x["receipt"] for x in board["items"])


def test_return_then_amend_and_discuss_without_signing(roles):
    submit, get = base(roles)
    *_, read, publish = fixture(roles)
    first = publish(read())
    submit(first, "return", 0, note="缺少复核样本")
    assert get()["items"][0]["status"] == "returned"
    second = publish(read(), note="已补充核查说明")
    submit(first, "accept", 0, code=409)
    submit(second, "accept", 0)
    submit(
        second,
        "result",
        1,
        choice="pending",
        scope_delta="讨论扩大范围",
        next_check=day(1),
    )
    assert get()["totals"]["known"] == 0 and get()["totals"]["pending"] == 1
    entry = get()["items"][0]
    assert entry["result"]["decided_on"] is None and entry["result"][
        "next_check"
    ] == day(1)


def test_one_linked_expansion_and_lost_ack_response(roles, monkeypatch):
    submit, get = base(roles)
    call, ids, path, _, signal = roles
    _, ticket, _, read, publish = fixture(roles)
    second = call(
        "admin",
        "POST",
        f"/api/intelligence/sources/{signal['source_id']}/imports",
        dict(
            url="https://rfp.example/new-scope",
            title="合成扩展需求",
            body="计划增购新接口。",
            authorization_ref="owned-sample",
            idempotency_key="second",
        ),
    )["signals"][0]
    paragraph = second["spans"][0]
    route = path + "/" + ticket["id"] + "/expansions"
    suggestion = post(
        call,
        "editor",
        route,
        ticket,
        dict(
            action="suggest",
            evidence={
                "signal_id": second["id"],
                "revision_id": second["revision_id"],
                "span_id": paragraph["id"],
                "quote": paragraph["text"],
            },
            department="模拟二部",
            value="核对接口",
            counterevidence="待确认",
            next_step="确认报价",
            kind="expansion",
            owner_id=ids["admin"],
        ),
    )
    converted = post(
        call,
        "admin",
        route,
        suggestion,
        dict(
            action="accept",
            decision_reason="核对新增范围",
            candidate_id=suggestion["data"]["expansions"][0]["id"],
        ),
    )
    oid = converted["data"]["expansions"][0]["opportunity_id"]
    handoff = publish(read())
    submit(handoff, "accept", 0)
    result = submit(
        handoff, "result", 1, choice="pending", expansion_id=oid, next_check=day(2)
    )
    original = service.records.write

    def interrupted(*a, **kw):
        saved = original(*a, **kw)
        if kw["kind"] == service.RECEIPT:
            raise HTTPException(504, "合成回执超时")
        return saved

    with monkeypatch.context() as patch:
        patch.setattr(service.records, "write", interrupted)
        submit(handoff, "ack", 2, "service", 504, idempotency_key="same-ack")
    receipts = [
        submit(handoff, "ack", 2, "service", idempotency_key="same-ack")
        for _ in range(2)
    ]
    assert receipts[0] == receipts[1]
    board = get()["items"][0]
    assert board["result"] == result["data"] and board["receipt"] == receipts[0]
    assert list(board["expansions"]) == [oid]
    submit(handoff, "ack", 2, "service", 409)
