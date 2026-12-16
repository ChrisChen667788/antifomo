"""Service cases keep their own clock and confirmation, even for signed delivery."""

import json
import os
from base64 import b64encode
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from test_commercial_service_cases import service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401

from app.services.commercial_service_clocks import ZONE


def report(file, data):
    if out := os.environ.get("AF_SHIFT_RECEIPT"):
        Path(out, file).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        )


def contract(call, path, minutes=90):
    result = call(
        "editor",
        "POST",
        path.replace("service-cases", "service-contracts"),
        {
            "contract_ref": "支持协议甲",
            "sla_minutes": minutes,
            "calendar": "24x7",
            "expected_revision": 0,
            "idempotency_key": "contract-144",
        },
    )
    return {k: result[k] for k in ("id", "revision")}


def exercise_shift(call, ids, path, inp, signal, lot):
    pin = contract(call, path)
    now = datetime.now(ZONE).replace(second=0, microsecond=0)

    def shifted(hours):
        return (now + timedelta(hours=hours)).isoformat()

    def window(expired):
        begin, end = shifted(-2), shifted(-1 if expired else 2)
        text = (
            "合同 支持协议甲 同意维护 "
            + begin[:16].replace("T", " ")
            + " 至 "
            + end[:16].replace("T", " ")
            + "\n"
            + ("禁止回退" if expired else "允许回退")
        )
        file = call(
            "admin",
            "POST",
            "/api/intelligence/signals/" + signal["id"] + "/attachments",
            {
                "revision_id": signal["revision_id"],
                "url": "https://rfp.example/" + str(uuid4()) + ".txt",
                "filename": "批复.txt",
                "expected_version": 0,
                "content_base64": b64encode(text.encode()).decode(),
            },
        )
        return {
            "window_attachment_id": file["id"],
            "window_start": begin,
            "window_end": end,
        }

    results = {}
    for two_gaps in (True, False):
        ticket = call(
            "editor",
            "POST",
            path,
            {**inp, "contract": pin, "idempotency_key": str(uuid4())},
        )
        original = ticket["data"]["events"][0]
        route = path + "/" + ticket["id"] + "/events"
        moved = call(
            "editor",
            "POST",
            route,
            {
                "action": "assign",
                "owner_id": ids["service"],
                "note": "交给服务复核",
                "expected_revision": 1,
                "idempotency_key": "shift",
            },
        )
        assert (
            moved["handover"]["on_duty"] == ids["editor"]
            and moved["data"]["owner_id"] == ids["service"]
        )
        read = {
            "contract": pin,
            "lot": lot,
            "delivery_revision": inp["delivery_revision"],
            **window(two_gaps),
            "rollback_allowed": not two_gaps,
            "contact": "项目接口人",
            "escalation": "服务主管",
            "waiting_for": "项目方",
            "first_inspection": shifted(1),
            "observe_until": shifted(3),
            "next_visit_at": shifted(2),
        }
        cmd = {
            "action": "accept_shift",
            "note": "独立核对",
            "readback": read,
            "expected_revision": 2,
            "idempotency_key": "accept",
        }
        call("admin", "POST", route, cmd, 403)
        call(
            "service",
            "POST",
            route,
            {**cmd, "readback": {**read, "lot": {**lot, "revision": 1}}},
            409,
        )
        saved = call("service", "POST", route, cmd)
        assert saved == call("service", "POST", route, cmd)
        checked = call("service", "GET", path + "/" + ticket["id"])
        assert (
            len(checked["data"]["events"]) == 3
            and checked["data"]["events"][0] == original
        )
        state = checked["handover"]
        if two_gaps:
            assert (
                state["missing"] == ["回退权限待核", "维护窗口无效或已过期"]
                and state["on_duty"] == ids["editor"]
            )
            assert checked["data"]["shift"]["readback"]["escalation"] == "服务主管"
        else:
            assert state["state"] == "accepted" and state["on_duty"] == ids["service"]
            call(
                "service",
                "POST",
                route,
                {**cmd, "expected_revision": 3, "idempotency_key": "again"},
                409,
            )
        results["expired" if two_gaps else "complete"] = {
            "state": state,
            "readback": checked["data"]["shift"],
            "timeline": checked["data"]["events"],
        }
    report("handover.json", results)


def test_unverified_terms_and_other_account_are_not_promises(service_basis):  # noqa: F811
    call, ids, path, inp, signal = service_basis
    first = call(
        "editor", "POST", path, {**inp, "contract_ref": "手记甲", "sla_minutes": 15}
    )
    assert (
        first["handover"]["can_promise"] is False
        and first["clocks"]["remaining_minutes"] is None
    )
    source = call(
        "admin",
        "POST",
        "/api/intelligence/sources/" + signal["source_id"] + "/imports",
        {
            "url": "https://rfp.example/another",
            "title": "另一客户的项目",
            "body": "采购人：合成二厂\n项目编号：RFP-2\n合规服务",
            "authorization_ref": "owned-sample",
            "idempotency_key": "notice-2",
        },
    )["signals"][0]
    customer = call(
        "editor",
        "POST",
        "/api/commercial/accounts",
        {
            "space_id": ids["space"],
            "name": "合成二厂",
            "signal_ids": [source["id"]],
            "idempotency_key": "buyer-2",
        },
        201,
    )
    other = call(
        "editor",
        "POST",
        "/api/commercial/opportunities",
        {
            "space_id": ids["space"],
            "account_id": customer["id"],
            "signal_id": source["id"],
            "title": "第二单",
            "owner_id": ids["editor"],
            "next_action": "核实",
            "reason": "第二家",
            "idempotency_key": "deal-2",
        },
        201,
    )
    bad = contract(
        call, "/api/commercial/opportunities/" + other["id"] + "/service-cases", 555
    )
    valid = contract(call, path)
    error = call(
        "editor",
        "POST",
        path,
        {**inp, "contract": bad, "idempotency_key": "wrong"},
        404,
    )
    assert "555" not in str(error) and "支持协议甲" not in str(error)
    second = call("editor", "POST", path, {**inp, "idempotency_key": "second"})
    assert (
        not second["handover"]["can_promise"]
        and second["clocks"]["remaining_minutes"] is None
    )
    route = path + "/" + second["id"] + "/events"
    returned = call(
        "editor",
        "POST",
        route,
        {
            "action": "return_shift",
            "note": "缺合同",
            "proof_owner_id": ids["admin"],
            "expected_revision": 1,
            "idempotency_key": "return",
        },
    )
    assert returned["data"]["proof_owner_id"] == ids["admin"]
    linked = call(
        "editor",
        "POST",
        route,
        {
            "action": "link_contract",
            "note": "已核本合同",
            "contract_pin": valid,
            "expected_revision": 2,
            "idempotency_key": "link",
        },
    )
    assert (
        linked["handover"]["can_promise"]
        and linked["data"]["contract"] == valid
        and linked["clocks"]["remaining_minutes"] is not None
    )
    report(
        "intake.json",
        {
            "manual": first["handover"],
            "absent": second["handover"],
            "unrelated_response": error,
            "linked": linked["handover"],
        },
    )
