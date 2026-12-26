"""Regression cases distilled from the strategy's synthetic counterexamples."""

import pytest
from app.services import commercial_bid_rules as rules
from app.services import commercial_bidroom as bids
from test_r21_promises import office  # noqa: F401
from test_r22_bids import STAMP, Desk, channel, desk, team  # noqa: F401


@pytest.mark.parametrize(
    "clause",
    [
        "2.5 模型安全方案，最高10分，未提供不得分。",
        "未提供材料不得该项分",
        "不予计分",
        "未响应不计分",
        "缺失计0分",
        "本项得零分。",
    ],
)
def test_scoring_without_hard_stop(clause):
    assert bids.hint(clause) == "scored"


@pytest.mark.parametrize(
    "clause",
    [
        "不得转包。",
        "不得分包。",
        "不得分拆。",
        "不得分发。",
        "★ 不满足则响应无效。",
        "无须提交，但不得转包。",
        "未附不得分，同时不得转包。",
        "可不提交截图，未提供不得分，但不得分包。",
        "不得分项转包。",
        "但不允许对外转包。",
        "Bidders must not subcontract.",
    ],
)
def test_hard_stop_survives_zero_and_exemptions(clause):
    info = rules.interpret(clause)
    assert info["locked"] and rules.classify(info) == "required"


def test_exception_requires_explicit_review_and_batch_does_not_swallow_it(desk):  # noqa: F811
    desk.edition(text="应提供授权书。\n应提供授权书，小微企业除外。\n未提交不得分。")
    desk.assign(same_hint=True)
    assert desk.book["counts"] == {"respond": 1, "unassigned": 2}
    desk.assign(line=2, code=422)
    desk.assign(line=2, correction_reason="复核本项目的例外适用范围")
    desk.assign(line=3, code=422)
    desk.assign(line=3, correction_reason="根据补遗提升内部核对级别")
    desk.answer(line=3)
    desk.approve(line=3)
    assert desk.book["rows"][2]["status"] == "second_review"
    desk.assign(line=1, category="information", correction_reason="不可豁免", code=422)


def test_partial_proofs_and_repeated_references_are_not_accepted(desk):  # noqa: F811
    desk.edition(text="* 功能得分1分，截图与第三方检测报告二者齐备计分。")
    info = desk.row["interpretation"]
    assert info["proofs"] == ["截图", "第三方检测报告"] and info["mode"] == "all"
    desk.assign(category="scored")
    for refs in (
        {},
        {"截图": "A"},
        {"截图": "A", "第三方检测报告": " Ａ "},
        {"截图": "A", "检测报告": "B"},
    ):
        desk.answer(proof_refs=refs, code=422)
    assert desk.refresh()["books"][0]["rows"][0]["status"] == "respond"
    desk.answer(proof_refs={"截图": "截图1", "第三方检测报告": "附件2·原件"})
    desk.approve()
    assert desk.row["status"] == "second_review"
    desk.send("second_review", allow=True, reason="自己重复复核", code=403)
    desk.decide(code=409)
    desk.answer(proof_refs={"截图": "截图1", "第三方检测报告": "附件2·修订"})
    assert desk.row["status"] == "review" and "review" not in desk.row


def test_alternatives_are_usable_but_not_proof_of_measured_performance(
    office, monkeypatch  # noqa: F811
):
    monkeypatch.setattr(bids, "clock", lambda: STAMP)
    office["grant"]("admin", "sa")
    d = Desk(
        {
            "req": office["request"],
            "ids": office["ids"],
            "url": office["path"] + "/channels",
        }
    )
    d.edition(text="各路至少12 token/s。须交原厂能力证明或承诺函。")
    assert d.row["interpretation"]["mode"] == "any"
    d.assign()
    d.answer(code=422)
    d.answer(proof_refs={"承诺函": "模拟承诺函A"})
    d.approve()
    assert not d.book["ready"]
    d.send("second_review", "manager", allow=True, reason="仅认可承诺函形式")
    d.decide(actor="manager")
    assert d.book["decision_live"]
    record = d.book["packet"]["lines"][0]
    assert record["second_reviewer"] == office["ids"]["manager"]
    assert record["proof_refs"] == {"承诺函": "模拟承诺函A"}
    office["grant"]("manager", "manager", "revoke")
    book = d.refresh()["books"][0]
    assert not book["decision_live"] and book["packet"] is None and not book["ready"]


def test_lot_count_and_threshold_comparators():
    for op, inclusive in [
        ("超过", False),
        ("不得超过", False),
        ("达到", True),
        ("不少于", True),
        ("≥", True),
        (">", False),
    ]:
        text = [
            f"普通项负偏离{op}五项将触发限制。",
            "★ 普通项：响应无效",
            "# 普通项现场演示",
            "普通项：其他",
            "普通项1",
            "普通项2",
            "一般技术参数三",
            "普通项四",
            "普通项五",
            "普通项六",
        ]
        rows = bids.lines("\n".join(text), 1)
        for row in rows:
            row["response"] = {"variance": row["line"] != 4}
        a = rules.lot_limits(rows[:-1])[0]
        b = rules.lot_limits(rows)[0]
        assert (a["count"], a["exceeded"]) == (5, inclusive)
        assert (b["count"], b["exceeded"]) == (6, True)
        for half in (rows[:7], [rows[0], *rows[7:]]):
            part = rules.lot_limits(half)[0]
            assert not part["exceeded"] and part["count"] == 3


def test_unknown_and_generic_are_not_made_into_qualified_evidence():
    assert rules.interpret("免于提供测试报告")["proofs"] == ["检测报告"]
    assert bids.hint("无需提供证明。") == "unknown"
    assert not rules.interpret("非普通项1")["ordinary"]
    assert rules.interpret("原厂能力证明和承诺函必须同时提交。")["mode"] == "all"


def test_excess_variance_cannot_be_approved_even_with_individual_dispositions(
    office, monkeypatch  # noqa: F811
):
    monkeypatch.setattr(bids, "clock", lambda: STAMP)
    office["grant"]("admin", "sa")
    d = Desk(
        {
            "req": office["request"],
            "ids": office["ids"],
            "url": office["path"] + "/channels",
        }
    )
    d.edition(
        text="普通项负偏离超过5项视为无效响应。\n"
        + "\n".join(f"普通项{i}，最高1分。" for i in range(1, 7))
    )
    d.assign()
    d.answer()
    d.approve()
    d.send("second_review", "manager", allow=True, reason="核实标包门槛")
    d.assign(line=2, category="scored", same_hint=True)
    for i in range(2, 8):
        d.answer(line=i, variance=True)
        d.send("exception", "legal", line=i, allow=True, reason="同意单项偏离")
        d.approve(line=i)
    assert d.book["counts"] == {"accepted": 7}
    assert d.book["limits"][0]["exceeded"] and not d.book["ready"]
    d.decide(actor="manager", code=409)
    d.answer(line=7)
    d.approve(line=7)
    assert d.book["limits"][0]["count"] == 5 and d.book["ready"]
    d.decide(actor="manager")
    assert d.book["decision_live"]
