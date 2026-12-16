"""Compare frozen service calculations against hand-counted Beijing business minutes."""

from base64 import b64encode
from datetime import datetime
from uuid import uuid4

from test_commercial_service_cases import service_basis  # noqa: F401
from test_commercial_service_shift import report
from test_r5_commercial_journey import team  # noqa: F401

from app.services import commercial_service_cases as cases
from app.services.commercial_r7_service import diagnosis
from app.services.commercial_service_clocks import clocks


def t(hour, date="2026-11-12"):
    return date + "T" + hour + ":00+08:00"


def event(action, state, hour, **kw):
    return {"action": action, "state": state, "at": t(hour), **kw}


def base():
    return {
        "calendar": "custom",
        "contract": {"revision": 1},
        "contract_terms": {
            "calendar": "custom",
            "opens": "09:00",
            "closes": "18:00",
            "weekdays": list(range(5)),
            "holidays": ["2026-11-13"],
            "work_dates": ["2026-11-14"],
            "pause_rule": "approval",
            "pause_while_waiting": True,
            "sla_minutes": 60,
        },
        "sla_minutes": 60,
        "pause_while_waiting": True,
        "state": "open",
    }


def test_holiday_and_only_approved_customer_time(monkeypatch):
    import os

    if path := os.environ.get("AF_CLOCK_RECEIPT"):
        monkeypatch.setenv("AF_SHIFT_RECEIPT", path)
    data = base()
    accepted = t("09:30", "2026-11-14")
    data["events"] = [
        event("open", "open", "17:30"),
        {"action": "respond", "state": "open", "at": accepted},
    ]
    first = diagnosis(data, datetime.fromisoformat(accepted))
    assert (
        first["first_response_minutes"] == 60
        and first["response_due_at"] == accepted == first["due_at"]
    )
    assert [
        s["charged_seconds"] for s in first["segments"] if s["charged_seconds"]
    ] == [1800, 1800]
    data["events"] = [
        event("open", "open", "09:00"),
        event("wait", "waiting", "09:20", wait_target="internal"),
        event("resume", "open", "09:40"),
        event("wait", "waiting", "10:00", wait_target="customer"),
        event("assign", "waiting", "10:10"),
        event(
            "approve_pause",
            "waiting",
            "10:15",
            pause_window={"approved_at": t("10:15"), "until": t("10:45")},
        ),
        event("resume", "open", "10:45"),
        event("resolve", "verifying", "10:55"),
    ]
    asof = datetime.fromisoformat(t("11:00"))
    second = clocks(data, asof)
    assert (
        second["charged_minutes"] == 90
        and second["verification_minutes"] == 5
        and second["first_response_minutes"] == 60
    )
    assert second["due_at"] == t("10:00") and second["reopen_count"] == 0
    unresolved = diagnosis(
        {**data, "events": data["events"][:5], "state": "waiting"}, asof
    )
    assert (
        unresolved["pending_review"]
        and unresolved["overdue"] is None
        and unresolved["due_at"] is None
    )
    report("segments.json", {"first": first, "work": second, "missing": unresolved})


