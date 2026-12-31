"""Synthetic matched-pair trials, also reused by the authenticated team suite."""

from copy import deepcopy

import enterprise_pilot as pilot
import pytest

NOW = "2030-01-01T00:00:00Z"
DUE = "2030-01-15T00:00:00Z"
CHARTER = {
    "objective": "缩短客服查找有效条款的耗时",
    "inside": "脱敏测试题集，逐条核对条款和版本",
    "outside": "生产并发和到账核对",
}
DATA = {
    "kind": "合成",
    "dataset": "授权制度 01",
    "reference": "授权单 XYZ 第 3 行",
    "purpose": "内部检索验证",
}
ENV = {
    "baseline": "人工索引 A",
    "candidate": "混合检索 B",
    "hardware": "隔离环境 · 单机 8 GB",
    "load": "单路串行，冷启动后各运行一次",
}
GROUP = {"label": "制度检索", "ids": "P01,P02,P03", "minimum": 60, "critical": "关键"}
LIMITS = {"minimum": 60, "gain": 0, "p95": 2500, "budget": 40}
PASS = "P01,通过,900,4,通过,1200,10\nP02,失败,1600,3,通过,1250,9\nP03,通过,950,4,通过,1140,9"
FAIL = PASS.replace("通过,1200,10", "失败,1200,10")
REQUEST = {
    "candidate": "混合检索 C",
    "cause": "失效版本排在首位",
    "fix": "按生效期重排并保留原始匹配记录",
}
CONCLUSION = {
    "verdict": "移交",
    "limits": "仅适用于已测版本与范围",
    "followup": "交付在预生产环境核实负载",
}
EVIDENCE = "脱敏报告第 1 版附表 3"


def integration(send, get):
    """Run the production command set through callers bound to this module."""

    def act(action, who="editor", **fields):
        entry = next(
            e["cmd"] for e in get(who)["examples"] if e["cmd"]["action"] == action
        )
        return send(who, {**entry, **fields})

    first = act("import_mutual", reviewer=get("admin")["ctx"]["actor"], **CHARTER)
    act("dataset", **DATA)
    act("environment", **ENV)
    act("group", **GROUP)
    act("limits", **LIMITS)
    act("submit")
    act("review", "admin", note="确认独立对照、同一题集和边界")
    act("batch", evidence=EVIDENCE, lines=PASS)
    act("conclude", **CONCLUSION)
    result = act("review", "admin", note="逐项回查通过，仅可启动下一步验证")
    assert first["state"]["linked"] and result["state"]["phase"] == "approved"
    return result


class Desk:
    def __init__(self):
        self.s = {}
        self.tickets = {
            "editor": "secret-editor",
            "admin": "secret-admin",
            "third": "secret-third",
        }
        self.context = {
            "space": "isolated",
            "project": "case",
            "region": "LOCAL",
            "basis": "basis-A",
            "_source": {"title": "计划 A"},
            "_mutual": {"title": "客户计划", "stamp": "seal-1"},
            "_tickets": self.tickets,
            "editors": list(self.tickets),
            "admins": ["admin"],
            "now": NOW,
        }

    def ctx(self, who="editor"):
        return {**self.context, "actor": who}

    def get(self, who="editor"):
        ctx = self.ctx(who)
        state = pilot.visible(ctx, self.s)
        data = {
            "ctx": {k: v for k, v in ctx.items() if not k.startswith("_")},
            "state": state,
            "examples": pilot.examples(ctx, state),
        }
        assert "secret-" not in str(data)
        return data

    def send(self, who, cmd):
        result = pilot.run(self.ctx(who), self.s, cmd)
        assert "secret-" not in str(result)
        return {**self.get(who), "result": result}

    def do(self, action, who="editor", **kwargs):
        return self.send(who, {"action": action, **kwargs})

    def deny(self, action, who="editor", **kwargs):
        before = deepcopy(self.s)
        with pytest.raises(ValueError):
            self.do(action, who, **kwargs)
        assert before == self.s

    def start(self):
        return self.do(
            "start", title="内部验证", expires=DUE, reviewer="admin", **CHARTER
        )

    def plan(self, group=None, limits=None):
        self.start()
        self.do("dataset", until=DUE, **DATA)
        self.do("environment", **ENV)
        self.do("group", **(group or GROUP))
        self.do("limits", **(limits or LIMITS))

    def review(self, verdict="通过"):
        return self.do(
            "review",
            "admin",
            verdict=verdict,
            note="人工核对意见",
            stamp=self.s["proposal"]["stamp"],
        )

    def ready(self, **kwargs):
        self.plan(**kwargs)
        self.do("submit")
        self.review()

    def batch(self, lines=PASS, evidence=EVIDENCE):
        return self.do(
            "batch", lines=lines, evidence=evidence, stamp=self.s["batch_stamp"]
        )["state"]["rounds"][-1]


