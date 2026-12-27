"""Exercise the local HTTP payload contract and the production algorithms it wraps."""

import json
import socket
import sqlite3

import hub_governance
import pytest
from hub_governance import tasks
from review_hub import encode, execute


def calc(key, **edits):
    raw = tasks()[key]["sample"] | edits
    return json.loads(execute(tasks(), encode({"key": key, "data": raw})))


@pytest.mark.parametrize("key", ["ops", "guarded", "locale"])
def test_options_and_extra_keys(key):
    t = tasks()[key]
    for name, choices in t["options"].items():
        assert t["sample"][name] in choices and len(set(choices)) == len(choices)
        for choice in choices:
            assert calc(key, **{name: choice})["rows"]
        with pytest.raises(ValueError):
            calc(key, **{name: "../../other"})
    for bad in ("file", "permissions", "__proto__", "grant", "url"):
        with pytest.raises(ValueError):
            calc(key, **{bad: "other"})


def test_no_writes_or_remote_calls(monkeypatch):
    def deny(*args, **kwargs):
        pytest.fail("unexpected side effect")

    with monkeypatch.context() as m:
        m.setattr("builtins.open", deny)
        m.setattr(socket, "socket", deny)
        m.setattr(sqlite3, "connect", deny)
        assert calc("ops")["rows"]
        assert calc("guarded", 工具状态="依赖外部系统")["headline"] == "外部依赖已拦截"
        assert calc("guarded")["rows"]


def test_internally_consistent_short_backup():
    out = calc("ops")
    assert "29 条" in out["rows"][1][1]
    assert "包内校验通过" in str(out)
    assert "停止恢复" in out["headline"]
    assert "未通过比对" in str(out)


def test_scope_gate_runs_first(monkeypatch):
    def deny(*args):
        pytest.fail("out of scope data")

    monkeypatch.setattr(hub_governance, "sample", deny)
    assert "停止核对" in calc("ops", 恢复地区="新加坡")["headline"]
    assert "停止核对" in calc("ops", 租户一致=False)["headline"]
    assert "无法模拟" in calc("ops", 原始记录数=1)["headline"]


@pytest.mark.parametrize("reason", ["附件损坏", "原文被替换", "清单变化", "记录重复"])
def test_bad_backup(reason):
    out = calc("ops", 备份异常=reason)
    assert "包内校验失败" in str(out)
    assert "停止恢复" in out["headline"]


def test_single_record_and_budget_limit():
    assert "1 条记录" in calc("ops", 原始记录数=1, 备份异常="无异常")["headline"]
    assert "停止恢复" in calc("ops", 原始记录数=1, 异常记录序号=1)["headline"]
    assert "已耗尽" in calc("ops", 已停机分钟=45, 备份异常="无异常")["headline"]
    assert "500 条记录" in calc("ops", 原始记录数=500, 备份异常="无异常")["headline"]


def test_resume_and_minimize():
    out = calc("guarded", 权限快照距今秒数=300)
    assert "续查完成" in out["headline"] and "断点" in str(out)
    assert "860000" in str(out)
    out = calc(
        "guarded", 执行情境="一次核对", 附带服务期限=False, 拟引用月数=1, 最多核对次数=1
    )
    assert "1 个字段" in out["headline"] and "36" not in str(out)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"拟引用金额元": 859999}, "原文"),
        ({"拟引用月数": 35}, "原文"),
        ({"工具状态": "已撤销"}, "已撤销"),
        ({"工具状态": "已退役"}, "原生"),
        ({"工具状态": "依赖外部系统"}, "外部依赖"),
        ({"执行情境": "续查前权限撤销"}, "撤销"),
        ({"执行情境": "续查前项目变化"}, "版本已变"),
        ({"最多核对次数": 1}, "次数不足"),
        ({"权限快照距今秒数": 301}, "超过五分钟"),
        ({"附带服务期限": False}, "单字段"),
    ],
)
def test_blocked_drafts_do_not_echo_source(change, reason):
    out = calc("guarded", **change)
    assert reason in str(out)
    assert "860000" not in str(out)
    assert "可列入草案" not in str(out)


def test_calendar_and_currency():
    out = calc("locale")
    assert "内部截止 2027-03-23" in out["headline"] and "日期待确认" in out["headline"]
    assert "2027-03-29T19:00:00+01:00" in str(out)
    assert "2027-03-30T02:00:00+08:00" in str(out)
    assert "1.234.567,800 GBP" in str(out)
    assert "交付当日休息" in str(out)
    out = calc("locale", 采购休息日="2027-03-10", 显示语言="英文", 日期顺序="月日年")
    assert "内部截止 2027-03-24" in out["headline"] and "待确认" not in out["headline"]
    assert "GBP 1,234,567.800" in str(out)
    assert out["rows"][1][1] == "2027-03-04"


def test_date_conflicts():
    out = calc(
        "locale", 交付补班日="2027-03-23", 日期顺序="月日年", 原始单据日期="18/04/2027"
    )
    assert "暂缓排期" in out["headline"] and "内部截止" not in str(out["rows"])
    assert "顺序冲突" in str(out)
    assert "日期无效" in str(calc("locale", 原始单据日期="31/02/2027"))


@pytest.mark.parametrize(
    ("key", "edit"),
    [
        ("ops", {"原始记录数": 501}),
        ("ops", {"租户一致": 1}),
        ("guarded", {"最多核对次数": 0}),
        ("guarded", {"拟引用金额元": True}),
        ("locale", {"单据金额": "1e3"}),
        ("locale", {"单据金额": 1.20}),
        ("locale", {"提前工作日": 31}),
        ("locale", {"截止小时按世界时": 24}),
        ("locale", {"采购休息日": "2027-02-29"}),
        ("locale", {"原始单据日期": "../abc"}),
    ],
)
def test_bad_payload(key, edit):
    with pytest.raises(ValueError):
        calc(key, **edit)
