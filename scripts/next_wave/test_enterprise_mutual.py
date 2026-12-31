"""Customer-facing plan data is entirely synthetic in these tests."""

from copy import deepcopy
from datetime import timedelta

import enterprise_mutual as api
import pytest
from forecast_io import instant

NOW = "2030-01-04T03:00:00Z"  # Friday, Shanghai
DUE = "2030-01-18T09:00:00Z"


def integration(send, get, linked=False):
    """Drive an isolated editor/admin pair through the public request shapes."""
    owner, peer = ("editor", "admin") if linked else ("admin", "editor")

    def act(who, action, **values):
        e = next(x["cmd"] for x in get(who)["examples"] if x["cmd"]["action"] == action)
        return send(who, {**e, **values})

    initial = act(owner, "import_pursuit" if linked else "start")
    for cmd in api.training(initial["ctx"]["now"], initial["ctx"]["actor"]):
        send(owner, cmd)
    yes = act(
        owner,
        "confirm",
        reference="合成会议纪要 01",
        excerpt="共同复核每件 12 分钟的验证目标。",
    )
    assert yes["state"]["phase"] == "confirmed" and not yes["state"]["handoff"]
    act(owner, "submit")
    final = act(peer, "review", verdict="通过", note="已核对会议纪要、工作日历和样本")
    assert (
        final["state"]["handoff"] == final["result"]["handoff"]
        and final["state"]["handoff"]["target"] == 12
    )
    return final


class Lab:
    def __init__(self):
        self.s = {}
        self.now = NOW
        self.basis = "opportunity-v1"
        self.tickets = {k: "secret-" + k for k in ("admin", "editor", "assistant")}
        self.p = {
            "id": "P1",
            "stamp": "lead1",
            "owner": "editor",
            "title": "已核商机",
            "due": DUE,
            "expired": False,
        }

    def ctx(self, actor="admin"):
        return {
            "actor": actor,
            "space": "S",
            "project": "A",
            "region": "LOCAL",
            "now": self.now,
            "basis": self.basis,
            "admins": ["admin"],
            "editors": list(self.tickets),
            "_tickets": self.tickets,
            "_source": {"title": "巡检试点"},
            "_pursuit": self.p,
        }

    def get(self, who="admin"):
        ctx = self.ctx(who)
        state = api.visible(ctx, self.s)
        view = {
            "state": state,
            "ctx": {"actor": who, "now": self.now},
            "examples": api.examples(ctx, state),
        }
        assert "secret-" not in str(view) and "_grant" not in str(view)
        return view

    def send(self, who, cmd):
        value = api.run(self.ctx(who), self.s, cmd)
        assert "secret-" not in str(value)
        return {**self.get(who), "result": value}

    def do(self, action, who="admin", **values):
        return self.send(who, {"action": action, **values})["state"]

    def reject(self, action, who="admin", **values):
        before = deepcopy(self.s)
        with pytest.raises(ValueError, match="invalid_mutual_operation"):
            self.do(action, who, **values)
        assert self.s == before

    def step(self, k, owner="admin", duration=1, **values):
        return self.do(
            "step",
            step=k,
            title=values.get("title", k),
            owner=owner,
            duration=duration,
            role="决策人",
            output="结论纪要",
        )

    def confirm(self, reference="纪要 1", **kw):
        return self.do(
            "confirm",
            stamp=self.get()["state"]["stamp"],
            reference=reference,
            excerpt="确认按当前排期试验",
            expires=kw.get("expires", self.s["due"]),
        )

    def submit(self):
        return self.do("submit", stamp=self.confirm()["stamp"])

    def approved(self, linked=False):
        return integration(self.send, self.get, linked)["state"]


@pytest.fixture
def draft():
    lab = Lab()
    lab.do("demo")
    return lab


def test_1100_owner_starts_standalone():
    lab = Lab()
    lab.reject("start", "editor", title="项目", due=DUE)
    lab.reject("start", title="项目", due=NOW)
    s = lab.do("start", title="项目", due=DUE)
    assert not s["linked"] and s["owner"] == "admin" and s["phase"] == "draft"
    lab.reject("demo")


