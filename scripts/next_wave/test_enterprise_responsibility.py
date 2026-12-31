"""Exercise handover projections without file-backed scenarios or business writes."""

import json
from copy import deepcopy

import pytest
from enterprise_chain_state import advance
from enterprise_responsibility import apply_responsibility
from test_enterprise_lifecycle import assert_consistent, seed


def answer(text, role="交付"):
    return apply_responsibility(text, advance(text, seed(text), role), role)


TEAMS = "销售跟客户谈合同外的新增要求，售前估算人天，交付负责返工，服务负责复用旧脚本。"


@pytest.mark.parametrize(
    "role, expected",
    [("销售", "scope"), ("售前", "estimate"), ("交付", "rework"), ("服务", "reuse")],
)
def test_explicit_role_overrides_viewer(role, expected):
    text = TEAMS + f"只看{role}的任务。"
    assert_consistent(text, answer(text, "销售"), expected)


@pytest.mark.parametrize("role", ["销售", "售前", "交付", "服务"])
def test_viewer_alone_does_not_filter(role):
    text = TEAMS + "交班还有哪些事项？"
    baseline = advance(text, seed(text), role)
    assert (
        apply_responsibility(text, deepcopy(baseline), role)["routes"]
        == baseline["routes"]
    )


@pytest.mark.parametrize(
    "suffix,expected",
    [
        ("售前还要跟进哪些工作？", ""),
        ("只看交付的工作。", "estimate"),
        ("只看销售手里的任务。", "scope"),
        ("现在还有哪些任务？", "scope estimate"),
        ("人天又转给服务。只看交付的任务。", ""),
        ("人天又转给服务。只看服务的任务。", "estimate"),
        ("如果人天转给服务，就由服务负责。只看交付。", "estimate"),
        ("人天没有转给服务。只看交付。", "estimate"),
    ],
)
def test_team_transfer(suffix, expected):
    text = "销售负责合同外培训，售前估算人天。估算转给交付。" + suffix
    assert_consistent(text, answer(text), expected)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("客户要求免费加合同外报表，客户撤回了，后来又要做。交接要保留什么？", "scope"),
        ("客户提出合同外加项，客户撤回。如果恢复需求，就照做。交接有哪些任务？", ""),
        ("客户提出合同外加项，客户撤回。并未恢复需求。交接有哪些任务？", ""),
        ("售前想沿用旧手册。主管叫停复用，随后又同意照旧使用。还有哪些待办？", "reuse"),
        ("交付负责返修错字，售前估算人天。错字已修完。交接要留哪些事？", "estimate"),
        (
            "售前估算人天，服务负责返修故障。测算改由客户自行负责。还要交接什么？",
            "rework",
        ),
        ("销售等客户发账号，交付等厂家提供证书。账号到齐，只看销售这边。", ""),
        (
            "销售等客户发账号，交付等厂家提供证书。账号到齐，只看交付这边。",
            "dependency",
        ),
        (
            "客户没给账号，厂家没给证书。客户承诺明天给账号，证书已收到。交接还要跟什么？",
            "dependency",
        ),
        ("客户没给账号，厂家没给账号。厂家账号已收到。交接还要跟什么？", "dependency"),
        ("客户没给账号，厂家没给证书。已拿到账号，证书也已收到。交接还要跟什么？", ""),
    ],
)
def test_only_effective_events_remain(text, expected):
    assert_consistent(text, answer(text), expected)


@pytest.mark.parametrize("source", ["reviewed", "selected", "project"])
def test_human_scope_and_negative_decisions_survive(source):
    text = "银梧项目销售负责合同外新要求，售前估算人天。只看售前。"
    base = advance(text, seed(text), "交付")
    base["routes"]["scope"] = source
    base["routes"].pop("estimate", None)
    base["excluded"] = ["estimate"]
    result = apply_responsibility(text, base, "交付", {"estimate"})
    assert result["routes"]["scope"] == source
    assert "estimate" not in result["routes"]
    assert "estimate" in result["excluded"]
    assert "银梧" not in json.dumps(result, ensure_ascii=False)


def test_no_ledger_mutation():
    text = "客户想加合同外的工作。估算转给售前。预算三万元，已付两万元，还有尾款未结。"
    before = advance(text, seed(text), "售前")
    assert before["comparison"]["status"] != "absent"
    assert apply_responsibility(text, deepcopy(before), "售前") == before
