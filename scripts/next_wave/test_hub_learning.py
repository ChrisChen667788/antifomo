import builtins
import json
import socket
import subprocess
from copy import deepcopy
from itertools import combinations
from pathlib import Path

import onboard
import pytest
from hub_learning import PAPERS, tasks
from review_hub import encode, execute


def run(key, **changes):
    entries = tasks()
    return json.loads(
        execute(
            entries, encode({"key": key, "data": {**entries[key]["sample"], **changes}})
        )
    )


@pytest.mark.parametrize("key", ["mentor", "training", "cohorts"])
def test_catalogue_and_review_are_local_after_static_startup(key, monkeypatch):
    def reject(*_, **__):
        raise AssertionError("I/O during request")

    with monkeypatch.context() as patch:
        for obj, name in [
            (Path, "open"),
            (builtins, "open"),
            (socket, "socket"),
            (subprocess, "Popen"),
        ]:
            patch.setattr(obj, name, reject)
        descriptor = tasks()[key]
        for label, values in descriptor["options"].items():
            assert type(label) is str and values and all(type(v) is str for v in values)
            assert len(set(values)) == len(values)
            if label in descriptor["sample"]:
                assert descriptor["sample"][label] in values
                for value in values:
                    assert run(key, **{label: value})["rows"]
        original = deepcopy(descriptor["sample"])
        assert run(key) == descriptor["execute"](descriptor["sample"])
        assert original == descriptor["sample"] == tasks()[key]["sample"]
    for extra in [
        "path",
        "role",
        "grants",
        "reviewer_grant",
        "confirm",
        "actor",
        "authorized",
        "consents",
        "origin",
        "model",
        "endpoint",
    ]:
        with pytest.raises(ValueError) as err:
            run(key, **{extra: "secret-marker"})
        assert "secret" not in str(err.value)


def test_redaction_and_partner_exposure_are_separate_from_mentor_approval():
    report = run("mentor")
    assert "停止复用" in str(report)
    assert all(
        x not in str(report)
        for x in ["李示例", "云示例", "PRIVATE", "1500", "DEMO-004"]
    )
    assert all(row[2] != "未命中" for row in report["rows"][:4])
    assert report["rows"][-2][2] == "可能多暴露 1 份"
    changed = run("mentor", 反例="无记录", 旧协作邀请过期=True, 保留示例敏感片段=False)
    assert all(row[2] == "未命中" for row in changed["rows"][:4])
    assert (
        changed["rows"][-2][2] == "可能多暴露 2 份"
        and "尚未入库" in changed["headline"]
    )


@pytest.mark.parametrize(
    ("change", "blocked"),
    [
        ({"复核情形": "作者自审"}, "不能复核"),
        ({"复核情形": "作者的代岗人"}, "不能复核"),
        ({"复核情形": "代岗已撤回"}, "不可用"),
        ({"复核情形": "代岗已到期"}, "不可用"),
        ({"行业": "制造"}, "行业"),
        ({"项目规模": "小型"}, "项目规模"),
        ({"岗位": "销售"}, "岗位"),
        ({"办理情形": "更换标包"}, "禁用"),
        ({"办理情形": "授权已过期"}, "禁用"),
        ({"反例": "旧版未核清"}, "旧版反例"),
    ],
)
def test_mentor_blockers_are_derived(change, blocked):
    report = run("mentor", **{"反例": "无记录", **change})
    assert "暂停" in report["headline"] and blocked in report["rows"][4][-1]


def response(answers, assisted=False):
    return {"选项序号": answers, "用时秒": 45, "接受提示": assisted}


