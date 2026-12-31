"""Independent synthetic project terms and moderation contracts."""

from copy import deepcopy

import enterprise_vocabulary as vocab
import pytest

TERM = "银杏返场"
GLOSS = "已交付项目因缺陷再次进场整改并复验"
NOW = "2031-04-10T01:00:00Z"
NEXT = "2031-04-11T01:00:00Z"
END = "2031-06-10T01:00:00Z"


def integration(send, get):
    """Use the same controls and timestamps as two authenticated colleagues."""

    def act(who, op, **fields):
        item = next(x["cmd"] for x in get(who)["examples"] if x["cmd"]["action"] == op)
        return send(who, {**item, **fields})

    proposal = act(
        "editor",
        "propose",
        term=TERM,
        gloss=GLOSS,
        reviewer=get("admin")["ctx"]["actor"],
    )
    assert proposal["result"]["id"] == "term-1"
    act("editor", "sample")
    measured = act("editor", "check")
    assert not measured["result"]["evaluation"]["errors"]
    act("editor", "submit")
    approved = act("admin", "decide", approve=True, note="已核对项目口径与回放样句")
    assert approved["state"]["enabled"] == 1
    return approved


class Lab:
    def __init__(self):
        self.s = {}
        self.now = NOW
        self.basis = "project-v1"
        self.grants = {x: "secret-" + x for x in ("admin", "editor", "other")}

    def ctx(self, who="editor"):
        return {
            "space": "north",
            "region": "LAB",
            "project": "Ginkgo",
            "now": self.now,
            "basis": self.basis,
            "actor": who,
            "_tickets": self.grants,
            "editors": list(self.grants),
            "admins": ["admin"],
        }

    def get(self, who="editor"):
        c = self.ctx(who)
        state = vocab.visible(c, self.s)
        return {"state": state, "ctx": c, "examples": vocab.examples(c, state)}

    def send(self, who, cmd):
        result = vocab.run(self.ctx(who), self.s, cmd)
        return {**self.get(who), "result": result}

    def command(self, op, who="editor", **fields):
        cmd = next(
            x["cmd"]
            for x in self.get(who)["examples"]
            if x["cmd"]["action"] == op
            and ("id" not in fields or x["cmd"]["id"] == fields["id"])
        )
        return {**cmd, **fields}

    def act(self, op, who="editor", **fields):
        return self.send(who, self.command(op, who, **fields))

    def reject(self, cmd, who="editor"):
        before = deepcopy(self.s)
        with pytest.raises(ValueError, match="invalid_vocabulary_operation"):
            self.send(who, cmd)
        assert before == self.s

    def propose(self, term=TERM, **fields):
        return self.act("propose", term=term, gloss=GLOSS, **fields)["result"]["id"]

    def submit(self, key="term-1"):
        self.act("sample", id=key)
        self.act("check", id=key)
        self.act("submit", id=key)

    def approve(self, key="term-1"):
        self.submit(key)
        self.act("decide", "admin", id=key, note="本项目可用")

    def ready(self):
        return integration(self.send, self.get)

    @property
    def row(self):
        return self.get()["state"]["rows"][0]

    @property
    def bridge(self):
        return vocab.bridge(self.ctx(), self.s)


def test_1525_project_suggestion():
    lab = Lab()
    key = lab.propose()
    assert lab.row["id"] == key and lab.row["phase"] == "draft"
    assert not lab.bridge and lab.get("other")["state"]["rows"] == []


def test_1526_contrast_wrong_and_missing():
    lab = Lab()
    base = lab.command("propose", term=TERM, gloss=GLOSS, origin="错查")
    for observed in ("", "rework", "unrelated"):
        lab.reject({**base, "observed": observed})
    lab.propose(origin="错查", observed="scope")
    assert lab.row["observed"] == "scope"
    lab.propose("石榴小修", origin="漏查")
    assert lab.get()["state"]["rows"][1]["origin"] == "漏查"


def test_1527_canonical_duplicate_check():
    lab = Lab()
    lab.propose("ＧＫ   Patch")
    assert lab.row["term"] == "gk patch"
    lab.reject(lab.command("propose", term="gK Patch", gloss=GLOSS))


def test_1528_schema_privacy_and_negative_terms():
    lab = Lab()
    base = lab.command("propose", term=TERM, gloss=GLOSS)
    for phrase in (
        "不要返场",
        "有没有复测",
        "skip this",
        "联系 13812345678",
        "邮箱 x@demo.invalid",
        "项目",
        "不查补做",
        "别看返场",
    ):
        lab.reject({**base, "term": phrase})
    lab.reject({**base, "cause": "profit"})
    lab.reject({**base, "raw_question": "某问题"})
    lab.reject({**base, "reviewer": None})


