"""Prepare scoped reference migrations from authorized project ledger exports. No source text is emitted."""

import sys
from pathlib import Path

from forecast_io import Parser, ensure, load, run

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.review.references import (
    Address,
    Batch,
    Hex,
    Legacy,
    Lot,
    Record,
    Scope,
    catalogue,
    plan,
    propose,
    resolve,
)

__all__ = [
    "Address",
    "Batch",
    "Hex",
    "Legacy",
    "Lot",
    "Record",
    "Scope",
    "catalogue",
    "main",
    "plan",
    "propose",
    "resolve",
]


def main():
    cli = Parser(description=__doc__)
    cli.add_argument("mode", choices=["plan", "check"])
    cli.add_argument("input")
    args = cli.parse_args()
    data = load(args.input)
    if args.mode == "plan":
        return plan(data)
    ensure(set(data) == {"projects", "address", "start", "end"})
    return resolve(**data)


if __name__ == "__main__":
    run(main)
