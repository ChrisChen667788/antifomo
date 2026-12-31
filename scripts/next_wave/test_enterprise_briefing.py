"""Synthetic onboarding exercises. Only use inputs exposed on the current page."""

from copy import deepcopy

import enterprise_briefing as api
import pytest

NOW = "2031-01-01T08:00:00Z"
GAP = "2031-01-02T08:00:00Z"
DEADLINE = "2031-01-08T08:00:00Z"
EXPIRES = "2031-01-14T08:00:00Z"
CITE = {
    "locator": "验收单 A 第 2 行",
    "passage": "隔离对照段落。仅首批站点通过。内部复核附注。",
    "quote": "仅首批站点通过",
}
ANSWER = {
    "impact": "首批完成，其余站点待验证",
    "limit": "不能宣布全单验收",
    "next_step": "核对未验条目清单",
}
QA = {
    "reply": "确认首批范围，先安排余下站点复验",
    "boundary": "须保留未通过项，不能保证其他站点效果",
}
CLAIM = {"commit": "联系实施同事核对第二批结果", "due": GAP}
MISSING = {"kind": "缺材料", "question": "缺少原始编号，能提供脱敏定位吗？", "due": GAP}
SOURCE = {
    "scope": ("仅新增一个入口", "按确认范围实施", "不得追加未核准模块", "核对范围表"),
    "estimate": (
        "费用限于首批服务",
        "不包含新增站点",
        "不得给出新折扣",
        "核对签认版本",
    ),
    "signoff": ("仅首批站点通过", "其余站点待验", "不得宣布全量验收", "核对下一批样本"),
    "variance": (
        "已计入返工工时",
        "额外适配占用人工",
        "内部实耗不外发",
        "整理返修原因",
    ),
}


def integration(send, get):
    """Use the editor as trainee and the assigning administrator as reviewer."""

    def act(action, who="editor", item=None, **fields):
        cmd = next(
            e["cmd"]
            for e in get(who)["examples"]
            if e["cmd"]["action"] == action
            and (item is None or e["cmd"].get("item") == item)
        )
        return send(who, {**cmd, **fields})

    start = act("start", "admin", recipient=get("editor")["ctx"]["actor"], role="交付")
    rows = start["state"]["rows"]
    for i, r in enumerate(rows, 1):
        key = r["id"]
        phrase, impact, limit, step = SOURCE[r["module"]]
        act(
            "cite",
            item=key,
            locator=f"合成记录 {i} 第 2 行",
            passage=f"隔离材料 {i}。{phrase}。仅供练习。",
            quote=phrase,
        )
        act("interpret", item=key, impact=impact, limit=limit, next_step=step)
        act("submit", item=key)
        act("verify", "admin", item=key, verdict="通过", note="已对照本条来源及限制")
    act("rehearse", excerpt=SOURCE[rows[0]["module"]][0], **QA)
    act("coach", "admin", verdict="通过", note="已说明当前交付范围与待验事项")
    final = act("receive", commit=CLAIM["commit"])
    assert final["state"]["phase"] == "accepted"
    return final


class Lab:
    def __init__(self, count=1):
        modules = ["signoff", "scope", "estimate", "variance"]
        self.s = {}
        self.trace = {
            "stamp": "case-a",
            "expires": EXPIRES,
            "items": [
                {
                    "id": modules[i % 4] + "." + str(i),
                    "module": modules[i % 4],
                    "title": "受控记录 " + str(i + 1),
                }
                for i in range(count)
            ],
        }
        self.context = {
            "project": "sample",
            "space": "lab",
            "region": "LOCAL",
            "basis": "v1",
            "now": NOW,
            "_trace": self.trace,
            "editors": ["admin", "editor", "other"],
            "admins": ["admin"],
            "_tickets": {k: "sensitive-" + k for k in ("admin", "editor", "other")},
        }

    def ctx(self, who="editor"):
        return {**self.context, "actor": who}

    def get(self, who="editor"):
        c = self.ctx(who)
        state = api.visible(c, self.s)
        out = {
            "ctx": {k: v for k, v in c.items() if not k.startswith("_")},
            "state": state,
            "examples": api.examples(c, state),
        }
        assert "sensitive-" not in str(out)
        return out

    def send(self, who, cmd):
        before = deepcopy(self.s)
        try:
            result = api.run(self.ctx(who), self.s, cmd)
        except ValueError:
            assert before == self.s
            raise
        assert "sensitive-" not in str(result)
        if cmd["action"] in api.READS:
            assert self.s == before
        return {**self.get(who), "result": result}

    def act(self, action, who="editor", idx=0, **kw):
        cmd = {"action": action}
        if action == "start":
            cmd.update(
                recipient="editor",
                role="交付",
                stamp=self.trace["stamp"],
                expires=DEADLINE,
            )
        elif action != "withdraw":
            cmd["stamp"] = self.s["_seal"]
        if "item" in api.FIELDS[action].split():
            cmd["item"] = self.s["rows"][idx]["id"]
        if action == "rehearse":
            cmd.update(anchor=self.s["rows"][0]["id"], excerpt=CITE["quote"])
        return self.send(who, {**cmd, **kw})

    def reject(self, *args, **kw):
        with pytest.raises(ValueError, match="invalid_briefing_operation"):
            self.act(*args, **kw)

    def start(self, role="交付"):
        self.act("start", "admin", role=role)
        return self

    def row(self, i=0):
        return self.get()["state"]["rows"][i]

    def submitted(self, idx=0):
        self.act("cite", idx=idx, **CITE)
        self.act("interpret", idx=idx, **ANSWER)
        self.act("submit", idx=idx)
        return self

    def confirm(self, idx=0):
        self.act("verify", "admin", idx=idx, verdict="通过", note="已核对岗位判断")
        return self

    def checked(self):
        self.start()
        for i in range(len(self.s["rows"])):
            self.submitted(i).confirm(i)
        return self

    def practice(self):
        self.checked().act("rehearse", **QA)
        return self

    def ready(self):
        self.practice().act("coach", "admin", verdict="通过", note="已核实")
        return self

    def accepted(self):
        self.ready().act("receive", **CLAIM)
        return self