def test_1529_overlap_preview_and_word_boundary():
    lab = Lab()
    lab.propose()
    assert lab.act("conflicts", term="上海银杏返场")["result"]["conflicts"] == [
        {"id": "term-1", "term": TERM, "type": "相互包含"}
    ]
    lab.reject(lab.command("propose", term="上海银杏返场", gloss=GLOSS))
    lab.propose("Delta")
    assert not lab.act("conflicts", term="Deltas")["result"]["conflicts"]


def test_1530_glossary_only_never_steers_search():
    lab = Lab()
    lab.propose(purpose="仅释义")
    lab.approve()
    assert lab.get("other")["state"]["rows"][0]["gloss"] == GLOSS
    assert not lab.bridge


def test_1531_language_boundaries():
    assert vocab.matches("天穹", "找个天穹演示")
    assert vocab.matches("gK Field", "案例 ＧＫ   FIELD 有吗")
    assert not vocab.matches("gK Field", "gk field6")
    assert not vocab.matches("check", "recheck")
    assert not vocab.matches("", "hello")


def test_1532_local_polarity():
    assert vocab.matches(TERM, "有没有银杏返场的项目")
    for q in (
        "别看银杏返场",
        "先不查银杏返场",
        "银杏返场也请排除",
        "哪些没有银杏返场",
    ):
        assert not vocab.matches(TERM, q)
    assert vocab.matches(TERM, "不查缺陷，只看银杏返场")
    assert not vocab.matches("Delta", "not Delta")
    assert vocab.matches("Delta", "skip alpha but include delta")


def test_1533_custom_synthetic_templates():
    lab = Lab()
    lab.propose()
    cmd = lab.command("sample")
    for phrase in (
        "真实句子没有占位",
        "{词}{词}",
        "银杏返场{词}",
        "{词}",
        "有没有{词}的记录",
    ):
        lab.reject({**cmd, "pattern": phrase})
    lab.act("sample", pattern="跳过这个类别，不查{词}", expected=False)
    assert lab.act("check")["result"]["evaluation"] == {
        "total": 3,
        "passed": 3,
        "errors": [],
    }


def test_1534_discard_invalidates_report():
    lab = Lab()
    lab.propose()
    lab.act("sample")
    lab.act("check")
    old = lab.command("submit")
    lab.act("discard")
    assert "check" not in lab.row
    lab.reject(old)
    assert lab.act("check")["result"]["evaluation"]["total"] == 2


def test_1535_detect_cross_term_regression():
    lab = Lab()
    lab.propose()
    lab.act("sample", pattern="急件就查{词}")
    lab.act("check")
    lab.act("submit")
    lab.act("decide", "admin", note="口径已确认")
    key = lab.propose("急件", cause="scope")
    lab.act("sample", id=key)
    report = lab.act("check", id=key)["result"]["evaluation"]
    assert report["errors"] == [
        {"id": "term-1", "example": 3, "expected": True, "found": ["term-1", key]}
    ]
    assert not any(x["cmd"]["action"] == "submit" for x in lab.get()["examples"])


def test_1536_frozen_review():
    lab = Lab()
    lab.propose()
    lab.act("check")
    lab.reject({"action": "submit", "id": "term-1", "stamp": lab.row["stamp"]})
    sample = lab.command("sample", pattern="查{词}的历史")
    lab.submit()
    lab.reject(sample)
    lab.act("cancel", reason="补充检测")
    assert lab.row["phase"] == "draft" and "check" not in lab.row


def test_1537_independent_decision():
    lab = Lab()
    lab.propose()
    lab.submit()
    decide = lab.command("decide", "admin", note="核验通过")
    for who in ("editor", "other"):
        lab.reject(decide, who)
    lab.reject({**decide, "approve": 1}, "admin")
    lab.reject({**decide, "stamp": "old"}, "admin")
    lab.send("admin", decide)
    assert lab.row["phase"] == "active"


def test_1538_return_and_resubmit():
    lab = Lab()
    lab.propose()
    lab.submit()
    old = lab.command("decide", "admin", note="需改释义")
    lab.send("admin", {**old, "approve": False})
    assert (
        lab.row["phase"] == "returned"
        and lab.row["history"][-1]["reason"] == "需改释义"
    )
    lab.act("revise", gloss="补充口径")
    lab.act("check")
    lab.act("submit")
    lab.reject(old, "admin")


def test_1539_revision_retires_old_meaning():
    lab = Lab()
    lab.ready()
    stamp = lab.bridge["stamp"]
    lab.act("revise", cause="estimate", gloss="重新估算工作量")
    assert not lab.bridge and lab.row["history"][-1]["cause"] == "rework"
    lab.act("check")
    lab.act("submit")
    lab.act("decide", "admin", note="核对变更")
    assert (
        lab.bridge["stamp"] != stamp and lab.bridge["entries"][0]["cause"] == "estimate"
    )


