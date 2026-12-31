"""Offline, reversible adjacent partition conversion; never activate a live store."""

import argparse
import json
import os
import sqlite3
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import enterprise_ops as ops
from enterprise_restore import read_package
from forecast_io import ensure
from guarded import digest


def convert(package, *, space, region, expected, direction, original=None):
    forward = direction == "forward"
    ensure(direction in ("forward", "rollback"))
    names = list(ops.SCHEMAS)
    source = package.get("schema")
    ensure(source in names)
    idx = names.index(source) + (1 if forward else -1)
    ensure(0 <= idx < len(names))
    destination = names[idx]
    older, newer = (source, destination) if forward else (destination, source)
    prior = ops.SCHEMAS[older]
    before, attachments = ops._check(package, region, space, expected)
    target = deepcopy(package)
    target["schema"] = destination
    for row in target["projects"]:
        for kind in sorted(set(ops.SCHEMAS[newer]) - set(prior)):
            empty = {
                "revision": 0,
                "data": {},
                "digest": digest([row["project"], kind, 0, {}]),
            }
            if forward:
                row["modules"][kind] = empty
            else:
                ensure(row["modules"].pop(kind) == empty)
    del target["digest"]
    target["digest"] = digest(target)
    if not forward:
        # Require the separately retained starting digest. Never drop later edits.
        ensure(target["digest"] == original)
    after, assets = ops._check(target, region, space, target["digest"])
    ensure(assets == attachments)
    old, new = (before, after) if forward else (after, before)
    ensure(old == {k: v for k, v in new.items() if k[1] in (*prior, "source")})
    return target


def run(package, *, space, region, expected, direction, original=None):
    target = convert(
        package,
        space=space,
        region=region,
        expected=expected,
        direction=direction,
        original=original,
    )
    inverse = convert(
        target,
        space=space,
        region=region,
        expected=target["digest"],
        direction="rollback" if direction == "forward" else "forward",
        original=expected,
    )
    ensure(ops.raw(inverse) == ops.raw(package))
    results = []
    with TemporaryDirectory(prefix="af-649-") as directory:
        for idx, item in enumerate((package, target, inverse)):
            result = ops.restore(
                item,
                space=space,
                region=region,
                expected=item["digest"],
                path=Path(directory) / f"station-{idx}.sqlite",
            )
            ensure(not result["differences"])
            results.append(
                {
                    "schema": item["schema"],
                    "objects": result["objects"],
                    "attachments": result["attachments"],
                }
            )
    return target, {
        "stations": results,
        "roundtrip": True,
        "original_unchanged": True,
        "activated": False,
        "production_approved": False,
        "digest": target["digest"],
    }


def rehearse(package, *, space, region, expected, target_generation=None):
    """Upgrade to the newest format and reverse every hop using independent receipts.

    Each station is validated in a separate SQLite file. Only the candidate at the
    top is returned, without replacing an existing partition or writing to production.
    """
    schemas = list(ops.SCHEMAS)
    if target_generation is not None:
        ensure(
            type(target_generation) is int
            and 6 <= target_generation <= 4 + len(schemas)
        )
        schemas = schemas[: target_generation - 4]
    ensure(isinstance(package, dict) and package.get("schema") in schemas[:-1])
    steps = len(schemas) - 1 - schemas.index(package["schema"])
    source = package
    retained = []
    receipt = []
    with TemporaryDirectory(prefix="af-rehearse-") as directory:

        def station(data, trusted):
            report = ops.restore(
                data,
                space=space,
                region=region,
                expected=trusted,
                path=Path(directory) / f"station-{len(receipt)}.sqlite",
            )
            receipt.append(
                {
                    "schema": data["schema"],
                    "digest": trusted,
                    "projects": report["projects"],
                    "objects": report["objects"],
                    "attachments": report["attachments"],
                }
            )

        station(source, expected)
        for _ in range(steps):
            retained.append(expected)
            source = convert(
                source,
                space=space,
                region=region,
                expected=expected,
                direction="forward",
            )
            expected = source["digest"]
            station(source, expected)
        candidate = source
        for old in reversed(retained):
            source = convert(
                source,
                space=space,
                region=region,
                expected=expected,
                direction="rollback",
                original=old,
            )
            station(source, old)
            expected = old
        ensure(ops.raw(source) == ops.raw(package))
    return candidate, {
        "stations": receipt,
        "digest": candidate["digest"],
        "roundtrip": True,
        "original_unchanged": True,
        "activated": False,
        "production_approved": False,
    }


def publish(target, dest):
    # No overwrite; link only after a complete, verified write on the same volume.
    with TemporaryDirectory(dir=dest.parent, prefix=".af-649-") as directory:
        stage = Path(directory) / "data"
        with stage.open("xb") as f:
            f.write(ops.raw(target))
            f.flush()
            os.fsync(f.fileno())
        ensure(read_package(stage) == target)
        os.chmod(stage, 0o600)
        os.link(stage, dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("direction", choices=["forward", "rollback", "rehearse"])
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    for field in ("space", "region", "expected"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--original")
    parser.add_argument(
        "--target-generation",
        type=int,
        help="Stop rehearsal at an older supported generation",
    )
    args = parser.parse_args()
    try:
        ensure((args.direction == "rollback") == bool(args.original))
        ensure(args.target_generation is None or args.direction == "rehearse")
        operation = rehearse if args.direction == "rehearse" else run
        extra = (
            {"target_generation": args.target_generation}
            if operation is rehearse
            else {"direction": args.direction, "original": args.original}
        )
        result, receipt = operation(
            read_package(args.source),
            space=args.space,
            region=args.region,
            expected=args.expected,
            **extra,
        )
        publish(result, args.dest)
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        RecursionError,
        OverflowError,
        sqlite3.Error,
    ):
        raise SystemExit("migration_refused") from None
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
