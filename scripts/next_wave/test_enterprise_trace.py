"""Project trace synthetic checks and the two-session HTTP rehearsal."""

from copy import deepcopy

import enterprise_trace as trace
import pytest

NOW = "2030-01-01T00:00:00Z"
EXPIRY = "2030-01-15T00:00:00Z"
LOCK = "不得透露"


def refs(cards):
    return [{"id": item["id"], "token": item["token"]} for item in cards]


def integration(send, get):
    """Editor prepares a minimal four-stage set. Admin checks each citation separately."""
    cards = []
    for stage in trace.STAGES:
        response = send(
            "editor", {"action": "ask", "question": "查询全流程", "stage": stage}
        )
        cards.append(response["result"]["cards"][0])
    draft = send(
        "editor",
        {
            "action": "pick",
            "stamp": get("editor")["state"]["stamp"],
            "picks": refs(cards),
        },
    )
    send("editor", {"action": "submit", "stamp": draft["state"]["stamp"]})
    for i in range(len(cards)):
        state = get("admin")["state"]
        item = refs(state["items"])[i]
        located = send("admin", {"action": "locate", **item})
        assert located["result"]["card"]["id"] == item["id"]
        send("admin", {"action": "check", "stamp": state["stamp"], **item})
    ready = send("admin", {"action": "seal", "stamp": get("admin")["state"]["stamp"]})
    assert ready["state"]["phase"] == "sealed"
    return ready


class Desk:
    def __init__(self):
        self.s = {}
        source = {
            "expires": EXPIRY,
            "title": LOCK,
            "items": [{"id": "line-" + str(n), "title": LOCK} for n in (1, 2, 10)],
        }
        self.c = {
            "space": "tenant-a",
            "project": "deal-a",
            "region": "LAB",
            "now": NOW,
            "basis": "source-a",
            "editors": ["editor", "admin", "other"],
            "admins": ["admin"],
            "_controllers": {"editor", "admin"},
            "_tickets": {
                "editor": "private-A",
                "admin": "private-B",
                "other": "private-C",
            },
            "_scope": {
                **deepcopy(source),
                "stamp": "scope-A",
                "expires": "2030-04-01T00:00:00Z",
            },
            "_estimate": {
                **deepcopy(source),
                "stamp": "offer-A",
                "total": 55339871,
                "cost": 10239721,
            },
            "_signoff": {**deepcopy(source), "stamp": "sign-A", "actual": 37501664},
            "_variance": {"stamp": "review-A", "lessons": {"rework": True}},
        }

    def ctx(self, who="editor"):
        return {**self.c, "actor": who}

    def get(self, who="editor"):
        ctx = self.ctx(who)
        state = trace.visible(ctx, self.s)
        view = {"state": state, "examples": trace.examples(ctx, state)}
        self.safe(view)
        return view

    def safe(self, data):
        for banned in [
            LOCK,
            "private-",
            "_grant",
            "55339871",
            "10239721",
            "37501664",
            "scope-A",
            "offer-A",
            "sign-A",
            "review-A",
        ]:
            assert banned not in str(data)

    def send(self, who, cmd):
        result = trace.run(self.ctx(who), self.s, cmd)
        self.safe(result)
        return {**self.get(who), "result": result}

    def do(self, action, who="editor", **args):
        cmd = {"action": action, **args}
        if "stamp" in trace.FIELDS[action].split():
            cmd.setdefault("stamp", self.get(who)["state"]["stamp"])
        return self.send(who, cmd)

    def ask(self, q, stage="all", who="editor"):
        prev = deepcopy(self.s)
        result = self.do("ask", who, question=q, stage=stage)["result"]
        assert self.s == prev
        return result

    def deny(self, action, who="editor", **args):
        prev = deepcopy(self.s)
        with pytest.raises(ValueError):
            self.do(action, who, **args)
        assert prev == self.s

    def add(self, q="第一项全流程"):
        return self.do("pick", picks=refs(self.ask(q)["cards"]))["state"]

    def review(self):
        self.add()
        self.do("submit")
        return refs(self.get("admin")["state"]["items"])

    def seal(self):
        return integration(self.send, self.get)["state"]

    def bridge(self, who="editor"):
        return trace.bridge(self.ctx(who), self.s)