def test_1101_only_current_qualified_owner_can_import():
    lab = Lab()
    lab.reject("import_pursuit", stamp="lead1")
    lab.reject("import_pursuit", "editor", stamp="prior")
    s = lab.approved(linked=True)
    assert s["linked"] and s["due"] == DUE and s["owner"] == "editor"
    lab.p["stamp"] = "changed"
    assert not api.bridge(lab.ctx(), lab.s)
    assert lab.get()["state"]["phase"] == "stale"


def test_1102_goal_in_existing_units(draft):
    goal = draft.s["goal"].copy()
    draft.reject("outcome", **{**goal, "monthly": True})
    draft.reject("outcome", **{**goal, "metric": "换口径"})
    s = draft.do("outcome", **{**goal, "target": 25})
    assert not s["value"]["improves"] and "目标耗时须低于样本均值" in s["issues"]


def test_1103_weighted_baseline_and_overlap_guard(draft):
    row = {
        "from_date": "2029-12-07",
        "to_date": "2029-12-08",
        "minutes": 40,
        "samples": 10,
        "reference": "样本二",
    }
    s = draft.do("baseline", **row)
    assert s["value"]["baseline"] == 20 and s["value"]["samples"] == 50
    draft.reject("baseline", **{**row, "reference": "重叠"})
    draft.reject(
        "baseline", **{**row, "from_date": "2029-12-01", "to_date": "2029-12-03"}
    )
    k = next(k for k, v in s["samples"].items() if v["reference"] == "样本二")
    assert (
        draft.do("discard_sample", sample=k, reason="客户撤回")["value"]["baseline"]
        == 24
    )


def test_1104_estimate_uses_observed_minutes_without_rounding(draft):
    assert draft.get()["state"]["value"]["annual_hours"] == 576
    s = draft.do(
        "baseline",
        from_date="2029-01-01",
        to_date="2029-01-01",
        minutes=29,
        samples=1,
        reference="补样",
    )
    assert s["value"]["annual_hours"] == round((989 / 41 - 12) * 240 * 12 / 60, 2)


def test_1105_buyer_functions_not_placeholder_names(draft):
    draft.reject("buyer", title="区 域运营总监", role="技术负责人")
    draft.reject("buyer", title="个人身份", role="访客")
    s = draft.do("buyer", role="技术负责人", title="应用负责人")
    assert s["buyers"]["技术负责人"] == "应用负责人"


def test_1106_holidays_and_timezones(draft):
    # Thursday night in New York, Friday in Shanghai.
    s = draft.do(
        "calendar",
        zone="America/New_York",
        start="2030-01-03",
        due=DUE,
        holidays=["2030-01-04"],
    )
    assert s["dates"]["finish"] == "2030-01-07"
    draft.reject(
        "calendar", zone="Asia/Shanghai", start="2030-01-03", due=DUE, holidays=[]
    )
    draft.reject(
        "calendar", zone="UTC", start="2030-01-04", due=DUE, holidays=["2030-01-20"]
    )


def test_1107_assignable_milestone_has_both_sides(draft):
    s = draft.step("M3", "editor", 2)
    assert (
        s["steps"]["M3"]["owner"] == "editor" and s["steps"]["M3"]["role"] == "决策人"
    )
    for k in (None, "external"):
        with pytest.raises(ValueError):
            draft.step("M3", k)
    draft.reject(
        "step",
        step="M4",
        title="缺客户岗位",
        owner="admin",
        role="采购负责人",
        output="摘要",
        duration=1,
    )


def test_1108_reject_indirect_cycle_and_dangling_edges(draft):
    draft.step("M3", "editor")
    draft.do("dependencies", step="M3", needs=["M2"])
    draft.reject("dependencies", step="M1", needs=["M3"])
    draft.reject("dependencies", step="M1", needs=["not-found"])
    draft.reject("drop", step="M1", reason="仍有依赖")
    assert "M3" not in draft.do("drop", step="M3", reason="移除末项")["steps"]


def test_1109_parallel_predecessors_use_latest_finish(draft):
    draft.step("M3", "editor", 3)
    s = draft.do("dependencies", step="M2", needs=["M1", "M3"])
    assert (
        s["dates"]["span"] == 4 and s["dates"]["slots"]["M2"]["start"] == "2030-01-09"
    )
    assert s["dates"]["critical"] == ["M3", "M2"]


