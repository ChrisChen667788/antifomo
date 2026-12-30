"""Synthetic, clock-controlled scenarios against the same commands used by the console."""

import json
from copy import deepcopy
from datetime import timedelta

import enterprise_success as api
import pytest
from forecast_io import instant
from guarded import digest

ADMIN = "admin"
EDITOR = "editor"
FLOW = [
    "open",
    "assign",
    "target",
    "baseline",
    "observe",
    "active",
    "core",
    "quality",
    "expand",
    "forecast",
    "submit",
    "judge",
    "export",
]


def proposal(view, action, serial, **changes):
    item = next(x for x in view["examples"] if x["cmd"]["action"] == action)
    cmd = deepcopy(item["cmd"])
    if "proof" in cmd:
        cmd["proof"] = digest(["synthetic", action, serial])
    if action == "judge":
        cmd["note"] = "已确认观察区间、统计口径和通知日期"
    return {**cmd, **changes}


def integration(get, post, linked=True):
    """Drive two test actors. Signatures get(who) / post(who,cmd)."""
    ids = {k: get(k)["ctx"]["actor"] for k in (ADMIN, EDITOR)}
    for n, step in enumerate(FLOW):
        who = EDITOR if step == "judge" else ADMIN
        if linked and step == "open":
            step = "adopt"
        cmd = proposal(get(who), step, n)
        if step == "assign":
            cmd["reviewer"] = ids[EDITOR]
        if step == "forecast":
            cmd.update(option="expand", seats=get(who)["state"]["proposal"]["total"])
        response = post(who, cmd)
    assert response["result"]["brief"]["next_period"]["seats"] == 117
    result = get(ADMIN)
    assert result["state"]["approved"]
    return result


class Lab:
    def __init__(self):
        self.context = {
            "project": "project-1",
            "space": "tenant",
            "basis": "project-v1",
            "region": "SG",
            "_tickets": {
                ADMIN: "secret-owner",
                EDITOR: "secret-peer",
                "support": "secret-ops",
            },
            "editors": [ADMIN, EDITOR, "support"],
            "admins": [ADMIN],
            "now": "2029-03-24T11:05:00Z",
            "_fulfil": {
                "id": "case",
                "stamp": "source-v1",
                "owner": EDITOR,
                "title": "内部标题",
                "lesson": "不可对外的处置记录",
            },
        }
        self.state = {}
        self.serial = 0

    def ctx(self, who=ADMIN):
        return {**self.context, "actor": who}

    def shift(self, days):
        self.context["now"] = (
            instant(self.context["now"]) + timedelta(days=days)
        ).isoformat()

    def get(self, who=ADMIN):
        c = self.ctx(who)
        data = api.visible(c, self.state)
        view = {"ctx": {"actor": who}, "state": data, "examples": api.examples(c, data)}
        assert "secret-" not in json.dumps(view)
        return view

    def post(self, who, cmd):
        self.serial += 1
        out = api.run(self.ctx(who), self.state, cmd)
        return self.get(who) | {"result": out}

    def go(self, step, who=ADMIN, **patch):
        return self.post(who, proposal(self.get(who), step, self.serial, **patch))

    def deny(self, action_name, who=ADMIN, **patch):
        frozen = deepcopy(self.state)
        with pytest.raises(ValueError):
            self.post(who, {"action": action_name, **patch})
        assert self.state == frozen

    def until(self, step):
        for action in FLOW:
            self.go(action, EDITOR if action == "judge" else ADMIN)
            if action == step:
                return self
        raise AssertionError(step)

    @property
    def data(self):
        return self.get()["state"]


@pytest.fixture
def lab():
    return Lab()


def test_1000_live_fulfilment_required(lab):
    cmd = proposal(lab.get(), "adopt", 1)
    lab.deny(**rename(cmd, stamp="old"))
    view = integration(lab.get, lab.post)
    assert view["state"]["linked"] and api.bridge(lab.ctx(), lab.state)
    lab.context["_fulfil"]["stamp"] = "v2"
    assert not api.bridge(lab.ctx(), lab.state)
    assert "plan" not in lab.data


def rename(cmd, **changes):
    return {
        "action_name": cmd["action"],
        **{k: v for k, v in cmd.items() if k != "action"},
        **changes,
    }


def test_1001_service_period_and_seats(lab):
    c = proposal(lab.get(), "open", 1)
    for kw in (
        {"seats": True},
        {"seats": 0},
        {"notice": 400},
        {"currency": "ZZZ"},
        {"title": " "},
        {"end": "2020-03-01"},
    ):
        lab.deny(**rename(c, **kw))
    lab.deny(who=EDITOR, **rename(c))
    lab.go("open")
    assert lab.data["plan"]["seats"] == 100 and not lab.data["linked"]


