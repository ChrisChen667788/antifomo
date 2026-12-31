"""Synthetic estimate assertions. The same integration() runs through the HTTP API."""

from copy import deepcopy

import pytest

import enterprise_estimate as estimate

NOW = "2030-01-01T00:00:00Z"
SCOPE = {
    "title": "报告变更",
    "stamp": "scope-a",
    "expires": "2030-03-02T00:00:00Z",
    "items": [{"id": "line-1", "title": "增加站点"}, {"id": "line-2", "title": "日报"}],
}
PRICE = {
    "role": "现场工程师",
    "quarters": 16,
    "rate": 50000,
    "cost_rate": 25000,
    "fee": 0,
    "expense": 0,
    "discount": 0,
    "justification": "",
}
TERMS = {
    "payment": "验收后按次结算，未含税",
    "requires": "提供隔离环境",
    "excludes": "不含生产扩容",
}
APPROVAL = {"note": "核对折后金额及条件", "reference": "授权-001"}
DELIVERY = {"reference": "送达-001"}
ACCEPTANCE = {"reference": "认可-001", "total": 400000}


def integration(send, get):
    """Two people, no networked quotation service or real receipt."""

    def act(action, who="editor", **updates):
        entry = next(
            e["cmd"] for e in get(who)["examples"] if e["cmd"]["action"] == action
        )
        return send(who, {**entry, **updates})

    first = act("start", reviewer=get("admin")["ctx"]["actor"])
    assert len(first["state"]["items"]) == 2
    for item in first["state"]["items"]:
        act("price", item=item["id"], **PRICE)
    act("terms", **TERMS)
    act("submit")
    edition = first["state"]["edition"]
    act("approve", "admin", note=APPROVAL["note"], reference=f"授权-{edition:03d}")
    act("deliver", reference=f"送达-{edition:03d}")
    result = act("accept", total=400000, reference=f"认可-{edition:03d}")
    assert result["state"]["phase"] == "accepted"
    assert result["state"]["summary"]["total"] == 400000
    return result


class Desk:
    def __init__(self):
        self.s = {}
        self.c = {
            "space": "lab",
            "project": "synthetic",
            "basis": "project-a",
            "region": "LAB",
            "_scope": deepcopy(SCOPE),
            "admins": ["admin"],
            "editors": ["editor", "admin", "other"],
            "_tickets": {
                "editor": "secret-e",
                "admin": "secret-a",
                "other": "secret-o",
            },
            "now": NOW,
        }

    def ctx(self, who="editor"):
        return {**self.c, "actor": who}

    def get(self, who="editor"):
        ctx = self.ctx(who)
        state = estimate.visible(ctx, self.s)
        view = {
            "ctx": {k: v for k, v in ctx.items() if not k.startswith("_")},
            "state": state,
            "examples": estimate.examples(ctx, state),
        }
        assert "secret-" not in str(view) and "_grant" not in str(view)
        return view

    def send(self, who, cmd):
        result = estimate.run(self.ctx(who), self.s, cmd)
        assert result["submitted"] is False
        return {**self.get(who), "result": result}

    def do(self, action, who="editor", **kwargs):
        cmd = next(
            e["cmd"] for e in self.get(who)["examples"] if e["cmd"]["action"] == action
        )
        return self.send(who, {**cmd, **kwargs})["state"]

    def deny(self, action, who="editor", **kwargs):
        before = deepcopy(self.s)
        with pytest.raises(ValueError):
            self.send(who, {"action": action, **kwargs})
        assert self.s == before

    def start(self, **kwargs):
        return self.do("start", **kwargs)

    def row(self, item="line-1", **kwargs):
        return self.do("price", item=item, **(PRICE | kwargs))

    def draft(self, reviewer="admin", **kwargs):
        self.start(reviewer=reviewer)
        for i in ("line-1", "line-2"):
            self.row(i, **kwargs)
        return self.do("terms", **TERMS)

    def review(self):
        self.draft()
        return self.do("submit")["stamp"]

    def approved(self):
        self.review()
        return self.do("approve", "admin", **APPROVAL)["stamp"]

    def delivered(self):
        self.approved()
        return self.do("deliver", **DELIVERY)["stamp"]

    def bridge(self):
        return estimate.bridge(self.ctx(), self.s)

    def compare(self, d=0, o=0):
        before = deepcopy(self.s)
        result = self.send(
            "editor", {"action": "compare", "extra_discount": d, "overrun": o}
        )
        assert self.s == before
        return result["result"]["compare"]