def test_same_epoch_supplement_and_deduplicated_warning(service_basis, monkeypatch):  # noqa: F811
    import os

    if path := os.environ.get("AF_CLOCK_RECEIPT"):
        monkeypatch.setenv("AF_SHIFT_RECEIPT", path)
    call, _, path, inp, _ = service_basis
    terms = path.replace("service-cases", "service-contracts")
    old = {
        "contract_ref": "支持甲",
        "sla_minutes": 90,
        "calendar": "custom",
        "opens": "09:00",
        "closes": "18:00",
        "expected_revision": 0,
        "idempotency_key": "base",
    }
    contract = call("editor", "POST", terms, old)
    pin = {"id": contract["id"], "revision": 1}
    new = call(
        "editor",
        "POST",
        terms,
        {
            **old,
            "expected_revision": 1,
            "closes": "19:00",
            "effective_at": t("18:00"),
            "idempotency_key": "add",
        },
    )
    monkeypatch.setattr(cases, "now", lambda: t("17:30"))
    case = call("editor", "POST", path, {**inp, "contract": pin})
    endpoint = path + "/" + case["id"] + "/events"
    monkeypatch.setattr(cases, "now", lambda: t("18:30"))
    amended = call(
        "editor",
        "POST",
        endpoint,
        {
            "action": "amend_terms",
            "contract_pin": {**pin, "revision": new["revision"]},
            "expected_revision": 1,
            "note": "按补充条款重算",
            "idempotency_key": "recalc",
        },
    )
    snapshot = amended["data"]["clock_revisions"][0]
    assert (
        snapshot["original"]["charged_minutes"] == 30
        and snapshot["updated"]["charged_minutes"] == 60
    )
    assert (
        snapshot["updated"]["due_at"] == t("19:00") and snapshot["delta_minutes"] == 30
    )
    warning = {
        "action": "clock_warning",
        "warning": {"clock_kind": "processing", "threshold_minutes": 45},
        "note": "内部提醒",
    }
    for i in (2, 3):
        current = call(
            "editor",
            "POST",
            endpoint,
            {**warning, "expected_revision": i, "idempotency_key": str(uuid4())},
        )
        assert (
            len(current["data"]["clock_alerts"]) == 1
            and current["data"]["events"] == amended["data"]["events"]
        )
        assert "r7_replies" not in current["data"] and current["data"][
            "clock_revisions"
        ] == [snapshot]
    report(
        "amendment.json",
        {
            "snapshot": snapshot,
            "internal": current["data"]["clock_alerts"],
            "customer_replies": 0,
        },
    )


def test_registered_pause_requires_current_file_and_is_reversible(
    service_basis, monkeypatch  # noqa: F811
):
    call, _, path, inp, signal = service_basis
    contract = call(
        "editor",
        "POST",
        path.replace("service-cases", "service-contracts"),
        {
            "contract_ref": "支持乙",
            "sla_minutes": 180,
            "calendar": "24x7",
            "pause_rule": "approval",
            "expected_revision": 0,
            "idempotency_key": "clock",
        },
    )
    monkeypatch.setattr(cases, "now", lambda: t("09:00"))
    row = call(
        "editor",
        "POST",
        path,
        {**inp, "contract": {"id": contract["id"], "revision": 1}},
    )
    endpoint = path + "/" + row["id"] + "/events"
    monkeypatch.setattr(cases, "now", lambda: t("10:00"))
    call(
        "editor",
        "POST",
        endpoint,
        {
            "action": "wait",
            "wait_target": "customer",
            "note": "等待反馈",
            "expected_revision": 1,
            "idempotency_key": "wait",
        },
    )
    origin = "/api/intelligence/sources/" + signal["source_id"]
    config = {
        "name": "隔离采购样本",
        "entry_url": "https://rfp.example",
        "approved_domains": ["rfp.example"],
        "authorization_ref": "owned-sample",
        "kind": "company",
        "status": "active",
        "expected_revision": 1,
        "readable_scope": "body_and_attachments",
    }
    call("admin", "PATCH", origin, config)
    text = "合同 支持乙 同意暂停 2026-11-12 10:15 至 2026-11-12 10:45"
    attachment = call(
        "admin",
        "POST",
        "/api/intelligence/signals/" + signal["id"] + "/attachments",
        {
            "revision_id": signal["revision_id"],
            "url": "https://rfp.example/permit.txt",
            "filename": "许可.txt",
            "expected_version": 0,
            "content_base64": b64encode(text.encode()).decode(),
        },
    )
    monkeypatch.setattr(cases, "now", lambda: t("10:15"))
    window = {
        "approval_id": attachment["id"],
        "approved_at": t("10:15"),
        "until": t("10:45"),
    }
    cmd = {
        "action": "approve_pause",
        "pause_window": window,
        "note": "批复",
        "expected_revision": 2,
        "idempotency_key": "pause",
    }
    call(
        "editor",
        "POST",
        endpoint,
        {**cmd, "pause_window": {**window, "approved_at": t("10:00")}},
        422,
    )
    confirmed = call("editor", "POST", endpoint, cmd)
    clock = clocks(confirmed["data"], datetime.fromisoformat(t("10:30")))
    assert (
        clock["paused"]
        and clock["charged_minutes"] == 75
        and clock["remaining_minutes"] == 105
    )
    call(
        "admin",
        "PATCH",
        origin,
        {**config, "expected_revision": 2, "readable_scope": "body_only"},
    )
    denied = call("editor", "GET", path + "/" + row["id"])
    assert (
        denied["clocks"]["pending_review"]
        and denied["clocks"]["remaining_minutes"] is None
    )
