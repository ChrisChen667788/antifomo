"""Independent decisions, authorization renewal, recommendation boundaries."""

import json
from copy import deepcopy
from threading import Event

import enterprise_actions as api
import enterprise_chain as chain
import enterprise_library as library
import enterprise_order as local
import enterprise_order_trial as trial
import pytest
from enterprise_quality import Circuit
from test_enterprise_library import live
from test_enterprise_ops import OTHER, OWNER, SOURCE, WORKER, context, later


def make():
    c = context()
    c.update(names={OWNER: "主管", WORKER: "执行人", OTHER: "同事"}, _source=SOURCE)
    c["editors"].append(OTHER)
    c["_tickets"][OTHER] = "x" * 64
    c = chain.linked(c, {k: (0, {}) for k in chain.FIELD_LEVEL})
    s = {}
    return c, s


class Case:
    def __init__(self, *, active=False):
        self.c, self.s = make()
        self.id = self.delegate("核对验收单")["id"]
        if active:
            self.act("claim")

    def delegate(self, title, due=1000):
        s = self.c["_milestones"]["success"]
        return api.run(
            self.c,
            self.s,
            {
                "action": "delegate",
                "stamp": s["stamp"],
                "stage": s["module"],
                "owner": WORKER,
                "title": title,
                "due": later(self.c, due)["now"],
            },
        )

    def act(self, action, who=WORKER, **kw):
        row = self.s["tasks"][self.id]
        cmd = {"action": action, "version": row["version"], "id": self.id}
        return api.run(dict(self.c, actor=who), self.s, cmd | kw)

    def reject(self, *args, **kw):
        s = deepcopy(self.s)
        with pytest.raises(ValueError):
            self.act(*args, **kw)
        assert self.s == s

    def show(self):
        return api.visible(self.c, self.s)["items"][0]


def test_1025_scope_and_revoked_receipt():
    lab = Case()
    with pytest.raises(ValueError):
        api.summary(dict(lab.c, region="UK"), lab.s)
    with pytest.raises(ValueError):
        api.summary(dict(lab.c, actor="external"), lab.s)
    lab.c["_tickets"].pop(WORKER)
    assert "核对验收单" not in str(api.summary(lab.c, lab.s))


def test_1026_server_derived_stages():
    c, s = make()
    stages = api.visible(c, s)["stages"]
    assert [v["module"] for v in stages] == list(api.LABELS)
    assert all(not v["started"] and v["hint"] for v in stages)
    assert len({v["stamp"] for v in stages}) == 7


def test_1027_due_order_exact_boundary():
    lab = Case()
    lab.delegate("短期跟进", due=1)
    lab.delegate("长期跟进", due=86401)
    assert [t["priority"] for t in api.visible(lab.c, lab.s)["queue"]] == [
        "24 小时内",
        "24 小时内",
        "计划中",
    ]
    lab.c = later(lab.c, 1)
    assert lab.show()["priority"] == "已逾期"
    assert lab.show()["title"] == "短期跟进"


def test_1028_filters_on_public_read_model():
    lab = Case()
    c = lab.c | {"actor": WORKER}
    (task,) = api.visible(c, lab.s)["queue"]
    assert (
        task["mine"]
        and task["here"]
        and task["status"] == "待认领"
        and task["project_title"] == SOURCE["title"]
    )
    assert not api.visible(lab.c, lab.s)["queue"][0]["mine"]


def test_1029_no_remote_edit():
    lab = Case()
    p, s = make()
    p["project"] = OTHER
    p["_portfolio"] = {"projects": [api.summary(lab.c, lab.s)], "limited": True}
    visible = api.visible(p, s)
    assert visible["limited"] and not visible["queue"][0]["here"]
    assert visible["queue"][0]["project"] == lab.c["project"]
    assert not any(e["cmd"].get("id") == lab.id for e in api.examples(p, visible))
    with pytest.raises(ValueError):
        api.run(p, s, {"action": "claim", "id": lab.id, "version": 1})


def test_1030_delegate_separation():
    lab = Case()
    with pytest.raises(ValueError):
        lab.delegate("核对验收单")
    t = lab.show()
    assert t["owner"] == WORKER and t["reviewer"] == OWNER
    spec = api.examples(lab.c, api.visible(lab.c, lab.s))[0]["cmd"]
    for patch in ({"owner": OWNER}, {"stamp": "forged"}, {"owner": "other"}):
        with pytest.raises(ValueError):
            api.run(lab.c, lab.s, spec | patch)
    with pytest.raises(ValueError):
        api.run(lab.c | {"actor": WORKER}, lab.s, spec)