@pytest.fixture
def q():
    return Desk()


def test_1325_only_current_scope(q):
    args = next(e["cmd"] for e in q.get()["examples"])
    q.c["_scope"] = None
    q.deny(**args)
    assert not q.get()["examples"]
    q.c["_scope"] = deepcopy(SCOPE)
    q.deny(**(args | {"stamp": "older"}))
    q.c["_scope"]["items"][1]["id"] = "Line-1"
    q.deny(**args)
    q.c["_scope"] = deepcopy(SCOPE)
    assert q.start()["items"] == SCOPE["items"]
    q.deny("price", item="outside", **PRICE)


def test_1326_one_currency_and_expiry(q):
    args = q.get()["examples"][0]["cmd"]
    for invalid in (
        {"currency": "JPY"},
        {"expires": NOW},
        {"expires": "2030-01-12"},
        {"expires": "2030-03-03T00:00:00Z"},
    ):
        q.deny(**(args | invalid))
    q.c["_scope"]["expires"] = "2031-01-01T00:00:00Z"
    q.deny(**(args | {"expires": "2030-04-02T00:00:00Z"}))
    assert q.start(currency="SGD")["currency"] == "SGD"
    q.deny("price", item="line-1", currency="EUR", **PRICE)


def test_1327_quarters_and_rate_rounding(q):
    q.start()
    x = q.row(quarters=3, rate=102, cost_rate=11)["summary"]["rows"]["line-1"]
    assert x["labor"] == 77 and x["labor_cost"] == 8
    for fail in (True, 0, 2.5, 40001):
        q.deny("price", item="line-1", **(PRICE | {"quarters": fail}))


def test_1328_once_per_item(q):
    q.start()
    x = q.row(fee=2100, expense=1800)["summary"]
    assert x["gross"] == 202100 and x["cost"] == 101800
    q.deny("price", item="line-1", **(PRICE | {"expense": -1}))


def test_1329_discount_before_cost(q):
    q.start()
    x = q.row(fee=5, discount=1000, justification="一次预付")["summary"]
    assert x["discount_value"] == 20001 and x["total"] == 180004 and x["cost"] == 100000
    for invalid in (1, 10000, 10001):
        q.deny("price", item="line-1", **(PRICE | {"discount": invalid}))


def test_1330_free_is_not_costless(q):
    x = q.draft(discount=10000, justification="补偿服务中断")["summary"]
    assert x["total"] == 0 and x["margin_tenths"] is None and x["profit"] == -200000
    assert "line-2 免费让步" in x["risks"]
    q.do("submit")
    q.do("approve", "admin", **APPROVAL)
    q.do("deliver", **DELIVERY)
    q.do("accept", reference="确认免单", total=0)
    assert q.bridge()["total"] == 0 and q.bridge()["cost"] == 200000


def test_1331_loss_not_hidden_by_positive_total(q):
    q.draft()
    x = q.row(expense=100001)["summary"]
    assert x["profit"] == 99999 and x["losses"] == ["line-1"]
    assert x["rows"]["line-1"]["profit"] == -1 and x["margin_tenths"] == 249


def test_1332_terms_separate_premises(q):
    q.start()
    q.deny("terms", **(TERMS | {"requires": "A-1", "excludes": "ａ１。"}))
    assert q.do("terms", **TERMS)["terms"] == TERMS


def test_1333_missing_recalculated(q):
    assert not q.draft()["missing"]
    x = q.do("remove", item="line-2")
    assert x["missing"] == ["日报"] and x["summary"]["total"] == 200000
    q.deny("submit")
    assert not q.row("line-2")["missing"]


def test_1334_additional_discount_compounds(q):
    q.draft(discount=1000, justification="预付")
    x = q.compare(d=500)
    assert x["scenario"]["total"] == 342000 and x["profit_delta"] == -18000
    assert "line-1 折扣超限" in x["scenario"]["risks"]


def test_1335_labor_overrun_only(q):
    q.draft(expense=4000)
    x = q.compare(o=1500)
    assert x["cost_delta"] == 30000 and x["scenario"]["total"] == 400000
    assert x["scenario"]["cost"] == 238000
    q.deny("compare", extra_discount=0, overrun=10001)


