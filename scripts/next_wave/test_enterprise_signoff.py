"""Synthetic line-level acceptance and authenticated integration helper."""

from copy import deepcopy

import enterprise_signoff as api
import pytest

NOW = "2030-03-01T09:00:00Z"
END = "2030-03-15T09:00:00Z"
CRITERION = {
    "metric": "单次查询耗时",
    "unit": "毫秒",
    "direction": "至多",
    "target": 500,
}
SAMPLE = {"population": 3, "quantity": 3, "allowed": 0}
DELIVERY = {"version": "C1", "location": "隔离环境的交付物目录"}
COSTS = {"labor": 8800, "external": 1200}
CUSTOMER = {
    "role": "业务代表",
    "excerpt": "本条试验结果符合已定要求",
    "location": "模拟验收记录第三行",
}
FIX = {
    "version": "C2",
    "cause": "未命中缓存",
    "remedy": "建立查询索引",
    "location": "隔离环境的增量交付",
}
REASON = {"cause": "额外适配", "allocation": "项目预算吸收", "remedy": "纳入后续估算"}
PASS = "1,500\n2，480\n3\t490"
FAIL = "1,501\n2,480\n3,490"


def integration(send, get):
    """Use server-issued forms and dynamic IDs, including the 0-price path."""

    def act(action, who="editor", item=None, **params):
        entry = next(
            x["cmd"]
            for x in get(who)["examples"]
            if x["cmd"]["action"] == action and x["cmd"].get("item") == item
        )
        return send(who, {**entry, **params})

    first = act("import_estimate", "admin", owner=get("editor")["ctx"]["actor"])
    ids = [x["id"] for x in first["state"]["rows"]]
    for i in ids:
        act("criterion", item=i, **CRITERION)
        act("baseline", item=i, value=700, proof="基准-" + i)
        act("sample", item=i, **SAMPLE)
    act("submit_plan")
    act("review_plan", "admin", approve=True, note="清单顺序与计划已确认")
    for i in ids:
        act("deliver", item=i, proof="交付-" + i, **DELIVERY)
        act("measure", item=i, proof="实测-" + i, lines=PASS)
        act("costs", item=i, proof="成本-" + i, **COSTS)
        act("customer", item=i, proof="回执-" + i, **CUSTOMER)
        act("submit", item=i)
        result = act(
            "review",
            "admin",
            item=i,
            approve=True,
            note="检查交付版本、抽样和客户确认单一致",
        )
    if result["state"]["margin"]["requires_reason"]:
        act("explain", **REASON)
    act("close", note="本单条目全部已复核", proof="合成收口依据")
    final = act("decide", "admin", approve=True, note="认可本次交付说明和费用归属")
    assert final["state"]["phase"] == "accepted"
    return final


