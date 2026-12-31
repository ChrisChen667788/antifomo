"""Change review. Synthetic sources only, no integrations or desktop access."""

from copy import deepcopy
from datetime import timedelta

import enterprise_scope as api
import pytest
from forecast_io import instant

NOW = "2030-01-06T03:40:00Z"
DUE = "2030-01-20T03:40:00Z"
LATE = "2030-03-10T03:40:00Z"
REFERENCE = "变更纪要 C-19 第 6 页"
EXCERPT = "新增站点和日报以本轮核对的范围为准。"


def integration(send, get, linked=False):
    """Two distinct authenticated sessions. Use the revision and real clock of each view."""
    owner = get("admin")["ctx"]["actor"]
    reviewer = get("editor")["ctx"]["actor"]

    def act(who, action, **fields):
        row = next(
            e["cmd"] for e in get(who)["examples"] if e["cmd"]["action"] == action
        )
        return send(who, {**row, **fields})

    if linked:
        start = act("admin", "import_rollout", reviewer=reviewer)
    else:
        start = act("admin", "start", reviewer=reviewer, title="门店扩容与报告切换")
    cycle = start["state"]["cycle"]
    for cmd in api.training(owner, cycle):
        send("admin", cmd)
    act("admin", "confirm", proof=f"{REFERENCE} 第 {cycle} 轮", excerpt=EXCERPT)
    act("admin", "submit")
    view = act(
        "editor", "review", approve=True, note="对照交付约定与澄清，范围和影响一致"
    )
    hand = view["state"]["handoff"]
    assert view["state"]["phase"] == "approved" and len(hand["items"]) == 2
    assert instant(hand["expires"]) - instant(view["ctx"]["now"]) > timedelta(days=30)
    return view


class Lab:
    def __init__(self, *, blank=False, demo=False):
        self.now = NOW
        self.basis = "project-v1"
        self.record = {}
        self.tickets = {k: "private-" + k for k in ("admin", "editor", "ops")}
        self.source = {
            "stamp": "rollout-1",
            "title": "站点签收",
            "units": 18,
            "batches": 2,
        }
        if demo:
            self.act("demo", reviewer="editor")
        elif not blank:
            self.act("start", reviewer="editor", title="运营变更")
            for x in api.training("admin")[:2]:
                self.send("admin", x)

    def ctx(self, who="admin"):
        return {
            "actor": who,
            "region": "LAB",
            "space": "alpha",
            "project": "project1",
            "basis": self.basis,
            "now": self.now,
            "editors": list(self.tickets),
            "admins": ["admin"],
            "_tickets": self.tickets,
            "_rollout": self.source,
        }

    def get(self, who="admin"):
        ctx = self.ctx(who)
        v = api.visible(ctx, self.record)
        return {"ctx": ctx, "state": v, "examples": api.examples(ctx, v)}

    @property
    def state(self):
        return self.get()["state"]

    def send(self, who, cmd):
        result = api.run(self.ctx(who), self.record, cmd)
        return {**self.get(who), "result": result}

    def command(self, op, who="admin", **fields):
        example = next(
            e["cmd"]
            for e in self.get(who)["examples"]
            if e["cmd"]["action"] == op
            and ("id" not in fields or e["cmd"].get("id") == fields["id"])
        )
        return {**example, **fields}

    def act(self, op, who="admin", **fields):
        return self.send(who, self.command(op, who, **fields))["state"]

    def reject(self, op, who="admin", **fields):
        before = deepcopy(self.record)
        with pytest.raises(ValueError, match="invalid_scope_operation"):
            api.run(self.ctx(who), self.record, {"action": op, **fields})
        assert self.record == before

    def add(self, n=1, **fields):
        cmd = {**api.training("admin")[n + 1], **fields}
        return self.send("admin", cmd)["state"]

    def confirm(self, proof=REFERENCE, expires=LATE):
        return self.act("confirm", proof=proof, excerpt=EXCERPT, expires=expires)

    def submit(self, proof=REFERENCE):
        self.confirm(proof)
        return self.act("submit")

    def approve(self):
        self.submit()
        return self.act("review", "editor", approve=True, note="原文与人力影响一致")

    def handoff(self):
        return api.bridge(self.ctx(), self.record)


