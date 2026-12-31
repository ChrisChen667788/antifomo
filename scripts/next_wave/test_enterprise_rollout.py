"""Synthetic handoff, window, health and rollout control checks."""

from copy import deepcopy
from datetime import timedelta
from time import sleep

import enterprise_rollout as api
import pytest
from forecast_io import instant

NOW = "2031-05-01T13:00:00Z"
EARLY = "2031-05-01T12:00:00Z"
END = "2031-05-01T14:00:00Z"
LATE = "2031-05-01T15:00:00Z"


def integration(send, get, *, advance=sleep):
    """Use only UI-offered commands. The default clock is the live server's."""
    lead, peer = "admin", "editor"
    admin_uid = get(lead)["ctx"]["actor"]
    reviewer = get(peer)["ctx"]["actor"]

    def act(who, op, **kw):
        choices = get(who)["examples"]
        cmd = next(
            e["cmd"]
            for e in choices
            if e["cmd"]["action"] == op
            and ("item" not in kw or e["cmd"]["item"] == kw["item"])
        )
        return send(who, {**cmd, **kw})

    act(lead, "import_pilot", units=1, reviewer=reviewer)
    act(lead, "batch", name="演示站点", owner=admin_uid)
    act(lead, "schedule")
    act(lead, "plan", version="S2", fallback="S1", procedure="恢复原规则并复核数据")
    act(lead, "threshold", seconds=1)
    for i, item in enumerate(api.CHECKS):
        act(lead, "check", item=item, passed=True, proof=f"合成就绪-{i}")
    act(lead, "training", qualified=1, proof="实操记录-A")
    act(lead, "drill", success=True, elapsed=12, proof="演练-A")
    act(lead, "submit")
    act(peer, "review", approve=True, note="已核对三个就绪项和操作手册")
    launch = act(lead, "begin", proof="变更-A")
    until = instant(launch["state"]["batches"][0]["until"])
    remaining = (until - instant(launch["ctx"]["now"])).total_seconds()
    if remaining > 0:
        # One real second in the lab only. Do not weaken the business clock.
        advance(min(1.1, remaining + 0.01))
    act(lead, "observe", requests=500, failures=0, latency=180, proof="观测-A")
    act(peer, "accept", approve=True, note="实操记录与窗口一致", proof="验收-A")
    act(lead, "handoff", duty="工作日联系服务台，夜间按值班表", outstanding="无")
    result = act(peer, "receive", approve=True, note="值班同事已明确", proof="接班-A")
    assert result["state"]["phase"] == "accepted"
    return result


