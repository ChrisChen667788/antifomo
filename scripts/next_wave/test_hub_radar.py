import json
from copy import deepcopy

import pytest
from hub_radar import tasks
from review_hub import encode, execute


def run(name, **patch):
    jobs = tasks()
    data = jobs[name]["sample"]
    data.update(patch)
    return json.loads(execute(jobs, encode({"key": name, "data": data})))


@pytest.mark.parametrize("name", ["procurement", "qualification", "funnel"])
def test_hub_sample_and_strict_scope(name, monkeypatch):
    import socket

    monkeypatch.setattr(
        socket, "create_connection", lambda *_a, **_k: pytest.fail("no network")
    )
    jobs = tasks()
    payload = jobs[name]["sample"]
    seed = deepcopy(payload)
    response = run(name)
    assert response == jobs[name]["execute"](payload)
    assert seed == payload and "https://" not in str(response)
    assert response["rows"] and all(
        len(r) == len(response["columns"]) for r in response["rows"]
    )
    for key in ("url", "file", "actor_id", "permissions", "space_id"):
        with pytest.raises(ValueError):
            run(name, **{key: "test"})


def procurement(group="更正复核", **fields):
    sample = tasks()["procurement"]["sample"][group]
    return run("procurement", **{group: {**sample, **fields}})


def test_deadlines_move_by_elapsed_interval_only_in_named_lot():
    one, two = procurement()["rows"]
    assert one[1:] == [
        "05-12 16:00",
        "05-15 16:00",
        "05-10 18:00",
        "05-13 18:00",
        "确认后重排",
    ]
    assert two[1] == two[2] and two[4] == "—"
    one, two = procurement(变更标包="第二包")["rows"]
    assert one[1] == one[2] and two[4] == "05-07 18:00"
    closed = procurement(核对时刻="2026-05-15 16:00")["rows"][0]
    assert closed[-1] == "已截止，停止提交" and closed[4] == "—"


@pytest.mark.parametrize(
    ("patch", "reason"),
    [
        ({"更正采购方": "乙方"}, "更正采购方不同"),
        ({"译文采购方": "乙方"}, "译文采购方"),
        ({"采购编号一致": False}, "采购编号不符"),
        ({"原公告引用": "未找到"}, "未找到原公告"),
        ({"原公告引用": "非当前版"}, "引用非当前版本"),
        ({"核对时刻": "2026-04-01 09:00"}, "早于公告"),
    ],
)
def test_no_proposal_on_unresolved_amendment(patch, reason):
    result = procurement(**patch)
    assert reason in result["headline"]
    assert all(row[2] == "待核实" and row[4] == "—" for row in result["rows"])


@pytest.mark.parametrize(
    ("patch", "tip"),
    [
        ({"确认批次": False}, "待确认或下一批"),
        ({"本轮地区上限": 1}, "待确认或下一批"),
        ({"德国结果": "空日"}, "空日"),
        ({"德国结果": "失败"}, "重新采集"),
        ({"德国结果": "停采"}, "停采"),
        ({"德国采购代码": "运维", "纳入运维": False}, "未纳入本轮代码"),
        ({"排除硬件": False}, "逐包核查混合代码"),
        ({}, "排除硬件"),
    ],
)
def test_same_day_coverage_and_exact_code_review(patch, tip):
    assert tip in procurement("地区覆盖", **patch)["notes"][-1]


def proof(**fields):
    docs = tasks()["qualification"]["sample"]["资格证明"]
    docs[-1].update(fields)
    return run("qualification", 资格证明=docs)


def test_qualification_uses_named_firm_lot_and_expiry():
    rows = run("qualification")["rows"]
    assert "投标截止" in rows[0][4] and rows[0][3] == "2026-05-14"
    assert rows[2][4] == "覆盖完整"
    assert rows[1][4] == rows[3][4] == "不可转授权"
    rows = proof(允许转授权=True, 适用标包="第二包")["rows"]
    assert rows[1][4] == "标包不符" and rows[3][4] == "覆盖完整"


@pytest.mark.parametrize(
    ("patch", "reason"),
    [
        ({"材料状态": "待复核"}, "待复核"),
        ({"产品匹配": False}, "产品不符"),
        ({"机构匹配": False}, "机构不符"),
        ({"材料状态": "已撤回"}, "已撤回"),
        ({"失效日期": "2026-06-29"}, "履约"),
    ],
)
def test_exclusions_are_not_relabelled_as_eligible(patch, reason):
    assert reason in proof(允许转授权=True, **patch)["rows"][1][4]


def test_different_chains_cannot_combine_to_bridge_expiry():
    docs = tasks()["qualification"]["sample"]["资格证明"]
    docs[0]["失效日期"] = "2026-05-21"
    docs.append(
        {
            **docs[0],
            "生效日期": "2026-05-22",
            "失效日期": "2026-07-01",
            "授权链": "独立链",
        }
    )
    assert run("qualification", 资格证明=docs)["rows"][0][4] != "覆盖完整"
    docs[-1]["授权链"] = "主链"
    assert run("qualification", 资格证明=docs)["rows"][0][4] == "覆盖完整"


def test_channel_metrics_use_all_observed_costs_and_exclude_unknowns_from_precision():
    result = run("funnel")
    assert "命中 15 条" in result["headline"] and "仍漏 3 条" in result["headline"]
    assert [
        "政府采购",
        "初筛",
        8,
        2,
        3,
        "80.0%",
        "7.1%",
        "27.3%",
        16.5,
        "5.13",
    ] in result["rows"]
    assert [
        "政府采购",
        "含补筛",
        10,
        3,
        1,
        "76.9%",
        "10.7%",
        "9.1%",
        21.0,
        "5.00",
    ] in result["rows"]
    assert any("抽查规则" in note for note in result["notes"])
    assert "正文有变" in result["notes"][0]
    assert "副本失联" in run("funnel", 迁移副本可读=False)["notes"][0]
    assert "正文一致" in run("funnel", 迁移正文一致=True)["notes"][0]


def test_no_denominator_does_not_mean_perfect_or_zero_quality():
    row = tasks()["funnel"]["sample"]["抽检样本"][0]
    empty = {k: 0 for k in row}
    item = {**empty, "渠道": "行业公告", "已选待核": 3}
    result = run("funnel", 抽检样本=[item])
    assert result["rows"][0][5:] == ["—", "—", "—", 4.5, "—"]
    for mutation in [
        {"已选待核": 0},
        {"初筛无关": -1},
        {"初筛有效": True},
        {"初筛有效": 1001},
        {"url": "foreign"},
    ]:
        with pytest.raises(ValueError):
            run("funnel", 抽检样本=[{**item, **mutation}])
    with pytest.raises(ValueError):
        run("funnel", 抽检样本=[item, item])


@pytest.mark.parametrize(
    "patch",
    [
        {"原公告采购方": "<tag>"},
        {"变更标包": "其他"},
        {"更正后截止": "2026-02-30 11:00"},
        {"原复核时间": "20:00"},
        {"path": "outside"},
    ],
)
def test_unknown_nested_fields_and_malformed_xml_inputs_rejected(patch):
    with pytest.raises(ValueError):
        procurement(**patch)