def test_1002_independent_review_assignment(lab):
    lab.go("open")
    lab.deny("assign", owner=ADMIN, reviewer=ADMIN)
    lab.deny("assign", owner=ADMIN, reviewer="other")
    lab.go("assign", owner=EDITOR, reviewer=ADMIN)
    assert not lab.get()["examples"] and lab.get(EDITOR)["examples"]


def test_1003_usage_threshold_and_repeated_proof(lab):
    lab.until("assign")
    c = proposal(lab.get(), "target", 3)
    lab.deny(**rename(c, usage=92, adoption=40))
    lab.go("target")
    lab.deny(
        **rename(proposal(lab.get(), "baseline", 8), proof=lab.data["target"]["proof"])
    )


def test_1004_baseline_precedes_contract(lab):
    lab.until("target")
    c = proposal(lab.get(), "baseline", 4)
    for kw in (
        {"cases": 0},
        {"cases": 29},
        {"start": c["end"]},
        {"minutes": 0},
        {"end": lab.data["plan"]["start"]},
        {"proof": "uncharted"},
    ):
        lab.deny(**rename(c, **kw))
    lab.go("baseline")
    assert lab.data["base"]["minutes"] == 1200


def test_1005_observation_dates_and_repair(lab):
    lab.until("baseline")
    c = proposal(lab.get(), "observe", 1)
    lab.deny(**rename(c, end="2030-01-01"))
    lab.go("observe")
    lab.deny(**rename(c))
    lab.go("active")
    lab.go("correct", minutes=1202, reason="更正本期跨组误计数")
    row = lab.data["observations"][-1]
    assert row["minutes"] == 1202 and "active" not in row


def test_1006_adoption_cannot_exceed_contract(lab):
    lab.until("observe")
    lab.deny("active", count=101, proof="a" * 64)
    lab.go("active", count=63)
    assert lab.data["analysis"]["stats"]["idle"] == 37


def test_1007_core_use_is_not_login(lab):
    lab.until("active")
    lab.deny("core", count=93, proof="b" * 64)
    lab.go("core")
    assert lab.data["analysis"]["stats"]["login_only"] == 16
    lab.go("active", count=3)
    assert "core_use" not in lab.data["analysis"]["stats"]


def test_1008_failed_service_and_critical_incidents(lab):
    lab.until("core")
    lab.deny("quality", passed=151, critical=0, proof="a" * 64)
    lab.go("quality", passed=130, critical=1)
    report = lab.data["analysis"]
    assert report["stats"]["failed"] == 20 and report["health"] == "red"


def test_1009_comparability_and_rejection(lab):
    lab.until("baseline")
    lab.go("observe", cohort="全部工单", cases=8, start="2029-03-23")
    report = lab.data["analysis"]
    assert (
        len(report["stats"]["blockers"]) == 4 and report["stats"]["saved_hours"] is None
    )
    lab.deny(
        "forecast",
        option="retain",
        seats=100,
        due="2029-03-30",
        next_step="排会",
        proof="d" * 64,
    )


def test_1010_normalized_gain_and_loss(lab):
    lab.until("observe")
    stats = lab.data["analysis"]["stats"]
    assert stats["saved_hours"] == "7.50" and stats["change"] == "30.00"
    lab.go("correct", minutes=1800, reason="遗漏人工复验成本")
    assert lab.data["analysis"]["stats"]["saved_hours"] == "-5.00"


def test_1011_health_uses_thresholds_not_rounded_display(lab):
    lab.until("quality")
    assert lab.data["analysis"]["health"] == "green"
    lab.go("quality", passed=142)
    assert lab.data["analysis"]["risk"] == ["服务质量未达标"]
    assert lab.data["analysis"]["health"] == "amber"


def test_1012_incomplete_and_stale_data(lab):
    lab.until("core")
    assert lab.data["analysis"]["health"] == "missing"
    lab.go("quality")
    lab.shift(46)
    assert "最近一次观察已超过 45 天" in lab.data["analysis"]["gaps"]
    lab.deny("expand", demand=10, price=3000, proof="d" * 64)


def test_1013_notification_schedule(lab):
    lab.until("assign")
    cal = lab.data["calendar"]
    assert cal["days"] == 90 and cal["steps"][0]["due"] == "2029-04-23"
    lab.shift(30)
    assert lab.data["calendar"]["steps"][0]["status"] == "today"


def test_1014_sequence_and_late_milestones(lab):
    lab.until("assign")
    lab.deny("milestone", proof="d" * 64, step="decision")
    lab.shift(31)
    assert lab.data["calendar"]["steps"][0]["status"] == "overdue"
    lab.go("milestone")
    assert lab.data["calendar"]["steps"][0]["status"] == "late"


def test_1015_intervention_assignee_and_due(lab):
    lab.until("assign")
    c = proposal(lab.get(), "issue", 3, remedy="请客户补充清单")
    lab.deny(**rename(c, owner=EDITOR))
    lab.deny(**rename(c, due="2020-01-01"))
    lab.go("issue", owner="support", remedy="现场辅导")
    lab.shift(8)
    assert "干预已逾期" in lab.data["analysis"]["risk"]


