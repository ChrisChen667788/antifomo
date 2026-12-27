"""Read-only local quotation review. All rates in examples are synthetic."""

import argparse
import json
import sys
from pathlib import Path

if __package__:
    from .quote_math import check
else:
    from quote_math import check


def example(case):
    data = {
        "schema": "quote-check-1",
        "currency": "CNY",
        "rounding": "half_up",
        "inclusive_split": "tax_first",
        "declared_total": "143.01",
        "rows": [
            {
                "id": "A-1",
                "currency": "CNY",
                "quantity": "3",
                "unit_price": "10.0017",
                "subtotal": "30.01",
                "tax_included": False,
                "tax_rate_pct": "10",
                "tax_base": "30.01",
                "declared_tax": "3.00",
            },
            {
                "id": "B-1",
                "currency": "CNY",
                "quantity": "1",
                "unit_price": "110",
                "subtotal": "110.00",
                "tax_included": True,
                "tax_rate_pct": "10",
                "tax_base": "100.00",
                "declared_tax": "10.00",
            },
        ],
    }
    if case == "unknown":
        del data["rows"][1]["tax_base"]
    if case == "difference":
        data["rows"][0]["subtotal"] = "30.00"
    return data


def unique(fields):
    result = {}
    for key, value in fields:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def reject(_):
    raise ValueError("non-decimal input")


def load(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("not a regular file")
    limit = 4 * 1024 * 1024
    with path.open("rb") as src:
        raw = src.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("file too large")
    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique,
        parse_constant=reject,
        parse_float=reject,
        parse_int=reject,
    )


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    for action in ("demo", "example"):
        modes.add_parser(action).add_argument(
            "case",
            choices=["matched", "unknown", "difference"],
            default="matched",
            nargs="?",
        )
    modes.add_parser("check").add_argument("file", type=Path)
    a = parser.parse_args(args)
    try:
        data = load(a.file) if a.action == "check" else example(a.case)
        result = data if a.action == "example" else check(data)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 2 if result.get("status") == "review" else 0
    except (OSError, ValueError, RecursionError, ArithmeticError):
        print(
            "Invalid quotation or local file. Check schema, identifiers and exact decimal strings.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