def test_1300_standalone_lead_and_reviewer():
    lab = Lab(blank=True)
    details = {"reviewer": "editor", "due": DUE, "title": "门店追加"}
    lab.reject("start", "ops", **details)
    lab.reject("start", **{**details, "reviewer": "admin"})
    assert lab.act("start", **details)["reviewer"]["by"] == "editor"
    lab.reject("start", **details)


def test_1301_live_rollout_binding():
    lab = Lab(blank=True)
    lab.reject("import_rollout", stamp="old", reviewer="editor", due=DUE)
    s = integration(lab.send, lab.get, True)["state"]
    assert s["source"] == lab.source and s["title"] == lab.source["title"]
    lab.source["stamp"] = "rollout-2"
    assert lab.state["phase"] == "stale" and not lab.handoff()
    lab.source = None
    assert not lab.handoff()


def test_1302_distinct_documents():
    lab = Lab()
    assert "一处门店" in lab.state["baseline"]["text"]
    lab.reject("request", locator="交付基线Ａ版第４页", text="再加两处")
    lab.add()
    lab.reject("baseline", locator="旧备注", text="偷偷替换")


def test_1303_verbatim_traces():
    lab = Lab()
    for key in ("before", "after"):
        with pytest.raises(ValueError):
            lab.add(**{key: "原文未出现"})
    row = lab.add()["lines"]["line-1"]
    assert row["after"] in lab.state["request"]["text"]


def test_1304_original_scope_does_not_feed_pricing():
    lab = Lab()
    lab.add(3)
    lab.act("impact", id="line-1", days=0, hours=1, risk="无变化")
    assert lab.approve()["phase"] == "included"
    assert not lab.handoff()


def test_1305_extra_work_requires_change_and_test():
    lab = Lab()
    lab.act("request", locator="客户来信", text="原范围为一处门店。增加两处门店。")
    with pytest.raises(ValueError):
        lab.add(after="原范围为一处门店")
    with pytest.raises(ValueError):
        lab.add(test="")
    assert lab.add()["summary"]["count"] == 1


def test_1306_replacement_cannot_surrender_twice():
    lab = Lab()
    lab.add(2, needs=[])
    with pytest.raises(ValueError):
        lab.add(1, kind="置换", before="每周运行报告")
    assert lab.add(1, kind="置换")["summary"]["count"] == 2


def test_1307_duplicate_title_or_excerpt():
    lab = Lab()
    lab.add(title="园区 A-2")
    with pytest.raises(ValueError):
        lab.add(3, title="园区ａ２")
    with pytest.raises(ValueError):
        lab.add(3, after="增加两处门店。")
    assert len(lab.state["lines"]) == 1


def test_1308_assigned_estimator_only():
    lab = Lab()
    with pytest.raises(ValueError):
        lab.add(owner="editor")
    lab.add(owner="ops")
    fields = {"id": "line-1", "hours": 5, "days": 2, "risk": "核对网络"}
    lab.reject("impact", **fields)
    s = lab.act("impact", "ops", **fields)
    assert s["lines"]["line-1"]["impact"]["by"] == "ops"


def test_1309_dependency_integrity():
    lab = Lab(demo=True)
    for needs in (["line-2"], ["line-1"], ["missing"]):
        with pytest.raises(ValueError):
            lab.act("revise", id="line-1", needs=needs)
    lab.reject("drop", id="line-1", reason="仍有引用")
    assert len(lab.act("drop", id="line-2", reason="取消日报")["lines"]) == 2


def test_1310_parallel_and_serial_elapsed():
    lab = Lab(demo=True)
    result = lab.state["summary"]
    assert result["days"] == 3 and result["critical"] == ["line-1", "line-2"]
    assert result["downstream"]["line-1"] == ["line-2"]
    lab.act("impact", id="line-3", hours=24, days=4, risk="分开排期")
    assert lab.state["summary"]["days"] == 4


