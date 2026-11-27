from hashlib import sha256

from app.services.commercial_runtime import digest
from app.services.commercial_service_pack import deliverable_sections, render_markdown, render_word, sections


def frozen_snapshot():
    return {
        "basis_hash": "old",
        "delivery": {
            "title": "旧项目",
            "revision": 3,
            "content_digest": "old-baseline",
            "items": [{"id": "a", "title": "旧交付项", "milestone": "新字段"}],
            "acceptance": {"a": {"confirmation": {"method": "旧签认"}}},
        },
        "purpose": "internal",
        "attachments": [],
        "open_issues": [],
        "poc": None,
        "rollback": "恢复旧环境",
    }


def test_unversioned_full_export_keeps_legacy_digest_and_file_bytes():
    snapshot = frozen_snapshot()
    checksum = digest(snapshot)
    assert checksum == "0a56cb298a433ab2697e0012d81185581f66ca4babd960cc7f0b67208aa0dfca"
    args = ("交付与服务移交 · 旧项目", 1, checksum, sections(snapshot))
    assert (
        sha256(render_markdown(*args)).hexdigest()
        == "6479edc6adeded336c377a4d2fcc827e6e98128eabcf45ac1b715b4dfc4200f8"
    )
    assert (
        sha256(render_word(*args)).hexdigest()
        == "460c47bd07430ef29aa6c02f6f23b69f6f93fffad533d15c2f5c73754fc1f9ce"
    )


def test_projected_poc_records_targets_observed_zero_missing_results_and_frozen_evidence_separately():
    snapshot = frozen_snapshot()
    snapshot["poc"] = {
        "title": "演练方案",
        "sample": "隔离样本",
        "environment": "测试环境",
        "data_scale": "20 项",
        "interfaces": "只读",
        "compute": "CPU",
        "network": "内网",
        "acceptance": "回放对照",
        "routes": [{"route": "process", "decision": "selected", "reason": "人工环节可先验证"}],
        "measurements": [
            {
                "metric": "错误数",
                "threshold": 2,
                "unit": "次",
                "observed": 0,
                "evidence": {"revision_id": "pinned-source", "span_id": "measured-span"},
            },
            {"metric": "耗时", "threshold": 30, "unit": "ms", "observed": None},
        ],
    }
    pin = {"poc_id": "record", "poc_revision": 2}
    poc = dict(deliverable_sections("poc", snapshot, pin, "parent"))
    assert "已复核 POC record · 第 2 版" in poc["冻结来源"]
    assert poc["验证设计与指标实测"] == [
        "错误数 · 目标 2 次 · 实测 0 次",
        "测试依据 pinned-source / measured-span",
        "耗时 · 目标 30 ms · 未实测",
    ]
    solution = dict(deliverable_sections("solution", snapshot, pin, "parent"))
    assert solution["技术路线与取舍"] == ["流程优化 · 采用 · 人工环节可先验证"]
    assert "验证设计与指标实测" not in solution