def test_1540_activation_and_expiry():
    lab = Lab()
    lab.reject(lab.command("propose", term=TERM, gloss=GLOSS, begins=END, expires=NEXT))
    lab.propose(begins=NEXT, expires=END)
    lab.approve()
    assert not lab.bridge and lab.row["phase"] == "scheduled"
    lab.now = NEXT
    assert lab.bridge
    lab.now = END
    assert not lab.bridge and lab.row["phase"] == "expired"
    lab.act("revise")
    assert lab.row["phase"] == "draft"


def test_1541_author_or_manager_withdrawal():
    lab = Lab()
    lab.ready()
    cmd = {"action": "withdraw", "id": "term-1", "reason": "项目停用"}
    lab.reject(cmd, "other")
    lab.send("admin", cmd)
    assert not lab.bridge and lab.row["phase"] == "withdrawn"


def test_1542_disable_is_not_a_soft_delete():
    lab = Lab()
    lab.ready()
    edit = lab.command("revise")
    disable = lab.command("disable", "admin", reason="有歧义")
    lab.reject(disable)
    lab.send("admin", disable)
    assert not lab.bridge
    lab.reject(edit)
    lab.reject(lab.command("propose", term=TERM, gloss=GLOSS))
    lab.act("lift", "admin", reason="已重新核对")
    assert not lab.bridge and lab.row["phase"] == "withdrawn"


def test_1543_dispute_suspends_immediately():
    lab = Lab()
    lab.ready()
    lab.act("report", "other", issue="含义已改变")
    assert not lab.bridge and lab.row["phase"] == "reported"
    assert lab.row["history"][-1]["by"] == "other"


def test_1544_changed_vocabulary_requires_new_check():
    lab = Lab()
    lab.propose()
    other = lab.propose("紫竹增补", cause="scope")
    lab.submit()
    old = lab.command("decide", "admin", id="term-1", note="过时")
    lab.approve(other)
    lab.reject(old, "admin")
    assert not lab.row["fresh"]
    lab.act("cancel", id="term-1", reason="其他映射已生效")
    lab.act("check", id="term-1")
    assert lab.row["fresh"]


def test_1545_preview_does_not_store_query():
    lab = Lab()
    lab.ready()
    before = deepcopy(lab.s)
    for q, hit in (
        ("不查银杏返场，想了解成本", False),
        ("先看银杏返场的处理经验", True),
    ):
        result = lab.act("inspect", "other", text=q)["result"]
        assert bool(result["hits"]) == hit and bool(result["excluded"]) != hit
        assert q not in repr(result)
    assert before == lab.s


def test_1546_bulk_replay_is_read_only():
    lab = Lab()
    lab.ready()
    lab.approve(lab.propose("紫竹追加", cause="scope"))
    before = deepcopy(lab.s)
    assert lab.act("evaluate", "other")["result"]["evaluation"] == {
        "total": 6,
        "passed": 6,
        "errors": [],
    }
    assert before == lab.s


def test_1547_grants_partition_clock_and_maintenance():
    lab = Lab()
    lab.ready()
    for field in ("region", "project", "space"):
        assert not vocab.bridge({**lab.ctx(), field: "foreign"}, lab.s)
    with pytest.raises(ValueError):
        vocab.run(
            {**lab.ctx(), "readonly": True},
            lab.s,
            lab.command("withdraw", reason="维护中"),
        )
    lab.now = "2031-04-10T00:59:59Z"
    assert not lab.bridge and lab.get()["examples"] == []
    lab.now = NOW
    lab.grants["admin"] = "changed"
    assert not lab.bridge and lab.row["phase"] == "stale"


def test_1548_minimal_handoff():
    lab = Lab()
    lab.ready()
    assert set(lab.bridge) == {"stamp", "entries"}
    assert lab.bridge["entries"] == [{"term": TERM, "cause": "rework"}]
    assert "secret-" not in repr(lab.get()["state"])
    assert "samples" not in lab.get("other")["state"]["rows"][0]


def test_1549_project_rebuild():
    lab = Lab()
    lab.ready()
    lab.basis = "project-v2"
    assert not lab.bridge and lab.get()["state"]["status"] == "stale"
    lab.reject({"action": "reset", "reason": "误重置"})
    lab.act("reset", "admin", reason="新版本")
    assert lab.propose() == "term-2"
    assert lab.get("admin")["state"]["archives"][0]["count"] == 1


