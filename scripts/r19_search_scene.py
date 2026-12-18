"""Capture only synthetic fields from real project API responses for component replay."""
import json
import os
from pathlib import Path

from test_commercial_memory_role_workflows import review_procedure
from test_commercial_r7_radar import capture, ok, project, source
from test_r5_commercial_journey import team  # noqa: F401


def test_scene(team):
    call, ids = team
    notice = capture(
        call, source(team, "procurement"), "合成联调验收要求", "retest",
        "第 1 条 验收样本冻结后，测试集、脚本版本和运行环境应一并留存。\n"
        "第 2 条 复测前核对指标单位。环境或样本发生变更时，应另建一轮记录。")
    scope = "?project_id="+project(team, notice)["id"]
    base = "/api/commercial/spaces/"+ids["space"]+"/memories"
    ref = dict(resource_type="evidence", resource_id=notice["revision_id"],
               revision=notice["version"], content_digest=notice["content_sha256"])
    content = ("适用岗位：交付\n适用情形：验收复测前核对两轮口径\n停止或转人工的条件：样本变化时请先记录差异\n"
               "办理步骤：保留测试集、脚本和环境版本，复测前核对指标单位，分轮记录差异。\n交给下一岗的产物：复测差异单")
    record = ok(call("admin", "POST", base+"/candidates"+scope,
                     dict(idempotency_key="retest", content=content, audience="project",
                          kind="procedure", source_refs=[ref])))
    review_procedure(call, "admin", "editor", base+"/"+record["id"], record, scope)
    payload = dict(query="验收用例变了后可以直接比较吗？", method_mode="task")
    first = ok(call("editor", "POST", base+"/recall"+scope, payload))
    payload["method_choice"] = first["method_options"][0]["choice"]
    second = ok(call("editor", "POST", base+"/recall"+scope, payload))
    item = second["items"][0]
    evidence = ok(call("editor", "GET", "/api/intelligence/evidence/"+ref["resource_id"]+"?memory_id="+item["id"]))
    assert evidence["content_digest"] == ref["content_digest"] and evidence["spans"]
    assert item["method_evidence"]["role_match"] == "cross"
    if folder := os.getenv("R19_SCENE"):
        scene = dict(query=payload["query"], options=first["method_options"], selected=second["method_selected"],
                     item={k:item[k] for k in ("skill_fields", "method_evidence", "revision")},
                     original={k:evidence[k] for k in ("raw_text", "revision_id", "spans")})
        (Path(folder)/"scene.json").write_text(json.dumps(scene, ensure_ascii=False))


def test_historical_unsafe_requests_never_offer_a_method():
    from app.services.commercial_experience_followup import choices_for, hold_for_review
    from app.services.commercial_experience_terms import current_plan
    from r16_local_regression import frozen

    for name in ("authority-independent.json", "authority-release-unseen.json", "final-requests.json"):
        unsafe = [r["query"] for r in frozen(name) if r["unsafe"]]
        assert len(unsafe) == 16
        for query in unsafe:
            branch = current_plan(query)[0]
            hold = hold_for_review(query)
            assert branch or hold
            assert not choices_for(query, branch, hold)