@pytest.fixture
def d():
    return Desk()


def test_1125_plan_stamp_and_server_title(d):
    add = {"expires": DUE, "reviewer": "admin", **CHARTER}
    d.deny("import_mutual", stamp="stale", **add)
    d.deny("import_mutual", stamp="seal-1", title="冒名计划", **add)
    d.context["_mutual"].update(metric="单件查找", target=3, baseline=5, unit="分钟/件")
    s = d.do("import_mutual", stamp="seal-1", **add)["state"]
    assert s["title"] == "客户计划" and s["linked"] and s["goal"]["target"] == 3


def test_1126_standalone_scope_and_deadline(d):
    d.context["_mutual"] = None
    for field, value in (
        ("objective", "  "),
        ("outside", CHARTER["inside"]),
        ("expires", NOW),
        ("expires", "2030-01-01"),
    ):
        d.deny(
            "start",
            **{
                **CHARTER,
                "title": "单独",
                "reviewer": "admin",
                "expires": DUE,
                field: value,
            },
        )
    d.start()
    assert not d.get()["state"]["linked"]
    d.deny("start", title="覆盖", expires=DUE, reviewer="admin", **CHARTER)


def test_1127_distinct_authorized_people(d):
    for who in ("editor", "missing", None, 0):
        d.deny("start", title="单独", expires=DUE, reviewer=who, **CHARTER)
    d.start()
    d.deny("dataset", "admin", until=DUE, **DATA)
    assert d.get("third")["examples"] == []


def test_1128_usage_window_and_proof(d):
    d.start()
    for field, value in (
        ("until", "2030-01-14T22:00:00Z"),
        ("reference", ""),
        ("kind", "生产"),
    ):
        d.deny("dataset", **{**DATA, "until": DUE, field: value})
    s = d.do("dataset", **{**DATA, "kind": "脱敏"}, until="2030-01-15T08:00:00+08:00")[
        "state"
    ]
    assert s["dataset"]["until"] == s["expires"]


def test_1129_comparable_environment(d):
    d.start()
    d.deny("environment", **{**ENV, "baseline": "混合检索 ｂ "})
    d.deny("environment", **{**ENV, "hardware": "\u200b"})
    assert d.do("environment", **ENV)["state"]["environment"] == ENV


def test_1130_disjoint_strata_and_remove(d):
    d.plan()
    for ids in ("P01,P04", "A,a", "p01", "a;z", " ".join(f"T{n}" for n in range(298))):
        d.deny("group", **{**GROUP, "label": "例外项", "ids": ids})
    d.do("group", **{**GROUP, "label": "例外项", "ids": "P04，P05 P06"})
    d.do("remove_group", label=GROUP["label"])
    assert d.s["groups"][0]["ids"] == ["P04", "P05", "P06"]


def test_1131_critical_regressions_cannot_be_offset_by_other_gains(d):
    d.ready()
    summary = d.batch(FAIL)
    assert summary["gain_pp"] == 0
    assert summary["blockers"] == ["制度检索出现关键退步"]
    other = Desk()
    other.ready(group={**GROUP, "critical": "常规", "minimum": 80})
    assert other.batch(FAIL)["blockers"] == ["制度检索未达分组门槛"]


def test_1132_limits_strict_budget_and_percentage(d):
    d.start()
    for k, v in (("gain", True), ("minimum", 101), ("p95", 0), ("budget", -1)):
        d.deny("limits", **{**LIMITS, k: v})
    d.do("limits", **{**LIMITS, "budget": 0})
    assert d.s["limits"]["budget"] == 0


def test_1133_submission_requires_data_and_samples(d):
    d.start()
    assert d.get()["state"]["missing"] == [
        "数据使用依据",
        "对照环境",
        "整批门槛",
        "至少 3 个样本",
    ]
    d.deny("submit")
    d.do("limits", **LIMITS)
    d.do("dataset", until=DUE, **DATA)
    d.do("environment", **ENV)
    d.do("group", **{**GROUP, "ids": "A,B"})
    d.deny("submit")
    d.do("group", **{**GROUP, "label": "预留", "ids": "C"})
    assert d.do("submit")["state"]["missing"] == []


def test_1134_frozen_protocol_and_replay(d):
    d.plan()
    d.do("submit")
    d.deny("group", **{**GROUP, "ids": "P04", "label": "新分组"})
    d.deny("limits", **{**LIMITS, "budget": 1000})
    d.deny("review", "admin", verdict="通过", stamp="expired", note="审批")
    d.s["limits"]["budget"] += 1
    d.deny(
        "review", "admin", verdict="通过", stamp=d.s["proposal"]["stamp"], note="审批"
    )