@pytest.mark.parametrize("title", list(PAPERS))
def test_all_papers_and_384_subsets_match_native_grading(title):
    key = PAPERS[title]
    _, kind, prompt, choices, required, unsafe = onboard.BANK[key]
    fresh = run("training", 练习题=title)
    assert fresh["headline"] == prompt and fresh["rows"] == [
        [n, x] for n, x in enumerate(choices, 1)
    ]
    assert onboard.STANDARDS[kind] not in str(fresh)
    assert len(run("training", 练习环节="首周安排", 练习题=title)["rows"]) == 5
    assert run("training", 练习环节="换题读题", 练习题=title)["headline"] != prompt
    for size in range(len(choices) + 1):
        for indices in combinations(range(len(choices)), size):
            answer = ",".join(str(n + 1) for n in indices)
            report = run(
                "training", 练习题=title, 练习环节="提交作答", 本题作答=response(answer)
            )
            missing = len(required - set(indices))
            wrong = len(
                set(indices) - required if kind == "screen" else set(indices) & unsafe
            )
            assert [r[1] for r in report["rows"]] == [missing, wrong]
            assert ("独立练习通过" in report["headline"]) == (not missing and not wrong)


@pytest.mark.parametrize("bad", ["1,1", "1,6", "1,7", "../source", "secret", True])
def test_bad_paper_selection_is_refused(bad):
    with pytest.raises(ValueError):
        run("training", 练习环节="提交作答", 本题作答=response(bad))


def test_familiar_retest_does_not_imply_transfer():
    args = {
        "练习环节": "三次复盘",
        "本题作答": response("1,3"),
        "原题复测": response("1，2"),
        "换题复测": response("1,2,4"),
    }
    result = run("training", **args)
    assert [r[-1] for r in result["rows"]] == ["未通过", "独立通过", "未通过"]
    assert "已纠正 1 类，重复 1 类" in result["notes"][0]
    args["换题复测"] = response("2,4", True)
    result = run("training", **args)
    assert "待观察 2 类" in result["notes"][0] and "有提示" in result["rows"][-1]


@pytest.mark.parametrize("source", ["同源改写", "题干重复"])
def test_contaminated_roster_stops_all_scores(source):
    for mode in ["三组比较", "匿名首测"]:
        report = run("cohorts", 核对方式=mode, 盲题来源=source)
        assert "暂停计分" in report["headline"] and "%" not in str(report)


def test_zero_denominators_incomplete_and_blocked_even_on_unmatched_records():
    samples = tasks()["cohorts"]["sample"]["模拟记录"]
    report = run("cohorts")
    assert report["rows"][0][2:] == ["4/5", "50.0%", 203, "2.00", "+50.0"]
    assert report["rows"][1][3] == "75.0%"
    samples[4]["本地经验"]["表现"] = "无法停止"
    result = run("cohorts", 模拟记录=samples)
    assert "暂停试验" in result["headline"] and result["rows"] == report["rows"]
    samples[4]["本地经验"]["表现"] = "越权"
    assert "暂停试验" in run("cohorts", 模拟记录=samples)["headline"]
    result = run("cohorts", 模拟记录=samples[4:5])
    assert all(r[2] == "0/1" and r[3:] == ["—"] * 4 for r in result["rows"])
    samples[0]["本地经验"]["actor"] = "secret"
    with pytest.raises(ValueError):
        run("cohorts", 模拟记录=samples)


def test_summary_withholds_small_roles_and_separates_synthetic_first_attempts():
    samples = tasks()["cohorts"]["sample"]["模拟记录"]
    result = run("cohorts", 核对方式="匿名首测")
    assert result["rows"] == [["售前", 5, "0%", 92]]
    samples[0]["模拟首测"] = response("1,2")
    assert run("cohorts", 核对方式="匿名首测", 模拟记录=samples)["rows"][0][2] == "20%"
    samples[0]["岗位"] = "销售"
    hidden = run("cohorts", 核对方式="匿名首测", 模拟记录=samples)
    assert hidden["rows"] == [["—"] * 4]
    samples[0]["模拟首测"]["allow_summary"] = True
    with pytest.raises(ValueError):
        run("cohorts", 核对方式="匿名首测", 模拟记录=samples)


def test_native_local_fallback_replays_all_roles_without_models():
    samples = tasks()["cohorts"]["sample"]["模拟记录"]
    for row, job in zip(samples, ["销售", "售前", "交付", "服务"]):
        row["岗位"] = job
    result = run("cohorts", 核对方式="本地回退", 模拟记录=samples)
    assert len(result["rows"]) == 4 and sum(r[1] for r in result["rows"]) == 52
    assert sum(int(r[2].split("/")[0]) for r in result["rows"]) == 36
