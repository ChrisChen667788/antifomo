"""Frozen router diagnostics. No downloads or independent evaluation inputs."""

import json
from copy import deepcopy
from hashlib import sha256

import enterprise_finder as finder
import enterprise_finder_bge as bge
import enterprise_finder_language as language
import enterprise_finder_trial as trial
import pytest

PROBE = "紫杉书签"
SIMILAR = "客户说顺便送点功能，没谈增加费用"


def scores(**values):
    return dict.fromkeys(language.SEEDS, 0.0) | values


@pytest.fixture
def ctx():
    return {
        "space": "sample",
        "region": "LAB",
        "project": "demo",
        "editors": ["a", "b"],
        "actor": "a",
        "_tickets": {"a": "grant-a", "b": "grant-b"},
        "now": "2030-01-02T00:00:00Z",
        "_lessons": {
            "limited": False,
            "projects": [
                {"scope": True},
                {"scope": False},
                {"scope": True},
                {"rework": False},
            ],
        },
    }


def spec(*keys, role="销售", outcome="全部结果"):
    return {"role": role, "selected": list(keys), "outcome": outcome}


def save(c, s, *keys, role="销售"):
    result = finder.run(c, s, {"action": "save", **spec(*keys, role=role)})
    assert result == {"status": "saved"}
    return finder.visible(c, s)["filters"][-1]["key"]


def test_1500_clean_before_model():
    calls = []
    for raw in (
        "",
        "x" * 161,
        "看一下某人@example.org",
        "ＡＢＣ＠ｅｘａｍｐｌｅ．ｃｏｍ",
        "前\n后",
        "\u200b变更",
    ):
        with pytest.raises(ValueError):
            language.classify(raw, model=calls.append)
    assert not calls
    assert "rework" in language.classify("返工" * 80)["routes"]


def test_1501_nfkc_boundaries():
    assert language.classify("ＲｅＷＯＲＫ")["routes"] == {"rework": "phrase"}
    assert language.classify("unreworked")["routes"] == {}
    assert language.fold("  THIRD-Party   A ") == "third party a"


def test_1502_scope_change(ctx):
    hit = finder.search(ctx, "客户想再加三张报表不收钱", "销售")
    assert hit["routes"] == {"scope": "pattern"} and hit["cards"][0]["cause"] == "scope"


def test_1503_rework(ctx):
    hit = finder.search(ctx, "复测后修复缺陷", "交付")
    assert hit["routes"] == {"rework": "phrase"}
    assert hit["cards"][0]["unchanged"] == 1 and "修复" in hit["cards"][0]["action"]


def test_1504_dependency_without_evidence(ctx):
    hit = finder.search(ctx, "供应商的接口没就绪", "售前")
    assert hit["missing"] == ["dependency"] and hit["status"] == "no_evidence"
    assert not hit["cards"]


def test_1505_estimation():
    assert set(language.classify("编排需要多少人天")["routes"]) == {"estimate"}
    assert set(language.classify("We underestimated effort")["routes"]) == {"estimate"}


def test_1506_reuse_not_workload():
    assert set(language.classify("现成组件省下工时")["routes"]) == {"reuse"}


def test_1507_even_budget():
    assert language.classify("结算分毫不差")["routes"] == {"stable": "pattern"}
    assert set(language.classify("no budget variance")["routes"]) == {"stable"}


def test_1508_negative_blocks_fallback():
    calls = []
    x = language.classify("排除返工，只看供应商", model=calls.append)
    assert x["excluded"] == ["rework"] and set(x["routes"]) == {"dependency"}
    assert language.classify("不要返工", model=calls.append)["fallback_blocked"]
    assert not calls


def test_1509_multi_intent():
    assert set(language.classify("工时低估，还有返工")["routes"]) == {
        "estimate",
        "rework",
    }