def test_1110_reverse_deadlines_and_slack(draft):
    draft.step("M3", "editor", 1)
    s = draft.do(
        "calendar",
        zone="Asia/Shanghai",
        start="2030-01-04",
        due="2030-01-08T09:00:00Z",
        holidays=[],
    )
    dates = s["dates"]
    assert dates["capacity"] == 3 and dates["margin"] == 1
    assert dates["slots"]["M1"]["latest_start"] == "2030-01-07"
    assert dates["slots"]["M3"]["slack"] == 2


def test_1111_person_conflicts_stop_confirmation(draft):
    s = draft.step("M3")
    assert s["dates"]["conflicts"][0]["steps"] == ["M1", "M3"]
    with pytest.raises(ValueError):
        draft.confirm()
    assert not draft.step("M3", "editor")["dates"]["conflicts"]


def test_1112_what_if_has_no_side_effects(draft):
    before = deepcopy(draft.s)
    d = draft.send("editor", {"action": "scenario", "step": "M1", "wait": 3})["result"][
        "scenario"
    ]
    assert d["change"] == 3 and d["affected"] == ["M1", "M2"] and draft.s == before


def test_1113_rescheduling_propagates_to_successors(draft):
    s = draft.do("delay", step="M1", wait=40, reason="客户封网")
    assert (
        s["dates"]["margin"] < 0
        and s["dates"]["slots"]["M2"]["latest_start"] is not None
    )
    assert s["dates"]["slots"]["M1"]["slack"] == s["dates"]["margin"]
    assert s["steps"]["M1"]["reschedule"]["reason"] == "客户封网"
    with pytest.raises(ValueError):
        draft.confirm()


def test_1114_block_and_resolution_record(draft):
    draft.do("block", step="M2", reason="负责人未到")
    with pytest.raises(ValueError):
        draft.confirm()
    item = draft.do("resolve", step="M2", note="替补到位")["steps"]["M2"]
    assert not item["block"] and item["resolution"]["block"]["reason"] == "负责人未到"


def test_1115_limited_client_acknowledgement(draft):
    draft.reject("confirm", stamp="old", excerpt="待核", reference="纪要", expires=DUE)
    s = draft.confirm(expires=DUE)
    assert s["confirmation"]["reference"] == "纪要 1" and s["phase"] == "confirmed"
    draft.now = DUE
    assert draft.get()["state"]["phase"] == "invalid"
    draft.reject("submit", stamp=s["stamp"])


def test_1116_revision_invalidates_ack_and_remembers_why(draft):
    s = draft.confirm()
    new = draft.do("delay", step="M2", wait=2, reason="客户盘点")
    assert not new.get("confirmation") and new["stamp"] != s["stamp"]
    assert new["reviews"][-1]["reason"] == "客户盘点"
    with pytest.raises(ValueError):
        draft.confirm()


def test_1117_freeze_prevents_silent_changes(draft):
    draft.reject("submit", stamp=draft.get()["state"]["stamp"])
    s = draft.submit()
    assert s["phase"] == "review"
    draft.reject("buyer", role="决策人", title="新负责人")
    draft.reject("delay", step="M1", wait=3, reason="突发延期")


def test_1118_dual_review_checks_stamp(draft):
    seal = draft.submit()["seal"]
    draft.reject("review", stamp=seal, verdict="通过", note="自己审批")
    draft.reject("review", "editor", stamp="old", verdict="通过", note="失效")
    s = draft.do("review", "editor", stamp=seal, verdict="通过", note="核对通过")
    assert s["phase"] == "approved" and s["handoff"]["owner"] == "admin"


def test_1119_return_requires_fresh_confirmation(draft):
    seal = draft.submit()["seal"]
    s = draft.do("review", "editor", stamp=seal, verdict="退回", note="请更新客户口径")
    assert s["phase"] == "draft" and s["last_note"] == "请更新客户口径"
    assert s["reviews"][0]["confirmation"] and not s.get("approval")
    with pytest.raises(ValueError):
        draft.confirm()
    draft.confirm("纪要 2")


def test_1120_minimal_pilot_handoff_only_after_live_review():
    lab = Lab()
    s = lab.approved()
    before = deepcopy(lab.s)
    doc = lab.send("editor", {"action": "handoff", "stamp": s["handoff"]["stamp"]})[
        "result"
    ]["handoff"]
    assert doc["baseline"] == 24 and doc["target"] == 12 and "reference" not in doc
    assert "纪要" not in str(doc) and doc["unit"] == "分钟/件" and lab.s == before
    lab.reject("handoff", stamp="other")