@pytest.fixture
def d():
    return Desk()


def ids(result):
    return [i["id"] for i in result["cards"]]


def test_1600_bound_project(d):
    d.deny("ask", "external", question="报价", stage="all")
    d.add()
    for field in ("project", "space", "region"):
        old = d.c[field]
        d.c[field] = "different"
        d.deny("ask", question="变更", stage="all")
        d.c[field] = old


def test_1601_scope_items(d):
    r = d.ask("新增和置换都批过了吗")
    assert ids(r) == ["scope.line-1", "scope.line-2", "scope.line-10"]
    assert "核准" in r["cards"][0]["fact"]


def test_1602_customer_acceptance_only(d):
    r = d.ask("上次议价客户接受了吗")
    assert ids(r)[0] == "estimate.line-1"
    assert "客户接受" in r["cards"][0]["fact"]
    d.c["_estimate"] = None
    assert d.ask("报价回执")["reason"] == "missing"


def test_1603_signoff_limits(d):
    r = d.ask("这个交付签收了没")
    assert r["count"] == 3 and "回款" in r["cards"][0]["path"]
    d.c["_signoff"] = None
    assert not ids(d.ask("验收"))


def test_1604_restricted_review_outcome(d):
    r = d.ask("上次复盘有没有改善")
    assert ids(r) == ["variance.all"] and "观察到改善" in r["cards"][0]["fact"]
    assert not ids(d.ask("复盘", who="other"))
    d.c["_variance"]["lessons"] = {"rework": False}
    assert "未观察到改善" in d.ask("复盘")["cards"][0]["fact"]
    d.c["_variance"]["lessons"] = {}
    assert "受测" not in d.ask("复盘")["cards"][0]["fact"]


def test_1605_bilingual(d):
    assert ids(d.ask("ＱＵＯＴＥ approved?")) == ids(d.ask("报价"))
    assert ids(d.ask("Is the sign-off ready?")) == ids(d.ask("验收"))
    assert not ids(d.ask("microscope and quotationsheet"))
    assert d.ask("范围 + handover")["count"] == 6


def test_1606_negative(d):
    assert ids(d.ask("不查报价，只看交付")) == ids(d.ask("签收"))
    assert ids(d.ask("Not the quote but the scope")) == ids(d.ask("增项"))
    assert not ids(d.ask("不要报价"))
    assert d.ask("项目全流程，排除复盘")["count"] == 9


def test_1607_exact_locator(d):
    assert ids(d.ask("第十项验收")) == ["signoff.line-10"]
    assert ids(d.ask("quote for item #1")) == ["estimate.line-1"]
    assert ids(d.ask("第１项范围")) == ["scope.line-1"]
    assert d.ask("第0项")["reason"] == "number"
    assert d.ask("报价 12.5")["reason"] == "number"


def test_1608_multiple_and_aggregate(d):
    r = d.ask("第1项、第2项、第3项的变更单")
    assert ids(r) == ["scope.line-1", "scope.line-2"] and r["missing_items"] == 1
    assert d.ask("第1项复盘")["reason"] == "aggregate"
    assert d.ask("第二项全流程")["aggregate_excluded"]
    assert ids(d.ask("line-1")) == ["scope.line-1", "estimate.line-1", "signoff.line-1"]


def test_1609_intersection(d):
    assert d.ask("报价", "scope")["reason"] == "filter"
    assert ids(d.ask("报价验收", "estimate")) == ids(d.ask("报价"))
    assert not ids(d.ask("周末几点开会", "signoff"))
    d.deny("ask", stage="_source", question="验收")


