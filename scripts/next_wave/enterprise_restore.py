"""Verify a candidate export and materialize a new, non-live SQLite audit copy."""

import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

from enterprise_ops import MAX_PACKAGE, restore
from forecast_io import Parser, ensure, fields, invalid


def read_package(path):
    path = Path(path)
    ensure(path.is_file() and not path.is_symlink())
    # Accommodate a pretty-printed envelope. restore() also enforces canonical size.
    with path.open("rb") as stream:
        data = stream.read(2 * MAX_PACKAGE + 1)
    ensure(len(data) <= 2 * MAX_PACKAGE)
    obj = json.loads(
        data.decode("utf-8"), object_pairs_hook=fields, parse_constant=invalid
    )
    ensure(isinstance(obj, dict))
    return obj["package"] if set(obj) == {"package"} else obj


def main(argv=None):
    parser = Parser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--region", required=True)
    parser.add_argument("--space", required=True)
    parser.add_argument("--expected", required=True)
    parser.add_argument("--compare", type=Path)
    try:
        args = parser.parse_args(argv)
        ensure(str(args.target) != ":memory:")
        report = restore(
            read_package(args.package),
            region=args.region,
            space=args.space,
            expected=args.expected,
            path=args.target,
            current=read_package(args.compare) if args.compare else None,
        )
        # Project identifiers are permitted only inside the authorized database.
        differences = report.pop("differences")
        report["differences_by_module"] = (
            dict(Counter(x["module"] for x in differences))
            if differences is not None
            else None
        )
        print(json.dumps(report, sort_keys=True))
        return 0
    except (
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        OSError,
        sqlite3.Error,
        RecursionError,
    ):
        print('{"error":"restore_refused"}', file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