def test_1121_owner_only_completion_in_dependency_order():
    lab = Lab()
    s = lab.approved()
    proof = {"reference": "M1 结果", "note": "客户样本已核"}
    lab.reject("complete", "editor", step="M1", **proof)
    lab.reject("complete", step="M2", **proof)
    lab.do("complete", step="M1", **proof)
    lab.reject("complete", step="M2", **proof)
    state = lab.do("complete", step="M2", reference="M2 结果", note="客户确认")
    assert len(state["done"]) == 2 and s["handoff"] == state["handoff"]


def test_1122_revoke_removes_projection_and_old_proofs():
    lab = Lab()
    hand = lab.approved()["handoff"]
    lab.reject("withdraw", "assistant", reason="冒用")
    lab.do("complete", step="M1", reference="R1", note="已核")
    s = lab.do("withdraw", reason="客户调整目标")
    assert not s["handoff"] and not s["done"] and "M1" in s["reviews"][-1]["done"]
    lab.reject("handoff", stamp=hand["stamp"])


def test_1123_role_change_and_expiry_fail_closed():
    lab = Lab()
    hand = lab.approved()["handoff"]
    lab.tickets["editor"] = "new-grant"
    assert lab.get()["state"]["phase"] == "invalid" and not api.bridge(lab.ctx(), lab.s)
    lab.tickets["editor"] = "secret-editor"
    lab.now = (instant(hand["due"]) + timedelta(seconds=1)).isoformat()
    assert not api.bridge(lab.ctx(), lab.s)
    lab.basis = "changed"
    assert lab.get()["state"]["phase"] == "stale"
    lab.reject("withdraw", reason="失效")


def test_1124_archive_preserves_summary_and_starts_new_round():
    lab = Lab()
    old = lab.approved()
    lab.reject("archive", "editor", reason="越权")
    lab.basis = "new"
    lab.do("archive", reason="重建依据")
    new = lab.do("demo")
    assert new["round"] == 2 and new["history"][0]["title"] == old["title"]
    assert old["stamp"] != new["stamp"] and not new["handoff"]
    with pytest.raises(ValueError):
        lab.confirm("合成会议纪要 01")


def test_unknown_input_and_read_only(draft):
    draft.reject("submit", stamp="forged", clear=True)
    with pytest.raises(ValueError):
        api.run(
            {**draft.ctx(), "readonly": True},
            draft.s,
            {"action": "archive", "reason": "只读"},
        )
    with pytest.raises(ValueError):
        api.visible({**draft.ctx(), "project": "B"}, draft.s)
    draft.reject(
        "step",
        step="__proto__",
        title="非法",
        owner="admin",
        role="决策人",
        duration=2,
        output="样本",
    )


def test_clock_rollback_cannot_reactivate_or_edit_future_authority(draft):
    seal = draft.submit()["seal"]
    draft.now = "2030-01-04T04:00:00Z"
    draft.do("review", "editor", stamp=seal, verdict="通过", note="按时核准")
    draft.now = "2030-01-04T03:30:00Z"
    assert draft.get()["state"]["phase"] == "stale"
    assert api.bridge(draft.ctx(), draft.s) is None
    draft.reject("archive", reason="跨越时钟重建")
    draft.now = "2030-01-04T04:30:00Z"
    assert draft.get()["state"]["phase"] == "approved"
    assert {
        item["cmd"]["action"]
        for item in api.examples(
            {**draft.ctx(), "readonly": True}, draft.get()["state"]
        )
    } == {"handoff", "scenario"}


def test_handoff_distinguishes_decision_date_from_confirmation_expiry():
    lab = Lab()
    expiry = "2030-01-05T00:00:00Z"

    def send(who, cmd):
        return lab.send(
            who, dict(cmd, expires=expiry) if cmd["action"] == "confirm" else cmd
        )

    hand = integration(send, lab.get, True)["state"]["handoff"]
    assert instant(hand["expires"]) == instant(expiry) < instant(hand["due"])
    lab.now = expiry
    assert not api.bridge(lab.ctx(), lab.s)