class Ledger:
    def __init__(self, units=2, *, linked=True, empty=False):
        self.state = {}
        self.now = NOW
        self.tickets = {x: "sensitive-" + x for x in ("admin", "editor", "ops")}
        self.scope = "SG"
        self.pilot = {"title": "试验组", "stamp": "pilot-a"}
        if not empty:
            if linked:
                self.send(
                    "admin",
                    {
                        "action": "import_pilot",
                        "stamp": "pilot-a",
                        "units": units,
                        "reviewer": "editor",
                    },
                )
            else:
                self.send(
                    "admin",
                    {
                        "action": "start",
                        "title": "独立站点交付",
                        "units": units,
                        "reviewer": "editor",
                    },
                )

    def ctx(self, who="admin"):
        return {
            "actor": who,
            "space": "test-space",
            "region": self.scope,
            "project": "project",
            "basis": "root",
            "editors": list(self.tickets),
            "admins": ["admin"],
            "_tickets": self.tickets,
            "_source": {"title": "独立项目"},
            "_pilot": self.pilot,
            "now": self.now,
        }

    def get(self, who="admin"):
        ctx = self.ctx(who)
        state = api.visible(ctx, self.state)
        view = {
            "ctx": {k: v for k, v in ctx.items() if not k.startswith("_")},
            "state": state,
            "examples": api.examples(ctx, state),
        }
        assert "sensitive-" not in str(view)
        return view

    def send(self, who, cmd):
        original = deepcopy(self.state)
        try:
            result = api.run(self.ctx(who), self.state, cmd)
        except ValueError:
            assert self.state == original
            raise
        assert not result["executed"] and "sensitive-" not in str(result)
        return {**self.get(who), "result": result}

    def act(self, action, who="admin", batch=1, **params):
        fields = api.COMMANDS[action].split()
        if "batch" in fields:
            params["batch"] = batch
        if "stamp" in fields and "stamp" not in params:
            visible = self.get(who)["state"]
            params["stamp"] = (
                visible["batches"][batch - 1] if "batch" in fields else visible
            )["stamp"]
        if "proof" in fields and "proof" not in params:
            params["proof"] = "proof-" + str(len(self.state["audit"]))
        return self.send(who, {"action": action, **params})

    def add(self, name="试点", count=2, owner="admin"):
        self.act("batch", name=name, count=count, owner=owner)

    def ready(self, idx=1, start=EARLY, end=END):
        self.act("schedule", batch=idx, start=start, end=end)
        self.act(
            "plan",
            batch=idx,
            version="V2",
            fallback="V1",
            procedure="读取冷备，抽查关键记录",
            rto=300,
        )
        self.act(
            "threshold", batch=idx, seconds=60, minimum=100, error_bps=100, p95_ms=400
        )
        for item in api.CHECKS:
            self.act("check", batch=idx, item=item, passed=True)
        self.act("training", batch=idx, expected=6, qualified=6)
        self.act("drill", batch=idx, success=True, elapsed=50)

    def release(self, batch=1):
        self.act("submit", batch=batch)
        self.act("review", "editor", batch=batch, approve=True, note="窗口已核实")

    def begin(self):
        self.add()
        self.ready()
        self.release()
        self.act("begin")
        return self

    def advance(self, seconds=60):
        self.now = (instant(self.now) + timedelta(seconds=seconds)).isoformat()

    def measure(self, requests=100, failures=1, latency=400):
        self.act("observe", requests=requests, failures=failures, latency=latency)
        return self.batch()

    def batch(self):
        return self.get()["state"]["batches"][0]

    def recover(self):
        self.act("stop", reason="归属错位")
        self.act("rollback", version="V1", elapsed=100)

    def accept(self):
        self.advance()
        self.measure()
        self.act("accept", "editor", approve=True, note="确认")
        return self


def test_1200_pilot_link_and_independent_path():
    lab = Ledger(empty=True)
    with pytest.raises(ValueError):
        lab.act("import_pilot", stamp="old", units=2, reviewer="editor")
    lab.pilot = None
    assert not any(x["cmd"]["action"] == "import_pilot" for x in lab.get()["examples"])
    with pytest.raises(ValueError):
        lab.act("import_pilot", stamp="pilot-a", units=2, reviewer="editor")
    assert Ledger().get()["state"]["source"] == "试验组"
    assert not Ledger(linked=False).get()["state"]["source"]


def test_1201_separate_operators_from_service_reviewers():
    lab = Ledger(empty=True)
    for who, other in [
        ("admin", "admin"),
        ("admin", "stranger"),
        ("admin", None),
        ("editor", "admin"),
    ]:
        with pytest.raises(ValueError):
            lab.act("start", who, title="独立", units=2, reviewer=other)
    lab = Ledger()
    for uid in ("editor", "guest", None):
        with pytest.raises(ValueError):
            lab.add(owner=uid)
    lab.add(owner="ops")
    with pytest.raises(ValueError):
        lab.act("training", expected=2, qualified=2)
    lab.act("training", "ops", expected=2, qualified=2)


def test_1202_allocate_consecutive_site_intervals():
    lab = Ledger(units=7)
    lab.add("A", 2)
    for name, count in [("a", 2), ("Ａ", 1), ("B", 6), ("C", True)]:
        with pytest.raises(ValueError):
            lab.add(name, count)
    assert lab.get()["state"]["remaining"] == 5
    lab.add("B", 5)
    assert [(b["first"], b["count"]) for b in lab.get()["state"]["batches"]] == [
        (1, 2),
        (3, 5),
    ]


