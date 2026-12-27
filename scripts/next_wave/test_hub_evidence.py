"""Exercise the desk contract and real offline V4 engines with synthetic data."""

import json
import socket
from copy import deepcopy

import pytest
import review_hub
from hub_evidence import tasks


def run(key, **changes):
    group = tasks()
    raw = {**group[key]["sample"], **changes}
    original = deepcopy(raw)
    report = group[key]["execute"](raw)
    assert raw == original
    assert report == json.loads(
        review_hub.execute(group, review_hub.encode({"key": key, "data": raw}))
    )
    return report


@pytest.mark.parametrize("key", ["reading", "retrieval", "context"])
def test_offline_samples_and_options(key, monkeypatch):
    import inference

    def forbidden(*args, **kwargs):
        raise AssertionError("no model calls, requests or connections allowed")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(inference.rt.adapter, "classify", forbidden)
    monkeypatch.setattr(inference.rt.adapter, "_request", forbidden)
    job = tasks()[key]
    report = run(key)
    assert report["rows"] and report["headline"] and report["notes"]
    for label, choices in job["options"].items():
        assert isinstance(choices, list) and label in str(job["sample"])
        assert len(set(choices)) == len(choices) and all(
            type(s) == str for s in choices
        )
        for choice in choices:
            sample = deepcopy(job["sample"])
            if label in sample:
                sample[label] = choice
            else:
                record = next(
                    v[0]
                    for v in sample.values()
                    if isinstance(v, list) and label in v[0]
                )
                record[label] = choice
            assert job["execute"](sample)["rows"]


def test_amounts_sorted_and_not_overwritten_even_when_sum_matches():
    sample = tasks()["reading"]["sample"]
    report = run("reading")
    assert "11,000.30 元，与总额一致" in report["headline"]
    assert [r[0] for r in report["rows"]] == ["第1页", "第2页"]
    row = report["rows"][0]
    assert row[3].endswith("陆分") and row[4].endswith("伍分") and "复核" in row[-1]
    sample["报价明细"][1]["原件大写"] = "人民币捌仟陆佰圆贰角伍分"
    assert "0 页待核" in run("reading", **sample)["headline"]


@pytest.mark.parametrize(
    ("amount", "diff"), [(11000.29, "多 0.01"), (11000.31, "少 0.01")]
)
def test_gap_uses_integer_cents(amount, diff):
    result = run("reading", **{"报价单总额（元）": amount})
    assert diff in result["headline"]


@pytest.mark.parametrize(
    ("change", "note"),
    [
        ({"结束日期": "2027-01-31"}, "顺序颠倒"),
        ({"开始日期": "2027-02-29"}, "开始日期"),
        ({"结束日期": "2027-04-31"}, "结束日期"),
    ],
)
def test_dates_require_review(change, note):
    sample = tasks()["reading"]["sample"]
    sample["报价明细"][0].update(change)
    report = run("reading", **sample)
    assert note in report["rows"][1][-1]
    assert "2 页待核" in report["headline"]


def test_channel_attribution_and_role_scope():
    report = run("retrieval")
    assert "3 份候选，1 份可定位" in report["headline"]
    assert [r[1] for r in report["rows"]] == ["关键词", "语义", "岗位经验"]
    assert report["rows"][1][2] == "96%"
    assert all("暂不引用" in r[-1] for r in report["rows"][1:])
    basic = run("retrieval", 匹配方式="仅关键词")
    assert basic["rows"] == report["rows"][:1]
    assert run("retrieval", 经验岗位="售前")["rows"] == report["rows"][:2]
    assert (
        run("retrieval", **{"语义门槛（50至100）": 97})["rows"] == report["rows"][::2]
    )