def test_1016_independent_retest_and_repair(lab):
    lab.until("assign")
    lab.go("issue", remedy="补足业务标准")
    lab.go("evidence", result="已核对")
    check = proposal(lab.get(EDITOR), "inspect", 1, reason="内容缺失", passed=False)
    lab.deny(**rename(check))
    lab.post(EDITOR, check)
    assert lab.data["actions"][0]["state"] == "repair"
    lab.go("evidence", result="已补件")
    lab.go("inspect", EDITOR, reason="重新核实")
    assert lab.data["actions"][0]["state"] == "closed"


def test_1017_expansion_gate(lab):
    lab.until("core")
    lab.go("quality", critical=1)
    lab.deny("expand", demand=1, price=1000, proof="d" * 64)
    lab.go("quality", critical=0)
    assert lab.data["analysis"]["eligible"]


def test_1018_deduct_unused_seats(lab):
    lab.until("quality")
    lab.go("expand", demand=6)
    assert lab.data["proposal"]["additional"] == 0
    lab.go("expand")
    value = lab.data["proposal"]
    assert (
        value["reuse"] == 8
        and value["total"] == 117
        and value["annual_minor"] == 2040000
    )


def test_1019_scenarios_constrain_counts(lab):
    lab.until("expand")
    assert [r["seats"] for r in lab.data["alternatives"]] == [100, 92, 117, 0]
    c = proposal(lab.get(), "forecast", 1)
    for mode, seats in [
        ("expand", 125),
        ("reduce", 100),
        ("retain", 90),
        ("exit", 100),
    ]:
        lab.deny(**rename(c, option=mode, seats=seats))
    for mode, seats in [("expand", 117), ("reduce", 90), ("retain", 100), ("exit", 0)]:
        lab.go("forecast", option=mode, seats=seats)
        assert lab.data["decision"]["option"] == mode


def test_1020_customer_review_grounded_metrics(lab):
    lab.until("submit")
    report = lab.data["review"]["brief"]
    assert (
        report["metrics"]["saved_hours"] == "7.50"
        and report["observed"]["cases"] == 150
    )
    assert api.bridge(lab.ctx(), lab.state) is None


def test_1021_return_and_stale_signature(lab):
    lab.until("submit")
    bad = proposal(lab.get(EDITOR), "judge", 5, note="退回", approved=False)
    lab.deny(**rename(bad))
    lab.post(EDITOR, bad)
    assert lab.data["stage"] == "returned"
    lab.go("forecast", next_step="确认下季度范围")
    lab.go("submit")
    lab.deny(who=EDITOR, **rename(bad, proof="d" * 64))
    lab.go("judge", EDITOR)
    assert lab.data["approved"]


def test_1022_export_scoped_personal_fields_and_no_writes(lab):
    integration(lab.get, lab.post, True)
    before = deepcopy(lab.state)
    brief = lab.go("export")["result"]["brief"]
    assert not brief["sent"] and before == lab.state
    assert lab.data["review"]["brief"] == brief
    payload = json.dumps(brief, ensure_ascii=False)
    for raw in [
        "secret-",
        "内部标题",
        "不可对外的处置记录",
        ADMIN,
        EDITOR,
        lab.data["target"]["proof"],
    ]:
        assert raw not in payload


def test_1023_changed_grants_and_approval_revocation(lab):
    lab.until("judge")
    anchor = api.bridge(lab.ctx(), lab.state)
    assert anchor
    old = lab.data["review"]["stamp"]
    lab.go("retract", reason="待重核")
    lab.deny("export", stamp=old)
    lab.go("forecast")
    lab.go("submit")
    lab.go("judge", EDITOR)
    assert api.bridge(lab.ctx(), lab.state)["stamp"] != anchor["stamp"]
    lab.context["_tickets"][EDITOR] = "reissued"
    assert api.bridge(lab.ctx(), lab.state) is None and lab.data["stage"] == "expired"
    lab.go("archive", reason="授权变更")
    assert lab.data["stage"] == "empty"


def test_1024_renewal_history_and_new_baseline(lab):
    lab.until("judge")
    old = lab.data["review"]["brief"]["reference"]
    lab.shift(121)
    assert not lab.data["approved"]
    c = proposal(lab.get(), "renew", 12)
    lab.deny(**rename(c, seats=1))
    lab.deny(**rename(c, start="2029-03-10"))
    lab.post(ADMIN, c)
    current = lab.data
    assert current["cycle"] == 2 and not current["roles"] and "base" not in current
    assert not current["observations"] and len(current["history"]) == 1
    assert not api.bridge(lab.ctx(), lab.state)
    assert current["history"][0]["record"]["reference"] == old
    lab.context["_tickets"][EDITOR] = "changed"
    assert lab.data["stage"] == "active" and "record" not in lab.data["history"][0]
