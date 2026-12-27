"""Independent signed role accounts; the external-provider outputs are isolated fixtures."""

from uuid import uuid4

from test_commercial_pilot import checked, pilot_payload, prepare, trial  # noqa: F401


def test_blind_option_scope_cost_and_separate_outcomes(trial):
    req, ids, sid, _, _ = trial
    signal, oids = prepare(trial)
    base = f"/api/commercial/spaces/{sid}/pilot"
    state = checked(req("sales", "POST", base, pilot_payload(ids, oids, "rehearsal")))
    url = f"{base}/{state['id']}"

    def apply(who, path, key, **body):
        return req(
            who,
            "POST",
            url + "/" + path,
            {"expected_revision": state["revision"], "idempotency_key": key, **body},
        )

    for role in ids:
        state = checked(
            apply(
                role, "confirm", role, attestation="rehearsal", note="合成岗位独立确认"
            )
        )
    span = signal["spans"][0]
    ref = {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "span_id": span["id"],
        "quote": span["text"],
    }
    pair = {
        "capability": "memmy",
        "opportunity_id": oids[0],
        "source": ref,
        "question": "谁负责验收？",
        "provenance": "rehearsal",
        "baseline": {"answer": "待补证", "latency_ms": 8, "cost_fen": None},
        "candidate": {"answer": "引用见指定条款", "latency_ms": 11, "cost_fen": 0},
    }
    assert (
        apply(
            "sales",
            "option-comparisons",
            "wrong-project",
            **{**pair, "opportunity_id": oids[1]},
        ).status_code
        == 422
    )
    state = checked(apply("sales", "option-comparisons", "pair", **pair))
    hidden = state["data"]["option_comparisons"][0]
    assert (
        not hidden["completed"]
        and "methods" not in hidden
        and "measurements" not in hidden
    )
    ballot = {
        "comparison_id": hidden["id"],
        "a": "correct",
        "b": "insufficient",
        "reason": "已对照标出的原文",
    }
    assert apply("sales", "option-votes", "self", **ballot).status_code == 403
    state = checked(apply("sa", "option-votes", "vote1", **ballot))
    assert "methods" not in state["data"]["option_comparisons"][0]
    assert apply("sa", "option-votes", "double", **ballot).status_code == 403
    state = checked(apply("service", "option-votes", "vote2", **ballot))
    result = state["data"]["option_comparisons"][0]
    assert (
        set(result["methods"].values()) == {"memmy", "current"}
        and len(result["votes"]) == 2
    )
    assert sorted(m["latency_ms"] for m in result["measurements"].values()) == [8, 11]
    summary = state["data"]["option_metrics"][0]
    assert (
        summary["pairs"] == 1 and summary["arms"]["current"]["cost_fen"]["known"] == 0
    )
    assert summary["arms"]["memmy"]["cost_fen"] == {"total": 0, "known": 1}
    assert (
        summary["arms"]["memmy"]["votes"] == 2 and summary["provenance"] == "rehearsal"
    )
    opt = {"capability": "memmy", "opportunity_id": oids[0], "reason": "费用缺实测"}
    assert (
        apply(
            "sales", "option-decisions", "early", choice="scoped_trial", **opt
        ).status_code
        == 422
    )
    state = checked(apply("sales", "option-decisions", "hold", choice="hold", **opt))
    state = checked(
        apply(
            "sales",
            "option-decisions",
            "offline",
            choice="exit",
            **{**opt, "capability": "mobile_offline"},
        )
    )
    results = state["data"]["option_decisions"]
    assert [i["capability"] for i in results] == [
        "memmy",
        "mobile_offline",
    ] and not any(i["runtime_enabled"] for i in results)
    assert req("another", "GET", base).status_code == 403
    assert (
        checked(req("delivery", "GET", base))["items"][0]["data"]["option_decisions"]
        == results
    )