def test_1311_split_workloads():
    lab = Lab(demo=True)
    result = lab.state["summary"]
    assert (result["added"], result["included"], result["workload"]) == (
        16,
        2,
        {"admin": 18},
    )
    lab.reject("impact", id="line-3", hours=True, days=1, risk="布线")


def test_1312_answer_window_extension():
    lab = Lab(demo=True)
    cmd = lab.command("confirm", proof=REFERENCE, excerpt=EXCERPT)
    lab.now = DUE
    assert lab.state["phase"] == "overdue"
    lab.reject(**_fields(cmd))
    lab.act("extend", due=LATE, reason="客户确认改期")
    assert lab.confirm()["events"][-2]["reason"] == "客户确认改期"


def _fields(cmd):
    return {"op": cmd["action"], **{k: v for k, v in cmd.items() if k != "action"}}


def test_1313_clarify_before_assessing_replacement():
    lab = Lab()
    lab.add(2, needs=[])
    assert any("澄清" in x for x in lab.state["issues"])
    lab.reject("impact", id="line-1", hours=2, days=1, risk="切换")
    lab.act("ask", id="line-1", question="哪天停周报")
    lab.act("answer", id="line-1", answer="日报启用当天", proof="清单 A")
    assert not lab.act("impact", id="line-1", hours=2, days=1, risk="切换")["issues"]


def test_1314_proof_reuse_across_types_and_rounds():
    lab = Lab(demo=True)
    with pytest.raises(ValueError):
        lab.confirm("合成澄清回执-１")
    lab.confirm()
    lab.act("archive", reason="调整范围")
    lab.act("demo", reviewer="editor")
    with pytest.raises(ValueError):
        lab.confirm("变更纪要c１９第６页")


def test_1315_confirmation_tracks_exact_measurements():
    lab = Lab(demo=True)
    cmd = lab.command("confirm", proof=REFERENCE, excerpt=EXCERPT)
    lab.act("impact", id="line-3", hours=6)
    lab.reject(**_fields(cmd))
    assert lab.confirm()["phase"] == "confirmed"


def test_1316_submission_freezes_case():
    lab = Lab(demo=True)
    cmd = lab.command("impact", id="line-3", hours=7)
    lab.confirm()
    lab.reject(**_fields(lab.command("submit")), who="ops")
    assert lab.act("submit")["phase"] == "review"
    lab.reject(**_fields(cmd))


def test_1317_only_designated_second_person_can_approve():
    lab = Lab(demo=True)
    stamp = lab.submit()["seal"]
    for person in ("ops", "admin"):
        lab.reject("review", person, stamp=stamp, approve=True, note="越权")
    lab.reject("review", "editor", stamp=stamp, approve=1, note="错型")
    assert lab.act("review", "editor", note="通过复核")["phase"] == "approved"


def test_1318_rejection_requires_fresh_confirmation():
    lab = Lab(demo=True)
    old = lab.submit()["seal"]
    state = lab.act("review", "editor", approve=False, note="需核对站点")
    assert state["reviews"][-1]["reason"] == "需核对站点" and state["phase"] == "draft"
    lab.submit("会议四")
    lab.reject("review", "editor", stamp=old, approve=True, note="误用旧版")


def test_1319_revision_invalidates_only_dependent_work():
    lab = Lab(demo=True)
    rows = lab.act("revise", id="line-1", reason="追加接入")["lines"]
    assert "impact" not in rows["line-1"] and "impact" not in rows["line-2"]
    assert rows["line-3"]["impact"]["hours"] == 2
    assert (
        "answer"
        not in lab.act("revise", id="line-2", title="仅保留日报")["lines"]["line-2"]
    )


