from datetime import UTC, datetime, timedelta
from tests.test_r5_commercial_journey import sample_opportunity, team
from test_commercial_service_cases import service_basis


def valid_policy():
    return {
        "idempotency_key": "policy",
        "expected_revision": 0,
        "release": "2.20",
        "max_p95_seconds": 30,
        "min_citation_fraction": 0.8,
        "max_cost_minor": 5,
        "candidate_enabled": True,
        "reason": "冻结独立测试条件",
    }


def test_quality_runs_are_pinned_scoped_and_independently_scored(team):
    req, ids = team
    signal, opp = sample_opportunity(team)
    base = "/api/commercial/spaces/" + ids["space"] + "/quality"
    cmd = {
        "idempotency_key": "sample",
        "opportunity_id": opp["id"],
        "role": "presales",
        "question": "采购人是谁",
        "answerable": True,
        "evidence_quote": "合成工厂",
        "baseline_tool": "人工核读",
        "authorization_ref": "教学演练",
        "difficulty": "routine",
    }
    assert req("admin", "POST", base + "/samples", cmd).status_code == 409
    assert req("editor", "POST", base + "/policy", valid_policy()).status_code == 403
    assert req("admin", "POST", base + "/policy", valid_policy()).is_success
    assert req("editor", "POST", base + "/samples", {**cmd, "evidence_quote": "原文没有"}).status_code == 422
    sample = req("editor", "POST", base + "/samples", cmd)
    assert sample.is_success, sample.text
    assert req("editor", "POST", base + "/samples", cmd).json()["id"] == sample.json()["id"]
    this = base + "/samples/" + sample.json()["id"]
    assert sample.json()["data"]["source_revision"] == signal["revision_id"]
    assert "evidence_quote" not in sample.json()["data"]
    replay = {
        "idempotency_key": "replay",
        "expected_revision": 1,
        "candidate": "ranked",
        "reference_limit": 1,
    }
    comp = req("editor", "POST", this + "/replay", replay)
    assert comp.is_success, comp.text
    row = comp.json()["data"]["comparisons"][0]
    assert row["methods"] is None and row["measures"] is None and not row["can_rate"]
    assert row["outputs"]["A"]["references"][0]["revision"] == signal["revision_id"]
    assert req("editor", "POST", this + "/replay", replay).json() == comp.json()
    review = {
        "idempotency_key": "rate",
        "expected_revision": 2,
        "replay_id": row["id"],
        "preferred": "A",
        "reason": "原文已定位",
    }
    assert req("editor", "POST", this + "/reviews", review).status_code == 403
    assert req("admin", "POST", this + "/reviews", review).is_success
    assert (
        req(
            "admin",
            "POST",
            this + "/reviews",
            {**review, "expected_revision": 3, "idempotency_key": "duplicate-rate"},
        ).status_code
        == 409
    )
    now = datetime.now(UTC) - timedelta(minutes=1)
    measured = {
        "idempotency_key": "duration",
        "expected_revision": 3,
        "started_at": (now - timedelta(seconds=42)).isoformat(),
        "ended_at": now.isoformat(),
        "workflow": "assisted",
        "outcome": "completed",
        "revisions": 2,
        "business_error": "deadline",
    }
    saved = req("editor", "POST", this + "/observations", measured)
    assert saved.is_success, saved.text
    assert (
        req("editor", "POST", this + "/observations", {**measured, "idempotency_key": "conflict"}).status_code
        == 409
    )
    board = req("admin", "GET", base).json()
    assert board["metrics"][0]["denominator"] == 1 and board["metrics"][0]["model_cost_minor"] == {
        "known_total": 0,
        "known_denominator": 0,
        "mean_per_known_task": None,
        "unknown": 1,
    }
    assert "critical_business_error" in board["gates"]["reasons"] and "duration" in board["gates"]["reasons"]
    assert "participant_trial" in board["gates"]["missing"] and board["gates"]["status"] == "blocked"
    internal = req(
        "editor",
        "POST",
        base + "/samples",
        {
            **cmd,
            "idempotency_key": "participant",
            "provenance": "internal_trial",
        },
    ).json()
    total = req(
        "editor",
        "POST",
        base + "/samples/" + internal["id"] + "/observations",
        {
            **measured,
            "expected_revision": 1,
            "business_error": "none",
        },
    )
    assert total.is_success
    mixed = req("admin", "GET", base).json()["gates"]
    assert mixed["sample_scope"] == "participant" and "critical_business_error" in mixed["reasons"]
    assert req("external", "GET", base).status_code == 403
    assert req(
        "admin",
        "POST",
        base + "/policy",
        {**valid_policy(), "idempotency_key": "rollback", "expected_revision": 1, "candidate_enabled": False},
    ).is_success
    assert (
        req(
            "editor",
            "POST",
            this + "/replay",
            {**replay, "idempotency_key": "paused", "expected_revision": 4},
        ).status_code
        == 409
    )
    assert req(
        "editor",
        "POST",
        this + "/observations",
        {**measured, "expected_revision": 4, "idempotency_key": "after-rollback"},
    ).is_success
    source = req("admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"]).json()[0]
    revoke = {
        **source["config"],
        "expected_revision": source["revision"],
        "name": source["name"],
        "status": "paused",
        "access_revoked": True,
    }
    assert req("admin", "PATCH", "/api/intelligence/sources/" + source["id"], revoke).is_success
    after = req("editor", "GET", base)
    assert after.is_success and after.json()["samples"] == [] and after.json()["metrics"] == []
    assert req(
        "editor", "POST", this + "/observations", {**measured, "expected_revision": 5}
    ).status_code in (403, 404)


