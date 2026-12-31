"""Isolated economics, controls, retrieval and correction scenarios."""

from copy import deepcopy

import enterprise_variance as api
import pytest
from enterprise_variance_trial import trial
from test_enterprise_ops import OTHER, OWNER, WORKER, context, later


class Lab:
    def __init__(self, cost=140, actual=190, initial=True):
        self.c = context()
        self.c["_signoff"] = {
            "stamp": "v1",
            "title": "私人信息",
            "currency": "CNY",
            "total": 200,
            "cost": cost,
            "actual": actual,
            "expires": later(self.c, 864000)["now"],
            "items": [{"id": "site", "title": "门店"}, {"id": "app", "title": "授权"}],
        }
        self.c["_controllers"] = {OWNER, WORKER}
        self.s = {}
        if initial:
            self.send("open")

    def send(self, a, who=OWNER, **kw):
        c = dict(self.c, actor=who)
        cmd = next(
            (
                x["cmd"]
                for x in api.examples(c, api.visible(c, self.s))
                if x["cmd"]["action"] == a
            ),
            {"action": a},
        )
        return api.run(c, self.s, {**cmd, **kw})

    def block(self, *args, **kw):
        snapshot = deepcopy(self.s)
        with pytest.raises(ValueError):
            self.send(*args, **kw)
        assert snapshot == self.s

    @property
    def view(self):
        return api.visible(self.c, self.s)

    def allocate(self):
        self.send("allocate", proof="工时表 B")
        return self

    def assign(self):
        self.allocate().send("assign", remedy="复测口径对齐")
        return self

    def submit(self, after=40):
        self.assign().send("measure", before=50, after=after, evidence="验收复测 A")
        return self

    def close(self, share=True, after=40):
        self.submit(after).send("review", WORKER, share=share, reason="复验通过")
        return self


def test_1425_signed_basis_only():
    l = Lab(initial=False)
    l.block("open", source="v2")
    l.block("open", cost=5)
    l.send("open")
    with pytest.raises(ValueError):
        api.visible(dict(l.c, project=OTHER), l.s)
    assert l.view["current"]["source"]["cost"] == 140


def test_1426_margin_rounding():
    r = api.costs({"cost": 2, "total": 3, "actual": 5, "currency": "GBP"})
    assert r["gross"] == -2 and r["gross_bp"] == -6667 and r["planned_bp"] == 3333
    assert r["impact"] == -3 and r["planned"] + r["impact"] == r["gross"]
    for x in (1.0, True, -1, 10**12 + 1):
        with pytest.raises(ValueError):
            api.costs({"cost": x, "total": 1, "actual": 0, "currency": "USD"})


def test_1427_no_fee():
    r = api.costs({"cost": 90, "total": 0, "actual": 100, "currency": "CNY"})
    assert r["free"] and r["loss"] == 100 and r["gross_bp"] is r["planned_bp"] is None


def test_1428_allocations_and_offsets():
    l = Lab()
    l.block("allocate", item="ghost", proof="A")
    l.send("allocate", amount=80, proof="A")
    l.block("allocate", amount=-30, proof="B")
    l.block("allocate", item="app", amount=-30, proof="A")
    l.send("allocate", item="app", cause="reuse", amount=-30, proof="C")
    assert l.view["gap"] == 0


def test_1429_remove_with_reason():
    l = Lab().allocate()
    prior = l.view["stamp"]
    l.send("remove", index=0, reason="材料归属错误")
    l.block("remove", stamp=prior, index=0, reason="重复请求")
    l.block("remove", stamp=l.view["stamp"], index=0, reason="重复请求")
    assert (
        l.view["current"]["lines"][0]["removal"]["reason"] == "材料归属错误"
        and l.view["gap"] == 50
    )


def test_1430_balance_gate():
    l = Lab(actual=140)
    l.block(
        "assign",
        stamp=l.view["stamp"],
        owner=OWNER,
        metric="返工分钟",
        due=later(l.c, 100)["now"],
        remedy="核对",
    )
    l.assign()
    assert l.view["current"]["lines"][0]["cause"] == "stable"
    l = Lab()
    l.send("allocate", amount=49, proof="旧依据")
    l.block(
        "assign",
        stamp=l.view["stamp"],
        owner=OWNER,
        metric="返工分钟",
        due=later(l.c, 100)["now"],
        remedy="不平",
    )