def test_rehearsal_by_customer_role_and_capability(trial, tmp_path):
    """Exercise the complete four-role trial and three independent capability decisions."""
    import json
    import os
    from pathlib import Path

    req, ids, sid, _, _ = trial
    first, main = prepare(trial)
    second, extra = prepare(trial, suffix="second")
    projects = [main[0], extra[0], main[1]]
    path = f"/api/commercial/spaces/{sid}/pilot"
    state = checked(
        req("sales", "POST", path, pilot_payload(ids, projects, "rehearsal"))
    )

    def command(who, action, key, **body):
        nonlocal state
        result = req(
            who,
            "POST",
            f"{path}/{state['id']}/{action}",
            {**body, "idempotency_key": key, "expected_revision": state["revision"]},
        )
        state = checked(result)
        return state["data"]

    for i, role in enumerate(ids):
        command(
            role,
            "confirm",
            role,
            attestation="rehearsal",
            note="独立合成账号确认演练范围",
        )
        command(
            role,
            "observation",
            role + "-obs",
            opportunity_id=projects[i % 3],
            outcome="completed",
            baseline=10,
            result=9,
            baseline_minutes=10,
            assisted_minutes=9,
            missed_items=1,
            rework_count=0,
            human_checks=1,
            actual_cost_fen=0,
            maintenance_minutes=1,
            note="预置演练数值",
        )
    for i, provider in enumerate(("memos", "memmy", "harness")):
        oid, signal = (projects[1], second) if i == 1 else (projects[0], first)
        span = signal["spans"][0]
        ref = {
            "signal_id": signal["id"],
            "revision_id": signal["revision_id"],
            "span_id": span["id"],
            "quote": span["text"],
        }
        row = command(
            "sales",
            "option-comparisons",
            "comparison-" + provider,
            capability=provider,
            opportunity_id=oid,
            task_role="sa",
            source=ref,
            question="列出本段明确要求的核对项。",
            provenance="rehearsal",
            candidate={"answer": span["text"], "latency_ms": 15, "cost_fen": None},
            baseline={"answer": "遗漏原文要求", "latency_ms": 8, "cost_fen": None},
        )["option_comparisons"][-1]
        assert "methods" not in row
        a = "correct" if row["outputs"]["A"] == span["text"] else "insufficient"
        b = "correct" if row["outputs"]["B"] == span["text"] else "insufficient"
        for voter in ("delivery", "sa"):
            command(
                voter,
                "option-votes",
                voter + provider,
                comparison_id=row["id"],
                a=a,
                b=b,
                reason="隔离金标逐段核对",
            )
        command(
            "sales",
            "option-decisions",
            "choice-" + provider,
            capability=provider,
            opportunity_id=oid,
            choice="hold",
            reason="待真实数据及成本验证",
        )
    # Other customers must never contribute comparisons to this capability decision.
    separate = command(
        "sales",
        "option-decisions",
        "other-account",
        capability="memos",
        opportunity_id=projects[1],
        choice="revise",
        reason="在本客户单独采样",
    )["option_decisions"][-1]
    assert separate["comparison_ids"] == []
    for capability in ("crm", "mobile_offline"):
        command(
            "sales",
            "option-decisions",
            "choice-" + capability,
            capability=capability,
            opportunity_id=projects[0],
            choice="hold",
            reason="未取得外部授权或损失数据",
        )
    final = command(
        "sales",
        "decision",
        "finish",
        decision="exit",
        reason="演练结束，关闭范围",
        next_review="线下决定试点",
    )
    assert final["status"] == "closed" and not final["capacity"]["ready"]
    board = checked(req("sa", "GET", path))["items"][0]
    assert all(item["paired"] == 1 for item in board["metrics"].values())
    metrics = board["data"]["option_metrics"]
    assert len(metrics) == 3 and len({m["customer"] for m in metrics}) == 2
    assert all(m["arms"][m["provider"]]["correct"] == 2 for m in metrics)
    assert all(m["arms"][m["provider"]]["cost_fen"]["known"] == 0 for m in metrics)
    receipt = {
        "scope": "isolated HTTP with synthetic signed role accounts, scripted reference judgments and fixture measurements",
        "real_participants": 0,
        "external_calls": 0,
        "actual_business_cost_observed": False,
        "roles": {
            k: {"observations": v["observations"], "paired": v["paired"]}
            for k, v in board["metrics"].items()
        },
        "customers": 2,
        "projects": 3,
        "blind_pairs": len(metrics),
        "independent_ballots": 6,
        "pairs_by_provider": {m["provider"]: m["pairs"] for m in metrics},
        "decisions": [
            {"capability": r["capability"], "choice": r["choice"]}
            for r in final["option_decisions"]
        ],
        "unknown_provider_cost_preserved": True,
        "cross_customer_citations_attached": 0,
        "runtime_enabled": any(r["runtime_enabled"] for r in final["option_decisions"]),
        "outcome": final["status"],
        "capacity": final["capacity"],
    }
    output = Path(
        os.environ.get("R6_TRIAL_REHEARSAL_RECEIPT", str(tmp_path / "receipt.json"))
    )
    output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")