def test_1031_return_and_reassign():
    lab = Case()
    lab.reject("claim", OTHER)
    lab.reject("return_work", reason="")
    lab.act("return_work", reason="需要交付同事")
    lab.reject("claim")
    assert lab.show()["mine"]
    lab.act("move", OWNER, owner=OTHER, reason="转交", due=later(lab.c, 2000)["now"])
    lab.reject("claim")
    lab.act("claim", OTHER)
    assert lab.show()["phase"] == "active"


@pytest.mark.parametrize("ok", [True, False])
def test_1032_defer_not_self_approved(ok):
    lab = Case(active=True)
    old = lab.show()["due"]
    new = later(lab.c, 9000)["now"]
    lab.act("delay", due=new, reason="等待签收")
    assert lab.show()["due"] == old and lab.show()["status"] == "待复核"
    assert "等待签收" not in str(api.visible(dict(lab.c, actor=OTHER), lab.s))
    lab.reject("settle", approve=True, note="本人确认")
    lab.reject("submit_work", proof="1" * 64, result="不能提前提交")
    lab.act("settle", OWNER, approve=ok, note="复核时间")
    assert lab.show()["due"] == (new if ok else old)
    lab.reject("settle", OWNER, approve=True, note="重复")


def test_1033_escalate_once():
    lab = Case()
    lab.reject("escalate", reason="提前")
    lab.c = later(lab.c, 1100)
    lab.act("escalate", OWNER, reason="已超时")
    assert lab.show()["escalated"]
    lab.reject("escalate", reason="重复")


def test_1034_completion_proof():
    lab = Case(active=True)
    lab.reject("submit_work", proof="raw", result="无摘要")
    lab.reject("submit_work", OWNER, proof="1" * 64, result="错误身份")
    lab.act("submit_work", proof="1" * 64, result="签收完成")
    assert lab.show()["receipt"] == "1" * 64
    public = api.visible(dict(lab.c, actor=OTHER), lab.s)
    assert "1" * 64 not in str(public) and "签收完成" not in str(public)
    lab.reject("inspect", OWNER, approve=True, proof="1" * 64, note="复用提交凭证")


def test_1035_resubmit_and_independent_acceptance():
    lab = Case(active=True)
    lab.act("submit_work", proof="1" * 64, result="提交")
    lab.reject("inspect", approve=True, proof="2" * 64, note="自批")
    lab.act("inspect", OWNER, approve=False, proof="2" * 64, note="少一张凭据")
    lab.act("submit_work", proof="3" * 64, result="补齐")
    lab.act("inspect", OWNER, approve=True, proof="4" * 64, note="验收")
    assert len(lab.act("history")["history"]) == 6
    assert lab.show()["phase"] == "closed" and not api.summary(lab.c, lab.s)["tasks"]
    lab.c["basis"] = "updated"
    assert not api.summary(lab.c, lab.s)["tasks"]
    lab.reject("history")


@pytest.mark.parametrize("cause", ["stage", "grant", "project"])
def test_1036_explicit_rebase(cause):
    lab = Case(active=True)
    if cause == "grant":
        lab.c["_tickets"][WORKER] = "renewed"
    if cause == "project":
        lab.c["basis"] = "updated"
    if cause == "stage":
        lab.c["_milestones"]["success"]["stamp"] = "different"
    lab.reject("history")
    lab.reject("submit_work", result="stale", proof="a" * 64)
    assert lab.show()["owner"] is None and lab.show()["phase"] == "stale"
    params = {
        "owner": OTHER,
        "title": "新核对",
        "due": later(lab.c, 5000)["now"],
        "reason": "重新核准",
    }
    lab.reject("rebase", OWNER, stamp="old", **params)
    lab.act(
        "rebase",
        OWNER,
        title="新核对",
        stamp=lab.c["_milestones"]["success"]["stamp"],
        owner=OTHER,
        due=later(lab.c, 5000)["now"],
        reason="重新核准",
    )
    lab.reject("claim")
    lab.act("claim", OTHER)
    assert len(lab.act("history", OTHER)["history"]) == 2
    assert lab.show()["title"] == "新核对"


def test_1037_handover_is_personal():
    lab = Case()
    view = api.run(dict(lab.c, actor=WORKER), lab.s, {"action": "handover"})["handover"]
    assert len(view["open"]) == 1 and view["internal_only"]
    assert not api.run(lab.c, lab.s, {"action": "handover"})["handover"]["open"]
    assert "ticket" not in json.dumps(view) and "proof" not in json.dumps(view)


def test_1038_version_and_history():
    lab = Case(active=True)
    lab.reject("return_work", version=1, reason="过期")
    lab.reject("history", OTHER)
    lab.act("submit_work", result="核对", proof="b" * 64)
    assert "proof" not in str(lab.act("history", OWNER))


