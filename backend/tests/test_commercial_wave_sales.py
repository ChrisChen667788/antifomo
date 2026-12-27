# ruff: noqa: F811  (shared pytest team fixture)
from datetime import UTC, datetime, timedelta

import pytest
from app.services import commercial_wave_sales as service
from test_r5_commercial_journey import sample_opportunity, team  # noqa: F401


@pytest.fixture
def project(team):
    req, ids = team
    signal, opp = sample_opportunity(team)
    root = f"/api/commercial/opportunities/{opp['id']}/review-lab/followup"

    def act(who, kind=None, rev=0, **data):
        payload = {
            "idempotency_key": "review-key-" + str(rev),
            "project_revision": opp["revision"],
            "topic": "demo",
            "action": kind,
            "expected": rev,
            **data,
        }
        return req(who, "POST" if kind else "GET", root, payload if kind else None)

    return act, ids, opp, signal


def test_handoff_expiry_and_replay(project, monkeypatch):
    act, ids, _, _ = project
    t = datetime.now(UTC)
    monkeypatch.setattr(service, "now", lambda: t)
    assert act("external").status_code in (403, 404)
    assert act("editor").json()["revision"] == 0
    proposal = {
        "member": ids["admin"],
        "at": (t + timedelta(hours=1)).isoformat(),
        "note": "确认投标时间",
    }
    assert act("admin", "offer", **proposal).status_code == 403
    assert act("editor", "offer", **proposal).json()["revision"] == 1
    assert act("editor", "offer", **proposal).json()["revision"] == 1
    assert act("editor", "offer", **{**proposal, "note": "更改时间"}).status_code == 409
    assert act("editor", "take", 1).status_code == 403
    assert act("admin", "take", 1).json()["revision"] == 2
    t += timedelta(hours=1)
    assert act("admin", "return", 2, note="完成").status_code == 409
    assert act("admin").json()["data"]["assignments"]["demo"]["state"] == "reclaim_due"
    assert act("editor", "reclaim", 2).status_code == 422
    assert act("editor", "reclaim", 2, note="到期收回").json()["revision"] == 3
    assert act("editor", "reclaim", 3, note="重复收回").status_code == 409


@pytest.mark.parametrize("result", ["decline", "return"])
def test_per_topic(project, result):
    act, ids, _, _ = project
    for index, key in enumerate(("bid", "service")):
        assert act(
            "editor",
            "offer",
            index,
            member=ids["admin"],
            at=(datetime.now(UTC) + timedelta(days=2)).isoformat(),
            topic=key,
            note="登记交接",
        ).is_success
    if result == "return":
        assert act("admin", "take", 2, topic="bid").is_success
    data = act(
        "admin", result, 3 if result == "return" else 2, topic="bid", note="逐条归还"
    ).json()
    assert data["data"]["assignments"]["service"]["state"] == "offered"
    assert data["data"]["assignments"]["bid"]["reason"] == "逐条归还"


def test_independent_contacts_and_stale_cas(project):
    act, _, _, _ = project
    at = (datetime.now(UTC) - timedelta(hours=53)).isoformat()
    first = act("editor", "contact", at=at, note="确认验收", channel="call")
    assert first.json()["followup"]["state"] == "unknown"
    assert act("editor", "verify", 1).status_code == 403
    assert act("admin", "verify", 0).status_code == 409
    assert act("admin", "verify", 1).json()["followup"]["state"] == "due"
    assert (
        act("editor", "contact", 2, at=at, note="相同时间", channel="call").status_code
        == 409
    )
    assert (
        act("editor", "void", 2, note="凭证有误").json()["followup"]["state"]
        == "unknown"
    )


def test_duplicate_check_excludes_unverified_and_withdrawn(project, team):
    act, ids, opp, signal = project
    req, _ = team
    at = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert act(
        "editor", "contact", at=at, note="不得跨商机展示", channel="meeting"
    ).is_success
    second = req(
        "admin",
        "POST",
        f"/api/intelligence/sources/{signal['source_id']}/imports",
        {
            "title": "第二份采购",
            "url": "https://rfp.example/second",
            "body": "验收本地知识平台。",
            "authorization_ref": "owned-sample",
            "idempotency_key": "second-notice",
        },
    ).json()["signals"][0]
    other = req(
        "editor",
        "POST",
        "/api/commercial/opportunities",
        {
            "space_id": ids["space"],
            "account_id": opp["account_id"],
            "title": "同一采购方",
            "signal_id": second["id"],
            "owner_id": ids["editor"],
            "reason": "新商机",
            "next_action": "核对记录",
            "idempotency_key": "other-opp",
        },
    )
    assert other.is_success, other.text
    path = f"/api/commercial/opportunities/{other.json()['id']}/review-lab/followup"
    assert not req("editor", "GET", path).json()["overlaps"]
    assert act("admin", "verify", 1).is_success
    checked = req("editor", "GET", path)
    assert len(checked.json()["overlaps"]) == 1 and "不得跨商机展示" not in checked.text
    assert act("admin", "void", 2, note="撤销回执").status_code == 403
    assert act("editor", "void", 2, note="撤销回执").is_success
    assert not req("editor", "GET", path).json()["overlaps"]


def test_fixed_forecast_and_protected_inputs(project):
    act, _, _, _ = project
    args = {"cents": 12001, "currency": "CNY", "note": "客户已沟通预算"}
    assert act("admin", "forecast", **args).status_code == 403
    assert act("editor", "forecast", **{**args, "cents": 12.2}).status_code == 422
    assert (
        act("editor", "forecast", **args).json()["data"]["forecast"]["cents"] == 12001
    )
    assert act("editor", "forecast", 1, **args).status_code == 409
    assert act("editor", "outcome", 1, **args).status_code == 409
    rejected = act("editor", "outcome", 1, **args, bogus="do-not-echo")
    assert rejected.status_code == 422 and "do-not-echo" not in rejected.text


def test_loss_uses_closure_evidence_and_exact_minor_units(project, team):
    act, _, opp, signal = project
    req, _ = team
    span = signal["spans"][-1]
    args = {"currency": "EUR", "cents": 12001, "note": "原报价折算"}
    assert act("editor", "forecast", **args).status_code == 200
    done = req(
        "editor",
        "POST",
        f"/api/commercial/opportunities/{opp['id']}/stage",
        {
            "expected_revision": opp["revision"],
            "stage": "lost",
            "reason": "预算取消",
            "exit_evidence": [
                {
                    "signal_id": signal["id"],
                    "revision_id": signal["revision_id"],
                    "span_id": span["id"],
                    "quote": span["text"],
                }
            ],
            "idempotency_key": "forecast-closure",
        },
    )
    assert done.status_code == 200, done.text[:180]
    args.update(project_revision=done.json()["revision"], note="预算取消")
    assert act("editor", "outcome", 1, **args).status_code == 422
    args["cents"] = 0
    result = act("editor", "outcome", 1, **args).json()
    assert result["data"]["outcome"]["variance_cents"] == -12001
    assert result["data"]["forecast"]["cents"] == 12001
    assert result["followup"]["state"] == "closed"
    assert act("editor", "outcome", 2, **args).status_code == 409
