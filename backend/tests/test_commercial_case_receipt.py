from uuid import uuid4

from test_commercial_service_cases import service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401


def test_first_response_after_lost_reply_is_read_only_and_scoped(service_basis):  # noqa: F811
    call, ids, path, inp, signal = service_basis
    created = call("editor", "POST", path, inp)
    case = path + "/" + created["id"]
    key = str(uuid4())
    receipt = case + "/event-result/" + key
    command = {
        "action": "respond",
        "note": "模拟现场笔记",
        "expected_revision": 1,
        "idempotency_key": key,
    }
    assert call("editor", "GET", receipt) == {"status": "not_submitted"}
    saved = call("editor", "POST", case + "/events", command)
    assert call("admin", "GET", receipt) == {"status": "not_submitted"}
    assert call("editor", "GET", receipt) == {"status": "committed", "revision": 2}
    assert call("editor", "POST", case + "/events", command) == saved
    call(
        "editor",
        "POST",
        case + "/events",
        {**command, "expected_revision": 2, "idempotency_key": str(uuid4())},
        409,
    )
    assert call("editor", "GET", case)["data"]["events"] == saved["data"]["events"]
    assert len(saved["data"]["events"]) == 2
    info = call("admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"])[0]
    call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + signal["source_id"],
        {
            **info["config"],
            "expected_revision": info["revision"],
            "access_revoked": True,
        },
    )
    denied = call("editor", "GET", receipt, code=403)
    assert command["note"] not in str(denied)
