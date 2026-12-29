"""Acceptance boundaries for 5.20 through 5.29. All account identifiers are synthetic."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import UUID

import enterprise_commerce as m
import pytest

ADMIN, SALES, SERVICE, SPACE, PROJECT, THIRD = [str(UUID(int=i)) for i in range(1, 7)]
EVIDENCE = "3" * 64


def ctx(actor=SALES):
    return {
        "actor": actor,
        "space": SPACE,
        "project": PROJECT,
        "admins": [ADMIN],
        "editors": [ADMIN, SALES, SERVICE],
        "now": "2026-12-01T00:00:00Z",
        "rev": 1,
    }


def example(action, state=None, actor=SALES):
    return next(
        x["cmd"]
        for x in m.examples(ctx(actor), state or {})
        if x["cmd"]["action"] == action
    )


def send(state, cmd, actor=SALES):
    result = m.run(ctx(actor), state, cmd)
    assert result["posted"] is result["approved"] is result["close_allowed"] is False
    assert state == json.loads(json.dumps(state))
    return result


def reject(state, cmd, actor=SALES):
    old = deepcopy(state)
    with pytest.raises(ValueError):
        send(state, cmd, actor)
    assert old == state


@pytest.fixture
def book():
    state = {}
    rules = example("policy", actor=ADMIN)
    rules["reviewers"]["service_lead"] = SERVICE
    send(state, rules, ADMIN)
    return state


def test_520_authorized_routes_are_frozen_at_submission(book):
    draft = example("quote", book)
    reject({}, draft)
    reject(book, example("policy", book, ADMIN))
    reject(book, dict(draft, reviewers={}))
    reject(book, dict(draft, accepted_bps=10000))
    reject(book, draft, ADMIN)
    row = send(book, draft)
    assert [(x["reason"], x["owner"]) for x in row["checks"]] == [
        ("discount", ADMIN),
        ("margin", ADMIN),
        ("payment_window", ADMIN),
        ("nonstandard_service", SERVICE),
    ]
    assert row["actor"] == SALES
    row["checks"].clear()
    assert len(book["quotes"][0]["checks"]) == 4


def test_520_exact_limits_and_duplicate_skus(book):
    draft = example("quote", book)
    draft.update(terms_days=30, promises=["day"])
    draft["lines"][0].update(catalogue_minor=2000, unit_minor=1700, cost_minor=1445)
    assert not send(book, draft)["checks"]
    reject(book, dict(draft, lines=draft["lines"] * 2))
    draft["lines"][0].update(unit_minor=1699)
    assert [x["reason"] for x in send(book, draft)["checks"]] == ["discount", "margin"]


def test_521_rule_simulation_changes_only_preview(book):
    draft = example("simulate", book)
    draft["candidate"].update(max_discount_bps=2500, minimum_margin_bps=1000)
    before = deepcopy(book)
    diff = send(book, draft)
    assert len(diff["removed"]) == 3 and not diff["added"]
    assert book == before
    assert send(book, example("quote", book))["policy"] == 1
    assert len(book["quotes"][0]["checks"]) == 4
    reject(book, dict(draft, active=draft["candidate"]))


def check(state, actor=ADMIN, **overrides):
    return send(
        state,
        {**example("review_quote", state, actor), "evidence": EVIDENCE, **overrides},
        actor,
    )


def test_522_nonstandard_service_requires_named_second_actor(book):
    send(book, example("quote", book))
    parent = {
        "action": "review_quote",
        "checks": [4],
        "decision": "checked",
        "quote_id": 1,
        "evidence": EVIDENCE,
    }
    reject(book, parent, ADMIN)
    reject(book, parent, SALES)
    reject(book, dict(parent, checks=[1, 4]), SERVICE)
    check(book)
    result = check(book, SERVICE, decision="return")
    assert result["checks"][3]["decision"] == "return"
    reject(book, parent, SERVICE)
    reject(
        book,
        {
            "action": "milestone",
            "quote_id": 1,
            "billed": 0,
            "accepted_bps": 10000,
            "evidence": EVIDENCE,
        },
        ADMIN,
    )


def test_523_saved_prior_is_authoritative_and_old_requests_expire(book):
    draft = example("quote", book)
    send(book, draft)
    old = example("review_quote", book, ADMIN)
    draft["lines"][0].update(quantity=3, unit_minor=100, due="2027-12-19")
    row = send(book, draft)
    assert row["previous"] == 1 and row["changes"] == [
        {
            "sku": "L",
            "before": {"quantity": 2, "amount": 160, "due": "2027-04-01"},
            "after": {"quantity": 3, "amount": 300, "due": "2027-12-19"},
            "difference": 140,
        }
    ]
    reject(book, dict(old, evidence=EVIDENCE), ADMIN)
    draft["lines"][0].update(sku="N")
    assert [x["difference"] for x in send(book, draft)["changes"]] == [-300, 300]
    reject(book, dict(draft, currency="USD"))


def test_524_partial_capacity_is_cumulative_and_revocable(book):
    send(book, example("quote", book))
    data = {
        "action": "milestone",
        "quote_id": 1,
        "billed": 40,
        "accepted_bps": 5000,
        "evidence": EVIDENCE,
    }
    reject(book, data, ADMIN)
    check(book)
    check(book, SERVICE)
    reject(book, data, SALES)
    send(book, data, ADMIN)
    request = {"action": "invoice", "quote_id": 1, "requested": 40}
    baseline = deepcopy(book)
    assert send(book, request)["hold"] is False
    assert send(book, dict(request, requested=41))["hold"]
    assert baseline == book
    reject(book, dict(data, billed=39), ADMIN)
    send(book, dict(data, accepted_bps=4999), ADMIN)
    assert send(book, request)["hold"]
    send(book, example("policy", book, ADMIN), ADMIN)
    reject(book, request)
    send(book, example("quote", book))
    check(book)
    check(book, SERVICE)
    reject(book, dict(data, quote_id=2, billed=39), ADMIN)


def test_525_two_person_handoff_and_reassignment(book):
    cmd = example("cash", book)
    reject(book, dict(cmd, reviewer=SALES))
    reject(book, dict(cmd, reviewer=THIRD))
    reject(book, dict(cmd, actor=ADMIN))
    row = send(book, cmd)
    assert row["reviewer"] == ADMIN and row["actor"] == SALES
    data = {"action": "review_cash", "batch_id": 1, "lines": [1], "evidence": EVIDENCE}
    reject(book, data, SALES)
    reject(book, data, SERVICE)
    reject(book, dict(data, lines=[1, 3]), ADMIN)
    send(book, data, ADMIN)
    reject(book, data, ADMIN)
    handoff = {"action": "reassign_cash", "batch_id": 1, "reviewer": SERVICE}
    reject(book, handoff, SERVICE)
    send(book, handoff)
    reject(book, dict(data, lines=[2]), ADMIN)
    batch = send(book, dict(data, lines=[2]), SERVICE)
    assert [r["confirmation"]["actor"] for r in batch["rows"]] == [ADMIN, SERVICE]
    assert batch["history"][0]["previous"] == ADMIN
    reject(
        book, {"action": "withdraw_cash", "batch_id": 1, "evidence": EVIDENCE}, SERVICE
    )


def change(cmd, mutate):
    plan, bank, rates = [json.loads(cmd[k]) for k in ("plan", "statement", "fx")]
    mutate(plan, bank, rates)
    statement = json.dumps(bank)
    fx = json.dumps(rates) if rates else None
    plan.update(
        statement_sha256=sha256(statement.encode()).hexdigest(),
        fx_sha256=sha256(fx.encode()).hexdigest() if fx else None,
    )
    return dict(cmd, plan=json.dumps(plan), statement=statement, fx=fx)


def test_526_split_receipts_and_unpaid_balance(book):
    def modify(plan, bank, fx):
        fx.clear()
        for i, amount in enumerate((2400, 5800)):
            plan["rows"][i].update(amount=amount, fx_evidence=None, reverse=None)
            bank["rows"][i].update(
                amount=amount,
                currency="USD",
                direction="credit",
                reverse_reference=None,
            )

    cmd = change(example("cash"), modify)
    result = send(book, cmd)
    assert result["balances"][0]["projected_minor"] == 1800
    assert len(result["rows"]) == 2 and not result["rows"][0]["rate"]
    assert send(book, cmd)["problems"]["duplicate_statement"] == [1, 2]


def test_527_fx_evidence_and_net_amounts(book):
    cmd = example("cash")
    batch = send(book, cmd)
    assert [r["net_minor"] for r in batch["rows"]] == [71950, -18050]
    assert batch["rows"][0]["rate"]["fee_minor"] == 50
    assert batch["rows"][1]["rate"]["numerator"] == 72
    assert batch["rows"][0]["rate"]["valid_from"].startswith("2026-05-01")
    assert "plan" not in batch and "statement" not in batch
    tampered = change(cmd, lambda p, b, f: f["rows"][0].update(fee_minor=49))
    bad = send({}, tampered)
    assert bad["blocked"] and not bad["balances"]
    assert "converted_amount" in bad["problems"]["mismatches"][0]["fields"]
    reject(book, dict(cmd, statement=cmd["statement"] + " "))


def test_528_reversal_chain_requires_matching_original_and_total(book):
    cmd = example("cash")
    ok = send({}, cmd)
    assert (
        ok["rows"][1]["reverse"] == ok["rows"][0]["receipt"]
        and ok["rows"][1]["reverse_reference"] == "B1"
    )
    assert ok["balances"][0]["projected_minor"] == 2500

    def over(plan, bank, fx):
        plan["rows"].append(
            dict(plan["rows"][1], receipt="P3", amount=7501, bank_reference="B3")
        )
        bank["rows"].append(dict(bank["rows"][1], amount=54057, bank_reference="B3"))
        fx["rows"].append(dict(fx["rows"][1], bank_reference="B3"))

    bad = send(book, change(cmd, over))
    assert not bad["balances"]
    assert "reversal_total" in bad["problems"]["mismatches"][0]["fields"]
    wrong = change(cmd, lambda p, b, f: b["rows"][1].update(reverse_reference="B88"))
    assert send({}, wrong)["blocked"]


def test_529_close_checks_report_all_problems_without_identity_spoofing(book):
    assert not send(book, {"action": "close_check"})["ready_for_manual_review"]
    cmd = example("cash")
    send(book, cmd)
    send(
        book,
        {"action": "review_cash", "batch_id": 1, "lines": [1], "evidence": EVIDENCE},
        ADMIN,
    )

    def broken(plan, bank, fx):
        bank["rows"][1].update(booked=bank["window_end"], bank_reference="B1")

    send(book, change(cmd, broken))
    report = send(book, {"action": "close_check"})
    assert not report["ready_for_manual_review"]
    assert report["exceptions"][0]["unconfirmed"] == [2]
    assert report["exceptions"][1]["duplicate_statement"] == [1, 2]
    assert report["exceptions"][1]["outside_statement"] == [2]
    send(book, {"action": "withdraw_cash", "batch_id": 2, "evidence": EVIDENCE}, ADMIN)
    send(
        book,
        {"action": "review_cash", "batch_id": 1, "lines": [2], "evidence": EVIDENCE},
        ADMIN,
    )
    assert send(book, {"action": "close_check"})["ready_for_manual_review"]


@pytest.mark.parametrize("field", ["space", "project", "actor", "now"])
def test_scope_or_future_window_rejected(field):
    context = ctx()
    context[field] = THIRD if field != "now" else "2026-05-01T00:00:00Z"
    if field == "actor":
        context["editors"].remove(SALES)
    with pytest.raises(ValueError):
        m.run(context, {}, example("cash"))


@pytest.mark.parametrize(
    "command",
    [
        {"action": "cash", "plan": None},
        {"action": "invoice", "requested": True, "quote_id": 1},
        {"action": "policy", "reviewers": {}},
        {"action": "close_check", "posted": True},
        {
            "action": "review_cash",
            "batch_id": 1,
            "lines": [1],
            "evidence": "not-a-digest",
        },
        {"action": "post"},
        {"action": "close"},
        {"action": "approve"},
        {"action": "send"},
    ],
)
def test_unknown_or_untyped_command_rejected(command):
    reject({}, command)


def test_526_confirmed_overpayment_still_requires_reviewer_resolution(book):
    cmd = example("cash")
    cmd["balances"][0]["outstanding"] = 15
    send(book, cmd)
    send(book, {**example("review_cash", book, ADMIN), "evidence": EVIDENCE}, ADMIN)
    check = send(book, {"action": "close_check"})
    assert check["exceptions"][0]["overpaid"] == [1]
    send(book, {**example("withdraw_cash", book, ADMIN), "evidence": EVIDENCE}, ADMIN)
    assert send(book, {"action": "close_check"})["active_batches"] == 0


def test_527_prior_currency_and_receipt_checks_across_workflows(book):
    cmd = example("quote", book)
    cmd["contract"] = "C1"
    send(book, cmd)
    reject(book, example("cash", book))
    reject(book, {**cmd, "contract": "c1"})


def test_525_changed_permissions_prevent_further_reviews(book):
    send(book, example("cash"))
    cmd = {**example("review_cash", book, ADMIN), "evidence": EVIDENCE}
    context = ctx(ADMIN)
    context["editors"].remove(ADMIN)
    with pytest.raises(ValueError):
        m.run(context, book, cmd)
    assert all("confirmation" not in r for r in book["batches"][0]["rows"])


def test_522_withdrawn_service_owner_blocks_milestone(book):
    send(book, example("quote", book))
    check(book)
    check(book, SERVICE)
    context = ctx(ADMIN)
    context["editors"].remove(SERVICE)
    with pytest.raises(ValueError):
        m.run(
            context,
            book,
            {
                "action": "milestone",
                "quote_id": 1,
                "accepted_bps": 10000,
                "billed": 0,
                "evidence": EVIDENCE,
            },
        )


def test_membership_reissued_cannot_reuse_a_review_assignment():
    state = {}
    tickets = {who: "v1" + who for who in ctx()["editors"]}

    def run_as(actor, cmd):
        return m.run({**ctx(actor), "_tickets": tickets}, state, cmd)

    run_as(ADMIN, example("policy", state, ADMIN))
    draft = example("quote", state)
    batch = example("cash", state)
    run_as(SALES, batch)
    reviewer = batch["reviewer"]
    approve = {**example("review_cash", state, reviewer), "evidence": EVIDENCE}
    tickets[reviewer] = "new membership"
    with pytest.raises(ValueError):
        run_as(reviewer, approve)
    tickets[ADMIN] = "rotated"
    with pytest.raises(ValueError):
        run_as(SALES, draft)