class Lab:
    def __init__(self, size=1, cost=15000, total=20000):
        self.s = {}
        self.quote = {
            "stamp": "v2",
            "title": "合成变更",
            "currency": "CNY",
            "expires": END,
            "items": [
                {"id": f"line-{i + 1}", "title": f"条目 {i + 1}"} for i in range(size)
            ],
            "total": total,
            "cost": cost,
        }
        self.c = {
            "now": NOW,
            "space": "workspace",
            "project": "sample",
            "region": "LOCAL",
            "basis": "basis",
            "admins": ["admin"],
            "editors": ["admin", "editor", "peer"],
            "_tickets": {"admin": "secret-a", "editor": "secret-e", "peer": "secret-p"},
            "_estimate": self.quote,
        }
        self.n = 0

    def ctx(self, who="editor"):
        return dict(self.c, actor=who)

    def get(self, who="editor"):
        c = self.ctx(who)
        state = api.visible(c, self.s)
        out = {
            "ctx": {k: v for k, v in c.items() if not k.startswith("_")},
            "state": state,
            "examples": api.examples(c, state),
        }
        assert "secret-" not in str(out)
        return out

    def send(self, who, cmd):
        before = deepcopy(self.s)
        try:
            result = api.run(self.ctx(who), self.s, cmd)
        except ValueError:
            assert before == self.s
            raise
        if cmd["action"] in api.READS:
            assert before == self.s
        assert "secret-" not in str(result)
        return {**self.get(who), "result": result}

    def act(self, action, who="editor", index=1, **kw):
        cmd = {"action": action}
        fields = api.SCHEMA[action].split()
        if "item" in fields:
            cmd["item"] = "line-" + str(index)
        if action == "import_estimate":
            cmd.update(stamp=self.quote["stamp"], owner="editor")
        elif action != "withdraw":
            cmd["stamp"] = self.get()["state"].get("stamp", "old")
        if "proof" in fields:
            self.n += 1
            cmd["proof"] = f"编号-{self.n}"
        return self.send(who, {**cmd, **kw})

    def deny(self, *args, **kw):
        with pytest.raises(ValueError, match="invalid_signoff_operation"):
            self.act(*args, **kw)

    def start(self):
        self.act("import_estimate", "admin")
        return self

    def plan(self, criterion=CRITERION, sample=SAMPLE):
        self.start()
        for i in range(1, len(self.quote["items"]) + 1):
            self.act("criterion", index=i, **criterion)
            self.act("baseline", index=i, value=700)
            self.act("sample", index=i, **sample)
        self.act("submit_plan")
        return self

    def ready(self, **kw):
        self.plan(**kw)
        self.act("review_plan", "admin", approve=True, note="确认口径")
        return self

    def row(self, i=1):
        return self.get()["state"]["rows"][i - 1]

    def test_run(self, lines=PASS, index=1):
        self.act("deliver", index=index, **DELIVERY)
        self.act("measure", index=index, lines=lines)
        return self

    def submit(self, index=1):
        self.test_run(index=index)
        self.act("costs", index=index, **COSTS)
        self.act("customer", index=index, **CUSTOMER)
        self.act("submit", index=index)
        return self

    def done(self, index=1):
        self.submit(index)
        self.act("review", "admin", index=index, approve=True, note="逐条验收通过")
        return self

    def accepted(self):
        integration(self.send, self.get)
        return self


def test_1400_signed_change_only():
    t = Lab(2)
    t.deny("import_estimate", "editor")
    t.deny("import_estimate", "admin", owner="admin")
    t.deny("import_estimate", "admin", stamp="v1")
    t.deny("import_estimate", "admin", total=1)
    t.quote["expires"] = NOW
    t.deny("import_estimate", "admin")
    t.quote["expires"] = END
    assert t.start().get()["state"]["quote"] == t.quote
    t.deny("import_estimate", "admin")


def test_1401_item_specific_criteria():
    t = Lab(2).start()
    t.deny("criterion", **dict(CRITERION, direction="同等"))
    t.deny("criterion", index=3, **CRITERION)
    t.act("criterion", **CRITERION)
    t.act(
        "criterion",
        index=2,
        metric="吞吐量",
        unit="条每秒",
        target=300,
        direction="至少",
    )
    assert t.row()["criterion"] == CRITERION
    assert t.row(2)["criterion"]["direction"] == "至少"


def test_1402_baseline_invalidation_and_proof_reuse():
    t = Lab().start()
    t.deny("baseline", value=0)
    t.act("criterion", **CRITERION)
    t.act("baseline", value=0, proof="Ａ 02")
    t.act("criterion", **dict(CRITERION, unit="秒"))
    assert "baseline" not in t.row()
    t.deny("baseline", value=1, proof="a02")


def test_1403_draw_without_replacement_or_redraw():
    t = Lab().start()
    for invalid in ((3, 4, 0), (3, 3, 3), (10**8, 101, 1), (10, 0, 0)):
        t.deny("sample", population=invalid[0], quantity=invalid[1], allowed=invalid[2])
    sample = dict(SAMPLE, population=10**8, quantity=100)
    a = Lab().ready(sample=sample).row()["sample"]["indices"]
    assert a == Lab().ready(sample=sample).row()["sample"]["indices"]
    assert len(set(a)) == 100 and 1 <= min(a) <= max(a) <= 10**8
    assert Lab().ready().row()["sample"]["indices"] == [1, 2, 3]


def test_1404_plan_checks_before_work():
    Lab().start().deny("submit_plan")
    t = Lab().plan()
    t.deny("review_plan", approve=True, note="自签")
    before = t.get()["state"]["stamp"]
    t.act("review_plan", "admin", approve=False, note="再核对")
    t.act("sample", **dict(SAMPLE, quantity=1))
    t.act("submit_plan")
    t.deny("review_plan", "admin", approve=True, note="错误口径", stamp=before)
    t.act("review_plan", "admin", approve=True, note="通过")
    t.deny("sample", **SAMPLE)
    assert len(t.row()["sample"]["indices"]) == 1


