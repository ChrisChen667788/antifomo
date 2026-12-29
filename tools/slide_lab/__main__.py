"""Run explicitly on selected local files. No telemetry, downloads or scheduler."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from .catalog import save, scan


def fit(work, dest, rounds, feedback=None, pilot=None):
    from .model import train

    def read(name):
        source = work / (name + ".jsonl")
        if (
            source.is_symlink()
            or not source.is_file()
            or source.stat().st_size > 512 * 1024**2
        ):
            raise ValueError("catalog")
        with source.open() as stream:
            return [json.loads(s) for s in stream]

    def optional(src, limit):
        if not src:
            return None
        if src.is_symlink() or not src.is_file() or src.stat().st_size > limit:
            raise ValueError("input")
        v = json.loads(src.read_text(encoding="utf-8"))
        if not isinstance(v, list):
            raise TypeError("array expected")
        return v

    if dest.exists():
        raise ValueError("choose a new run folder")
    decks = read("pages")
    assets = read("assets") if (work / "assets.jsonl").exists() else []
    profile, metrics = train(
        decks,
        assets,
        rounds,
        optional(feedback, 128 * 1024),
        set(optional(pilot, 16 * 1024**2) or []),
    )
    dest.mkdir(mode=0o700, parents=True)
    save(dest / "style.json", profile)
    save(dest / "metrics.json", metrics)
    save(dest / "seen.json", [d["id"] for d in decks])
    return {
        "decks": len(decks),
        "family_count": metrics["distinct_families"],
        "score_gate": metrics["fit"]["enabled"],
        "profile": profile,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    scan_cmd = commands.add_parser("scan")
    scan_cmd.add_argument("--root", type=Path, action="append", required=True)
    scan_cmd.add_argument("--work", type=Path, required=True)
    scan_cmd.add_argument("--group", choices=["pages", "assets"], required=True)
    scan_cmd.add_argument("--refresh", action="store_true")
    fit_cmd = commands.add_parser("train")
    fit_cmd.add_argument("--work", type=Path, required=True)
    fit_cmd.add_argument("--out", type=Path, required=True)
    fit_cmd.add_argument("--rounds", type=int, choices=range(1, 9), default=8)
    fit_cmd.add_argument("--feedback", type=Path)
    fit_cmd.add_argument("--exclude-from-test", type=Path)
    exp = commands.add_parser("compare")
    exp.add_argument("--input", type=Path, required=True)
    exp.add_argument("--fit", type=Path, required=True)
    exp.add_argument("--out", type=Path, required=True)
    exp.add_argument("--use-palette", action="store_true")
    exp.add_argument(
        "--inspect",
        action="store_true",
        help="check visual regressions on actual native renders",
    )
    exp.add_argument(
        "--material", type=Path, help="optional local layer/material statistics"
    )
    args = parser.parse_args()
    os.umask(0o077)
    # Set the temp root before any render, and never fall back to local disk.
    work = args.work if args.action != "compare" else args.out.parent
    if not work.is_dir() or work.is_symlink() or work.resolve() == Path("/"):
        parser.error("Choose an existing private working folder")
    scratch = work.resolve() / ".slide-lab-tmp"
    if scratch.is_symlink():
        parser.error("Unsafe temp folder")
    scratch.mkdir(mode=0o700, exist_ok=True)
    tempfile.tempdir = os.environ["TMPDIR"] = str(scratch)
    try:
        if args.action == "scan":
            result = scan(args.root, args.work, args.group, refresh=args.refresh)
        elif args.action == "train":
            result = fit(
                args.work, args.out, args.rounds, args.feedback, args.exclude_from_test
            )
        else:
            from .trials import compete

            trial = compete(
                args.input,
                args.fit,
                args.out,
                args.use_palette,
                inspect=args.inspect,
                material=args.material,
            )
            result = {
                "pages": len(trial["pages"]),
                "rollback": trial["rollback"],
                "fonts": trial["fonts"],
            }
    except Exception as exc:  # noqa: BLE001 - redact third-party parsers at CLI boundary
        # File parsers and validators can include business text in error messages.
        print(
            "Local run stopped ("
            + type(exc).__name__
            + "). Check inputs, distinct families, output directory and rendering tools.",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
