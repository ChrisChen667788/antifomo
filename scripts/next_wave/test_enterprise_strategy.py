"""Synthetic role journeys. All public test evidence is fictitious."""

from copy import deepcopy

import enterprise_strategy as api
import pytest

NOW = "2030-01-05T10:30:00Z"
DUE = "2030-01-15T00:00:00Z"


def integration(get, post, linked=True, with_response=False):
    """Caller supplies (account)->view and (account, command)->view."""
    owner, peer = ("editor", "admin") if linked else ("admin", "editor")

    def send(who, action, **kw):
        example = next(
            x["cmd"] for x in get(who)["examples"] if x["cmd"]["action"] == action
        )
        return post(who, {**example, **kw})

    first = send(owner, "import_pursuit" if linked else "start")
    if with_response:
        send(owner, "bind_bid")
    for cmd in api.training(first["ctx"]["now"], first["ctx"]["actor"]):
        post(owner, cmd)
    send(
        peer,
        "challenge",
        verdict="通过",
        note="以样本齐套日为前提，不能承诺固定上线日。",
    )
    send(owner, "submit", summary="先核验交接窗口及维护报价，再按双方确认的范围推进。")
    return send(peer, "review", note="已对照纪要和交接承诺，须保留未定范围。")


class Lab:
    def __init__(self):
        self.s = {}
        self.tickets = {
            "admin": "private-admin",
            "editor": "private-editor",
            "peer": "private-peer",
        }
        self.now = NOW
        self.p = {
            "id": "lead1",
            "title": "商机测试",
            "due": DUE,
            "owner": "editor",
            "stamp": "lead-a",
            "expired": False,
        }
        self.bid = {
            "id": "release",
            "title": "测试移交",
            "owner": "admin",
            "stamp": "bid-a",
            "commitments": ["承诺测试一场"],
        }
        self.bid_origin = "lead-a"

    def ctx(self, who="admin"):
        return {
            "project": "test",
            "space": "space",
            "region": "LOCAL",
            "actor": who,
            "admins": ["admin"],
            "editors": list(self.tickets),
            "_tickets": self.tickets,
            "now": self.now,
            "basis": "root",
            "_source": {"title": "新项目"},
            "_pursuit": self.p,
            "_response": self.bid,
            "_bid_origin": self.bid_origin,
        }

    def get(self, who="admin"):
        ctx = self.ctx(who)
        v = api.visible(ctx, self.s)
        view = {
            "ctx": {k: v for k, v in ctx.items() if not k.startswith("_")},
            "state": v,
            "examples": api.examples(ctx, v),
        }
        assert "private-" not in str(view)
        return view

    def post(self, who, cmd):
        value = api.run(self.ctx(who), self.s, cmd)
        assert "private-" not in str(value)
        return {**self.get(who), "result": value}

    def act(self, action, who="admin", **kw):
        return self.post(who, dict(action=action, **kw))

    def deny(self, action, who="admin", **kw):
        before = deepcopy(self.s)
        with pytest.raises(ValueError):
            self.act(action, who, **kw)
        assert self.s == before

    def challenge(self, verdict="通过"):
        return self.act(
            "challenge",
            "editor",
            issue="Q1",
            stamp=self.s["issues"]["Q1"]["reply"]["stamp"],
            verdict=verdict,
            note="不同意无条件交付",
        )

    def submit(self):
        self.challenge()
        self.act("submit", decision="推进", summary="先核实齐套日期")
        return self.s["seal"]

    def approve(self):
        stamp = self.submit()
        self.act("review", "editor", stamp=stamp, verdict="通过", note="确认交付约束")
        return stamp

    def link(self):
        return api.bridge(self.ctx(), self.s)


@pytest.fixture
def demo():
    obj = Lab()
    obj.act("demo")
    return obj


def test_925_start_requires_current_source_and_owner():
    a = Lab()
    a.deny("import_pursuit", stamp=a.p["stamp"])
    a.deny("import_pursuit", "editor", stamp="stale")
    a.deny("start", "editor", title="未授权项目", due=DUE)
    assert integration(a.get, a.post)["state"]["approved"]
    a.p["stamp"] = "amended"
    assert a.link() is None and "商机测试" not in str(a.get()["state"])
    a.act("archive", reason="公告更正后作废")
    assert integration(a.get, a.post, False)["state"]["approved"]