def test_1510_off_topic(ctx):
    calls = []
    x = finder.search({**ctx, "_finder_model": calls.append}, "发票模板", "销售")
    assert x["status"] == "unknown" and x["fallback_blocked"] and not x["cards"]
    assert not calls


def test_1511_vocabulary_withdrawal(ctx):
    state = {}
    query = {"action": "query", "question": PROBE, **spec()}
    ctx["_vocabulary"] = {"entries": [{"term": PROBE, "cause": "scope"}]}
    assert finder.run(ctx, state, query)["routes"] == {"scope": "project"}
    ctx["_vocabulary"] = None
    assert finder.run(ctx, state, query)["status"] == "unknown"
    assert not state


def test_1512_sparse_support():
    assert language.sparse(SIMILAR)["scope"] == pytest.approx(1.0)
    assert language.classify(SIMILAR)["routes"] == {"scope": "similar"}
    assert all(v == 0 for v in language.sparse("zzzzzz").values())


def test_1513_bge_centroids_and_gate():
    score = bge.centroids([[1, 0], [0, 1]], ["scope", "reuse"])
    assert score([1, 0])["scope"] == pytest.approx(1)
    with pytest.raises(ValueError):
        score([0.4, 0.4])
    with pytest.raises(ValueError):
        bge.centroids([[2, 0], [0, 1]], ["scope", "reuse"])
    assert language.classify(PROBE, model=lambda _: scores(scope=0.16))["routes"] == {
        "scope": "semantic"
    }
    assert (
        language.classify(PROBE, model=lambda _: scores(scope=0.159))["model"]
        == "abstained"
    )


def test_1514_timeout_and_invalid_embedding():
    def timeout(_):
        raise TimeoutError

    for model in (
        timeout,
        lambda _: None,
        lambda _: scores(other=float("nan")),
        lambda _: {"scope": 1},
    ):
        x = language.classify(PROBE, model=model)
        assert x["model"] == "unavailable" and not x["routes"]
    assert language.classify(SIMILAR, model=timeout)["routes"] == {"scope": "similar"}


def test_1515_disagreement_or_margin():
    x = language.classify(SIMILAR, model=lambda _: scores(reuse=0.9))
    assert x["model"] == "disagreement" and not x["routes"]
    for y in [scores(scope=0.3, reuse=0.29), scores(other=0.8)]:
        x = language.classify(PROBE, model=lambda _, v=y: v)
        assert x["model"] == "abstained" and not x["routes"]


def test_1516_explicit_choice(ctx):
    calls = []
    ctx["_finder_model"] = calls.append
    hit = finder.search(ctx, "", **spec("scope"))
    assert hit["routes"] == {"scope": "selected"} and hit["model"] == "not_needed"
    for query, keys in [
        ("返工", ["scope"]),
        ("", ["scope", "scope"]),
        ("", ["invalid"]),
    ]:
        with pytest.raises(ValueError):
            finder.search(ctx, query, "售前", keys)
    assert not calls


def test_1517_four_roles(ctx):
    cards = [
        finder.search(ctx, "返工", role)["cards"][0]
        for role in ("销售", "售前", "交付", "服务")
    ]
    assert len({c["action"] for c in cards}) == 4
    assert len({c["check"] for c in cards}) == 1
    with pytest.raises(ValueError):
        finder.search(ctx, "返工", "访客")


def test_1518_subset_and_limits(ctx):
    ctx["_lessons"]["limited"] = True
    x = finder.search(ctx, "", **spec("scope", "rework", outcome="有改善"))
    assert x["limited"] and x["missing"] == ["rework"]
    card = x["cards"][0]
    assert (card["projects"], card["improved"], card["unchanged"], card["subset"]) == (
        3,
        2,
        1,
        2,
    )
    assert (
        finder.search(ctx, "", **spec("rework", outcome="有改善"))["status"]
        == "filtered"
    )
    ctx["_lessons"]["projects"] = [{"scope": True, "rework": False}]
    with pytest.raises(ValueError):
        finder.search(ctx, "范围蔓延", "销售")