def test_1203_changing_fallback_requires_another_drill():
    lab = Ledger()
    lab.add()
    lab.ready()
    for fallback in ("V2", "ｖ２"):
        with pytest.raises(ValueError):
            lab.act("plan", version="V2", fallback=fallback, procedure="还原", rto=1)
    lab.act("plan", version="V2", fallback="V0", procedure="还原", rto=1)
    assert "drill" not in lab.batch()
    with pytest.raises(ValueError):
        lab.act("submit")


def test_1204_readiness_reference_and_negative_result():
    lab = Ledger()
    lab.add()
    lab.ready()
    lab.act("check", item="备份", passed=False, proof="BACKUP-01")
    assert "备份未就绪" in lab.batch()["blockers"]
    with pytest.raises(ValueError):
        lab.act("check", item="备份", passed=True, proof="backup-01")
    lab.act("check", item="备份", passed=True, proof="backup-02")
    assert not lab.batch()["blockers"]


def test_1205_practical_training_gaps():
    lab = Ledger()
    lab.add()
    with pytest.raises(ValueError):
        lab.act("training", expected=4, qualified=5)
    lab.act("training", expected=4, qualified=2)
    assert lab.batch()["training"]["missing"] == 2
    assert "还有 2 人未通过实操" in lab.batch()["blockers"]


def test_1206_blackouts_exclude_both_directions():
    lab = Ledger()
    lab.add()
    lab.act("blackout", start=END, end=LATE, reason="月结")
    with pytest.raises(ValueError):
        lab.act("schedule", start=NOW, end=LATE)
    lab.act("schedule", start=NOW, end=END)
    with pytest.raises(ValueError):
        lab.act("blackout", start=NOW, end=END, reason="重复")
    lab.act("unblock", index=1, reason="月结已完成")
    assert not lab.get()["state"]["blackouts"]


def test_1207_conflicts_compare_instants_not_strings():
    lab = Ledger()
    lab.add("甲", 1)
    lab.add("乙", 1)
    lab.act("schedule", start=NOW, end=END)
    for start in ("2031-05-01T21:30:00+08:00", "2031-05-01T14:00:00"):
        with pytest.raises(ValueError):
            lab.act("schedule", batch=2, start=start, end=LATE)
    lab.act("schedule", batch=2, start="2031-05-01T22:00:00+08:00", end=LATE)
    assert len(lab.state["batches"]) == 2


def test_1208_shift_invalidates_previously_reviewed_snapshot():
    lab = Ledger()
    lab.add()
    lab.ready()
    lab.act("submit")
    old = lab.batch()["stamp"]
    lab.act("review", "editor", approve=True, note="同意")
    lab.act("schedule", start=NOW, end=END)
    assert lab.batch()["phase"] == "draft"
    with pytest.raises(ValueError):
        lab.act("begin")
    lab.act("submit")
    with pytest.raises(ValueError):
        lab.act("review", "editor", stamp=old, approve=True, note="重复")


def test_1209_measurement_limits_are_bounded():
    lab = Ledger()
    lab.add()
    base = {"minimum": 5, "seconds": 60, "error_bps": 100, "p95_ms": 900}
    for key, v in [
        ("minimum", 0),
        ("seconds", False),
        ("error_bps", 10000),
        ("p95_ms", 0),
    ]:
        with pytest.raises(ValueError):
            lab.act("threshold", **{**base, key: v})
    lab.act("threshold", **base)
    assert lab.batch()["threshold"] == base


def test_1210_rehearsal_needs_success_and_recovery_objective():
    lab = Ledger()
    lab.add()
    lab.ready()
    for success, elapsed in [(True, 301), (False, 2)]:
        lab.act("drill", success=success, elapsed=elapsed)
        assert not lab.batch()["drill"]["passed"]
    lab.act("drill", success=True, elapsed=300)
    assert lab.batch()["drill"]["passed"]