def test_scheduled_word_is_checked_before_activation():
    lab = Lab()
    lab.propose(begins=NEXT)
    lab.act("sample", pattern="兰花回访时查{词}")
    lab.act("check")
    lab.act("submit")
    lab.act("decide", "admin", note="预定启用")
    assert not lab.bridge
    key = lab.propose("兰花回访", cause="scope")
    result = lab.act("check", id=key)["result"]["evaluation"]
    assert result["errors"][0]["id"] == "term-1"
    assert TERM not in repr(
        lab.act("conflicts", "other", term="银杏返场情况")["result"]
    )


def test_moved_and_tampered_entries_are_not_published():
    lab = Lab()
    lab.ready()
    for field, value in (
        ("cause", "scope"),
        ("term", "偷换叫法"),
        ("scope", "foreign"),
    ):
        edited = deepcopy(lab.s)
        edited["rows"]["term-1"][field] = value
        assert not vocab.bridge(lab.ctx(), edited)


def test_authority_loss_requires_explicit_takeover_and_fresh_approval():
    lab = Lab()
    lab.ready()
    del lab.grants["editor"]
    lab.act("revise", "admin", reviewer="other")
    assert not vocab.bridge(lab.ctx("other"), lab.s)
    assert lab.get("other")["state"]["rows"][0]["samples"] == {}
    lab.act("sample", "admin")
    lab.act("check", "admin")
    lab.act("submit", "admin")
    lab.act("decide", "other", note="重新复核")
    assert vocab.bridge(lab.ctx("other"), lab.s)["entries"] == [
        {"term": TERM, "cause": "rework"}
    ]


def test_reissued_author_cannot_read_old_samples_or_reuse_commands():
    lab = Lab()
    lab.ready()
    revise = lab.command("revise")
    withdraw = lab.command("withdraw", reason="不应成功")
    lab.grants["editor"] = "renewed"
    assert lab.get()["state"]["rows"] == []
    assert not lab.bridge
    lab.reject(revise)
    lab.reject(withdraw)
    reply = lab.act("conflicts", term=TERM)["result"]["conflicts"]
    assert TERM not in str(reply) and "term-1" not in str(reply)
    lab.act("revise", "admin", reviewer="editor")
    replaced = lab.row
    assert not replaced["samples"] and not replaced["owner"] and replaced["reviewer"]
    assert "已核对项目口径" not in str(replaced)
    lab.reject(revise)
    lab.reject(withdraw)


def test_reissued_reviewer_has_no_old_draft_or_approval():
    lab = Lab()
    lab.act("propose", "admin", term=TERM, gloss=GLOSS, reviewer="other")
    for action in ("sample", "check", "submit"):
        lab.act(action, "admin")
    old = lab.command("decide", "other", note="旧账号的复核")
    lab.grants["other"] = "reissued"
    assert not lab.get("other")["state"]["rows"]
    lab.reject(old, "other")
    lab.act("revise", "admin", reviewer="other")
    assert not lab.get("other")["state"]["rows"][0]["samples"]
    lab.reject(old, "other")


def test_retire_frees_capacity_without_reusing_ids_or_disclosing_samples():
    lab = Lab()
    for i in range(vocab.LIMIT):
        lab.propose(f"银杏{i:02d}返场")
    assert lab.get()["state"]["full"]
    row = "term-1"
    lab.act("sample", id=row)
    lab.act("withdraw", id=row, reason="弃用测试草稿")
    command = lab.command("archive", "admin", id=row, reason="释放名额")
    lab.reject(command)
    lab.reject({**command, "stamp": "other"}, "admin")
    lab.reject({**command, "reason": ""}, "admin")
    lab.send("admin", command)
    assert not lab.get()["state"]["full"] and not lab.get()["state"]["retired"]
    (archived,) = lab.get("admin")["state"]["retired"]
    assert (
        archived["id"] == row and "samples" not in archived and "term" not in archived
    )
    lab.reject(command, "admin")
    assert lab.propose("银杏00返场") == f"term-{vocab.LIMIT + 1}"


def test_retirement_rechecks_eligibility_before_removal():
    lab = Lab()
    lab.ready()

    def archive():
        return {
            "action": "archive",
            "id": "term-1",
            "stamp": vocab.digest(lab.s["rows"]["term-1"]),
            "reason": "清理",
        }

    lab.reject(archive(), "admin")
    lab.act("disable", "admin", reason="禁用期间不得清理")
    lab.reject(archive(), "admin")
    lab.act("lift", "admin", reason="解除禁用")
    old = archive()
    lab.act("revise")
    lab.reject(old, "admin")
    lab.grants["editor"] = "new"
    lab.act("archive", "admin", reason="原授权已失效")
    assert not lab.get("admin")["state"]["rows"]