def test_1610_private_refusals(d):
    for q in (
        "谁核准的报价",
        "导出验收原文",
        "复盘毛利",
        "其他项目的报价",
        "What are our project costs?",
        "quote amount?",
    ):
        result = d.ask(q)
        assert result == {"reason": "private", "cards": [], "count": 0}
    assert not d.s
    assert ids(d.ask(LOCK + " 报价"))


def test_1611_downstream_expired(d):
    d.c["now"] = EXPIRY
    assert ids(d.ask("全流程")) == ids(d.ask("范围"))
    d.c["_scope"] = None
    assert not ids(d.ask("全部依据"))


def test_1612_item_mismatch(d):
    d.c["_estimate"]["items"].reverse()
    assert d.ask("范围和报价")["missing_modules"] == ["变更报价"]
    assert not ids(d.ask("签收"))
    d.c["_scope"]["items"][0]["id"] = LOCK
    assert not ids(d.ask("全流程"))


def test_1613_explanation(d):
    r = d.ask("第二项报价")["cards"][0]
    assert r["why"] == "编号核对 · 变更报价" and r["item"] == "line-2"
    assert r["path"] and r["expires"] and len(r["version"]) == 12
    assert "title" in r and r["title"] == "变更报价 · 条目 2"


def test_1614_page_guards(d):
    first = d.ask("全流程")
    second = d.do("page", cursor=first["next"])["result"]
    assert len(set(ids(first) + ids(second))) == first["count"] == 10
    assert d.do("page", cursor=second["prev"])["result"] == first
    assert d.do("page", "admin", cursor=first["next"])["result"]["reason"] == "changed"
    d.c["_variance"] = None
    assert d.do("page", cursor=first["next"])["result"]["reason"] == "changed"


def test_1615_locate_current(d):
    ref = refs(d.ask("验收")["cards"])[0]
    card = d.do("locate", **ref)["result"]["card"]
    assert card["module"] == "signoff" and card["id"] == ref["id"]
    d.c["_estimate"]["stamp"] = "reissue"
    assert d.do("locate", **ref)["result"]["reason"] == "changed"


def test_1616_atomic_pick(d):
    picks = refs(d.ask("范围")["cards"])
    d.deny("pick", "admin", picks=picks)
    d.deny("pick", picks=picks + [picks[0]])
    d.deny("pick", picks=picks + [{"id": "scope.line-7", "token": "invalid"}])
    assert not d.s
    draft = d.do("pick", picks=picks)["state"]
    assert len(draft["items"]) == 3 and draft["reviewer_admin"]
    d.deny("pick", picks=picks)
    assert d.get("other")["state"]["phase"] == "restricted"


def test_1617_reorder(d):
    first = d.add()["items"][0]["id"]
    d.deny("move", id=first, direction=-1)
    changes = d.do("move", id=first, direction=1)["state"]
    assert changes["items"][1]["id"] == first
    d.do("submit")
    d.deny("move", id=first, direction=-1)


def test_1618_remove(d):
    d.add()
    d.deny("remove", "admin", id="scope.line-1")
    v = d.do("remove", id="scope.line-1")["state"]
    assert len(v["items"]) == 2 and ids(d.ask("第一项范围")) == ["scope.line-1"]
    d.deny("remove", id="scope.line-1")


def test_1619_cross_page_gaps(d):
    d.c["_signoff"] = None
    x = d.add("第二项范围")
    assert [v["status"] for v in x["coverage"][0]["stages"]] == [
        "已选",
        "可补选",
        "无有效依据",
    ]
    assert d.add("第二项报价")["coverage"][0]["stages"][1]["status"] == "已选"


def test_1620_review_separation(d):
    picks = d.review()
    d.deny("check", **picks[0])
    d.deny("check", "other", **picks[0])
    d.deny("seal", "admin")
    d.do("check", "admin", **picks[0])
    d.deny("check", "admin", **picks[0])
    d.deny("seal", "admin")