def test_1431_owner_due():
    l = Lab().allocate()
    l.block("assign", owner=OTHER, remedy="复测")
    l.block("assign", owner=WORKER, remedy="无独立复核人")
    l.block("assign", due=l.c["_signoff"]["expires"], remedy="复测")
    l.send("assign", due=later(l.c, 10)["now"], remedy="复测")
    l.c = later(l.c, 11)
    assert l.view["late"]
    l.send("measure", before=10, after=1, evidence="复测 B")
    assert l.view["current"]["attempts"][0]["late"]


def test_1432_measurement_owner():
    l = Lab().assign()
    l.block(
        "measure", WORKER, stamp=l.view["stamp"], before=10, after=5, evidence="冒领"
    )
    l.block("measure", before=-1, after=0, evidence="负数")
    assert api.bridge((m := Lab().close(after=51)).c, m.s)["lessons"] == {
        "rework": False
    }


def test_1433_return_to_owner():
    l = Lab().submit()
    l.send("review", WORKER, approve=False, reason="缺凭证")
    assert l.view["phase"] == "returned"
    l.block("measure", before=50, after=25, evidence="验收复测 A")
    l.block("measure", before=51, after=20, evidence="第二轮 B")
    l.send("measure", before=50, after=25, evidence="第二轮 B")
    assert l.view["current"]["attempts"][0]["reason"] == "缺凭证"
    assert len(l.view["current"]["attempts"]) == 2


def test_1434_must_be_independent():
    l = Lab().submit()
    l.block("review", stamp=l.view["stamp"], approve=True, share=True, reason="自审")
    l.block("review", WORKER, stamp="old", reason="过时")
    l.block("review", WORKER, approve=False, share=True, reason="驳回")
    l.send("review", WORKER, reason="有效")
    assert l.view["phase"] == "closed"


def test_1435_invalid_sources_and_repeat():
    l = Lab().close()
    for bad in (
        later(l.c, -1),
        later(l.c, 864000),
        dict(l.c, basis="changed"),
        dict(l.c, _tickets={OWNER: "a" * 64}),
    ):
        assert not api.bridge(bad, l.s)
    l.c["_signoff"]["stamp"] = "v2"
    assert l.view["phase"] == "stale"
    l.send("open")
    assert l.view["history"] and not l.view["current"]["lines"]


def test_1436_withdrawn_report():
    l = Lab().close()
    s = l.view["stamp"]
    l.send("withdraw", reason="上游重核")
    l.block("report", stamp=s)
    assert not api.bridge(l.c, l.s)
    l.send("open")
    assert l.view["history"][0]["reason"] == "上游重核"


def test_1437_private_record():
    l = Lab().close()
    l.block("report", stamp="old")
    report = l.send("report")["report"]
    assert (
        "_grant" not in str(report)
        and report["internal"]
        and report["record"]["attempts"][0]["share"]
    )
    l.c["_controllers"] = {WORKER}
    assert l.view["phase"] == "restricted" and "current" not in l.view
    l.block("report", stamp=report["version"])


def test_1438_only_taxonomy():
    for share in (True, False):
        l = Lab().close(share)
        result = api.bridge(l.c, l.s)
        assert result["lessons"] == ({"rework": True} if share else {})
        assert (
            "私人信息" not in str(result) and "stamp" in result and "cost" not in result
        )


def test_1439_multilingual():
    assert api.intent("少算了 extra work 还有 REWORK") == {
        "estimate",
        "scope",
        "rework",
    }
    assert not api.intent("unblocked 可行吗")


def test_1440_exclusions():
    assert api.intent("不要看返工，只看漏算") == {"estimate"}
    assert not api.intent("no rework") and not api.intent("车辆报价")