def test_1320_withdraw_stops_existing_handoff():
    lab = Lab(demo=True)
    stamp = lab.approve()["handoff"]["stamp"]
    lab.reject("withdraw", "editor", reason="误撤销")
    state = lab.act("withdraw", reason="客户调整")
    assert "approval" in state["reviews"][-1] and not lab.handoff()
    lab.reject("handoff", stamp=stamp)


def test_1321_expiry_and_clock_rollback():
    lab = Lab(demo=True)
    lab.approve()
    lab.now = "2030-01-05T07:00:00Z"
    assert not lab.handoff() and not lab.get()["examples"]
    lab.reject("archive", reason="时间错误")
    lab.now = LATE
    assert lab.state["phase"] == "expired" and not lab.handoff()
    assert lab.act("withdraw", reason="重新确认")["phase"] == "overdue"


def test_1322_latest_grants_and_partitions():
    lab = Lab(demo=True)
    lab.approve()
    assert "private-" not in repr(lab.state)
    assert not api.bridge({**lab.ctx(), "region": "UK"}, lab.record)
    assert not api.bridge({**lab.ctx(), "basis": "new-project"}, lab.record)
    lab.tickets["editor"] = "new-grant"
    assert not lab.handoff() and lab.state["phase"] == "stale"


def test_1323_minimal_quote_handoff():
    lab = Lab(blank=True)
    approved = integration(lab.send, lab.get)["state"]
    before = deepcopy(lab.record)
    doc = lab.send(
        "editor", {"action": "handoff", "stamp": approved["handoff"]["stamp"]}
    )["result"]["handoff"]
    assert set(doc) == {"stamp", "expires", "title", "items"}
    assert [x["id"] for x in doc["items"]] == ["line-1", "line-2"]
    assert all(set(x) == {"id", "title"} for x in doc["items"])
    assert before == lab.record


def test_1324_rebuild_after_invalidated_source():
    lab = Lab(blank=True)
    integration(lab.send, lab.get, True)
    lab.source = None
    assert len(lab.act("archive", reason="上线重新验收")["history"]) == 1
    s = integration(lab.send, lab.get)["state"]
    assert s["cycle"] == 2 and not s["source"] and lab.handoff()


def test_readonly_and_command_validation():
    lab = Lab(demo=True)
    before = deepcopy(lab.record)
    with pytest.raises(ValueError):
        api.run(
            {**lab.ctx(), "readonly": True},
            lab.record,
            {"action": "archive", "reason": "冻结"},
        )
    lab.reject("archive", reason="附加字段", _grant="extra")
    assert lab.record == before


def test_item_limit_is_enforced():
    lab = Lab()
    lab.act(
        "request", locator="申请表", text="。".join(f"增加第 {n} 项" for n in range(21))
    )
    for n in range(20):
        lab.add(title=f"增加第 {n} 项", after=f"增加第 {n} 项")
    with pytest.raises(ValueError):
        lab.add(title="增加第 20 项", after="增加第 20 项")
    assert lab.state["summary"]["count"] == 20


def test_other_editor_only_receives_released_items():
    lab = Lab(demo=True)
    assert not lab.get("ops")["examples"]
    lab.approve()
    other = lab.get("ops")
    assert other["state"]["limited"]
    assert all(
        k not in other["state"]
        for k in ("lines", "baseline", "request", "confirmation", "reviews")
    )
    assert REFERENCE not in repr(other)
    assert (
        lab.send("ops", other["examples"][0]["cmd"])["result"]["handoff"]
        == lab.handoff()
    )


def test_missing_reviewer_or_owner_cannot_fall_back_to_lead():
    lab = Lab(blank=True)
    lab.reject("demo", reviewer=None)
    lab = Lab()
    with pytest.raises(ValueError):
        lab.add(owner=None)
    assert not lab.state["lines"]


def test_unusable_rollout_does_not_disable_independent_case():
    lab = Lab(blank=True)
    lab.source = {"stamp": "old"}
    assert not lab.state["origin"]
    lab.reject("import_rollout", reviewer="editor", stamp="old", due=DUE)
    assert integration(lab.send, lab.get)["state"]["phase"] == "approved"