def test_1625_assign_from_current_projection():
    t = Lab()
    t.reject("start")
    t.reject("start", "admin", recipient="admin")
    t.reject("start", "admin", stamp="changed")
    t.reject("start", "admin", items=[])
    t.reject("start", "admin", expires="2031-02-01T08:00:00Z")
    t.start()
    assert t.get()["state"]["mentor"] == "admin"
    assert t.get()["state"]["recipient"] == "editor"
    t.reject("start", "admin")


def test_1626_distinct_questions_and_priority():
    expected = {
        "销售": "estimate",
        "售前": "scope",
        "交付": "signoff",
        "服务": "signoff",
    }
    questions = set()
    for role, first in expected.items():
        t = Lab(4).start(role)
        assert t.row()["module"] == first
        questions.update(r["question"] for r in t.get()["state"]["rows"])
    assert len(questions) == 16
    Lab().reject("start", "admin", role="财务")


def test_1627_quote_is_located_but_other_text_is_not_stored():
    t = Lab().start()
    t.reject("cite", "admin", **CITE)
    t.reject("cite", **dict(CITE, quote="全部通过"))
    t.reject("cite", **dict(CITE, quote="仅"))
    t.act("cite", **CITE)
    assert t.row()["citation"]["quote"] == CITE["quote"]
    assert "内部复核附注" not in str(t.s)
    assert "_passage" not in str(t.get())


def test_1628_three_separate_role_decisions():
    t = Lab().start()
    t.reject("interpret", **ANSWER)
    t.act("cite", **CITE)
    t.reject("interpret", **dict(ANSWER, impact=CITE["quote"]))
    t.reject("interpret", **dict(ANSWER, limit=ANSWER["impact"]))
    t.act("interpret", **ANSWER)
    t.act("interpret", **dict(ANSWER, impact="仅覆盖一批"))
    assert t.row()["analysis"]["impact"] == "仅覆盖一批"


def test_1629_gap_blocks_only_one_item():
    t = Lab(2).start()
    t.reject("gap", **dict(MISSING, due=DEADLINE))
    t.act("gap", **MISSING)
    t.reject("cite", **CITE)
    t.submitted(1).confirm(1)
    assert t.row()["status"] == "gap" and t.row(1)["status"] == "verified"
    assert t.get("admin")["state"]["progress"]["gaps"] == 1


def test_1630_answer_needs_distinct_reviewer_and_locator():
    t = Lab().start()
    t.act("gap", **MISSING)
    t.reject("reply", answer="请查验", locator="验收台账")
    t.reject("reply", "admin", answer="请查验", locator=" ")
    t.act("reply", "admin", answer="见附表 1", locator="交付物 A")
    assert t.row()["status"] == "answered"
    assert t.get()["state"]["progress"]["mine"] == 1
    t.reject("submit")


