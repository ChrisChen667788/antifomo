import io
import json
import os
import socket
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from hub_delivery import tasks


def execute(key, raw):
    return tasks()[key]["execute"](raw)


def sample(key):
    return tasks()[key]["sample"]


@pytest.mark.parametrize("key", ["kickoff", "service", "capacity"])
def test_isolated_deterministic_scalar_preview(key, monkeypatch):
    raw = sample(key)
    before = deepcopy(raw)
    expected = execute(key, raw)
    assert raw == before

    def no(*args, **kwargs):
        raise AssertionError("unexpected I/O")

    with monkeypatch.context() as fake:
        fake.setattr(socket, "create_connection", no)
        fake.setattr(socket.socket, "connect", no)
        fake.setattr(subprocess, "run", no)
        fake.setattr(io, "open", no)
        fake.setattr("builtins.open", no)
        assert execute(key, raw) == expected
    assert set(expected) == {"headline", "rows", "columns", "notes"}
    assert expected["rows"] and len(expected["rows"]) <= 2000
    assert 0 < len(expected["columns"]) <= 24
    assert all(
        len(r) == len(expected["columns"]) and all(type(v) in (str, int) for v in r)
        for r in expected["rows"]
    )
    assert json.loads(json.dumps(expected, allow_nan=False)) == expected
    raw.clear()
    assert sample(key) == before