def test_926_response_binding_never_crosses_sources():
    a = Lab()
    a.act("start", title="独立", due=DUE)
    a.deny("bind_bid", stamp="bid-a")
    b = Lab()
    assert integration(b.get, b.post, with_response=True)["state"]["commitments"] == [
        "承诺测试一场"
    ]
    b.bid["commitments"].append("另一承诺")
    assert not b.link() and b.get()["state"]["phase"] == "stale"


def rate(option, criterion, score=4):
    return {
        "option": option,
        "criterion": criterion,
        "score": score,
        "kind": "已核实",
        "ref": "E1",
        "rationale": "依据访谈逐项记录",
    }


def result():
    return {
        "outcome": "输单",
        "winner": "O3",
        "criterion": "C2",
        "cause": "运维费用未提前确认",
        "label": "采购结果记录",
        "body": "本次选中备选集成商。",
        "quote": "选中备选集成商",
    }


def test_927_stay_and_unique_alternatives(demo):
    demo.deny("competitor", name="维持 现状")
    demo.deny("competitor", "editor", name="另一个方案")
    demo.act("competitor", name="自建平台")
    assert [r["name"] for r in demo.get()["state"]["choices"]["rows"]] == [
        "我方方案",
        "维持现状",
        "备选集成商",
        "自建平台",
    ]


def test_928_criteria_exact_partition(demo):
    demo.deny("criterion", name="交付周期", weight=20, threshold=2)
    demo.deny("criterion", name="验收", weight=True, threshold=2)
    demo.act("criterion", name="验收", weight=20, threshold=5)
    assert demo.get()["state"]["choices"]["rows"][0]["low"] is None
    demo.deny("weights", values={"C1": 40, "C2": 60})
    demo.act("weights", values={"C1": 30, "C2": 50, "C3": 20})
    assert demo.get()["state"]["choices"]["complete"]


def test_929_sources_require_contiguous_excerpt(demo):
    proof = {
        "label": "工作会",
        "body": "内部备注。会议确认仅限内部演示。",
        "quote": "确认可以交付",
        "expires": DUE,
    }
    demo.deny("cite", **proof)
    saved = demo.act("cite", **(proof | {"quote": "仅限内部演示"}))
    source = saved["state"]["sources"]["E2"]
    assert source["start"] == proof["body"].index("仅限内部演示")
    assert "内部备注" not in str(demo.s) and "内部备注" not in str(saved)


@pytest.mark.parametrize("mode", ["expired", "withdrawn"])
def test_930_timed_or_revoked_source_stops_score(demo, mode):
    if mode == "expired":
        demo.approve()
        demo.now = demo.s["sources"]["E1"]["expires"]
        assert not demo.link()
        demo.deny("brief")
    else:
        demo.act("withdraw_source", ref="E1", reason="会议记录已更正")
    data = demo.get()["state"]
    assert (
        data["choices"]["rows"][0]["known"] == 0
        and "quote" not in data["sources"]["E1"]
    )
    assert data["blockers"] and "answer" not in data["issues"]["Q1"]["reply"]


def test_931_decision_map_exposes_unknown_stance(demo):
    args = {
        "person": "架构代表",
        "role": "技术",
        "influence": 4,
        "attitude": "反对",
        "ref": "E1",
    }
    demo.deny("stakeholder", **(args | {"ref": "E2"}))
    demo.act("stakeholder", **args)
    assert [x["person"] for x in demo.get()["state"]["routes"]] == ["P1", "P2"]
    demo.act("stakeholder", **(args | {"attitude": "支持"}))
    assert not demo.get()["state"]["routes"][1]["ask"]


def test_932_introduction_path_is_acyclic(demo):
    demo.act(
        "stakeholder",
        person="经理",
        role="采购",
        influence=1,
        attitude="未知",
        ref="E1",
    )
    demo.act("introduce", person="P1", via="P2")
    assert demo.get()["state"]["routes"][0]["path"] == ["P2", "P1"]
    demo.deny("introduce", person="P2", via="P1")
    demo.act("introduce", person="P1", via="")
    assert demo.get()["state"]["routes"][0]["path"] == ["P1"]