def test_1441_no_double_weight():
    l = Lab()
    l.send("allocate", proof="站点", amount=20)
    l.send("allocate", proof="授权", amount=30, item="app")
    l.send("assign", remedy="复验")
    l.send("measure", before=5, after=6, evidence="台账")
    l.send("review", WORKER, share=True, reason="确实变差")
    result = api.learn(
        {
            "projects": [api.bridge(l.c, l.s)["lessons"], {"rework": True}],
            "limited": True,
        },
        "返工",
        "交付",
    )
    card = result["cards"][0]
    assert (
        result["limited"]
        and card["projects"] == 2
        and card["unchanged"] == card["improved"] == 1
    )


def test_1442_advice_only():
    l = Lab(initial=False)
    l.c["_lessons"] = {"projects": [{"scope": True}], "limited": False}
    assert "客户" in l.send("learn", role="销售", question="多做")["cards"][0]["action"]
    assert not l.send("learn", role="售前", question="涉及折扣")["cards"] and not l.s


def test_1443_baseline_comparison():
    r = trial()
    assert r["n"] >= 30 and r["local"]["exact"] > r["literal"]["exact"]
    assert not r["local"]["wrong_labels"] and r["local"]["exact"] >= 30


def test_new_signer_cannot_inherit_former_costs_even_in_history():
    lab = Lab().close()
    c = lab.c
    c["actor"] = OTHER
    c["_controllers"] = {WORKER, OTHER}
    c["editors"].append(OTHER)
    c["_tickets"][OTHER] = "d" * 64
    c["_signoff"] = None
    assert lab.view["phase"] == "stale"
    assert not lab.view["current"] and "gross" not in lab.view
    c["_signoff"] = {
        "stamp": "new",
        "title": "本轮变更",
        "items": [{"id": "next", "title": "新条目"}],
        "expires": later(c, 9000)["now"],
        "total": 500,
        "actual": 450,
        "cost": 470,
        "currency": "CNY",
    }
    lab.send("open", OTHER)
    assert lab.view["history"][0]["title"] == "先前轮次"
    assert not any(
        v in str(lab.view) for v in ("私人信息", "工时表 B", "验收复测 A", "复验通过")
    )


def test_distinct_measured_cause_and_normalized_evidence():
    l = Lab()
    l.send("allocate", proof="工时表１Ａ", amount=20)
    l.block("allocate", proof="工时表 1a", cause="dependency", amount=30)
    l.send("allocate", proof="项目日报2", cause="dependency", amount=30)
    l.block("assign", subject="scope", remedy="未测原因")
    l.send("assign", subject="dependency", metric="等待分钟", remedy="前置催交")
    l.send("measure", before=20, after=10, evidence="证明１ A")
    l.send("review", WORKER, approve=False, reason="缺依据")
    l.block("measure", before=20, after=10, evidence="证明1a")
    l.send("measure", before=20, after=10, evidence="补证B")
    l.send("review", WORKER, share=True, reason="补正")
    assert api.bridge(l.c, l.s)["lessons"] == {"dependency": True}
    assert {
        x["cmd"]["action"] for x in api.examples(dict(l.c, readonly=True), l.view)
    } == api.READS


def test_specific_coaching_for_each_cause_and_audience():
    for key, (name, *_) in api.CAUSES.items():
        pool = {"projects": [{key: False}], "limited": False}
        cards = [api.learn(pool, name, role)["cards"][0] for role in api.ROLES]
        assert len({v["action"].split(" · ")[1] for v in cards}) == 4
        assert all(card["unchanged"] == 1 and card["check"] for card in cards)
    assert (
        api.learn({"projects": [], "limited": False}, "销量", "销售")["matched"] == []
    )
    assert api.learn({"projects": [], "limited": False}, "返工", "售前")["matched"] == [
        "重复返工"
    ]


def test_separate_probe_and_diagnostic_sets():
    r = trial()
    assert [r[k]["n"] for k in ("challenge", "holdout", "probe")] == [36, 64, 60]
    for group in (r, r["challenge"], r["holdout"], r["probe"]):
        assert group["literal"]["exact"] < group["local"]["exact"]
        assert group["n"] == group["local"]["exact"] + len(group["local"]["errors"])