def test_1405_artifact_and_version_required():
    t = Lab().ready()
    t.deny("measure", lines=PASS)
    t.deny("deliver", **dict(DELIVERY, location=" "))
    t.deny("deliver", "admin", **DELIVERY)
    t.act("deliver", **DELIVERY)
    assert t.row()["runs"][0]["location"] == DELIVERY["location"]
    t.deny("deliver", **DELIVERY)


def test_1406_measurement_must_be_complete():
    t = Lab().ready()
    t.act("deliver", **DELIVERY)
    for lines in (
        "1,2",
        "1,1\n2,3\n1,1",
        "1,1\n2,3\n4,1",
        "1,-1\n2,0\n3,0",
        "1,5e2\n2,2\n3,0",
    ):
        t.deny("measure", lines=lines, proof="可复用失败请求")
    t.act("measure", lines=PASS, proof="可复用失败请求")
    test = t.row()["runs"][0]["test"]
    assert (test["values"], test["mean"], test["improvement"]) == (
        [500, 480, 490],
        490,
        210,
    )


def test_1407_direction_tolerance_and_blocking():
    t = Lab().ready().test_run(FAIL)
    assert t.row()["state"] == "defect" and t.row()["runs"][0]["test"]["misses"] == [1]
    t.deny("submit")
    u = (
        Lab()
        .ready(
            sample=dict(SAMPLE, allowed=1),
            criterion=dict(CRITERION, direction="至少", target=490),
        )
        .test_run()
    )
    result = u.row()["runs"][0]["test"]
    assert result["worst"] == 480 and result["passed"] and result["misses"] == [2]
    assert result["improvement"] == -210


def test_1408_manual_defect_reopens_and_retires_customer_evidence():
    t = Lab().ready().done()
    t.act("report", "admin", reason="现场回归发现失效项")
    row = t.row()
    assert row["state"] == "defect" and "customer" not in row and "cost" not in row
    assert any(x.get("approve") for x in row["events"])
    t.deny("close", note="不能放行")


def test_1409_disputed_line_is_on_hold():
    t = Lab().ready().done()
    t.act("dispute", reason="客户对计量单位有疑问")
    assert t.get()["state"]["progress"]["accepted"] == []
    t.deny("close", note="忽略争议")
    t.deny("resolve", repair=False, note="自行裁决")
    t.act("resolve", "admin", repair=True, note="需要修复")
    t.act("dispute", reason="复查")
    t.act("resolve", "admin", repair=False, note="维持原结论")
    assert t.row()["state"] == "defect"


def test_1410_fix_requires_new_artifact_and_trace():
    t = Lab().ready().test_run(FAIL)
    t.deny("fix", **dict(FIX, version="Ｃ１"))
    t.deny("fix", **dict(FIX, cause=" "))
    t.act("fix", **FIX)
    assert [x["version"] for x in t.row()["runs"]] == ["C1", "C2"]
    assert t.row()["state"] == "testing"


def test_1411_retest_detects_regression_and_recovery():
    t = Lab().ready().test_run(FAIL)
    t.act("fix", **FIX)
    t.deny("measure", lines="1,100")
    t.act("measure", lines="1,200\n2,600\n3,500")
    test = t.row()["runs"][-1]["test"]
    assert test["resolved"] == [1] and test["regressed"] == [2]
    t.deny("fix", **dict(FIX, version="C1"))
    t.act("fix", **dict(FIX, version="C3"))
    t.act("measure", lines=PASS)
    assert t.row()["state"] == "qualified"


def test_1412_costs_replace_cumulative_amount():
    t = Lab().ready().test_run()
    t.deny("costs", labor=True, external=0)
    t.deny("costs", labor=0, external=0)
    t.deny("costs", labor=api.MAX, external=1)
    t.act("costs", **COSTS)
    t.act("costs", labor=9500, external=0)
    assert t.get()["state"]["margin"]["actual"] == 9500
    assert [x["labor"] for x in t.row()["events"] if x["action"] == "costs"] == [
        8800,
        9500,
    ]


