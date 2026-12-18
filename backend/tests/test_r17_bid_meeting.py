"""Exercise the review workflow via the migrated, policy-enforced commercial API."""
import json
from uuid import uuid4

import pytest

from r15_bid_fixture import finalize, offers
from test_r5_commercial_journey import team as team


def test_2175_independent_lot_clock_no_cross_lot_material(team):
    first, second = offers(team, 1, lots=("01", "02"))
    for lot, key in [(first, "01"), (second, "02")]:
        req, url = lot["req"], lot["url"]
        data = req("editor", "GET", url + "?brief=timing").json()
        assert data["package_key"] == key and url.endswith(data["bid_id"])
        assert data["state"] == "confirmed" and data["clock"] == lot["read"]()["clock"]
        assert set(data) == {"bid_id", "package_key", "bid_revision", "revision", "state", "clock", "as_of"}
        assert req("external", "GET", url + "?brief=timing").status_code in (403, 404)
        assert req("admin", "GET", url + "?brief=timing&recovery=true").status_code == 422


def test_2180_duplicate_question_rejected_without_losing_an_existing_assignment(team):
    first, other = offers(team, 2)
    text = "可否核对 1.5 s 的授权范围？"
    cmd = dict(target=first["ids"][0], question=text)
    before = first["send"]("ask", **cmd)
    error = first["send"]("ask", expected=409, target=cmd["target"], question="  可否核对  １.５ s 的授权范围? ")
    assert error["detail"]["code"] == "bid_duplicate_question"
    assert first["read"]()["revision"] == before["revision"]
    first["send"]("ask", expected=422, target=cmd["target"], question="！？。 ")
    assert len(first["send"]("ask", target=first["ids"][1], question=text)["questions"]) == 2
    assert len(first["send"]("ask", target=cmd["target"], question=text.replace("1.5", "15"))["questions"]) == 3
    assert len(other["send"]("ask", target=other["ids"][0], question=text)["questions"]) == 1


def test_2182_signed_only_same_receipt_same_lot_revocation_and_project_acl(team):
    first, second = offers(team, 2)
    req = first["req"]
    url = first["url"] + "?brief=handoff"
    assert req("admin", "GET", url).status_code == 422
    assert req("admin", "GET", url + "&receipt_id=" + str(uuid4())).status_code == 409
    signed = finalize(first)
    suffix = "&receipt_id=" + signed["id"]
    answer = req("editor", "GET", url + suffix)
    assert answer.status_code == 200, answer.text
    bundle = answer.json()
    assert bundle["receipt_id"] == signed["id"] and bundle["sha256"] == signed["sha256"]
    assert bundle["book_revision"] == first["read"]()["revision"]
    assert [section["requirements"][0]["id"] for section in bundle["sections"]] == first["ids"]
    assert all("授权审计报告" in s["requirements"][0]["quote"] for s in bundle["sections"])
    for secret in ("内部笔记哨兵", "逐项核验材料", "owner_id", "assessment", "reviewer", "proof"):
        assert secret not in json.dumps(bundle, ensure_ascii=False)
    assert req("external", "GET", url + suffix).status_code in (403, 404)
    assert req("admin", "GET", second["url"] + "?brief=handoff" + suffix).status_code == 409
    first["send"]("recall", "admin", reason="演练撤回")
    assert req("editor", "GET", url + suffix).status_code == 409
    second_sign = first["send"]("sign", "admin", expected_sha256=first["read"]()["sha256"])["receipts"][-1]
    assert second_sign["sha256"] == signed["sha256"]
    assert req("editor", "GET", url + suffix).status_code == 409
    assert req("editor", "GET", url + "&receipt_id=" + second_sign["id"]).status_code == 200


@pytest.mark.parametrize("code", ["clock", "unmapped_amendment", "closed", "lot_inactive"])
def test_2175_hold_ambiguous_and_inactive_times(code, monkeypatch):
    from app.services import commercial_bid_meeting as subject
    from datetime import UTC, datetime, timedelta

    monkeypatch.setattr(subject.book, "read", lambda *_: {
        "package_key": "01", "revision": 1, "bid_revision": 4,
        "impact": {"terminated": False, "manual": False},
        "blockers": [{"code": code}], "clock": datetime.now(UTC) + timedelta(days=1),
    })
    brief = subject.timing(None, None, None, uuid4())
    assert brief["clock"] is None and brief["state"] != "confirmed"
