"""Synthetic quote data; no tax rates are inferred or recommended."""

import json
from copy import deepcopy
from decimal import localcontext

import pytest
from quote_math import check
from quotes import example, main


def quote(currency="CNY", **values):
    data = example("matched")
    data.pop("declared_total")
    data["currency"] = currency
    data["rows"] = [
        {
            "id": "X",
            "quantity": "1",
            "currency": currency,
            "unit_price": "100",
            "subtotal": "100",
            "tax_base": "100",
            "tax_rate_pct": "0",
            "tax_included": False,
            **values,
        }
    ]
    return data


def test_line_round_then_sum_in_native_currency():
    data = example("matched")
    original = deepcopy(data)
    out = check(data)
    assert data == original
    assert out["totals"] == {"net": "130.01", "tax": "13.00", "gross": "143.01"}
    assert out["rows"][0]["raw_product"] == "30.0051"
    assert out["rows"][1]["gross"] == "110.00"


@pytest.mark.parametrize(
    ("currency", "price", "reported", "minor"),
    [
        ("CNY", "1.005", "1.00", "0.01"),
        ("EUR", "1.005", "1.00", "0.01"),
        ("USD", "1.005", "1.00", "0.01"),
        ("GBP", "1.005", "1.00", "0.01"),
        ("SGD", "1.005", "1.00", "0.01"),
        ("JPY", "100.5", "100", "1"),
        ("KWD", "1.0005", "1.000", "0.001"),
    ],
)
def test_rounding_order_and_minor_units(currency, price, reported, minor):
    data = quote(currency, unit_price=price, subtotal=reported, tax_base=reported)
    wrong = check(data)
    assert "totals" not in wrong
    assert wrong["rows"][0]["minor_unit"] == minor
    assert wrong["rows"][0]["subtotal_delta_minor"] == "-1"
    data["rounding"] = "half_even"
    assert check(data)["totals"]["gross"] == reported


def test_tax_base_missing_never_reveals_a_quote_total_or_implied_basis():
    data = example("unknown")
    data["declared_total"] = "12345678.90"
    result = check(data)
    assert "totals" not in result and "12345678.90" not in json.dumps(result)
    assert "total_delta_minor" not in result and "gross" not in result["rows"][1]
    assert result["rows"][1]["original"]["subtotal"] == "110.00"
    assert result["blocked_rows"] == ["B-1"]


@pytest.mark.parametrize(
    ("key", "value", "reason"),
    [
        ("tax_rate_pct", None, "tax_rate_required"),
        ("tax_rate_pct", "101", "tax_rate_required"),
        ("tax_rate_pct", "1e1", "tax_rate_required"),
        ("tax_rate_pct", "10%", "tax_rate_required"),
        ("tax_included", "false", "tax_flag_required"),
        ("tax_included", None, "tax_flag_required"),
        ("tax_included", 0, "tax_flag_required"),
        ("tax_base", None, "tax_base_required"),
        ("tax_base", "100.000", "tax_base_required"),
        ("tax_base", "99", "tax_base_mismatch"),
        ("declared_tax", "0.001", "tax_precision"),
        ("declared_tax", "1.00", "tax_mismatch"),
        ("unit_price", "1e2", "unit_price"),
        ("unit_price", "-10", "unit_price"),
        ("unit_price", "10.123456789", "unit_price"),
        ("quantity", "0", "quantity"),
        ("quantity", 1.0, "quantity"),
        ("quantity", "1.0000001", "quantity"),
        ("subtotal", "0.001", "subtotal_precision_or_missing"),
        ("subtotal", "101.00", "subtotal_mismatch"),
    ],
)
def test_review_on_ambiguous_or_conflicting_inputs(key, value, reason):
    out = check(quote(**{key: value}))
    assert out["status"] == "review"
    assert reason in out["rows"][0]["issues"] and "totals" not in out


def test_rounded_tax_first_or_net_first_requires_documented_split():
    data = quote(
        unit_price="0.03",
        subtotal="0.03",
        tax_base="0.02",
        tax_included=True,
        tax_rate_pct="20",
    )
    a = check(data)
    assert a["totals"] == {"gross": "0.03", "net": "0.02", "tax": "0.01"}
    assert a["rows"][0]["split_difference_minor"] == "1"
    data["inclusive_split"] = "net_first"
    assert "totals" not in check(data)
    data["rows"][0]["tax_base"] = "0.03"
    assert check(data)["totals"]["tax"] == "0.00"
    del data["inclusive_split"]
    assert "inclusive_split_required" in check(data)["rows"][0]["issues"]


def test_precision_does_not_depend_on_host_defaults():
    price = "9999999999999999.99999999"
    units = "999999999999"
    data = quote(unit_price=price, quantity=units)
    with localcontext() as ctx:
        ctx.prec = 5
        row = check(data)["rows"][0]
    assert row["subtotal_delta_minor"] == "-999999999998999999999998990000"
    assert row["expected_subtotal"] == "9999999999989999999999990000.00"


def test_do_not_convert_or_combine_mixed_currency_rows():
    data = example("matched")
    data["rows"][1]["currency"] = "GBP"
    out = check(data)
    assert "totals" not in out
    assert (
        out["rows"][1]["currency"] == "GBP"
        and out["rows"][1]["original"]["subtotal"] == "110.00"
    )
    assert "unsupported_currency" in check(quote("XYZ"))["rows"][0]["issues"]


def test_missing_policy_and_mismatched_declared_total():
    data = example("matched")
    data["declared_total"] = "143.02"
    assert check(data)["total_delta_minor"] == "1" and "totals" not in check(data)
    del data["rounding"]
    assert check(data)["blocked_rows"] == ["A-1", "B-1"]


def test_ambiguous_rows_rejected():
    data = example("matched")
    data["rows"][1]["id"] = "A-1"
    with pytest.raises(ValueError):
        check(data)
    data["rows"] = []
    with pytest.raises(ValueError):
        check(data)


@pytest.mark.parametrize(
    "bad",
    [
        '{"id":"secret","id":"other"}',
        '{"rows":[NaN]}',
        '{"price":1.23}',
        '{"x":42}',
        "not JSON",
    ],
)
def test_invalid_file_keeps_content_private(tmp_path, capsys, bad):
    src = tmp_path / "private.json"
    src.write_text(bad)
    assert main(["check", str(src)]) == 1
    capture = capsys.readouterr()
    assert (
        not capture.out and "secret" not in capture.err and "private" not in capture.err
    )


def test_read_only_cli_and_examples(tmp_path, capsys):
    assert main(["example", "unknown"]) == 0
    data = capsys.readouterr().out
    path = tmp_path / "sample.json"
    path.write_text(data)
    assert main(["check", str(path)]) == 2 and path.read_text() == data
    assert list(tmp_path.iterdir()) == [path]
    assert "totals" not in json.loads(capsys.readouterr().out)
    assert main(["demo"]) == 0
    assert json.loads(capsys.readouterr().out)["totals"]["gross"] == "143.01"