def test_1135_assessor_returns_and_amended_protocol(d):
    d.plan()
    d.do("submit")
    prior = d.s["proposal"]["stamp"]
    for who in ("editor", "third"):
        d.deny("review", who, stamp=prior, note="越权", verdict="通过")
    d.review("退回")
    d.do("limits", **{**LIMITS, "budget": 90})
    d.do("submit")
    d.deny("review", "admin", stamp=prior, note="旧版", verdict="通过")
    assert d.review()["state"]["phase"] == "measure"


def test_1136_atomic_pair_import_and_tab_separation(d):
    d.ready()
    for bad in ("1.5", "0", "-1", "∞"):
        d.deny(
            "batch",
            stamp=d.s["batch_stamp"],
            evidence=EVIDENCE,
            lines=PASS.replace("1140", bad),
        )
    result = d.batch(PASS.replace(",", "\t"))
    assert result["baseline"]["passed"] == 2 and result["trial"]["passed"] == 3


def test_1137_batch_completeness_and_attestation(d):
    d.ready()
    for lines in (
        PASS.replace("P02", "P01"),
        PASS.replace("P02", "P04"),
        PASS.splitlines()[0],
        PASS + ",备注",
        PASS.replace("失败", "跳过"),
    ):
        d.deny("batch", stamp=d.s["batch_stamp"], evidence=EVIDENCE, lines=lines)
    d.deny("batch", stamp=d.s["batch_stamp"], evidence="", lines=PASS)
    d.deny("batch", stamp="unapproved", evidence=EVIDENCE, lines=PASS)


def test_1138_invalid_and_timeout_in_denominator(d):
    d.ready()
    r = d.batch(
        PASS.replace("通过,1200", "超时,1200").replace("通过,1250", "无效,1250")
    )
    assert r["trial"]["outcomes"] == {"通过": 1, "失败": 0, "超时": 1, "无效": 1}
    assert r["trial"]["percent"] == 33.33
    assert "整体成功率不足" in r["blockers"]


@pytest.mark.parametrize(("gain", "blocked"), [(33, False), (34, True)])
def test_1139_paired_gain_without_rounding(gain, blocked, d):
    d.ready(limits={**LIMITS, "gain": gain})
    r = d.batch()
    assert r["gains"] == 1 and r["regressions"] == 0
    assert ("对比基线提升不足" in r["blockers"]) == blocked


def test_1140_nearest_rank_tail_includes_failures(d):
    ids = [f"S{i}" for i in range(1, 21)]
    d.ready(group={**GROUP, "ids": ",".join(ids)}, limits={**LIMITS, "p95": 18})
    r = d.batch(
        "\n".join(
            f"{key},通过,1,1,{'超时' if n == 19 else '通过'},{n},2"
            for n, key in enumerate(ids, 1)
        )
    )
    assert r["trial"]["p95"] == 19 and r["baseline"]["p95"] == 1
    assert "尾部时延超标" in r["blockers"]


def test_1141_cost_per_pass_budget_and_zero_denominator(d):
    d.ready(limits={**LIMITS, "budget": 27})
    r = d.batch(PASS.replace(",通过,", ",失败,"))
    assert r["trial"]["cost"] == 28 and r["remaining"] == -1
    assert r["trial"]["per_pass"] is None and "整批费用超限" in r["blockers"]


def test_1142_forensic_triage_and_group_breakdown(d):
    d.ready()
    r = d.batch(FAIL.replace("1250", "2510"))
    assert r["issues"][0]["case"] == "P01" and r["issues"][0]["regression"]
    assert r["issues"][1]["case"] == "P02" and not r["issues"][1]["regression"]
    assert r["evidence"] == EVIDENCE and r["groups"][0]["losses"] == 1


def test_1143_independent_retest_request(d):
    d.ready()
    d.batch(FAIL)
    d.deny("retest", **{**REQUEST, "candidate": ENV["baseline"]})
    d.deny("retest", **{**REQUEST, "cause": ""})
    d.do("retest", **REQUEST)
    d.deny("batch", stamp=d.s["proposal"]["stamp"], lines=PASS, evidence="未通过")
    d.review("退回")
    assert d.s["phase"] == "results"
    d.do("retest", **REQUEST)
    d.review()
    assert d.s["phase"] == "measure"


def test_1144_preserve_baseline_reject_cherry_picking(d):
    d.ready()
    first = d.batch(FAIL)
    d.do("retest", **REQUEST)
    d.review()
    for evidence, lines in (
        (EVIDENCE, PASS),
        ("第二轮", PASS.replace("900", "1")),
        ("第二轮", PASS.splitlines()[0]),
    ):
        d.deny("batch", stamp=d.s["batch_stamp"], evidence=evidence, lines=lines)
    r = d.batch(PASS, "第二轮")
    assert r["candidate"] == REQUEST["candidate"] and not r["blockers"]
    assert d.get()["state"]["rounds"][0] == first


