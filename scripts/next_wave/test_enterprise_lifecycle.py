"""Handover invariants independently of any evaluation manifest."""

import json
from copy import deepcopy

import pytest

from enterprise_discourse import reconcile
from enterprise_lifecycle import advance
from enterprise_structured import _route


def seed(text):
    prior = _route(text)
    return reconcile(text, prior, "交付", protect=set(prior["excluded"]))


def assert_consistent(text, result, expected):
    keys = result["routes"].keys()
    assert keys == set(expected.split())
    assert not keys & set(result["excluded"])
    assert text not in json.dumps(result, ensure_ascii=False)
    if result.get("transitions"):
        assert not result["guidance"]["options"]
        for row, part in zip(result["events"], result["segments"], strict=True):
            assert row["part"] == part["part"]
            assert row["causes"] == part["accepted"]
            assert set(row["causes"]) <= keys
            assert not set(part["accepted"]) & set(part["excluded"])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("客户想免费加合同外导出。该要求已经撤回。", ""),
        ("客户想免费加合同外导出。该要求已经撤回。现在又说这项还是得加。", "scope"),
        ("客户希望免费加合同外通知，需求还没撤回。", "scope"),
        ("客户要加合同外的推送。假如他们撤回就不用做了。", "scope"),
        ("客户要加合同外的推送。客户预计明天撤回。", "scope"),
        ("供应商没给证书，资料已经给齐。", "dependency"),
        ("客户没给账号，账号已经开了。", ""),
        ("客户没给账号，账号已经开了。刚才账号又失效了。", "dependency"),
        ("我们想沿用旧的培训课件。课件改成从零编写。", ""),
        ("我们想沿用旧的培训课件。课件改成从零编写。现在还是想复用。", "reuse"),
        ("上线需要多少人天？工作量已敲定。", ""),
        ("上线需要多少人天？工作量已敲定。又要重估部署人天。", "estimate"),
        ("交付的后台报错了，需要返工。问题已经修好并通过复验。", ""),
        (
            "交付的后台报错了，需要返工。问题已经修好并通过复验。缺陷又复发了。",
            "rework",
        ),
        ("客户要加合同外内容，设备商没交账号。当前只想问如何催。", "dependency"),
        ("原厂欠测试账号，客户还要加合同外报表。目前只想查加项。", "scope"),
        ("本周客户提出合同外的新增报表，刚刚取消了。另想沿用旧的接口脚本。", "reuse"),
        (
            "客户要加合同外的运维，厂商没有发证书。客户撤回要求，厂商没给证书。",
            "dependency",
        ),
        ("下周实施需要估几个人天？如果人力定下来就不用估了。", "estimate"),
        ("现在要复用上次的验收文档，决定放弃旧文档，从头写。", ""),
        ("客户要免费加合同外对账。现在已撤回。上期预算八万元，已付八万元。", "stable"),
        (
            "客户想免费加合同外培训。供应商没给账号。但客户已撤销培训，原厂还没发密钥。",
            "dependency",
        ),
    ],
)
def test_sequential_updates(text, expected):
    before = seed(text)
    result = advance(text, before, "交付")
    assert_consistent(text, result, expected)
    assert not result["guidance"]["question"]


@pytest.mark.parametrize("source", ["selected", "reviewed", "project"])
def test_human_decisions_are_immutable(source):
    text = "客户要免费加合同外处理。该要求已撤回。"
    data = seed(text)
    data["routes"]["scope"] = source
    snapshot = deepcopy(data)
    assert advance(text, data, "交付", set()) == snapshot


def test_human_dismissal_survives_reopen():
    text = "客户想免费加合同外推送。已撤回。现在又说这项还是得加。"
    data = seed(text)
    data["routes"].pop("scope", None)
    data["excluded"] = ["scope"]
    assert "scope" not in advance(text, data, "交付", {"scope"})["routes"]


def test_fiscal_clarification_and_privacy():
    text = "玉山测试客户想免费加合同外对账。客户已经撤了。预算八万元，已付八万元，还有尾款没付。"
    before = seed(text)
    expected = deepcopy(before["comparison"])
    result = advance(text, before, "交付")
    assert result["comparison"] == expected
    assert result["guidance"]["origin"] == "ledger"
    assert result["guidance"]["question"]
    assert result["transitions"]
    assert not any(
        secret in str(result["transitions"]) for secret in ("玉山", "八万", "对账")
    )
    assert_consistent(text, result, "")


@pytest.mark.parametrize(
    "q,label",
    [
        ("打算沿用去年那套巡检脚本，没必要再从头写。", "reuse"),
        ("场地方没给确认函，敲定后得留多少工时？", "estimate"),
        (
            "下阶段培训需多少人天帮估算下。前期接入已经完工，核准与实耗都是32人天。",
            "estimate",
        ),
    ],
)
def test_preserve_unresolved_forecasts_and_negation(q, label):
    from enterprise_structured import route

    assert label in route(q)["routes"]