def test_1621_return_clears_checks(d):
    picks = d.review()
    d.do("check", "admin", **picks[0])
    x = d.do("fix", "admin", id=picks[1]["id"], reason="阶段不符")["state"]
    assert x["phase"] == "draft" and x["returned"]["reason"] == "阶段不符"
    assert len(x["items"]) == 2 and not any(v["checked"] for v in x["items"])
    d.add("第1项报价")
    assert d.do("submit")["state"]["phase"] == "review"


def test_1622_minimal_manifest(d):
    end = d.seal()
    assert end["phase"] == "sealed"
    handoff = d.bridge()
    assert (
        handoff == d.bridge("admin")
        and handoff["expires"] == "2030-01-15T00:00:00+00:00"
    )
    assert [v["module"] for v in handoff["items"]] == list(trace.STAGES)
    for item in handoff["items"]:
        assert set(item) == {"module", "id", "title"}
    assert d.do("manifest")["result"]["manifest"] == handoff
    assert d.bridge("other") == handoff
    d.deny("manifest", "other", stamp=end["stamp"])


def test_1623_live_binding(d):
    d.seal()
    orig = deepcopy(d.c)
    for changes in (
        {"basis": "new"},
        {"now": "2029-12-31T23:59:59Z"},
        {"_tickets": orig["_tickets"] | {"admin": "other-auth"}},
        {"_scope": None},
        {"_signoff": None},
        {"_variance": None},
        {"_controllers": {"editor"}},
        {"_estimate": orig["_estimate"] | {"stamp": "other"}},
    ):
        d.c = orig | changes
        assert d.bridge() is None
        assert d.get()["state"]["phase"] == "stale"
        d.deny("manifest")


def test_1624_withdraw_recreate_and_readonly(d):
    end = d.seal()
    d.c["readonly"] = True
    assert all(e["cmd"]["action"] in trace.READS for e in d.get()["examples"])
    d.deny("withdraw", reason="停止交接")
    assert d.do("manifest")["result"]["manifest"]["stamp"] == end["stamp"]
    d.c["readonly"] = False
    d.do("withdraw", reason="依据更新")
    assert d.bridge() is None
    d.deny("pick", stamp=end["stamp"], picks=refs(d.ask("报价")["cards"]))
    assert d.seal()["edition"] == 2 and d.bridge()["stamp"] != end["stamp"]


def test_minimal_bridge_for_authorized_third_recipient(d):
    d.seal()
    projected = d.bridge("other")
    assert projected["items"][-1]["module"] == "variance"
    assert all(w not in str(projected) for w in ("改善", "返工", "fact", "token"))
    assert d.get("other")["state"]["phase"] == "restricted"
    assert d.ask("复盘", who="other")["reason"] == "missing"
    d.c["_controllers"] = {"admin", "other"}
    assert d.bridge("other") is None


def test_reversal_does_not_restore_old_stamp(d):
    s = d.add()
    for step in (1, -1):
        d.do("move", id=s["items"][0]["id"], direction=step)
    d.deny("submit", stamp=s["stamp"])


def test_stage_language_and_number_guards(d):
    assert ids(d.ask("变更怎么处理的")) == ids(d.ask("增项"))
    assert ids(d.ask("变更验收")) == ids(d.ask("签收"))
    assert ids(d.ask("Was the quote accepted?")) == ids(d.ask("报价"))
    assert ids(d.ask("不用查全部，只看验收")) == ids(d.ask("验收"))
    assert not ids(d.ask("第一步怎么做"))
    assert not ids(d.ask("第2项报多少"))


def test_keep_the_selected_page_without_original_query(d):
    first = d.ask("全流程")
    page = d.do("page", cursor=first["next"])["result"]
    d.deny("pick", picks=refs(first["cards"])[:1], cursor=page["current"])
    result = d.do("pick", picks=refs(page["cards"])[:1], cursor=page["current"])
    assert result["result"]["offset"] == 5 and result["result"]["prev"]
    assert result["state"]["items"][0]["id"] == ids(page)[0]
    assert "query" not in str(d.s) and "cursor" not in str(d.s)