def test_observation_rejects_unknown_time_zone_and_unexplained_exclusion():
    import pytest
    from pydantic import ValidationError
    from app.schemas.commercial_quality import Observation

    cfg = {
        "idempotency_key": "time",
        "expected_revision": 1,
        "workflow": "baseline",
        "outcome": "excluded",
        "revisions": 0,
    }
    with pytest.raises(ValidationError):
        Observation(
            **cfg, started_at="2025-01-01T00:00:00", ended_at="2025-01-01T00:01:00", reason="发起者撤回"
        )
    with pytest.raises(ValidationError):
        Observation(**cfg, started_at="2025-01-01T00:00:00Z", ended_at="2025-01-01T00:01:00Z")


def test_ranker_keeps_historical_material_for_historical_questions_only():
    from app.services.commercial_quality import evaluate

    refs = [
        {"text": v}
        for v in ["历史计划的验收指标：吞吐量", "验收指标：已解决的接口数量", "数据平台可提供只读样本"]
    ]
    current, _ = evaluate("当前验收指标是什么", "ranked", refs, 1)
    historical, _ = evaluate("历史计划的验收指标", "ranked", refs, 1)
    unknown, _ = evaluate("数据跨境许可证编号", "ranked", refs, 1)
    assert current["references"] == [refs[1]]
    assert historical["references"] == [refs[0]]
    assert unknown["references"] == [] and unknown["text"] == "待补证"
    long_line = {"text": "条款" * 300, "start": 50, "end": 650}
    visible, _ = evaluate("条款", "ranked", [long_line], 1)
    reference = visible["references"][0]
    assert reference["end"] - reference["start"] == len(reference["text"]) == 350


def test_service_metrics_follow_delivery_access_and_scope(service_basis, tmp_path):
    from uuid import UUID, uuid4
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.services.commercial_identity import Principal
    from app.services.commercial_quality import dashboard

    from test_commercial_service_shift import contract
    call, ids, path, case, _source = service_basis
    one = call("editor", "POST", path, case)
    call(
        "editor",
        "POST",
        path,
        {**case, "idempotency_key": "known", "sla_minutes": 5, "contract_ref": "获准测试条款"},
    )
    call(
        "editor",
        "POST",
        path + "/" + one["id"] + "/events",
        {"expected_revision": 1, "idempotency_key": "response", "action": "respond", "note": "已首响"},
    )
    board = "/api/commercial/spaces/" + ids["space"] + "/quality"
    # Manual SLA text is indicative only. A separately registered contract must count.
    draft = call("editor", "GET", board)["service"]
    assert (draft["cases"], draft["sla_denominator"], draft["unknown_target"]) == (2, 0, 2)
    call("editor", "POST", path, {**case, "idempotency_key": "registered", "contract": contract(call, path, 5)})
    result = call("editor", "GET", board)["service"]
    assert (result["cases"], result["sla_denominator"], result["unknown_target"], result["overdue"]) == (
        3,
        1,
        2,
        0,
    )
    assert result["first_response_denominator"] == 1 and result["first_response_p95_minutes"] is not None

    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    with Session(engine) as db:
        scoped = dashboard(db, Principal(UUID(ids["editor"])), UUID(ids["space"]), opportunity_ids={uuid4()})
        assert scoped["service"]["cases"] == 0 and scoped["metrics"] == []
    engine.dispose()
    src = call("admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"])[0]
    call(
        "admin",
        "PATCH",
        "/api/intelligence/sources/" + src["id"],
        {
            **src["config"],
            "expected_revision": src["revision"],
            "name": src["name"],
            "status": "paused",
            "access_revoked": True,
        },
    )
    assert call("editor", "GET", board)["service"]["cases"] == 0


def test_pausing_generation_keeps_retrieval_available(team):
    req, ids = team
    _, opp = sample_opportunity(team)
    base = "/api/commercial/spaces/" + ids["space"] + "/quality"
    assert req(
        "admin", "POST", base + "/policy", {**valid_policy(), "paused_candidate": "grounded_draft"}
    ).is_success
    sample = req(
        "editor",
        "POST",
        base + "/samples",
        {
            "opportunity_id": opp["id"],
            "role": "sales",
            "question": "采购人是谁",
            "answerable": True,
            "evidence_quote": "合成工厂",
            "baseline_tool": "人工核读",
            "authorization_ref": "合成测试",
            "difficulty": "routine",
            "idempotency_key": "s",
        },
    ).json()
    path = base + "/samples/" + sample["id"] + "/replay"
    assert (
        req(
            "editor",
            "POST",
            path,
            {"candidate": "grounded_draft", "expected_revision": 1, "idempotency_key": "draft"},
        ).status_code
        == 409
    )
    assert req(
        "editor", "POST", path, {"candidate": "ranked", "expected_revision": 1, "idempotency_key": "rank"}
    ).is_success
    # The comparison is an explicit request under the same pinned policy.
    trial = req("editor", "POST", path, {
        "candidate": "field_checked", "baseline": "ranked", "expected_revision": 2, "idempotency_key": "fields",
    })
    assert trial.is_success, trial.text
    paired = trial.json()["data"]["comparisons"][-1]
    assert paired["methods"] is None
    assert set(paired["outputs"]) == {"A", "B"}