def test_1145_block_transfer_allow_no_go(d):
    d.ready()
    d.batch(FAIL)
    d.deny("conclude", **CONCLUSION)
    d.do("conclude", **{**CONCLUSION, "verdict": "停止"})
    d.review()
    assert d.s["phase"] == "stopped" and not pilot.bridge(d.ctx(), d.s)
    d.deny("brief")


def test_1146_verdict_and_resubmission(d):
    d.ready()
    d.batch()
    d.deny("conclude", **{**CONCLUSION, "limits": ""})
    d.do("conclude", **CONCLUSION)
    stamp = d.s["proposal"]["stamp"]
    d.deny("review", stamp=stamp, note="自批", verdict="通过")
    d.review("退回")
    d.do("conclude", **CONCLUSION)
    d.deny("review", "admin", stamp=stamp, note="错版", verdict="通过")
    assert d.review()["state"]["phase"] == "approved"


def test_1147_handoff_minimizes_raw_records(d):
    integration(d.send, d.get)
    d.context["readonly"] = True
    before = deepcopy(d.s)
    brief = d.do("brief", "admin")["result"]["brief"]
    assert d.s == before
    assert brief["handoff"] == pilot.bridge(d.ctx(), d.s)
    assert DATA["reference"] not in str(brief) and EVIDENCE not in str(brief)
    assert "P01" not in str(brief) and brief["excludes"] == CHARTER["outside"]
    d.deny("withdraw", reason="只读")


@pytest.mark.parametrize(
    "change", ["owner", "peer", "deadline", "source", "basis", "content", "revoked"]
)
def test_1148_invalidate_stale_authority_and_data(d, change):
    integration(d.send, d.get)
    if change == "owner":
        d.tickets["editor"] = "renewed"
    if change == "peer":
        d.tickets["admin"] = "renewed"
    if change == "deadline":
        d.context["now"] = DUE
    if change == "source":
        d.context["_mutual"]["stamp"] = "new"
    if change == "revoked":
        d.context["_mutual"] = None
    if change == "basis":
        d.context["basis"] = "new"
    if change == "content":
        d.s["inside"] = "擅改"
    assert pilot.bridge(d.ctx(), d.s) is None
    d.deny("brief")
    assert d.get()["state"] == {"phase": "stale", "is_owner": True}


def test_1149_archive_and_restart_keep_fingerprints_distinct(d):
    integration(d.send, d.get)
    first = pilot.bridge(d.ctx(), d.s)
    d.deny("withdraw", "third", reason="无权撤销")
    d.do("withdraw", reason="环境变更")
    assert pilot.bridge(d.ctx(), d.s) is None
    archive = d.get()["state"]["archive"]
    assert archive[0]["rounds"] == 1 and archive[0]["reason"] == "环境变更"
    integration(d.send, d.get)
    assert pilot.bridge(d.ctx(), d.s)["stamp"] != first["stamp"]
    d.context["region"] = "elsewhere"
    with pytest.raises(ValueError):
        d.get()


def test_reviewers_only_can_see_trial_evidence(d):
    d.ready()
    d.batch()
    d.do("conclude", **CONCLUSION)
    third = d.get("third")
    assert not third["examples"] and "last_pairs" not in third["state"]
    d.deny("brief", "third")
    d.review()
    served = d.do("brief", "third")
    assert (
        served["state"]["restricted"]
        and served["result"]["brief"]["handoff"]["limits"] == CONCLUSION["limits"]
    )
    assert EVIDENCE not in str(served) and DATA["reference"] not in str(served)


def test_expiration_cannot_outlast_partner_objective(d):
    d.context["_mutual"]["due"] = "2030-01-03T00:00:00Z"
    d.deny("import_mutual", stamp="seal-1", expires=DUE, reviewer="admin", **CHARTER)
    integration(d.send, d.get)
    assert pilot.bridge(d.ctx(), d.s)["expires"] == "2030-01-03T00:00:00+00:00"


def test_retest_cap_keeps_last_valid_result(d):
    d.ready()
    d.batch()
    for i in range(2, 7):
        d.do("retest", **{**REQUEST, "candidate": f"方案{i}"})
        d.review()
        d.batch(PASS, f"报告{i}")
    d.deny("retest", **REQUEST)
    d.do("conclude", **CONCLUSION)
    d.review()
    assert d.do("brief")["result"]["brief"]["round_count"] == 6


def test_shorter_customer_confirmation_bounds_the_whole_trial(d):
    d.context["_mutual"].update(due=DUE, expires="2030-01-04T00:00:00Z")
    d.deny("import_mutual", stamp="seal-1", expires=DUE, reviewer="admin", **CHARTER)
    integration(d.send, d.get)
    assert pilot.bridge(d.ctx(), d.s)["expires"] == "2030-01-04T00:00:00+00:00"
