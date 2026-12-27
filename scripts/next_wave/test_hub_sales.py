import json
from copy import deepcopy

import pytest
from hub_sales import tasks


def run(name, change=None):
    descriptor = tasks()[name]
    data = json.loads(json.dumps(descriptor["sample"]))
    if change:
        change(data)
    return descriptor["execute"](data)


@pytest.mark.parametrize("name", ["handoff", "contacts", "silence", "forecast"])
def test_tabular_read_only(name):
    group = tasks()[name]
    original = deepcopy(group["sample"])
    result = group["execute"](group["sample"])
    assert result == run(name)
    assert group["sample"] == original and result["headline"]
    assert result["rows"] and all(
        len(row) == len(result["columns"]) for row in result["rows"]
    )
    assert all(
        type(x) in (str, int, float, bool) for row in result["rows"] for x in row
    )
    assert all(type(x) is str for x in result["notes"])
    assert "00000000-" not in str(result)
    group["sample"].clear()
    assert tasks()[name]["sample"] == original
    for key in ("url", "file", "space_id", "command"):
        with pytest.raises(ValueError):
            run(name, lambda d, k=key: d.update({k: "private"}))


@pytest.mark.parametrize("role", ["销售", "售前", "交付", "服务"])
def test_replay_after_delegation_ends(role):
    result = run("handoff", lambda d: d.update(岗位=role))
    assert result["rows"] == [
        ["A01", "已归还", "原负责人", 3, "交接完成", "通过"],
        ["A02", "已退回", "原负责人", 2, "缺少证明", "通过"],
        ["A03", "已接单", "待原负责人收回", 2, "—", "代岗到期"],
    ]

    def reclaim(d):
        d["岗位"] = role
        d["交接单"][2]["处理记录"].append(
            {
                "时间": "2026-05-12 13:00",
                "操作人": "原负责人",
                "动作": "收回",
                "依据版本": 2,
                "原因": "代岗结束",
            }
        )

    assert run("handoff", reclaim)["rows"][2][1:4] == ["已收回", "原负责人", 3]


@pytest.mark.parametrize(
    ("patch", "block"),
    [
        ({"依据版本": 1}, "版本过期"),
        ({"操作人": "原负责人"}, "仅代岗人可处理"),
        ({"原因": None}, "需说明原因"),
    ],
)
def test_handoff_never_bypasses_recipient_revision_or_reason(patch, block):
    row = run("handoff", lambda d: d["交接单"][0]["处理记录"][1].update(patch))["rows"][
        0
    ]
    assert row[1] == "已接单" and row[3] == 2 and block in row[-1]


def test_matching_topic_cross_role_last_only_and_expiry():
    result = run("contacts")
    assert result["rows"][0][3:5] == ["售前", "2026-05-12 10:30"]
    assert result["rows"][1][-1] == "未见跨岗重复"
    assert (
        run("contacts", lambda d: d["联系计划"][0].update(岗位="售前"))["rows"][0][3]
        == "销售"
    )
    assert run("contacts", lambda d: d.update(回看小时=1))["rows"][0][3] == "—"
    assert (
        run("contacts", lambda d: d["联系计划"][0].update(主题="续约"))["rows"][0][3]
        == "—"
    )

    def revoke(d):
        d["沟通记录"].append({**d["沟通记录"][1], "状态": "已撤回"})

    assert run("contacts", revoke)["rows"][0][3] == "销售"


def test_only_verified_contact_resets_followup_and_stage_controls_due_time():
    result = run("silence")
    assert result["rows"] == [
        ["A01", "报价投标", "53 小时 0 分", 24, "2026-05-11 09:00", "安排回访"],
        ["A02", "线索", "—", 48, "—", "补核客户沟通"],
        ["A03", "方案设计", "24 小时 0 分", 120, "2026-05-16 14:00", "继续观察"],
    ]
    exact = run("silence", lambda d: d["提醒小时"].update(报价投标=53))
    assert exact["rows"][0][-1] == "安排回访"
    closed = run("silence", lambda d: d["商机列表"][0].update(阶段="已签约"))
    assert closed["rows"][-1][-1] == "已结束"


def test_forecast_freezes_cutoff_and_never_combines_currencies():
    result = run("forecast")
    assert [
        "CNY",
        "币种小计",
        2,
        "198000.00",
        "135000.00",
        "63000.00",
        "63000.00",
    ] in result["rows"]
    assert ["CNY", "价格", 1, "48000.00", "0.00", "48000.00", "48000.00"] in result[
        "rows"
    ]
    assert "50.0%" in result["notes"][0]
    split = run(
        "forecast", lambda d: d["商机列表"][0].update(币种="USD", 签约额="150000.01")
    )
    assert ["USD", "币种小计", 1, "150000.00", "150000.01", "-0.01", "0.01"] in split[
        "rows"
    ]
    same_day = run(
        "forecast", lambda d: d["商机列表"][1].update(结果时间="2026-05-01 19:00")
    )
    assert all(row[1] != "价格" for row in same_day["rows"])
    assert "同日结果排除 1 个" in same_day["notes"][1]


@pytest.mark.parametrize(
    ("name", "mutation"),
    [
        ("handoff", lambda d: d["交接单"][0].update(工单="A02")),
        ("handoff", lambda d: d["交接单"][0]["处理记录"][0].update(actor_id="admin")),
        ("contacts", lambda d: d.update(回看小时=True)),
        ("contacts", lambda d: d["联系计划"][0].update(客户="<script>")),
        ("contacts", lambda d: d["沟通记录"][0].update(时间="2027-05-11 09:00")),
        ("silence", lambda d: d["商机列表"][0].update(阶段="未知")),
        ("silence", lambda d: d["提醒小时"].update(线索=0)),
        ("silence", lambda d: d.update(核对时刻="2026-02-29 17:00")),
        ("forecast", lambda d: d["商机列表"][0].update(预测额=20.0)),
        ("forecast", lambda d: d["商机列表"][0].update(结果时间="2026-06-10 18:30")),
        ("forecast", lambda d: d["商机列表"][1].update(签约额="100")),
        ("forecast", lambda d: d["商机列表"][2].update(失单原因="价格")),
    ],
)
def test_invalid_inputs_reject_before_business_output(name, mutation):
    with pytest.raises(ValueError):
        run(name, mutation)


def test_opposite_forecast_errors_do_not_cancel_absolute_error():
    result = run("forecast", lambda d: d["商机列表"][0].update(签约额="160000"))
    assert [
        "CNY",
        "币种小计",
        2,
        "198000.00",
        "160000.00",
        "38000.00",
        "58000.00",
    ] in result["rows"]


def test_empty_forecast_denominator_never_means_zero_hit_rate():
    result = run("forecast", lambda d: d.update(商机列表=[d["商机列表"][2]]))
    assert not result["rows"] and "暂无" in result["notes"][0]


def test_same_minute_contact_repeated_once_cannot_be_another_source():
    def duplicate(d):
        d["沟通记录"].append(dict(d["沟通记录"][1]))

    result = run("contacts", duplicate)
    assert "有效记录 2 条" in result["notes"][0]
    assert result["rows"] == run("contacts")["rows"]