def test_933_verified_only_or_explicit_guess(demo):
    cmd = rate("own", "C2")
    for patch in [{"ref": "missing"}, {"kind": "推测"}, {"score": True}, {"score": 6}]:
        demo.deny("rate", **(cmd | patch))
    cost = demo.get()["state"]["choices"]["rows"][0]["items"][1]
    assert cost["value"] is None and cost["estimate"] == 3
    demo.act("rate", **cmd)
    assert demo.get()["state"]["choices"]["rows"][0]["items"][1]["value"] == 4


def test_934_mandatory_gate_and_interval_stable_after_key_sort(demo):
    import json

    demo.s = json.loads(json.dumps(demo.s, sort_keys=True))
    out = demo.get()["state"]["choices"]
    own = out["rows"][0]
    assert own["option"] == "own" and (own["low"], own["high"]) == (48, 88)
    assert out["leader"] is None
    demo.act("rate", **rate("own", "C2", 5))
    assert demo.get()["state"]["choices"]["leader"] == "own"
    demo.act("rate", **rate("own", "C1", 1))
    assert demo.get()["state"]["choices"]["rows"][0]["failed"] == ["C1"]
    demo.challenge()
    demo.deny("submit", decision="推进", summary="越过门槛")
    demo.act("submit", decision="退出", summary="强制项未通过")


def test_935_counterfactual_weights_cannot_write_through(demo):
    old = deepcopy(demo.s)
    demo.deny("scenario", values={"C1": 99, "C2": 4})
    result = demo.act("scenario", "editor", values={"C1": 25, "C2": 75})["result"]
    assert (
        result["scenario"]["rows"][0]["low"] == 20
        and result["baseline"]["rows"][0]["low"] == 48
        and old == demo.s
    )


def test_936_pressure_compares_only_eligible_competitors(demo):
    p = demo.act("pressure")["result"]["pressure"]
    assert p == {
        "rival": "O3",
        "margin": -28,
        "risks": [{"criterion": "C2", "loss": 40}],
        "own_blocked": False,
    }
    demo.act("rate", **rate("O3", "C1", 1))
    assert demo.act("pressure")["result"]["pressure"]["rival"] is None


def test_937_gaps_mandatory_first_even_when_weight_lower(demo):
    demo.act("weights", values={"C1": 10, "C2": 90})
    gaps = demo.act("gap_plan")["result"]["gaps"]
    assert gaps[0]["mandatory"] and gaps[0]["criterion"] == "C1"
    assert not gaps[1]["mandatory"] and gaps[1]["weight"] == 90


def test_938_objection_grounded_in_buyer_and_criterion(demo):
    demo.deny("object", person="na", criterion="C2", question="如何核实？")
    demo.act("object", person="P1", criterion="C2", question="维护成本？")
    demo.challenge()
    demo.deny("submit", decision="暂缓", summary="仍缺反问")


def test_939_reply_requires_proof_and_scope_limit(demo):
    args = {
        "issue": "Q1",
        "answer": "可以先演示。",
        "ref": "E1",
        "limit": "仅限测试数据。",
    }
    for patch in [{"ref": "unknown"}, {"limit": " "}, {"answer": None}]:
        demo.deny("reply", **(args | patch))
    previous = demo.s["issues"]["Q1"]["reply"]["stamp"]
    demo.act("reply", **args)
    assert demo.s["issues"]["Q1"]["reply"]["stamp"] != previous


def test_940_peer_challenge_must_match_current_reply(demo):
    old = demo.s["issues"]["Q1"]["reply"]["stamp"]
    args = {"issue": "Q1", "stamp": old, "verdict": "通过", "note": "确认范围"}
    demo.deny("challenge", **args)
    demo.challenge("退回")
    assert not demo.get()["state"]["issues"]["Q1"]["passed"]
    demo.act("reply", issue="Q1", answer="修订", ref="E1", limit="不超出演练")
    demo.deny("challenge", "editor", **args)
    demo.challenge()
    assert demo.get()["state"]["issues"]["Q1"]["passed"]


def test_941_coaching_identifies_unsupported_promises(demo):
    plan = demo.act("coach", "editor")["result"]["coach"]
    assert any("技术" in line for line in plan["questions"])
    assert any("维护成本" in line for line in plan["avoid"])
    assert "不承诺具体上线日" in plan["avoid"][0]
    assert not plan["committed"]


