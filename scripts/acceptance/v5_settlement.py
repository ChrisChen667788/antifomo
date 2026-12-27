"""Compare explicit local ledger, statement and exchange-rate exports. Never posts."""

import argparse
import hashlib
import json
import os
import stat
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.services.commercial_settlement_audit import MAX_BYTES, Rejected, compare


def example():
    """Deterministic fixtures for a synthetic sale and partial reversal."""
    scope = {
        "organization": str(UUID(int=1)),
        "account": str(UUID(int=2)),
        "window_start": "2026-05-01T00:00:00Z",
        "window_end": "2026-06-01T00:00:00Z",
    }

    def encode(obj):
        return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode()

    original = b"SYNTHETIC BANK EVIDENCE ONLY\n"
    rate = b"SYNTHETIC CONVERSION EVIDENCE ONLY\n"
    plan, bank, quotes = [], [], []
    for i, (amount, net) in enumerate([(10000, 71950), (2500, 18050)], 1):
        common = {"bank_reference": f"B{i}", "booked": f"2026-05-0{i}T12:00:00Z"}
        plan.append(
            {
                **common,
                "project": str(UUID(int=3)),
                "contract": "C1",
                "phase": 1,
                "receipt": f"P{i}",
                "reverse": "P1" if i == 2 else None,
                "currency": "USD",
                "amount": amount,
                "evidence": hashlib.sha256(original).hexdigest(),
                "fx_evidence": hashlib.sha256(rate).hexdigest(),
            }
        )
        bank.append(
            {
                **common,
                "currency": "CNY",
                "amount": net,
                "direction": "debit" if i == 2 else "credit",
                "reverse_reference": "B1" if i == 2 else None,
            }
        )
        quotes.append(
            {
                "bank_reference": common["bank_reference"],
                "source": "USD",
                "target": "CNY",
                "numerator": 72,
                "denominator": 10,
                "fee_minor": 50,
                "valid_from": scope["window_start"],
                "valid_until": scope["window_end"],
                "evidence": hashlib.sha256(rate).hexdigest(),
            }
        )
    statement = encode(
        {**scope, "original_sha256": hashlib.sha256(original).hexdigest(), "rows": bank}
    )
    fx = encode({**scope, "rows": quotes})
    expected = encode(
        {
            **scope,
            "rows": plan,
            "statement_sha256": hashlib.sha256(statement).hexdigest(),
            "fx_sha256": hashlib.sha256(fx).hexdigest(),
        }
    )
    return {
        "plan": expected,
        "statement": statement,
        "fx": fx,
        "bank-original": original,
        "fx-original": rate,
    }


def read_file(path: Path):
    if path.is_symlink() or not path.is_file():
        raise Rejected("regular_file_required")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise Rejected("invalid_size_or_type")
        data = stream.read(MAX_BYTES + 1)
        if (
            len(data) != info.st_size
            or os.fstat(stream.fileno()).st_mtime_ns != info.st_mtime_ns
        ):
            raise Rejected("source_changed")
    return data


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Rejected("invalid_arguments")


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="mode", required=True)
    actions.add_parser("demo")
    sample = actions.add_parser("example")
    sample.add_argument(
        "part", choices=("plan", "statement", "fx", "bank-original", "fx-original")
    )
    cmd = actions.add_parser("compare", allow_abbrev=False)
    cmd.add_argument("--organization", type=UUID, required=True)
    cmd.add_argument("--account", type=UUID, required=True)
    cmd.add_argument("--plan", type=Path, required=True)
    cmd.add_argument("--statement", type=Path, required=True)
    cmd.add_argument("--fx", type=Path)
    cmd.add_argument("--bank-original", type=Path)
    cmd.add_argument("--fx-original", type=Path, action="append", default=[])
    args = parser.parse_args()
    if args.mode == "example":
        sys.stdout.buffer.write(example()[args.part])
        return 0
    if args.mode == "demo":
        sample = example()
        report = compare(
            sample["plan"],
            sample["statement"],
            fx_data=sample["fx"],
            organization=UUID(int=1),
            account=UUID(int=2),
            as_of=datetime(2026, 6, 1, tzinfo=UTC),
        )
    else:
        if len(args.fx_original) > 100:
            raise Rejected("too_many_originals")
        report = compare(
            read_file(args.plan),
            read_file(args.statement),
            organization=args.organization,
            account=args.account,
            as_of=datetime.now(UTC),
            fx_data=read_file(args.fx) if args.fx is not None else None,
            bank_original_digest=hashlib.sha256(
                read_file(args.bank_original)
            ).hexdigest()
            if args.bank_original
            else None,
            fx_original_digests={
                hashlib.sha256(read_file(path)).hexdigest() for path in args.fx_original
            }
            if args.fx_original
            else None,
        )
    print(
        json.dumps(
            {
                "input": "synthetic_demo" if args.mode == "demo" else "supplied_files",
                **report,
            },
            indent=2,
        )
    )
    return int(report["status"] != "review_required")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Rejected as exc:
        print(json.dumps({"error": str(exc), "posting_allowed": False}))
    except (ValueError, TypeError, OSError, OverflowError, RecursionError):
        # Validation messages can carry private filenames or entire input rows.
        print(json.dumps({"error": "invalid_input", "posting_allowed": False}))
    raise SystemExit(2)
