import builtins
import json
import socket
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest
from hub_finance import tasks
from review_hub import encode, execute


@pytest.mark.parametrize("key", ["pipeline", "settlement", "benefit"])
def test_local_form_returns_deterministic_safe_results_without_io(monkeypatch, key):
    def forbidden(*_, **__):
        raise AssertionError("I/O")

    with monkeypatch.context() as patch:
        for obj, name in (
            (builtins, "open"),
            (Path, "open"),
            (socket, "socket"),
            (subprocess, "Popen"),
        ):
            patch.setattr(obj, name, forbidden)
        catalogue = tasks()
        task = catalogue[key]
        data = task["sample"]
        initial = deepcopy(data)
        via_http = json.loads(execute(catalogue, encode({"key": key, "data": data})))
        direct = task["execute"](data)
    assert via_http == direct
    assert data == initial == tasks()[key]["sample"]
    assert direct["headline"] and direct["rows"] and direct["notes"]
    for k in (
        "path",
        "space_id",
        "confirmed_lines",
        "permissions",
        "account_ref",
        "posted",
    ):
        with pytest.raises(ValueError) as error:
            task["execute"]({**data, k: "secret-injected-value"})
        assert "secret" not in str(error.value)


def test_pipeline_catches_offsetting_changes_and_resolves_each_direction():
    task = tasks()["pipeline"]
    data = task["sample"]
    a, b = data["商机"]
    report = task["execute"](data)
    assert "1 笔存在双向冲突" in report["headline"]
    assert [r[2] for r in report["rows"][1:3]] == ["10,000.00 CNY", "−10,000.00 CNY"]
    a["CRM"]["预测额"] = "200000"
    report = task["execute"](data)
    assert "0 笔存在双向冲突" in report["headline"]
    assert "提报" in report["rows"][1][-1]
    a["CRM"] = a["工作台"]
    b["工作台"] = b["CRM"]
    assert "0 笔需核对" in task["execute"](data)["headline"]


def test_pipeline_missing_and_cross_currency_never_infer_cash():
    task = tasks()["pipeline"]
    data = task["sample"]
    a, b = data["商机"]
    a["CRM"]["币种"] = "USD"
    b["CRM仍有记录"] = False
    report = task["execute"](data)
    assert "CRM缺项" in str(report["rows"])
    assert "币种不同" in str(report["rows"])
    assert [
        "方案设计 · USD",
        "0.00 / 180000.00",
        "−180,000.00 USD",
        "阶段合计",
    ] in report["rows"]
    b["商机编号"] = a["商机编号"]
    with pytest.raises(ValueError):
        task["execute"](data)
    b["商机编号"] = "../secret"
    with pytest.raises(ValueError):
        task["execute"](data)


def test_settlement_delta_balance_and_excess_collection():
    task = tasks()["settlement"]
    data = task["sample"]
    report = task["execute"](data)
    assert report["rows"][1][3] == "1.00" and "暂不" in report["headline"]
    data["银行扣款元"] = "3605"
    report = task["execute"](data)
    assert (
        "2,500.00 USD" in report["headline"] and "53,990.00 CNY" in report["notes"][0]
    )
    data["期初应收美元"] = "5000"
    assert "可能多收 2,500.00 USD" in task["execute"](data)["headline"]
    data.update(计划冲正美元="8001", 银行扣款元="57612.20")
    report = task["execute"](data)
    assert "冲正超出原收款" in str(report["rows"]) and "暂不" in report["headline"]


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("重复流水号", "排重"),
        ("缺少冲正", "补齐"),
        ("冲正引用不符", "回查原收款"),
        ("原件变化", "核对原件"),
    ],
)
def test_settlement_blocks_projection_on_evidence_anomaly_even_with_balanced_amounts(
    status, expected
):
    task = tasks()["settlement"]
    report = task["execute"](
        {**task["sample"], "银行扣款元": "3605", "流水情况": status}
    )
    assert expected in str(report["rows"]) and "USD" not in report["headline"]


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("折算汇率", "0"),
        ("折算汇率", "0.0000001"),
        ("计划收款美元", 0.01),
        ("银行扣款元", "1.111"),
        ("每笔手续费元", "-1"),
        ("流水情况", "过账"),
    ],
)
def test_rejects_unsafe_money_and_actions(field, bad):
    task = tasks()["settlement"]
    with pytest.raises(ValueError):
        task["execute"]({**task["sample"], field: bad})


def test_benefit_missing_data_changes_decision_and_keeps_negative_effects():
    task = tasks()["benefit"]
    data = task["sample"]
    report = task["execute"](data)
    assert (
        "−40.00 至 160.00" in report["headline"]
        and "33.33 至 126.67" in report["notes"][0]
    )
    last = data["同题记录"][-1]
    last["新流程分钟"] = 200
    assert task["execute"](data) == report
    last.update(计时状态="完整", 新流程分钟=15)
    assert "20.00 至 120.00" in task["execute"](data)["headline"]
    last["新流程分钟"] = 200
    report = task["execute"](data)
    assert report["rows"][-1][1] == "-180" and "复查" in report["rows"][-1][-1]
    assert "未核实" in report["notes"][-1]


@pytest.mark.parametrize("scope", ["任务不同", "资历不同", "项目规模不同"])
def test_benefit_drops_mismatched_pairs_and_refuses_fake_identity(scope):
    task = tasks()["benefit"]
    data = task["sample"]
    for row in data["同题记录"]:
        row["对照范围"] = scope
    report = task["execute"](data)
    assert "无法试算" in report["headline"] and all(
        "重配" in r[-1] for r in report["rows"]
    )
    data["同题记录"][0]["owner"] = "finance"
    with pytest.raises(ValueError):
        task["execute"](data)