def test_1211_readiness_blocks_uncovered_sites_and_short_window():
    lab = Ledger()
    lab.add(count=1)
    lab.ready()
    with pytest.raises(ValueError):
        lab.act("submit")
    lab.add("乙", 1)
    lab.act("schedule", start=NOW, end="2031-05-01T13:01:00Z")
    with pytest.raises(ValueError):
        lab.act("submit")
    lab.act("schedule", start=NOW, end=END)
    lab.act("submit")
    assert lab.batch()["phase"] == "submitted"


def test_1212_release_is_independent_and_can_be_returned():
    lab = Ledger()
    lab.add()
    lab.ready()
    lab.act("submit")
    with pytest.raises(ValueError):
        lab.act("review", approve=True, note="自批")
    lab.act("review", "editor", approve=False, note="窗口太窄")
    assert lab.batch()["changes"][-1]["note"] == "窗口太窄"
    lab.release()
    assert lab.batch()["phase"] == "approved"


def test_1213_only_operator_in_window_after_prior_acceptance():
    lab = Ledger()
    lab.add("甲", 1)
    lab.add("乙", 1)
    lab.ready()
    lab.ready(2, END, LATE)
    lab.release()
    lab.release(2)
    with pytest.raises(ValueError):
        lab.act("begin", batch=2)
    with pytest.raises(ValueError):
        lab.act("begin", "ops")
    lab.act("begin")
    lab.now = END
    with pytest.raises(ValueError):
        lab.act("begin", batch=2)
    assert "前批尚未验收" in lab.get()["state"]["batches"][1]["wait"]


def test_1214_active_traffic_and_soak_are_both_required():
    lab = Ledger().begin()
    assert lab.measure()["phase"] == "observing"
    lab.advance()
    assert lab.measure(0, 0, 0)["phase"] == "observing"
    assert lab.measure(99, 0)["phase"] == "observing"
    assert lab.measure()["phase"] == "measured"
    lab.now = END
    assert lab.batch()["phase"] == "timeout"
    with pytest.raises(ValueError):
        lab.act("accept", "editor", approve=True, note="晚签")
    lab.act("rollback", version="V1", elapsed=80)


def test_1215_stop_on_error_or_latency_even_with_thin_traffic():
    for requests, failed, latency in [(99, 1, 20), (100, 0, 401)]:
        lab = Ledger().begin()
        assert lab.measure(requests, failed, latency)["phase"] == "halted"
        with pytest.raises(ValueError):
            lab.measure()
    lab = Ledger().begin()
    lab.advance()
    assert lab.measure()["phase"] == "measured"


def test_1216_manual_emergency_stop_prevents_accept():
    lab = Ledger().begin()
    lab.advance()
    lab.measure()
    lab.act("stop", "editor", reason="跨站点错误")
    assert lab.batch()["incident"] == "跨站点错误"
    with pytest.raises(ValueError):
        lab.act("accept", "editor", approve=True, note="忽略故障")


def test_1217_record_rollback_without_hiding_overdue_result():
    lab = Ledger().begin()
    lab.act("stop", reason="服务不可用")
    with pytest.raises(ValueError):
        lab.act("rollback", version="V9", elapsed=45)
    lab.act("rollback", version="V1", elapsed=450)
    assert lab.batch()["restores"][-1]["overdue"]


def test_1218_independent_recovery_confirmation():
    lab = Ledger().begin()
    lab.recover()
    with pytest.raises(ValueError):
        lab.act("recheck", approve=True, note="自验")
    lab.act("recheck", "editor", approve=False, note="备库仍异常")
    assert lab.batch()["phase"] == "halted"
    lab.act("rollback", version="V1", elapsed=150)
    lab.act("recheck", "editor", approve=True, note="恢复")
    assert len(lab.batch()["restores"]) == 2


