"""Opt-in local BGE probe for two *structured* approved methods; no production data."""
import json
import os
from pathlib import Path
from time import perf_counter

from test_commercial_r15_search import setup
from test_r5_commercial_journey import team  # noqa: F401


def test_project_rerank(team):
    add, lookup, _, _, _ = setup(team)
    ids = {
        add("retest", "交付", "验收复测前核对样本与环境",
            "冻结验收样本和环境版本，与原基线逐项对照。", "没有样本就暂停", "复测版本对照表"): "retest",
        add("scope", "交付", "复测未通过时重新确定范围",
            "记录复测失败项，重新比对样本基线。", "未获授权暂停", "偏差处理记录"): "scope",
    }
    q = "交付验收样本怎样复测并保留环境版本？"
    report = {}
    for mode in ["baseline", "task", "hybrid"]:
        start = perf_counter()
        result = lookup(q, method_mode=mode)
        labels = [ids[item["id"]] for item in result["items"]]
        report[mode] = dict(order=labels, status=result["semantic_status"],
                            api_ms=round((perf_counter()-start)*1000,1))
        assert not result["provider_status"]
        if mode == "task":
            assert labels[0] == "retest"
            # Only display fields needed by the offline component test.
            if folder := os.getenv("R18_PROBE"):
                scene = {k: result[k] for k in ("method_mode", "semantic_status")}
                scene["items"] = [
                    dict(id=ids[r["id"]], source_refs=[{} for _ in r["source_refs"]],
                         **{k:r[k] for k in ("method_evidence", "skill_fields", "revision")})
                    for r in result["items"]]
                (Path(folder)/"scene.json").write_text(json.dumps(scene,ensure_ascii=False))
    assert set(report["hybrid"]["order"]) == set(report["task"]["order"])
    assert not lookup("怎样办", method_mode="hybrid")["items"]
    if folder := os.getenv("R18_PROBE"):
        (Path(folder)/"probe.json").write_text(json.dumps(report,indent=2)+"\n")
