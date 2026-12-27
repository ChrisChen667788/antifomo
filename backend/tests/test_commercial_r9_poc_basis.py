"""A score must be grounded in the actual reading of this metric, including upgraded workspaces."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services.commercial_poc_measurement_basis import reading_status
from test_commercial_r7_radar import capture, ok, project, ref, source
from test_commercial_r9_deal import command
from test_r5_commercial_journey import team


@pytest.mark.parametrize(
    "name, unit, value, source, quote, expected",
    [
        (
            "响应时延",
            "ms",
            120,
            "响应时延目标100ms，实测120ms",
            "实测120ms",
            "verified",
        ),
        (
            "响应时延",
            "ms",
            100,
            "响应时延目标100ms，实测120ms",
            "100ms",
            "ambiguous_basis",
        ),
        (
            "响应时延",
            "ms",
            85,
            "响应时延实测120ms；灾备响应时延实测85ms",
            "85ms",
            "ambiguous_basis",
        ),
        (
            "响应时延",
            "毫秒",
            85,
            "响应时延实测85 ms；灾备响应时延实测120 ms",
            "响应时延实测85 ms",
            "verified",
        ),
        (
            "latency",
            "ms",
            120,
            "latency target: 100 ms, observed: 120 ms.",
            "120 ms",
            "verified",
        ),
        ("latency", "ms", 85.5, "Observed latency (ms): 85.5.", "85.5", "verified"),
        ("latency", "ms", 85.5, "Latency (ms): measured 85.5.", "85.5", "verified"),
        (
            "cache latency",
            "ms",
            91,
            "Latency target: 91 ms. Actual cache latency = 113 ms.",
            "91 ms",
            "ambiguous_basis",
        ),
        (
            "cache latency",
            "ms",
            113,
            "Latency target: 91 ms. Actual cache latency = 113 ms.",
            "113 ms",
            "verified",
        ),
        (
            "响应时延",
            "ms",
            12,
            "响应时延测得 12 ms。响应时延测得 30 ms。",
            "响应时延测得 12 ms。响应时延测得 30 ms。",
            "ambiguous_basis",
        ),
        ("速率", "条/s", 1000, "速率测得 1,000 条/s", "1,000 条/s", "verified"),
        ("latency", "ms", 80, "p95 latency observed 80 ms", "80 ms", "ambiguous_basis"),
    ],
)
def test_measurement_basis(name, unit, value, source, quote, expected):
    assert (
        reading_status(
            dict(
                metric=name,
                unit=unit,
                observed=value,
                comparison="at_most",
                evidence={"quote": quote},
            ),
            source,
        )
        == expected
    )


def test_mixed_targets_corrections_and_pre_upgrade_gate(team, tmp_path):
    req, ids = team
    src = source(team, "procurement")
    signal = capture(
        req,
        src,
        "验证台账",
        "obs",
        "包号：02\n时延目标100ms，实测120ms；灾备时延实测70ms；修正时延实测85ms",
    )
    oid = project(team, signal)["id"]
    root = f"/api/commercial/opportunities/{oid}"

    def plan(name, metric, observed, excerpt):
        data = dict(
            title=name,
            sample="样例",
            environment="集成环境",
            data_scale="万条",
            interfaces="HTTP",
            compute="CPU",
            network="内网",
            acceptance="时延成功",
            rollback="恢复基线",
            owner_id=ids["editor"],
            scope="internal",
            routes=[
                dict(route=r, decision="deferred", reason="同样本")
                for r in ("ai", "data", "process")
            ],
            measurements=[
                dict(
                    metric=metric,
                    threshold=100,
                    comparison="at_most",
                    unit="ms",
                    observed=observed,
                    evidence={**ref(signal, excerpt), "quote": excerpt},
                )
            ],
            idempotency_key=str(uuid4()),
        )
        saved = ok(req("editor", "POST", root + "/pocs", data))
        reviewed = ok(
            req(
                "admin",
                "POST",
                root + "/pocs/" + saved["id"] + "/review",
                dict(
                    expected_revision=1, idempotency_key=str(uuid4()), reason="独立核查"
                ),
            )
        )
        return command(
            "assess",
            poc_id=reviewed["id"],
            poc_revision=reviewed["revision"],
            weights=[dict(metric_index=0, weight=100, required=True)],
            threshold=80,
        )

    gate = root + "/deal-review/readiness"
    for name, value, cite, expected in [
        ("目标误用", 100, "100ms", "ambiguous_basis"),
        ("他项读数", 70, "70ms", "ambiguous_basis"),
        ("真实超标", 120, "120ms", "verified"),
    ]:
        row = ok(req("editor", "POST", gate, plan(name, "时延", value, cite)))
        assert row["data"]["metrics"][0]["basis_status"] == expected
        assert (
            row["data"]["score"] == 0 and row["data"]["recommendation"] == "remediate"
        )
        assert (
            req(
                "admin",
                "POST",
                gate + "/" + row["id"],
                command("sign", rev=1, decision="go", reason="继续"),
            ).status_code
            == 422
        )
    correct = plan("重测结果", "修正时延", 85, "修正时延实测85ms")
    saved = ok(req("editor", "POST", gate, correct))
    assert saved["data"]["score"] == 100
    # Simulate a pending assessment saved by the former calculation. The old
    # signed/result history remains readable; a pending record cannot be signed.
    engine = create_engine("sqlite:///" + str(tmp_path / "r5.sqlite"))
    legacy_id = uuid4()
    with Session(engine) as db:
        db.add(
            WorkRecord(
                id=legacy_id,
                space_id=UUID(ids["space"]),
                opportunity_id=UUID(oid),
                kind="r9_readiness",
                object_key=str(legacy_id),
                revision=1,
            )
        )
        db.flush()
        legacy = {
            k: v for k, v in saved["data"].items() if k != "measurement_basis_version"
        }
        legacy["metrics"] = [
            {k: v for k, v in m.items() if k != "basis_status"}
            for m in legacy["metrics"]
        ]
        db.add(
            WorkRecordRevision(
                record_id=legacy_id,
                revision=1,
                actor_id=UUID(ids["editor"]),
                request_key="pre-upgrade",
                request_digest="0" * 64,
                data=legacy,
            )
        )
        db.commit()
    engine.dispose()
    archived = next(
        row
        for row in ok(req("admin", "GET", gate))["items"]
        if row["id"] == str(legacy_id)
    )
    assert archived["data"]["score"] == 100 and not archived["fresh"]
    assert (
        req(
            "admin",
            "POST",
            gate + "/" + str(legacy_id),
            command("sign", rev=1, decision="go", reason="沿用旧分"),
        ).status_code
        == 409
    )
    fresh = ok(
        req("editor", "POST", gate, {**correct, "idempotency_key": str(uuid4())})
    )
    assert (
        ok(
            req(
                "admin",
                "POST",
                gate + "/" + fresh["id"],
                command("sign", rev=1, decision="go", reason="复核实测"),
            )
        )["data"]["status"]
        == "go"
    )
