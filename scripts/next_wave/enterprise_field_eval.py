"""Read-only field diagnostics with optional externally pinned FIFO receipts.

Does not open team databases or start a model. Only aggregate model metrics are returned.
"""

import argparse
import json
from pathlib import Path

import enterprise_quality as quality
import enterprise_recall as recall
from forecast_io import ensure


def evaluate(inputs):
    results = []
    for path, pin in inputs:
        file = Path(path)
        ensure(
            file.is_file() and not file.is_symlink() and file.stat().st_size <= 380000
        )
        with file.open("rb") as stream:
            data = stream.read(380001)
        ensure(len(data) <= 380000)
        audit = quality.audit(data.decode("utf-8"), pin)
        ensure(not any(row["sha256"] == pin for row in results))
        results.append(audit)
    return {
        "schema": "af.field.eval.1",
        "search": recall.diagnostic(),
        "reviewed_receipts": results,
        "new_model_calls": 0,
        "production_approved": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--receipt", nargs=2, action="append", metavar=("FILE", "SHA256"), default=[]
    )
    args = parser.parse_args()
    try:
        result = evaluate(args.receipt)
    except (
        OSError,
        TypeError,
        KeyError,
        IndexError,
        ValueError,
        RecursionError,
        ArithmeticError,
    ):
        parser.error("invalid receipt, digest or schema")
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