def test_1219_restart_preserves_prior_attempt_but_requires_fresh_proofs():
    lab = Ledger().begin()
    lab.recover()
    with pytest.raises(ValueError):
        lab.act("restart", remedy="未复验")
    lab.act("recheck", "editor", approve=True, note="恢复")
    lab.act("restart", remedy="修订配置和依赖")
    item = lab.batch()
    assert item["phase"] == "draft" and item["attempt"] == 2
    assert item["history"][0]["incident"] == "归属错位"
    assert not item.get("threshold") and not item["checks"]
    with pytest.raises(ValueError):
        lab.act(
            "check",
            item="备份",
            passed=True,
            proof=item["history"][0]["restore"]["proof"],
        )


def test_1220_acceptance_requires_latest_observation_and_new_evidence():
    lab = Ledger().begin()
    lab.advance()
    old = lab.measure()["stamp"]
    lab.measure(101)
    with pytest.raises(ValueError):
        lab.act("accept", "editor", stamp=old, approve=True, note="依据过期")
    with pytest.raises(ValueError):
        lab.act("accept", approve=True, note="本人")
    lab.act("accept", "editor", approve=False, note="样本有误")
    with pytest.raises(ValueError):
        lab.act("accept", "editor", approve=True, note="原样")
    lab.measure()
    lab.act("accept", "editor", approve=True, note="补件通过")
    assert lab.batch()["phase"] == "accepted"


def test_1221_exposure_counts_across_two_batches():
    lab = Ledger(units=5)
    lab.add("甲", 2)
    lab.add("乙", 3)
    lab.ready()
    lab.ready(2, END, LATE)
    lab.release()
    lab.release(2)
    lab.act("begin")
    lab.accept()
    lab.now = END
    lab.act("begin", batch=2)
    lab.act("stop", batch=2, reason="异常")
    lab.act("rollback", batch=2, version="V1", elapsed=120)
    report = lab.get()["state"]
    assert (report["completed"], report["risk"], report["awaiting_restore_check"]) == (
        2,
        3,
        3,
    )


def test_1222_only_all_accepted_batches_can_hand_over():
    lab = Ledger().begin()
    with pytest.raises(ValueError):
        lab.act("handoff", duty="一线", outstanding="待查")
    lab.accept()
    lab.act("handoff", duty="热线值班", outstanding="夜班重点观察")
    assert not api.bridge(lab.ctx(), lab.state)
    lab.act("receive", "editor", approve=False, note="缺负责人")
    assert lab.get()["state"]["phase"] == "active"
    assert lab.state["handoffs"][0]["review"]["note"] == "缺负责人"


def test_1223_service_receipt_is_scoped_and_read_only():
    lab = Ledger(empty=True)
    integration(lab.send, lab.get, advance=lab.advance)
    ref = api.bridge(lab.ctx(), lab.state)
    assert ref["units"] == ref["batches"] == 1
    before = deepcopy(lab.state)
    result = lab.act("receipt")["result"]["receipt"]
    assert result["waves"][0]["measured"]["requests"] == 500
    assert "proof" not in str(result) and "duty" not in str(result)
    assert before == lab.state
    with pytest.raises(ValueError):
        lab.act("receipt", stamp="stale")


def test_1224_upstream_or_grant_drift_stops_handoff():
    lab = Ledger(empty=True)
    integration(lab.send, lab.get, advance=lab.advance)
    stamp = api.bridge(lab.ctx(), lab.state)["stamp"]
    lab.pilot["stamp"] = "renewed"
    assert lab.get()["state"] == {"phase": "stale"} and not api.bridge(
        lab.ctx(), lab.state
    )
    with pytest.raises(ValueError):
        lab.act("receipt", stamp=stamp)
    lab.pilot["stamp"] = "pilot-a"
    lab.tickets["editor"] = "new"
    assert not api.bridge(lab.ctx(), lab.state)
    lab.act("withdraw", reason="重新检查")
    assert lab.get()["state"]["archived"] == 1
    lab.act("start", units=1, title="重建", reviewer="editor")
    assert lab.state["cycle"] == 2 and not api.bridge(lab.ctx(), lab.state)
    with pytest.raises(ValueError):
        lab.act("receipt", stamp=stamp)