def test_isolated_import_and_first_run_without_backend_environment(tmp_path):
    folder = Path(__file__).resolve().parent
    db = tmp_path / "untouched.db"
    shot = """
from hub_delivery import tasks
import sys
for item in tasks().values():
    assert item["execute"](item["sample"])["rows"]
assert 'app.db' not in sys.modules and 'app.main' not in sys.modules
assert not any('wechat' in key.lower() for key in sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-B", "-E", "-c", shot],
        cwd=folder,
        timeout=20,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "DATABASE_URL": "sqlite:///" + str(db)},
    )
    assert result.returncode == 0, result.stderr
    assert not db.exists()


def test_kickoff_real_dependencies():
    raw = sample("kickoff")
    draft = execute("kickoff", raw)
    assert "待指定验收人" in draft["notes"]
    assert draft["rows"][-1][-1] == "缺 15 分钟"
    assert "12:15" in draft["notes"][-2] and "180 分钟" in draft["notes"][-2]
    raw["验收人"] = "客户丙"
    raw["计划"][-1]["工时分钟"] = 60
    assert "交负责人复核" in execute("kickoff", raw)["headline"]
    raw["验收人"] = raw["交付负责人"] + " "
    assert "验收人与交付负责人需分开" in execute("kickoff", raw)["notes"]


@pytest.mark.parametrize(
    "key,value",
    [
        ("状态", "待核实"),
        ("状态", "已撤回"),
        ("凭证编号", None),
        ("复核人", None),
        ("复核时间", "2027-01-11T09:01:00+08:00"),
    ],
)
def test_unverified_conditions(key, value):
    raw = sample("kickoff")
    raw["启动条件"][0][key] = value
    out = execute("kickoff", raw)
    assert "需复核" in out["rows"][2] and "有启动条件待核实" in out["notes"]


def test_kickoff_scope_and_cycle():
    raw = sample("kickoff")
    raw["计划"][0]["前置任务"] = ["联调"]
    assert any(
        "依赖成环" in s and "联调" in s for s in execute("kickoff", raw)["notes"]
    )
    raw["合同范围"].append("技术培训")
    assert any(
        "尚未排期" in s and "技术培训" in s for s in execute("kickoff", raw)["notes"]
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("任务", "联调"),
        ("任务", "<script>"),
        ("工时分钟", True),
        ("工时分钟", 0),
        ("范围", "未定义"),
        ("前置任务", ["从未定义"]),
        ("前置任务", ["网络", "网络"]),
    ],
)
def test_invalid_kickoff(field, value):
    raw = sample("kickoff")
    raw["计划"][0][field] = value
    with pytest.raises(ValueError):
        execute("kickoff", raw)


def test_service_time():
    raw = sample("service")
    output = execute("service", raw)
    assert output["headline"] == "已计时 120 分钟，已到时限"
    assert output["rows"][0][1].endswith("08:30")
    assert [sum(r[i] for r in output["rows"]) for i in (3, 4, 5)] == [120, 60, 30]
    assert "主管 丁" in output["notes"][1]
    raw["合同允许等客户暂停"] = False
    assert "超时 60 分钟" in execute("service", raw)["headline"]
    raw["服务日历"] = "全天"
    assert "超时 90 分钟" in execute("service", raw)["headline"]


def test_off_shift_and_available():
    raw = sample("service")
    for key, target in (("备岗", "丙"), ("主责", "乙")):
        raw["当前排班"][key]["在线"] = True
        assert target in execute("service", raw)["notes"][1]
    for item in raw["当前排班"].values():
        item["下班"] = raw["检查时间"]
    assert "人工值班台" in execute("service", raw)["notes"][1]
    raw["存在投诉"] = False
    assert "不建议升级" in execute("service", raw)["notes"][1]


@pytest.mark.parametrize(
    "field,value",
    [
        ("备岗", "乙"),
        ("主管", "丙"),
        ("检查时间", "2027-01-11T09:00:00Zzzz"),
        ("检查时间", "2027-01-11T09:00:00+08:00"),
        ("合同允许等客户暂停", 1),
    ],
)
def test_invalid_service(field, value):
    raw = sample("service")
    raw[field] = value
    with pytest.raises(ValueError):
        execute("service", raw)


def test_reallocation_and_expired_deadline():
    raw = sample("capacity")
    data = execute("capacity", raw)
    conflict, pick = data["rows"]
    assert conflict[3:] == ["2027-01-11 10:00", "2027-01-11 11:00", "超出 20 个百分点"]
    assert pick[2] == "乙" and pick[-1] == "升级给主管"
    raw["已排"][1]["占用百分比"] = 30
    raw["待接单"][0]["回复截止"] = "2027-01-11T09:30:00+08:00"
    raw["待接单"].append(dict(raw["待接单"][0], 编号="工作四"))
    updated = execute("capacity", raw)
    assert "0 段超配" in updated["headline"] and "2 项可安排" in updated["headline"]
    assert updated["rows"][0][4] == updated["rows"][1][3]
    assert all(r[5] == "等待确认" for r in updated["rows"])
    raw["资源"][1]["技能"] = ["故障排查"]
    assert "2 项缺人" in execute("capacity", raw)["headline"]


@pytest.mark.parametrize(
    "key,field,value",
    [
        ("资源", "成员", "乙"),
        ("已排", "成员", "其他"),
        ("已排", "占用百分比", 101),
        ("已排", "编号", "工作三"),
        ("待接单", "分钟", 0),
    ],
)
def test_capacity_rejects_unknown(key, field, value):
    raw = sample("capacity")
    raw[key][0][field] = value
    with pytest.raises(ValueError):
        execute("capacity", raw)


@pytest.mark.parametrize("key", ["kickoff", "service", "capacity"])
def test_unsupported_fields_rejected(key):
    raw = sample(key)
    raw["source"] = "../something"
    with pytest.raises(ValueError):
        execute(key, raw)


def test_no_ambiguous_roster_key():
    raw = sample("service")
    raw["当前排班"]["主责 "] = dict(raw["当前排班"]["主责"], 在线=True)
    with pytest.raises(ValueError):
        execute("service", raw)


def test_optional_fields_after_round_trip():
    raw = sample("kickoff")
    raw.update(验收人="", 交付负责人="　")
    raw["启动条件"][0].update(复核时间="", 复核人="", 凭证编号="")
    out = execute("kickoff", raw)
    assert "待指定验收人" in out["notes"] and "待指定交付负责人" in out["notes"]
    assert any("缺复核人、缺凭证编号、缺复核时间" in n for n in out["notes"])
    assert "补齐" in out["headline"]


def test_clock_normalization_and_aliases():
    raw = sample("kickoff")
    raw.update(
        交付负责人="Engineer",
        验收人=" engineer",
        拟启动="2027-01-11 10:00+08:00",
        最晚完成="2027-01-11T04:00Z",
    )
    result = execute("kickoff", raw)
    assert "验收人与交付负责人需分开" in result["notes"]
    assert result["rows"][-1][-1] == "缺 15 分钟"
    raw["最晚完成"] = "2027-01-11 12:00"
    with pytest.raises(ValueError):
        execute("kickoff", raw)


def test_renaming_roster_roles_does_not_lose_schedules():
    raw = sample("service")
    raw["处理记录"][-1]["经办"] = "经办二"
    raw.update(主管="值班长", 备岗="第二值班人")
    output = execute("service", raw)
    assert "值班长" in output["notes"][1] and "经办二 离线" in output["notes"][2]
    raw["当前排班"]["备岗"]["在线"] = True
    assert "备岗 第二值班人" in execute("service", raw)["notes"][1]
    del raw["当前排班"]["备岗"]
    assert "未提供班次" in execute("service", raw)["notes"][2]


@pytest.mark.parametrize(
    "change,reason",
    [
        (lambda r: r.update(技能="新技能"), "缺少新技能"),
        (lambda r: r.update(分钟=180), "时长超过剩余窗口"),
    ],
)
def test_supply_gap_explanations(change, reason):
    raw = sample("capacity")
    change(raw["待接单"][0])
    result = execute("capacity", raw)
    assert reason in result["notes"][0] and "工作三" in result["notes"][0]
    assert result["rows"][-1][-1] == "升级给主管"


def test_no_skill_capacity_or_window_explanation():
    raw = sample("capacity")
    raw["资源"][1]["可用百分比"] = 90
    assert "可用上限" in execute("capacity", raw)["notes"][0]
    raw["资源"][1].update(可用百分比=100, 下班="2027-01-11 09:30+08:00")
    assert "班次重合" in execute("capacity", raw)["notes"][0]
    raw["检查时间"] = "2027-01-11 11:00+08:00"
    assert "已过最晚结束" in execute("capacity", raw)["notes"][0]


def test_provisional_booking_conflict():
    raw = sample("capacity")
    raw["待接单"][0].update(分钟=120)
    raw["待接单"].append(dict(raw["待接单"][0], 编号="工作四"))
    result = execute("capacity", raw)
    assert "暂留占用" in result["notes"][0]
