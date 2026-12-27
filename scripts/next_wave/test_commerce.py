import json
from hashlib import sha256

import commerce as c
import pytest


def test_simulation_does_not_modify_current_routes():
    raw = c.quote_example()
    before = json.dumps(raw)
    result = c.quote(raw)
    assert result["changes"][0]["difference"] == 80
    assert result["changes"][0]["after"]["due"] == "2027-04-01"
    assert {r[1] for r in result["active_review"]} == {
        "discount",
        "margin",
        "payment_window",
        "nonstandard_service",
    }
    assert result["simulation"]["removed"] == [[None, "payment_window", "finance"]]
    assert result["milestone"] == {
        "ceiling_minor": 80,
        "remaining_minor": 40,
        "hold": True,
    }
    assert not result["approved"] and not result["sent"] and not result["posted"]
    assert before == json.dumps(raw)


def test_boundaries_with_partial_confirmation():
    raw = c.quote_example()
    order = raw["after"]
    order["requested"] = 40
    assert not c.quote(raw)["milestone"]["hold"]
    order["accepted_bps"] = 4999
    assert c.quote(raw)["milestone"]["hold"]
    order["lines"].append(order["lines"][0])
    with pytest.raises(ValueError):
        c.quote(raw)


@pytest.mark.parametrize("v", [True, -1, 10001, 0.01, "0"])
def test_strict_money_and_basis_points(v):
    raw = c.quote_example()
    raw["candidate"]["minimum_margin_bps"] = v
    with pytest.raises(ValueError):
        c.quote(raw)


def test_native_cash_reversed_and_fx_breakdown():
    result = c.cash(c.sample(), c.example())
    assert result["balances"][0]["projected_minor"] == 2500
    assert result["handover"][1]["reverse_line"] == 1
    assert result["handover"][1]["rate"]["fee_minor"] == 50
    assert (
        result["unconfirmed"] == [2]
        and not result["posted"]
        and not result["close_allowed"]
    )


def test_reviewer_and_scope():
    raw = c.sample()
    with pytest.raises(ValueError):
        c.cash(dict(raw, operator=raw["reviewer"]), c.example())
    with pytest.raises(ValueError):
        c.cash(dict(raw, account=raw["reviewer"]), c.example())


def test_reject_statement_duplicate_or_changed_original():
    files = c.example()
    files["bank-original"] = b"other"
    result = c.cash(c.sample(), files)
    assert not result["balances"]
    stream = json.loads(files["statement"])
    stream["rows"] *= 2
    files["statement"] = json.dumps(stream).encode()
    assert c.cash(c.sample(), files)["duplicate_statement_lines"] == [1, 2, 3, 4]


def test_excess_refund_block_and_same_currency_split():
    files = c.example()
    plan = json.loads(files["plan"])
    plan["rows"][1]["amount"] = 10001
    files["plan"] = json.dumps(plan).encode()
    assert not c.cash(c.sample(), files)["balances"]
    bank = json.loads(files["statement"])
    for n, x in enumerate((3000, 5500)):
        plan["rows"][n].update(reverse=None, amount=x, fx_evidence=None)
        bank["rows"][n].update(
            currency="USD", amount=x, direction="credit", reverse_reference=None
        )
    files.pop("fx")
    files.pop("fx-original")
    files["statement"] = json.dumps(bank).encode()
    plan.update(statement_sha256=sha256(files["statement"]).hexdigest(), fx_sha256=None)
    files["plan"] = json.dumps(plan).encode()
    result = c.cash(c.sample(), files)
    assert result["balances"][0]["projected_minor"] == 1500
    assert result["balances"][0]["lines"] == [1, 2]