def test_1413_customer_confirmation_and_correction():
    t = Lab().ready().test_run()
    t.deny("customer", **CUSTOMER)
    t.act("costs", **COSTS)
    t.deny("submit")
    t.act("customer", proof="回执A", **CUSTOMER)
    t.deny("costs", **COSTS)
    t.act("amend", reason="补充确认")
    t.deny("customer", proof="回执A", **CUSTOMER)
    t.act("customer", **CUSTOMER)
    t.act("submit")
    assert t.row()["state"] == "submitted"


def test_1414_review_cannot_reuse_rejected_receipt():
    t = Lab().ready().submit()
    old = t.get()["state"]["stamp"]
    t.deny("review", approve=True, note="自行通过")
    t.act("review", "admin", approve=False, note="补依据")
    assert "customer" not in t.row()
    t.deny("submit")
    t.act("customer", **CUSTOMER)
    t.act("submit")
    t.deny("review", "admin", approve=True, note="过期", stamp=old)
    t.act("review", "admin", approve=True, note="已核")
    assert t.row()["state"] == "accepted"


def test_1415_partial_progress_does_not_authorize_settlement():
    t = Lab(2).ready().done()
    assert t.act("progress")["result"]["progress"] == {
        "accepted": ["line-1"],
        "pending": ["line-2"],
        "currency": "CNY",
        "accepted_cost": 10000,
        "at": NOW,
    }
    t.deny("close", note="未全验")
    t.deny("receipt")
    assert not api.bridge(t.ctx(), t.s)


def test_1416_reopen_is_isolated_to_one_item():
    t = Lab(2).ready().done().done(2)
    before = t.row(2)
    t.deny("reopen", reason="未经独立检查")
    t.act("reopen", "admin", reason="重核实耗")
    assert t.row(2) == before and t.row()["state"] == "qualified"
    assert "customer" not in t.row()
    assert t.get()["state"]["progress"]["accepted_cost"] == 10000


def test_1417_cost_overrun_negative_margin_and_free_concession():
    t = Lab(2, total=0).ready().done()
    assert t.get()["state"]["margin"]["profit"] is None
    t.done(2)
    m = t.get()["state"]["margin"]
    assert (m["rate"], m["profit"], m["delta"], m["loss"]) == (
        None,
        -20000,
        5000,
        20000,
    )
    u = Lab(total=8000).ready().done()
    assert u.get()["state"]["margin"]["rate"] == -25


def test_1418_scenario_is_read_only():
    t = Lab(2).ready().done()
    m = t.act("scenario", extra=20000)["result"]["scenario"]
    assert m["loss"] == 10000 and m["overrun"] == 15000 and m["missing"] == 1
    assert t.get()["state"]["margin"]["actual"] == 10000
    t.deny("scenario", extra=-5)


def test_1419_risk_reason_required_and_retired_on_reopen():
    t = Lab(cost=9999).ready().done()
    t.deny("close", note="漏说明")
    t.deny("explain", **dict(REASON, allocation=""))
    t.act("explain", **REASON)
    assert t.get()["state"]["explanation"] == REASON
    t.act("reopen", "admin", reason="更正金额")
    assert "explanation" not in t.get()["state"]


def test_1420_ready_to_close_freezes_items():
    t = Lab().ready().done()
    t.act("close", note="已收齐凭据")
    t.deny("reopen", "admin", reason="不可更改")
    t.deny("report", reason="须先退回")
    assert t.get()["state"]["phase"] == "closing" and not api.bridge(t.ctx(), t.s)


def test_1421_rejected_close_requires_fresh_application():
    t = Lab().ready().done()
    t.act("close", note="已收齐凭据", proof="结案1")
    previous = t.get()["state"]["stamp"]
    t.deny("decide", approve=True, note="本人")
    t.act("decide", "admin", approve=False, note="补充记录")
    t.deny("close", note="旧凭据", proof="结案1")
    t.act("close", note="新凭据")
    t.deny("decide", "admin", approve=True, note="旧请求", stamp=previous)
    t.act("decide", "admin", approve=True, note="已通过")
    assert api.bridge(t.ctx(), t.s)["actual"] == 10000