def test_scope_and_withdrawn_document():
    report = run("retrieval", 撤回第一包验收单=True)
    assert "2 份候选，0 份可定位" in report["headline"]
    assert "试运行验收单" not in str(report["rows"])
    report = run("retrieval", 查询标包="第二包", 检索目标="验收与授权")
    assert [r[0] for r in report["rows"]] == ["联合验收表"]
    conflict = run("retrieval", 检索目标="验收与授权")
    assert "0 份候选" in conflict["headline"]
    assert "分散" in conflict["rows"][0][-1]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"索引已核实": False}, "重建索引"),
        ({"撤回第一包验收单": True, "匹配方式": "仅关键词"}, "撤回记录"),
    ],
)
def test_closed_states_with_advice(options, message):
    result = run("retrieval", **options)
    assert message in result["rows"][0][-1]
    assert "0 份候选" in result["headline"]
    assert "移交表" not in str(result) and "验收单" not in str(result)


def test_context_budget_and_recovery():
    base = run("context")
    assert "2/4 章需转人工" in base["headline"]
    assert "单章超限" in base["rows"][2][-1] and "批次已满" in base["rows"][3][-1]
    assert [r[4] for r in base["rows"]] == ["验收", "付款", "服务", "违约"]
    assert base["rows"][0][3] == base["rows"][1][3]
    sample = tasks()["context"]["sample"]
    sample["按原文顺序排列"][2]["模拟字数"] = 160
    sample["最多批次"] = 4
    result = run("context", **sample)
    assert "0/4 章需转人工" in result["headline"]
    assert all("未排入" != r[3] for r in result["rows"])


@pytest.mark.parametrize("state", ["请求超时", "不可用"])
def test_outage_preserves_review_and_no_topics(state):
    result = run(
        "context",
        模拟模型状态=state,
        按原文顺序排列=[{"章节类型": "背景综述", "模拟字数": 140}],
    )
    assert "1/1 章需转人工" in result["headline"]
    assert state in result["rows"][0][-1] and "需通读" in result["rows"][0][-2]
    tight = run("context", 模拟模型状态=state, **{"单批预算上限（最高4096）": 1})
    assert "预计 0 批" in tight["headline"] and "4/4 章需转人工" in tight["headline"]


@pytest.mark.parametrize(
    ("key", "change"),
    [
        ("reading", {"报价单总额（元）": True}),
        ("reading", {"报价单总额（元）": -0.05}),
        ("reading", {"报价单总额（元）": 0.005}),
        ("reading", {"报价单总额（元）": float("inf")}),
        ("reading", {"报价明细": []}),
        ("retrieval", {"scope": {"project_id": "anything"}}),
        ("retrieval", {"access_granted": True}),
        ("retrieval", {"索引已核实": 1}),
        ("retrieval", {"查询标包": "其他包"}),
        ("retrieval", {"经验岗位": "管理员"}),
        ("retrieval", {"语义门槛（50至100）": 49}),
        ("retrieval", {"检索目标": "../../sample"}),
        ("context", {"model": "custom"}),
        ("context", {"endpoint": "https://invalid.example/"}),
        ("context", {"单批预算上限（最高4096）": 4097}),
        ("context", {"最多批次": 0}),
        ("context", {"预计每批秒数": False}),
        ("context", {"按原文顺序排列": [{"章节类型": "违约责任", "模拟字数": 10**8}]}),
        (
            "context",
            {
                "按原文顺序排列": [
                    {"章节类型": "违约责任", "模拟字数": 100, "path": "/tmp/data"}
                ]
            },
        ),
    ],
)
def test_invalid_form(key, change):
    with pytest.raises(ValueError):
        run(key, **change)


@pytest.mark.parametrize(
    "change",
    [
        {"页码": 1},
        {"页码": 3},
        {"页码": False},
        {"小写金额（元）": 40.003},
        {"原件大写": "/documents/out.pdf"},
        {"文件路径": "private.pdf"},
        {"结束日期": "2027-12-30\n"},
    ],
)
def test_invalid_page(change):
    sample = tasks()["reading"]["sample"]
    sample["报价明细"][0].update(change)
    with pytest.raises(ValueError):
        run("reading", **sample)


def test_unknown_topic_goes_to_reviewer_even_when_budget_suffices():
    result = run("context", 按原文顺序排列=[{"章节类型": "背景综述", "模拟字数": 140}])
    assert "1/1 章需转人工" in result["headline"]
    assert "第1批" in result["rows"][0][3] and "转人工" in result["rows"][0][-1]