def test_1039_workload():
    lab = Case(active=True)
    lab.delegate("第二项", due=2000)
    lab.act("submit_work", result="证据齐全", proof="b" * 64)
    lab.c = later(lab.c, 1100)
    by = {v["name"]: v for v in api.visible(lab.c, lab.s)["load"]}
    assert by["主管"] == {"name": "主管", "total": 1, "late": 1, "review": 1}
    assert by["执行人"]["total"] == 1 and not by["执行人"]["late"]


def evidence():
    return {
        "citations": [
            {"key": k, "stamp": k * 64, "quote": "核实" + k, "advice": "private"}
            for k in "ab"
        ]
    }


def test_1040_explicit_and_bound():
    c, s, _ = live()
    emitted = []

    def probe(payload):
        emitted.append(payload)
        return {
            "stamp": payload["stamp"],
            "selection": [payload["citations"][0]["key"]],
        }

    c.update(_ranker=probe, _generation=10)
    criteria = {
        "query": "关单",
        "role": "服务",
        "limit": 5,
        "sector": "",
        "budget": 4096,
        "reserve": 512,
    }
    pack = library.run(c, s, dict(action="pack_cards", **criteria))
    base = criteria | {"stamp": pack["stamp"]}
    with pytest.raises(ValueError):
        library.run(c, s, dict(action="local_rank", **base))
    for keys in ([], ["foreign"]):
        with pytest.raises(ValueError):
            library.run(c, s, dict(action="order_selected", keys=keys, **base))
    assert not emitted
    key = pack["citations"][0]["key"]
    with pytest.raises(ValueError):
        library.run(
            c,
            s,
            dict(
                action="order_selected", keys=[key], **(base | {"query": "关单要什么"})
            ),
        )
    assert not emitted
    res = library.run(c, s, dict(action="order_selected", keys=[key], **base))
    assert res["route"] == "review" and set(emitted[0]["citations"][0]) == {
        "key",
        "quote",
    }
    assert not res["approved"]
    minimal = local.selected(evidence(), "问题", ["a"], 1024, 128)
    request = local.request_body(
        local.wire(local.payload("问题", minimal["citations"])), 1
    )
    assert request["model"] == local.NAME and request["stream"] is False
    assert minimal["bytes"] == len(json.dumps(request, ensure_ascii=False).encode())
    assert "private" not in str(minimal) and len(minimal["citations"]) == 1
    with pytest.raises(ValueError):
        local.selected(evidence(), "问题", ["a"], minimal["bytes"] + 127, 128)


def test_1041_disabled_and_bad_pin(monkeypatch):
    monkeypatch.delenv("AF_ORDER_ENABLED", raising=False)
    assert local.configured() is None
    monkeypatch.setenv("AF_ORDER_ENABLED", "1")
    monkeypatch.setenv("AF_ORDER_DIGEST", "not-a-pin")
    with pytest.raises(ValueError):
        local.configured()


def test_1042_strict_answer():
    p = local.selected(evidence(), "问题", ["a", "b"], 4096, 512)

    def read(text):
        return local.decode(
            {
                "model": local.NAME,
                "done": True,
                "message": {"role": "assistant", "content": text},
            },
            p,
        )

    assert read('{"answer":"B"}')["selection"] == ["b", "a"]
    for text in (
        '{"answer":"A","text":"other"}',
        '{"answer":"C"}',
        '{"answer":"B","answer":"A"}',
        '{"answer":0}',
    ):
        with pytest.raises(ValueError):
            read(text)


def test_1043_bounded_worker_and_fallback():
    p = local.selected(evidence(), "问题", ["a", "b"], 4096, 512)
    gate = Circuit(deadline=0.02, cooldown=10)
    wait = Event()
    try:
        r = local.order(p, lambda _: wait.wait(3), circuit=gate)
        assert r["reason"] == "timeout" and r["items"] == p["citations"]
        assert local.order(p, None)["reason"] == "not_configured"
        assert local.order(p, lambda _: None, circuit=gate)["reason"] == "cooldown"
    finally:
        wait.set()


def test_1044_control_set():
    r = trial.evaluate()
    assert r["positive"] == 36 and len(r["cases"]) == 40 and r["choices"] >= 8
    assert {x["role"] for x in r["cases"]} == {"服务", "交付", "售前", "销售"}
    assert not r["negative_false_use"] and r["rules"] == r["final"]


def test_1045_report_no_silent_pass():
    r = trial.evaluate()
    assert not r["manual_retest"] and not r["auto_enable"] and r["hold"]
    for k, v in [
        ("final", "fake"),
        ("latency_ms", -1),
        ("expected", "wrong"),
        ("candidates", []),
    ]:
        cases = deepcopy(r["cases"])
        cases[0][k] = v
        with pytest.raises(ValueError):
            trial.assess(cases)