def test_1422_only_reduced_handoff_and_minimal_download():
    t = Lab(2).accepted()
    ref = api.bridge(t.ctx(), t.s)
    assert ref == {**t.quote, "stamp": ref["stamp"], "actual": 20000}
    t.c["readonly"] = True
    data = t.act("receipt")["result"]["receipt"]
    assert data == {**ref, "approved_at": NOW}
    assert CUSTOMER["excerpt"] not in str(data)
    assert {e["cmd"]["action"] for e in t.get()["examples"]} == {"receipt", "progress"}
    t.deny("withdraw", reason="只读")
    ref["items"].clear()
    assert len(api.bridge(t.ctx(), t.s)["items"]) == 2


def test_1423_clock_basis_source_and_membership_change():
    t = Lab().accepted()
    for change in (
        {"basis": "v2"},
        {"_estimate": None},
        {"_estimate": dict(t.quote, total=1)},
        {"admins": []},
        {"editors": ["editor"]},
        {"_tickets": dict(t.c["_tickets"], admin="new")},
        {"now": END},
        {"now": "2030-03-01T08:59:59Z"},
    ):
        c = {**t.ctx(), **change}
        assert api.bridge(c, t.s) is None
        assert api.visible(c, t.s)["phase"] in ("stale", "future")
        assert not api.visible(c, t.s).get("quote")
    t.c["now"] = "2030-03-01T08:59:59Z"
    t.deny("withdraw", reason="时钟回拨")


def test_1424_revoke_archive_rebuild():
    t = Lab().accepted()
    old = api.bridge(t.ctx(), t.s)
    t.c["_estimate"] = None
    t.deny("withdraw", "peer", reason="越权")
    t.act("withdraw", "admin", reason="撤回本轮")
    assert api.bridge(t.ctx(), t.s) is None and t.get()["state"]["archived"] == 1
    t.c["_estimate"] = t.quote
    t.start()
    t.act("criterion", **CRITERION)
    t.deny("baseline", value=123, proof="基准-line-1")
    t.deny("receipt", stamp=old["stamp"])
    assert t.get()["state"]["cycle"] == 2


def test_editors_outside_assignment_never_receive_raw_evidence_or_financials():
    t = Lab()
    assert t.get("peer")["state"]["quote"] is None
    t.accepted()
    data = t.get("peer")
    assert data["state"]["restricted"] and not data["examples"]
    assert "cost" not in str(data) and CUSTOMER["location"] not in str(data)
    t.deny("receipt", "peer")
    t.deny("progress", "peer")
    t.deny("scenario", "peer", extra=0)


def test_legacy_missing_or_invalid_upstream_has_no_fallback():
    t = Lab()
    for value in (
        None,
        {},
        dict(t.quote, items=t.quote["items"] * 2),
        dict(t.quote, expires="invalid"),
    ):
        t.c["_estimate"] = value
        assert not t.get("admin")["examples"]
        t.deny("import_estimate", "admin")
    t.c["_estimate"] = t.quote
    t.accepted()
    t.s["rows"][0]["cost"]["actual"] -= 1
    assert api.bridge(t.ctx(), t.s) is None


def test_concession_and_other_currencies():
    t = Lab(total=0)
    t.quote["currency"] = "GBP"
    t.accepted()
    assert (
        api.bridge(t.ctx(), t.s)["total"] == 0
        and t.get()["state"]["explanation"] == REASON
    )


def test_spreadsheet_crlf_and_exact_threshold_boundary():
    t = Lab().ready().test_run("3\t500\r\n1\t500\r\n2\t500\r\n")
    assert t.row()["runs"][0]["test"]["misses"] == []


def test_concurrent_changes_never_approve_or_price_an_outdated_row():
    t = Lab(2).ready().submit()
    stale = next(
        x["cmd"] for x in t.get("admin")["examples"] if x["cmd"]["action"] == "review"
    )
    t.act("deliver", index=2, **DELIVERY)
    with pytest.raises(ValueError):
        t.send("admin", {**stale, "approve": True, "note": "过期批次"})
    assert t.row()["state"] == "submitted" and t.row(2)["state"] == "testing"


def test_regrant_does_not_restore_owner_access_or_allow_owner_withdrawal():
    t = Lab().accepted()
    t.c["_tickets"]["editor"] = "secret-new"
    assert t.get()["state"] == {"phase": "stale", "can_withdraw": False}
    assert not api.bridge(t.ctx("admin"), t.s)
    t.deny("withdraw", reason="原授权已经失效")
    t.act("withdraw", "admin", reason="重新指定负责人")
    assert t.start().get()["state"]["cycle"] == 2