def test_1336_exact_admin_triggers(q):
    assert not q.draft("other", cost_rate=40000)["missing"]
    for change in (
        {"discount": 1001, "justification": "付款期变更"},
        {"cost_rate": 40001},
        {"fee": 49600000},
        {"discount": 10000, "justification": "减免"},
    ):
        state = q.row(**change)
        assert "须由另一位管理员复核" in state["missing"]
        q.deny("submit")
    q.row(discount=1000, justification="付款期变更")
    assert q.do("submit")["phase"] == "review"
    assert q.do("approve", "other", **APPROVAL)["phase"] == "approved"


def test_1337_reassign_without_self_review(q):
    q.draft("other", cost_rate=42000)
    for user in ("editor", "outsider", "other"):
        q.deny("assign", reviewer=user)
    assert not q.do("assign", reviewer="admin")["missing"]
    assert q.get("other")["state"]["restricted"]
    assert q.do("submit")["phase"] == "review"


def test_1338_freeze_quote(q):
    assert q.review()
    q.deny("price", item="line-1", **PRICE)
    q.deny("terms", **TERMS)
    q.deny("preview")
    assert q.bridge() is None


def test_1339_approval_bound_to_grant(q):
    stamp = q.review()
    for who in ("editor", "other"):
        q.deny("approve", who, stamp=stamp, **APPROVAL)
    q.deny("approve", "admin", stamp="previous", **APPROVAL)
    assert q.do("approve", "admin", **APPROVAL)["approval"]["by"] == "admin"
    assert q.bridge() is None


def test_1340_return_specific_row(q):
    stamp = q.review()
    q.deny("return", "admin", stamp=stamp, item="line-3", note="核算")
    x = q.do("return", "admin", item="line-2", note="日报漏算安装")
    assert x["revisions"][0]["total"] == 400000
    assert x["phase"] == "draft" and x["revisions"][0]["note"] == "日报漏算安装"
    q.row(fee=5200)
    q.deny("submit")


def test_1341_reprice_and_replay(q):
    stamp = q.review()
    q.do("return", "admin", item="", note="核实费用")
    q.deny("submit")
    x = q.row(fee=3000, expense=2000)
    assert x["difference"] == {
        "changed": ["line-1"],
        "price_delta": 3000,
        "cost_delta": 2000,
        "terms_changed": False,
    }
    assert q.do("submit")["stamp"] != stamp
    q.deny("approve", "admin", stamp=stamp, **APPROVAL)


def test_1342_customer_preview_has_no_cost(q):
    stamp = q.approved()
    x = q.send("editor", {"action": "preview"})["result"]["preview"]
    assert x["stamp"] == stamp and sum(v["total"] for v in x["items"]) == x["total"]
    for secret in (
        "rate",
        "cost",
        "reference",
        "approval",
        "profit",
        "授权-001",
        "现场工程师",
    ):
        assert secret not in str(x)
    q.deny("preview", "other")


def test_1343_delivery_is_manual(q):
    stamp = q.approved()
    q.deny("accept", stamp=stamp, currency="CNY", **ACCEPTANCE)
    q.deny("deliver", "admin", stamp=stamp, **DELIVERY)
    q.deny("deliver", stamp=stamp, reference="授权 ００１")
    assert q.do("deliver", **DELIVERY)["phase"] == "delivered"
    assert q.bridge() is None


def test_1344_dispute_invalidates_old_quote(q):
    stamp = q.delivered()
    x = q.do("dispute", reference="来函-02", note="变更付款条件")
    assert x["phase"] == "draft" and x["revisions"][-1]["kind"] == "客户异议"
    q.deny("preview")
    q.do("terms", **(TERMS | {"payment": "月结"}))
    assert q.do("submit")["stamp"] != stamp
    q.deny("approve", "admin", stamp=q.s["stamp"], **APPROVAL)
    q.do("approve", "admin", note="重新批准", reference="复核-02")
    q.do("deliver", reference="送达-02")
    q.deny("accept", stamp=stamp, currency="CNY", **ACCEPTANCE)


def test_1345_exact_receipt_amount(q):
    stamp = q.delivered()
    args = {"stamp": stamp, "currency": "CNY", **ACCEPTANCE}
    for change in (
        {"currency": "USD"},
        {"total": True},
        {"total": 399999},
        {"reference": "送达001"},
    ):
        q.deny("accept", **(args | change))
    assert q.do("accept", **ACCEPTANCE)["phase"] == "accepted"