def test_1631_follow_up_never_auto_verifies():
    t = Lab().start()
    t.act("gap", **MISSING)
    t.act("reply", "admin", answer="附表", locator="A")
    t.reject("ask_again", question=MISSING["question"], due=GAP)
    t.act("ask_again", question="附表没有行号，在哪一行？", due=GAP)
    t.act("reply", "admin", answer="第 2 行", locator="A2")
    t.reject("check", enough=False, note="继续")
    t.act("check", enough=True, note="已定位到第二行")
    assert len(t.row()["gaps"]) == 2
    assert t.row()["status"] == "new" and not t.row()["gaps"][0]["decision"]["enough"]
    t.reject("submit")


def test_1632_live_deadline_clock_and_responsibility():
    t = Lab().start()
    t.act("gap", **MISSING)
    assert t.get("admin")["state"]["progress"]["tasks"][0]["urgency"] == "24 小时内"
    t.context["now"] = GAP
    p = t.act("progress", "admin")["result"]["progress"]
    assert p["late"] == 1 and p["mine"] == 1 and p["tasks"][0]["minutes"] == 0
    t.act("reply", "admin", answer="迟到的回执", locator="B3")
    assert t.get()["state"]["progress"]["tasks"][0]["mine"]
    assert t.row()["status"] == "answered"


def test_1633_submission_freezes_current_claim():
    t = Lab().start()
    t.reject("submit")
    t.submitted()
    assert t.row()["submission"]["reference"]
    t.reject("cite", **CITE)
    t.reject("interpret", **ANSWER)
    t.reject("verify", verdict="通过", note="自批")


def test_1634_revise_at_requested_depth():
    t = Lab().start().submitted()
    old = t.s["_seal"]
    t.act("verify", "admin", verdict="重写判断", note="补下一步责任人")
    assert (
        t.row()["status"] == "read"
        and t.row()["citation"]["locator"] == CITE["locator"]
    )
    t.reject("interpret", **ANSWER)
    t.act("interpret", **dict(ANSWER, next_step="交付负责人确认回归测试"))
    t.act("submit")
    t.reject("verify", "admin", verdict="通过", note="旧意见", stamp=old)
    t.act("verify", "admin", verdict="重查原文", note="重核版本")
    assert "citation" not in t.row()
    t.reject("cite", **CITE)
    t.act("cite", **dict(CITE, locator="确认单 2"))


def test_1635_reconcile_two_and_keep_unaffected():
    t = Lab(3).checked()
    pair = {
        "first": t.row()["id"],
        "second": t.row(1)["id"],
        "question": "两个成本范围不一致",
    }
    t.reject("conflict", **dict(pair, first=pair["second"]))
    t.act("conflict", **pair)
    t.reject("rehearse", **QA)
    t.reject("reconcile", answer="自选", locator="A")
    t.act("reconcile", "admin", answer="采用变更后的范围", locator="附录 B")
    assert [t.row(i)["status"] for i in range(3)] == ["read", "read", "verified"]
    assert t.row()["resolution"]["locator"] == "附录 B"
    t.reject("interpret", **ANSWER)


def test_1636_progress_contains_worklist_not_source_material():
    t = Lab(3).start().submitted(0).confirm(0).submitted(1)
    p = t.act("progress")["result"]["progress"]
    assert (p["verified"], p["pending"], p["submitted"], p["mine"]) == (1, 2, 1, 1)
    assert CITE["quote"] not in str(p) and ANSWER["impact"] not in str(p)
    assert t.act("progress", "admin")["result"]["progress"]["mine"] == 1
    t.reject("progress", "other")


def test_1637_rehearsal_needs_current_anchor_and_exact_quote():
    t = Lab().start()
    t.reject("rehearse", **QA)
    u = Lab(2).checked()
    u.reject("rehearse", **QA, anchor=u.row(1)["id"])
    u.reject("rehearse", **QA, excerpt="全部")
    u.reject("rehearse", "admin", **QA)
    u.act("rehearse", **QA)
    assert u.get()["state"]["phase"] == "review"
    u.reject("gap", **MISSING)


def test_1638_review_return_and_targeted_retry():
    t = Lab(2).practice()
    t.reject("coach", verdict="通过", note="自批")
    t.act("coach", "admin", verdict="重写复盘", note="补充未知风险")
    assert t.get()["state"]["progress"]["verified"] == 2
    t.reject("rehearse", **QA)
    t.act("rehearse", **dict(QA, boundary="等客户确认范围后再决定"))
    t.act("retry", "admin", idx=1, note="原件过期")
    assert t.row()["status"] == "verified" and t.row(1)["status"] == "new"
    assert "practice" not in t.get()["state"]


def test_1639_explicit_personal_receipt_only():
    t = Lab().ready()
    assert not api.bridge(t.ctx(), t.s)
    t.reject("receive", "admin", **CLAIM)
    t.reject("receive", **dict(CLAIM, due=DEADLINE))
    t.reject("receive", **dict(CLAIM, due=NOW))
    t.act("receive", **CLAIM)
    assert api.bridge(t.ctx(), t.s)["role"] == "交付"
    t.reject("receive", **CLAIM)