def test_1519_save_filters_without_original(ctx):
    state = {}
    q = "项目蓝杉一期的免费增项"
    finder.run(ctx, state, {"action": "query", "question": q, **spec()})
    assert not state
    key = save(ctx, state, "scope")
    v = finder.visible(ctx, state)
    assert v["filters"] == [{"key": key, **spec("scope")}]
    assert "蓝杉" not in str(state) and "grant-a" not in str(v)
    assert finder.bridge(ctx, state) is None
    with pytest.raises(ValueError):
        finder.run(ctx, state, {"action": "save", "question": q, **spec("scope")})


def test_1520_permissions(ctx):
    s = {}
    key = save(ctx, s, "scope")
    previous = deepcopy(s)
    for change in (
        {"actor": "b"},
        {"_tickets": {"a": "rotated"}},
        {"now": "2029-01-01T00:00:00Z"},
    ):
        assert not finder.visible(ctx | change, s)["filters"]
    for change in (
        {"actor": "b"},
        {"actor": "external"},
        {"space": "other"},
        {"region": "GB"},
        {"project": "alt"},
    ):
        for a in ("remove", "replay"):
            with pytest.raises(ValueError):
                finder.run(ctx | change, s, {"action": a, "key": key})
    assert s == previous


def test_1521_replay_latest(ctx):
    s = {}
    cmd = {"action": "replay", "key": save(ctx, s, "scope")}
    before = deepcopy(s)
    assert finder.run(ctx, s, cmd)["cards"][0]["projects"] == 3
    ctx["_lessons"]["projects"] = []
    assert finder.run(ctx, s, cmd)["status"] == "no_evidence"
    assert s == before


def test_1522_removal_readonly_and_quota(ctx):
    s = {}
    key = save(ctx, s, "scope", "reuse")
    with pytest.raises(ValueError):
        save(ctx, s, "reuse", "scope")
    cmd = {"action": "remove", "key": key}
    with pytest.raises(ValueError):
        finder.run(ctx | {"readonly": True}, s, cmd)
    assert finder.run(ctx | {"readonly": True}, s, cmd | {"action": "replay"})["cards"]
    assert finder.run(ctx, s, cmd)["status"] == "removed"
    for role in ("销售", "售前", "交付", "服务"):
        for name in ("scope", "reuse"):
            save(ctx, s, name, role=role)
    with pytest.raises(ValueError):
        save(ctx, s, "stable")
    assert len(finder.visible(ctx, s)["filters"]) == 8


def test_1523_legacy_baselines():
    cases = trial.data(trial.HERE / "enterprise_variance_questions.json")
    literal = trial.measure(cases, "literal")
    v14 = trial.measure(cases, "v14")
    local = trial.measure(cases)
    assert len(cases) == 36
    assert (literal["exact"], v14["exact"], local["exact"]) == (6, 36, 36)
    assert local["false_referrals"] == 0 and local["multi_exact"] == 6


def test_1524_independent_sample_integrity(tmp_path):
    one, two = tmp_path / "one.json", tmp_path / "two.json"
    cases = {
        "复测和返工样本甲": "rework",
        "发票样本乙": "",
        "供应商样本丙": "dependency scope",
    }
    one.write_text(json.dumps(cases))
    item = trial.evaluate([one])[one.name]
    assert item["sha256"] == sha256(one.read_bytes()).hexdigest()
    assert (item["count"], item["unrelated"], item["multi"]) == (3, 1, 1)
    local = item["local"]
    assert (local["exact"], local["missed_labels"], local["micro_f1"]) == (2, 1, 0.8)
    for content in (
        one.read_text(),
        '{"same":"","same":""}',
        json.dumps({next(iter(language.SEEDS["scope"])): "scope"}),
    ):
        two.write_text(content)
        with pytest.raises(ValueError):
            trial.evaluate([one, two])
