"""Temporary SQLite recovery drills, local dependency and legacy plugin checks."""

import shutil
import sqlite3
import sys
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from tempfile import TemporaryDirectory

from forecast_io import Parser, ensure, load, run
from ops_store import create, drill, export, sample, verify

ROOT = Path(__file__).resolve().parents[2]


def preflight():
    from packaging.requirements import Requirement

    requirements = ROOT / "backend/requirements.txt"
    dependencies = []
    for line in requirements.read_text().splitlines():
        line = line.partition("#")[0].strip()
        if not line:
            continue
        dep = Requirement(line)
        if dep.marker and not dep.marker.evaluate():
            continue
        try:
            current = version(dep.name)
        except PackageNotFoundError:
            current = None
        dependencies.append(
            {
                "package": dep.name,
                "required": str(dep.specifier),
                "installed": current,
                "matches": current is not None and current in dep.specifier,
            }
        )
    packages = load(ROOT / "package-lock.json")["packages"]
    web = []
    for name in ("react", "react-dom", "next"):
        key = "node_modules/" + name
        required = packages[key]["version"]
        try:
            actual = load(ROOT / key / "package.json")["version"]
        except (KeyError, OSError, ValueError):
            actual = None
        web.append(
            {
                "package": name,
                "required": required,
                "installed": actual,
                "matches": actual == required,
            }
        )
    tools = {
        name: bool(shutil.which(name))
        for name in ("node", "npm", "soffice", "pdfinfo", "pdftotext", "pdftoppm")
    }
    paths = (
        "backend/requirements.txt",
        "backend/requirements-r15.lock",
        "package-lock.json",
        "backend/tests/test_r5_commercial_journey.py",
        "backend/tests/r15_handoff_journey.py",
    )
    files = {}
    for name in paths:
        file = ROOT / name
        files[name] = (
            sha256(file.read_bytes()).hexdigest()
            if file.is_file() and not file.is_symlink()
            else None
        )
    return {
        "python": ".".join(str(x) for x in sys.version_info[:3]),
        "sqlite": sqlite3.sqlite_version,
        "python_packages": dependencies,
        "web_core": web,
        "programs_on_path": tools,
        "files": files,
        "missing_or_mismatched": [
            r["package"] for r in dependencies + web if not r["matches"]
        ],
        "fresh_install_verified": False,
        "workflow_executed": False,
    }


def main():
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("example", "preflight"):
        sub.add_parser(mode)
    sub.add_parser("drill").add_argument("counts", type=int, nargs="*")
    sub.add_parser("export").add_argument("count", type=int)
    for mode in ("verify", "plugins"):
        sub.add_parser(mode).add_argument("input")
    args = parser.parse_args()
    if args.mode == "preflight":
        return preflight()
    if args.mode == "verify":
        payload = load(args.input)
        rows = verify(payload)
        return {
            "documents": len(rows),
            "verified_attachments": len(rows),
            "digest": payload["digest"],
            "trusted_origin": False,
        }
    if args.mode in ("example", "plugins"):
        from ops_plugins import example, report

        return example() if args.mode == "example" else report(load(args.input))
    try:
        if args.mode == "export":
            with TemporaryDirectory() as tmp:
                scope = (Path(tmp) / "source.sqlite", "example", "GB")
                create(*scope, sample(args.count))
                return export(scope)
        sizes = args.counts or [10, 100, 1000]
        ensure(len(sizes) <= 10 and all(1 <= n <= 3000 for n in sizes))
        results = []
        for n in sizes:
            with TemporaryDirectory() as tmp:
                results.append(drill(Path(tmp), n))
        return {
            "synthetic": True,
            "temporary_sqlite": True,
            "production": False,
            "runs": results,
        }
    except (sqlite3.Error, RuntimeError, TimeoutError):
        raise ValueError("drill_failed") from None


if __name__ == "__main__":
    run(main)