def test_limited_scope_needs_direct_project_gain_and_all_observed_costs(
    trial, monkeypatch
):
    """Policy branch only. All people, 'observed' results, costs and authorizations here are fixtures."""
    from app.services import commercial_trial_options as options

    monkeypatch.setattr(options, "randbelow", lambda n: 0)
    req, ids, sid, _, _ = trial
    _, oids = prepare(trial)
    path = f"/api/commercial/spaces/{sid}/pilot"
    state = checked(req("sales", "POST", path, pilot_payload(ids, oids, "internal")))

    def attempt(who, route, key, **body):
        return req(
            who,
            "POST",
            f"{path}/{state['id']}/{route}",
            {**body, "idempotency_key": key, "expected_revision": state["revision"]},
        )

    for role in ids:
        state = checked(
            attempt(
                role, "confirm", role, attestation="participant", note="test fixture"
            )
        )

    def pair(oid, key, a, b, fee):
        nonlocal state
        opp = checked(req("sales", "GET", "/api/commercial/opportunities/" + oid))
        sig = checked(
            req("sales", "GET", "/api/intelligence/signals/" + opp["signal_id"])
        )
        span = sig["spans"][0]
        source = dict(
            signal_id=sig["id"],
            revision_id=sig["revision_id"],
            span_id=span["id"],
            quote=span["text"],
        )
        state = checked(
            attempt(
                "sales",
                "option-comparisons",
                key,
                opportunity_id=oid,
                capability="memmy",
                source=source,
                question="核对测试条款",
                provenance="observed",
                candidate=dict(answer="A", cost_fen=fee, latency_ms=10),
                baseline=dict(answer="B", cost_fen=0, latency_ms=10),
            )
        )
        cid = state["data"]["option_comparisons"][-1]["id"]
        for role in ("sa", "service"):
            state = checked(
                attempt(
                    role,
                    "option-votes",
                    key + role,
                    comparison_id=cid,
                    a=a,
                    b=b,
                    reason="test fixture",
                )
            )

    def choose(oid, key):
        return attempt(
            "sales",
            "option-decisions",
            key,
            opportunity_id=oid,
            capability="memmy",
            choice="scoped_trial",
            authorization="test fixture",
            measured_loss_minutes=1,
            reason="test fixture",
        )

    pair(oids[0], "tie", "correct", "correct", 0)
    pair(oids[1], "gain", "correct", "insufficient", 1)
    assert choose(oids[0], "wrong-project").status_code == 422
    state = checked(choose(oids[1], "right-project"))
    assert state["data"]["option_decisions"][-1]["runtime_enabled"] is False
    pair(oids[2], "unknown", "wrong", "correct", None)
    assert choose(oids[1], "unknown-cost").status_code == 422

    def scope(capability, key, **fields):
        return attempt(
            "sales",
            "option-decisions",
            key,
            opportunity_id=oids[0],
            capability=capability,
            choice="scoped_trial",
            authorization="test fixture",
            reason="test fixture",
            **fields,
        )

    assert (
        scope("mobile_offline", "no-outage", measured_loss_minutes=0).status_code == 422
    )
    assert scope("mobile_offline", "no-consent", measured_loss_minutes=4).status_code == 422
    evidence = {
        "lost_notes": 1, "receipt": "synthetic-loss-record",
        "owner_consent": "simulated-consent", "retention_minutes": 60,
        "fields": ["follow_up_owner", "unknowns"],
    }
    for bad in ({"fields": ["content"]}, {"fields": ["unknowns","unknowns"]}, {"receipt": "NOT FREE TEXT"}, {"owner_consent": " "}, {"retention_minutes": 2000}):
        assert scope(
            "mobile_offline", str(uuid4()), measured_loss_minutes=4, mobile_evidence={**evidence, **bad}
        ).status_code == 422
    state = checked(
        scope("mobile_offline", "confirmed-outage", measured_loss_minutes=4, mobile_evidence=evidence)
    )
    assert not state["data"]["option_decisions"][-1]["runtime_enabled"]
    assert scope("crm", "no-crm-record", measured_loss_minutes=4).status_code == 422
    # Exercise the decision lookup separately from the real service_sync protocol test.
    from app.services import commercial_service_cases

    cid = uuid4()
    intent = {
        "status": "applied",
        "field": "case_status",
        "request_id": "fixture-request",
        "receipt_id": "fixture-receipt",
        "settled_via": "write",
    }

    def isolated_crm_record(db, actor, oid, case_id):
        assert str(oid) == oids[0] and case_id == cid
        return {"data": {"crm": {"intent": intent, "synced": True,"external_id":"test-ticket","external_revision":"8"}}}

    monkeypatch.setattr(commercial_service_cases, "get", isolated_crm_record)
    inputs = {
        "measured_loss_minutes": 2,
        "field_map": "case_status -> case_status",
        "crm_case_id": str(cid),
        "idempotency_receipt": "fixture-request",
        "reconciliation_receipt": "fixture-receipt",
    }
    assert scope("crm", "no-lookup", **inputs).status_code == 422
    intent["settled_via"] = "lookup"
    assert (
        scope(
            "crm", "different-request", **{**inputs, "idempotency_receipt": "unrelated"}
        ).status_code
        == 422
    )
    intent["last_lookup"] = {"status": "unverified"}
    assert scope("crm", "latest-lookup-unmatched", **inputs).status_code == 422
    intent.pop("last_lookup")
    intent["receipt_id"] = "r" * 240
    assert scope("crm", "possible-legacy-truncation", **{**inputs, "reconciliation_receipt": "r" * 240}).status_code == 422
    intent["receipt_id"] = inputs["reconciliation_receipt"]
    assert scope("crm","legacy-without-scope",**inputs).status_code==422
    intent.update(external_id="test-ticket",external_revision="8",protocol=2,complete_lookup=True,
                  receipt_id_complete=True,last_lookup={"status":"matched"})
    state = checked(scope("crm", "matched", **inputs))
    assert state["data"]["option_decisions"][-1]["crm_case_id"] == str(cid)
