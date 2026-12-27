"""Regression cases through the same payload validation as the review desk."""

import json
import socket
from copy import deepcopy
from pathlib import Path

import pytest
from hub_tender import tasks
from review_hub import encode, execute


def sample(key):
    return tasks()[key]["sample"]


def render(key, data):
    return json.loads(execute(tasks(), encode({"key": key, "data": data})))


@pytest.mark.parametrize("key", ["clauses", "amendment", "seals"])
def test_samples_are_independent_and_no_io(key, monkeypatch):
    def blocked(*args, **kw):
        raise AssertionError("unexpected IO")

    data = sample(key)
    before = deepcopy(data)
    with monkeypatch.context() as m:
        m.setattr(socket, "socket", blocked)
        m.setattr("builtins.open", blocked)
        m.setattr(Path, "open", blocked)
        answer = render(key, data)
    assert answer["rows"] and answer["notes"]
    assert data == before == sample(key)
    with pytest.raises(ValueError):
        render(key, {**data, "文件": "demo.pdf"})


def test_continuation_and_independent_package_decisions():
    d = sample("clauses")
    assert "原页 17 → 18" in str(render("clauses", d))
    a, b = d["逐包核对"]
    b["分包确认"] = "已核实"
    a["确认有效至"] = "2027-02-01"
    assert "0 条待处理" in render("clauses", d)["headline"]
    b["分包确认"] = "已撤回"
    result = render("clauses", d)
    assert "对照原件" in result["rows"][1][-1]
    assert "撤回" in result["rows"][2][-1]
    d["证明已撤销"] = True
    assert all("证明已撤销" in r[-1] for r in render("clauses", d)["rows"][1:])


@pytest.mark.parametrize(
    ("k", "value", "msg"),
    [
        ("证明覆盖本包", False, "另补覆盖"),
        ("证明内容已复核", False, "先复核"),
        ("复核人", "售前甲", "以外"),
        ("确认有效至", "2027-01-31", "过期"),
        ("标包", "B", "重名"),
    ],
)
def test_package_blocker(k, value, msg):
    d = sample("clauses")
    d["逐包核对"][0][k] = value
    assert msg in render("clauses", d)["rows"][1][-1]


@pytest.mark.parametrize(
    ("k", "value", "msg"),
    [
        ("页码", 20, "补齐缺页"),
        ("页码", 17, "重复页"),
        ("条款号", "T-02", "条款号"),
        ("第三列原文", "接上页：不需要报告", "否定"),
        ("第三列原文", "附检测原件", "明示"),
    ],
)
def test_refuse_unsafe_join(k, value, msg):
    d = sample("clauses")
    d["跨页原文"][1][k] = value
    ans = render("clauses", d)
    assert "暂缓" in ans["headline"] and msg in ans["rows"][0][-1]
    assert "先逐页" in ans["rows"][-1][-1]


def test_amendment_locations_assignment_and_validity():
    d = sample("amendment")
    out = render("amendment", d)
    assert "续办" in out["rows"][-1][2] and "履约" in out["rows"][-1][2]
    d.update(
        答复摘录="采购人答复：标包：A，调整 A-1",
        处理方式="替换",
        报价负责人在岗=False,
        证明有效至="2027-03-10",
        分包确认有效至="2027-02-01",
    )
    out = render("amendment", d)
    assert "定位 1 行" in out["headline"] and "0 个岗位" in out["headline"]
    assert "TECH-09" not in str(out["rows"])
    assert "报价第 1 行" in out["rows"][1][1]
    assert "拟替换" in out["rows"][1][2] and "改派" in out["rows"][1][3]
    assert "未见缺口" in out["rows"][-1][2]
    d["证明有效至"] = "2027-03-09"
    assert "履约" in render("amendment", d)["rows"][-1][2]
    d["开标顺延天数"] = 3
    assert "请纠正" in render("amendment", d)["rows"][0][-1]


@pytest.mark.parametrize(
    ("body", "msg"),
    [
        ("标包：A，调整 A-10 与 TECH-09", "编号"),
        ("标包：A，调整 A-1 和 A-1", "编号"),
        ("标包：A，调整 A-1.1 与 TECH-09", "编号"),
        ("标包：A，不调整 A-1", "否定"),
        ("标包：B，调整 A-1", "按标包"),
        ("标包：A，暂定 TECH-09", "暂定"),
    ],
)
def test_ambiguous_answer(body, msg):
    d = sample("amendment")
    d["答复摘录"] = "采购人答复：" + body
    out = render("amendment", d)
    assert "暂缓" in out["headline"] and msg in out["rows"][0][-1]


def test_unchanged_deadline():
    d = sample("amendment")
    d["截止顺延天数"] = 0
    assert "未发生截止顺延" in str(render("amendment", d))


def test_page_gap_and_seal_collision_are_distinct():
    d = sample("seals")
    base = str(render("seals", d))
    assert "缺页" in base and "240 平方毫米" in base
    d["实际页数"] = 12
    a, b = d["拟签章"]
    a["上"] = b["上"] = 216
    b["左"] = 110
    assert "未见位置冲突" in render("seals", d)["headline"]
    b["页码"] = 11
    out = render("seals", d)
    assert len(out["rows"]) == 1 and "印章重叠" in out["rows"][0]
    b["左"] = 145
    assert "未见位置冲突" in render("seals", d)["headline"]
    b["旋转角度"] = "90°"
    assert "旋转不一致" in str(render("seals", d))


def test_no_map_and_bounds():
    d = sample("seals")
    d["保护文字"] = []
    d["拟签章"][0]["左"] = 180
    out = str(render("seals", d))
    assert "超出纸张" in out and "超出允许区" in out and "未提供保护文字" in out


@pytest.mark.parametrize(
    ("key", "field", "bad"),
    [
        ("seals", "预期页数", True),
        ("seals", "纸宽毫米", 0),
        ("amendment", "截止顺延天数", 731),
        ("amendment", "处理方式", "自动签章"),
        ("clauses", "核对日期", "2027-02-29"),
        ("clauses", "证明已撤销", 1),
        ("amendment", "答复摘录", "X" * 481),
    ],
)
def test_invalid_shape(key, field, bad):
    d = sample(key)
    d[field] = bad
    with pytest.raises(ValueError):
        render(key, d)


@pytest.mark.parametrize(
    ("key", "field", "count"),
    [
        ("clauses", "逐包核对", 25),
        ("seals", "拟签章", 17),
        ("seals", "保护文字", 33),
        ("clauses", "跨页原文", 9),
    ],
)
def test_limits(key, field, count):
    d = sample(key)
    d[field] = [d[field][0]] * count
    with pytest.raises(ValueError):
        render(key, d)