def test_reject_wrong_project_extra_fields_and_maintenance():
    lab = Ledger()
    with pytest.raises(ValueError):
        lab.act("batch", name="甲", count=2, owner="admin", stamp="伪造")
    with pytest.raises(ValueError):
        api.run(
            {**lab.ctx(), "readonly": True},
            lab.state,
            {"action": "withdraw", "reason": "停用"},
        )
    lab.scope = "UK"
    with pytest.raises(ValueError):
        lab.get()
    with pytest.raises(ValueError):
        lab.act("withdraw", reason="停用")


def test_draft_undo_cannot_erase_prior_release_or_reuse_reference():
    lab = Ledger()
    lab.add("甲", 1)
    lab.add("乙", 1)
    lab.act("check", batch=2, item="环境", passed=True, proof="old")
    with pytest.raises(ValueError):
        lab.act("undo_batch", batch=1, reason="越序")
    lab.act("undo_batch", batch=2, reason="错选分支")
    assert lab.get()["state"]["remaining"] == 1
    lab.add("丙", 1)
    with pytest.raises(ValueError):
        lab.act("check", batch=2, item="环境", passed=True, proof="old")
    lab.ready()
    lab.release()
    with pytest.raises(ValueError):
        lab.act("undo_batch", batch=2, reason="不能改变已批范围")


def test_new_operator_must_reconfirm_the_evidence_before_proceeding():
    lab = Ledger()
    lab.add()
    lab.ready()
    lab.release()
    with pytest.raises(ValueError):
        lab.act("reassign", owner="editor", reason="与复核冲突")
    lab.act("reassign", owner="ops", reason="轮岗")
    assert lab.batch()["phase"] == "draft" and not lab.batch()["checks"]
    assert not any(k in lab.batch() for k in ("drill", "training", "submitted"))
    with pytest.raises(ValueError):
        lab.act("begin", "ops")
    with pytest.raises(ValueError):
        lab.act("check", "admin", item="环境", passed=True)
    lab.act("check", "ops", item="环境", passed=True)


def test_target_change_resets_training_and_safety_checks():
    lab = Ledger()
    lab.add()
    lab.ready()
    lab.act("plan", version="V3", fallback="V2", procedure="核查账户", rto=120)
    assert not lab.batch()["checks"] and "training" not in lab.batch()
    with pytest.raises(ValueError):
        lab.act("submit")


def test_expired_pilot_never_appears_as_a_valid_start_or_handoff():
    lab = Ledger(empty=True)
    lab.pilot.update(expires=END, limits="仅甲方试用")
    assert lab.get()["state"]["pilot"]["limits"] == "仅甲方试用"
    integration(lab.send, lab.get, advance=lab.advance)
    lab.now = END
    assert lab.get()["state"] == {"phase": "stale"} and not api.bridge(
        lab.ctx(), lab.state
    )
    lab.act("withdraw", reason="已到期")
    assert all(
        entry["cmd"]["action"] != "import_pilot" for entry in lab.get()["examples"]
    )


def test_receipt_unavailable_before_its_own_timestamp():
    lab = Ledger(empty=True)
    integration(lab.send, lab.get, advance=lab.advance)
    seal = api.bridge(lab.ctx(), lab.state)
    assert seal and not api.bridge(lab.ctx("outsider"), lab.state)
    lab.advance(-120)
    assert not api.bridge(lab.ctx(), lab.state)
    assert lab.get()["state"] == {"phase": "stale"}
    with pytest.raises(ValueError):
        lab.act("withdraw", reason="时间回拨")
    with pytest.raises(ValueError):
        lab.act("receipt", stamp=seal["stamp"])
    lab.advance(120)
    assert api.bridge(lab.ctx(), lab.state) == seal


def test_change_window_must_fit_entirely_inside_technical_approval():
    lab = Ledger()
    lab.pilot["expires"] = END
    lab.add()
    with pytest.raises(ValueError):
        lab.ready(start=END, end=LATE)
    options = lab.get()["examples"]
    window = next(x["cmd"] for x in options if x["cmd"]["action"] == "schedule")
    assert instant(window["end"]) == instant(END)
    lab.ready()