def test_1640_followup_or_reopen_and_reassess():
    t = Lab(2).accepted()
    result = {"outcome": "已转交", "note": "已移交实施负责人", "locator": "转交记录 4"}
    t.act("followup", **result)
    assert t.get()["state"]["progress"]["tasks"] == []
    t.reject("followup", **result)
    t.reject("correction", "admin", note="代新人提交", locator="记录")
    t.act("correction", idx=1, note="发现版本不一致", locator="复测记录 4")
    assert api.bridge(t.ctx(), t.s) is None
    assert t.row(1)["status"] == "new" and t.row()["status"] == "verified"
    assert "acceptance" not in t.get()["state"]
    t.reject("receipt")


def test_1641_compact_internal_receipt():
    t = Lab(4)
    integration(t.send, t.get)
    ref = api.bridge(t.ctx(), t.s)
    assert set(ref) == {"title", "role", "count", "stamp"} and ref["count"] == 4
    t.context["readonly"] = True
    out = t.act("receipt")["result"]["receipt"]
    assert out["stamp"] == ref["stamp"] and CITE["quote"] not in str(out)
    assert "editor" not in str(out) and "signoff" not in str(out)
    t.reject("withdraw", "admin", reason="只读")
    t.reject("receipt", "other")


def test_1642_authority_and_clock_invalidate_approved_handoff():
    t = Lab().accepted()
    for change in (
        {"_trace": None},
        {"_trace": dict(t.trace, stamp="b")},
        {"basis": "new"},
        {"_tickets": dict(t.context["_tickets"], editor="new")},
        {"admins": []},
        {"now": DEADLINE},
        {"now": "2031-01-01T07:59:59Z"},
    ):
        c = {**t.ctx(), **change}
        assert not api.bridge(c, t.s)
        view = api.visible(c, t.s)
        assert view["phase"] in ("stale", "future")
        assert not view.get("rows") and CITE["quote"] not in str(view)
    t.context["now"] = "2031-01-01T07:59:59Z"
    t.reject("withdraw", "admin", reason="早于记录")


def test_1643_withdraw_and_rebuild_separate_cycles():
    t = Lab().accepted()
    stamp = t.s["_seal"]
    t.reject("withdraw", "other", reason="未参与")
    t.act("withdraw", "admin", reason="换班")
    assert t.get()["state"]["archived"] == 1 and not api.bridge(t.ctx(), t.s)
    t.start(role="销售")
    assert t.get()["state"]["cycle"] == 2 and t.row()["status"] == "new"
    t.reject("cite", stamp=stamp, **CITE)
    assert not t.row()["reviews"]


def test_invalid_sources_never_create_or_leak_editor_material():
    t = Lab()
    for source in (
        None,
        {},
        dict(t.trace, items=t.trace["items"] * 2),
        dict(t.trace, expires=NOW),
    ):
        t.context["_trace"] = source
        assert not t.get("admin")["examples"]
        t.reject("start", "admin")
    t.context["_trace"] = t.trace
    t.accepted()
    viewer = t.get("other")
    assert not viewer["examples"] and viewer["state"] == {"phase": "restricted"}
    t.s["rows"][0]["status"] = "new"
    assert api.bridge(t.ctx(), t.s) is None


def test_short_upstream_default_and_legacy_source_without_expiry():
    t = Lab()
    t.trace["expires"] = GAP
    assert api.instant(t.get("admin")["examples"][0]["cmd"]["expires"]) == api.instant(
        GAP
    )
    del t.trace["expires"]
    integration(t.send, t.get)
    assert api.bridge(t.ctx(), t.s)


def test_source_can_disappear_after_submission_and_be_retired_by_admin():
    t = Lab().start().submitted()
    t.context["_trace"] = None
    t.reject("verify", "admin", verdict="通过", note="旧版")
    t.act("withdraw", "admin", reason="来源撤回")
    assert not t.get("admin")["examples"]


def test_cost_material_needs_two_live_controllers():
    t = Lab(4)
    t.context["_controllers"] = {"admin", "editor"}
    assert t.get("admin")["state"]["eligible"] == ["editor"]
    t.reject("start", "admin", recipient="other")
    t.accepted()
    t.context["_controllers"] = {"admin"}
    assert not api.bridge(t.ctx("admin"), t.s)
    assert t.get()["state"]["phase"] == "stale"
    u = Lab()
    u.context["_controllers"] = set()
    u.act("start", "admin", recipient="other")
    assert u.get("other")["state"]["reader"]