def test_942_named_followup_deadline_and_authority(demo):
    fields = {
        "ref": "E1",
        "criterion": "C2",
        "owner": "editor",
        "title": "核查费用",
        "due": DUE,
    }
    for patch in [
        {"due": NOW},
        {"owner": "outside"},
        {"criterion": "Z"},
        {"owner": None},
        {"ref": "missing"},
    ]:
        demo.deny("assign", **(fields | patch))
    demo.act("assign", **fields)
    demo.tickets["editor"] = "renewed"
    assert not demo.get()["state"]["tasks"][-1]["valid"]
    demo.act("replace_task", task="T2", ref="E1", owner="peer", reason="交接", due=DUE)
    assert demo.get()["state"]["tasks"][-1]["owner"] == "peer"


def test_943_overdue_result_is_attributable_once(demo):
    demo.act(
        "assign",
        ref="E1",
        criterion="C2",
        owner="editor",
        title="维护报价",
        due="2030-01-06T00:00:00Z",
    )
    demo.now = "2030-01-07T00:00:00Z"
    assert demo.get()["state"]["tasks"][-1]["late"]
    fields = {"task": "T2", "ref": "E1", "result": "已确认"}
    demo.deny("complete", **fields)
    demo.act("complete", "editor", **fields)
    demo.deny("complete", "editor", **fields)
    row = demo.get()["state"]["tasks"][-1]
    assert row["done"] and row["late"]


def test_944_submission_seals_input(demo):
    demo.deny("submit", decision="推进", summary="未挑战")
    stamp = demo.submit()
    assert stamp and demo.link() is None
    demo.deny("rate", **rate("stay", "C1"))
    demo.deny("review", "editor", stamp="old", verdict="通过", note="旧版本")


def test_945_review_return_and_resubmit(demo):
    stamp = demo.submit()
    args = {"stamp": stamp, "verdict": "通过", "note": "确认"}
    demo.deny("review", **args)
    demo.act("review", "editor", **(args | {"verdict": "退回"}))
    assert demo.get()["state"]["prior"][0]["reason"] == "确认"
    demo.act("submit", decision="推进", summary="再审")
    assert stamp != demo.s["seal"]
    demo.deny("review", "editor", **args)
    demo.act("review", "editor", **(args | {"stamp": demo.s["seal"]}))
    assert demo.link()


def test_946_brief_contains_only_approved_current_strategy(demo):
    demo.deny("brief")
    stamp = demo.approve()
    brief = demo.act("brief", "editor")["result"]["brief"]
    assert (
        brief["strategy"]["stamp"] == stamp
        and brief["internal_only"]
        and not brief["submitted"]
    )
    demo.tickets["editor"] = "renewed"
    assert not demo.link()
    demo.deny("brief")


def test_947_reopen_preserves_prior_stamp_and_stops_export(demo):
    stamp = demo.approve()
    demo.deny("reopen", "peer", stamp=stamp, reason="非负责人")
    demo.act("reopen", stamp=stamp, reason="客户变更")
    assert demo.get()["state"]["prior"][-1]["stamp"] == stamp
    assert not demo.link()
    demo.deny("brief")


def test_948_result_checks_winner_and_new_proof(demo):
    demo.approve()
    demo.deny("result", "editor", **result())
    for patch in [{"outcome": "赢单"}, {"winner": "unknown"}, {"quote": "未核对"}]:
        demo.deny("result", **(result() | patch))
    demo.act("result", **result())
    assert demo.get()["state"]["phase"] == "outcome"
    demo.deny("result", **result())


@pytest.mark.parametrize(
    ("winner", "fit"), [("own", "吻合"), ("O3", "偏差"), ("", "无明确判断")]
)
def test_949_retrospective_keeps_original_forecast(demo, winner, fit):
    demo.act("rate", **rate("own", "C2", 5))
    demo.approve()
    outcome = {"own": "赢单", "O3": "输单", "": "取消"}[winner]
    demo.act(
        "result",
        **(
            result()
            | {
                "winner": winner,
                "outcome": outcome,
                "body": outcome + "确认。",
                "quote": outcome,
            }
        ),
    )
    args = {
        "stamp": demo.s["result"]["stamp"],
        "instruction": "核实报价",
        "lesson": "缺乏书面成本依据",
    }
    demo.deny("retrospect", **args)
    demo.deny("retrospect", "peer", **(args | {"stamp": "other"}))
    out = demo.act("retrospect", "editor", **args)["state"]
    assert out["lesson"]["fit"] == fit and out["phase"] == "closed"
    assert out["intent"]["forecast"] == "own"