def test_1346_bridge_and_minimal_handoff(q):
    integration(q.send, q.get)
    b = q.bridge()
    assert b == {
        "stamp": q.s["_seal"],
        "title": SCOPE["title"],
        "items": SCOPE["items"],
        "expires": q.s["expires"],
        "currency": "CNY",
        "total": 400000,
        "cost": 200000,
    }
    x = q.send("other", {"action": "brief"})["result"]["brief"]
    assert x == {k: v for k, v in b.items() if k != "cost"}
    b["items"].clear()
    assert len(q.bridge()["items"]) == 2


def test_1347_stale_source_grant_and_clock(q):
    q.c["now"] = "2030-01-02T02:00:00Z"
    integration(q.send, q.get)
    original = deepcopy(q.c)
    for change in (
        {"now": NOW},
        {"now": q.s["expires"]},
        {"basis": "changed"},
        {"_scope": None},
        {"_scope": SCOPE | {"stamp": "other"}},
        {"_scope": SCOPE | {"title": "changed"}},
        {"_tickets": q.c["_tickets"] | {"admin": "revoked"}},
    ):
        q.c = original | change
        assert q.bridge() is None and q.get()["state"]["phase"] == "stale"
        q.deny("brief")
    q.c = original | {"space": "outside"}
    assert q.bridge() is None
    q.deny("withdraw", reason="撤回")


def test_1348_maintenance_and_privacy(q):
    integration(q.send, q.get)
    x = q.get("other")
    assert (
        x["state"]["restricted"] and "cost" not in str(x) and "送达-001" not in str(x)
    )
    q.deny("compare", "other", extra_discount=0, overrun=0)
    q.deny("withdraw", "other", reason="占用")
    q.c["readonly"] = True
    assert {i["cmd"]["action"] for i in q.get()["examples"]} == estimate.READS
    q.deny("withdraw", reason="停止")
    assert q.compare()["profit_delta"] == 0


def test_1349_rebuild_retains_used_evidence(q):
    integration(q.send, q.get)
    old = q.bridge()
    x = q.do("withdraw", "admin", reason="需要重报")
    assert x["history"][-1]["digest"] == old["stamp"] and q.bridge() is None
    stamp = q.review()
    q.deny("approve", "admin", stamp=stamp, **APPROVAL)
    q.do("approve", "admin", reference="核准-2", note="已核实")
    q.do("deliver", reference="送达-2")
    q.deny("accept", stamp=stamp, currency="CNY", **ACCEPTANCE)
    q.do("accept", reference="同意-2", total=400000)
    assert q.bridge()["stamp"] != old["stamp"] and q.s["edition"] == 2


def test_after_approval_admin_role_still_required(q):
    q.draft(discount=1500, justification="合并采购")
    q.do("submit")
    q.do("approve", "admin", **APPROVAL)
    q.do("deliver", **DELIVERY)
    q.do("accept", total=340000, reference="确认-新")
    q.c["admins"] = []
    assert q.bridge() is None
    q.deny("brief")


def test_tamper_and_injected_identity(q):
    q.deny(**{**q.get()["examples"][0]["cmd"], "actor": "admin", "action": "start"})
    integration(q.send, q.get)
    q.s["lines"]["line-2"]["cost_rate"] = 24000
    assert q.bridge() is None
    q.deny("brief")


def test_limits_and_incomplete_simulation(q):
    q.start()
    q.deny("compare", extra_discount=50, overrun=100)
    q.row(fee=estimate.MAX_MONEY - 200000)
    q.deny("price", item="line-2", **PRICE)
    assert q.get()["state"]["summary"]["gross"] == estimate.MAX_MONEY


def test_full_title_and_two_independent_rounds(q):
    q.c["_scope"]["title"] = "长" * 512
    q.deny(**(q.get()["examples"][0]["cmd"] | {"reviewer": None}))
    first = integration(q.send, q.get)
    assert q.bridge()["title"] == q.c["_scope"]["title"]
    q.do("withdraw", reason="调整范围")
    second = integration(q.send, q.get)
    assert first["state"]["stamp"] != second["state"]["stamp"]
    assert second["state"]["edition"] == 2
