import builtins
import json
import socket
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest
from hub_commercial import tasks


@pytest.mark.parametrize("key", ["quote", "commerce", "partner", "retention"])
def test_tasks_are_in_memory_only_and_return_bounded_primitive_cells(key, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("external operation")

    with monkeypatch.context() as patch:
        for obj, name in [
            (builtins, "open"),
            (Path, "open"),
            (subprocess, "Popen"),
            (socket, "socket"),
        ]:
            patch.setattr(obj, name, forbidden)
        task = tasks()[key]
        data = task["sample"]
        original = deepcopy(data)
        result = task["execute"](data)
        assert data == original
        assert result == tasks()[key]["execute"](original)
    assert set(result) == {"headline", "columns", "rows", "notes"}
    assert result["headline"] and result["notes"]
    assert all(type(n) is str for n in result["notes"] + result["columns"])
    assert all(len(row) == len(result["columns"]) for row in result["rows"])
    assert all(type(cell) is str for row in result["rows"] for cell in row)
    assert "PRIVATE" not in json.dumps(result)
    with pytest.raises(ValueError) as err:
        task["execute"]({**data, "role": "secret-fake-owner"})
    assert "secret" not in str(err.value)


def test_quote_switches_from_blocked_line_to_total_to_verified():
    job = tasks()["quote"]
    data = job["sample"]
    row = data["报价明细"][0]
    assert job["execute"](data)["rows"][0][1:3] == ["30.00", "30.01"]
    row["小计"] = "30.01"
    assert "143.01 CNY" in job["execute"](data)["headline"]
    data["填报含税总额"] = "143.00"
    assert "低 1" in job["execute"](data)["notes"][-1]
    del row["计税基数"]
    result = job["execute"](data)
    assert "补齐计税基数" in result["rows"][0][-1] and "143.01" not in str(result)


@pytest.mark.parametrize("bad", [None, 0.1, 1234, False, {}, []])
def test_numeric_quotes_are_never_laundered_as_exact_decimals(bad):
    job = tasks()["quote"]
    data = job["sample"]
    data["报价明细"][0]["单价"] = bad
    with pytest.raises(ValueError):
        job["execute"](data)


def test_contract_review_keeps_active_and_trial_separate():
    job = tasks()["commerce"]
    data = job["sample"]
    result = job["execute"](data)
    assert "先暂停" in result["headline"]
    assert ["现行复核", "整单", "账期", "财务"] in result["rows"]
    assert ["模拟移除", "整单", "账期", "财务"] in result["rows"]
    data["变更后"]["申请开票分"] = 4000000
    assert "待人工复核" in job["execute"](data)["headline"]
    data["变更后"]["申请开票分"] = True
    with pytest.raises(ValueError):
        job["execute"](data)


@pytest.mark.parametrize("membership", ["离职", "撤回邀请", "邀请过期", "撤回原件"])
def test_partner_disclosure_after_revocation(membership):
    job = tasks()["partner"]
    report = job["execute"]({**job["sample"], "合作状态": membership})
    assert "不可用" in report["headline"]
    assert "第 2 版" not in str(report)
    assert not any("签收" in x for row in report["rows"] for x in row)


@pytest.mark.parametrize(
    ("stage", "expected"),
    [
        ("已交付", "等待"),
        ("已签收", "确认"),
        ("已换版", "重新签收"),
        ("有争议", "冻结"),
        ("已解决", "重新签收"),
        ("已收回", "收回"),
    ],
)
def test_attachment_scenarios(stage, expected):
    job = tasks()["partner"]
    report = job["execute"]({**job["sample"], "附件状态": stage})
    assert expected in report["headline"]


def test_admin_view_or_binding_cannot_be_supplied():
    job = tasks()["partner"]
    for extra in (
        {"view": {}},
        {"audience": "host"},
        {"grant": {}},
        {"临时报价复核人数": True},
        {"临时报价复核人数": 3},
    ):
        with pytest.raises(ValueError):
            job["execute"]({**job["sample"], **extra})


def test_retention_does_not_disclose_dependencies_after_retraction():
    job = tasks()["retention"]
    data = job["sample"]
    assert "存在冲突" in str(job["execute"](data))
    data["原件状态"] = "已撤回"
    assert "知识库" not in str(job["execute"](data))
    data["原件状态"] = "可核验"
    data["仍有引用"] = []
    data["最短保留期限"] = "2026-12-01T00:00:00Z"
    assert "待人工确认" in job["execute"](data)["headline"]
    data["长期冻结"] = True
    assert "长期冻结" in str(job["execute"](data))


def test_browser_boundary_roundtrips_chinese_inputs():
    from review_hub import encode, execute

    catalogue = tasks()
    for key, task in catalogue.items():
        payload = encode({"key": key, "data": task["sample"]})
        output = json.loads(execute(catalogue, payload))
        assert output == task["execute"](task["sample"])
        if key == "commerce":
            assert "1,000.00 CNY" in output["headline"]
        if key == "quote":
            assert output["rows"][0][0] == "A-1"
