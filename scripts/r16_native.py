"""Offline installer and synthetic acceptance runner. Never opens a user database."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from r15_handoff import execute, rehearse
from r15_handoff_package import LOCK, TEMPLATE, extract
from r15_handoff_store import digest, require


def preflight(source, build, fonts, wheels):
    """Return actionable check codes only. No local paths or environment dumps."""
    checks = {}
    checks["python_3_11"] = sys.version_info[:2] == (3, 11)
    for tool in (*build["required_tools"], "node", "npm"):
        checks["tool_" + tool] = bool(shutil.which(tool))
    if checks["tool_node"]:
        checks["node_22"] = subprocess.check_output(
            ["node", "--version"], text=True
        ).startswith("v22.")
    docs = json.loads((source / "package.json").read_bytes())
    lock = json.loads((source / "package-lock.json").read_bytes())["packages"][""]
    checks["npm_lock"] = all(
        lock.get(key, {}) == docs.get(key, {})
        for key in ("dependencies", "devDependencies", "optionalDependencies")
    )
    config = dict(
        row.split("=", 1)
        for row in (source / TEMPLATE).read_text().splitlines()
        if row and not row.startswith("#")
    )
    checks["native_only"] = all(
        config.get(k) == v
        for k, v in {
            "COMMERCIAL_TEAM_MODE": "true",
            "WECHAT_AGENT_AUTO_START": "false",
            "WECHAT_URL_SEARCH_ENABLED": "false",
            "COMMERCIAL_MEMORY_CONFIG_PATH": "",
            "LLM_PROVIDER": "mock",
            "PENDING_ITEM_RECOVERY_ENABLED": "false",
            "RESEARCH_JOB_WORKER_ENABLED": "false",
            "STRATEGY_LLM_PROVIDER": "mock",
        }.items()
    )
    font_hashes = {
        digest(p.read_bytes())
        for p in fonts.glob("*")
        if p.is_file()
        and not p.is_symlink()
        and p.suffix.lower() in {".otf", ".ttf", ".ttc"}
    }
    checks["font_pair"] = len(font_hashes) >= 2
    requirements = (source / LOCK).read_text().replace(chr(92) + "\n", " ")
    hashes = {
        digest(p.read_bytes())
        for p in wheels.glob("*.whl")
        if not p.is_symlink() and p.is_file()
    }
    missing = []
    for row in requirements.splitlines():
        if "==" in row and not row.startswith("#"):
            if not set(re.findall(r"sha256:([0-9a-f]{64})", row)) & hashes:
                missing.append(row.split("==", 1)[0])
    checks["locked_wheels"] = bool(hashes) and not missing and "==" in requirements
    return {
        "checks": checks,
        "missing_wheels": missing,
        "ok": all(checks.values()),
        "build_digest": build["build_digest"],
        "schema_revision": build["schema_revision"],
        "version": build["version"],
        "file_count": len(build["files"]),
    }


def install(source, directory, wheels):
    # A new venv for each path, even when the package bytes are identical.
    require(not directory.exists() and not directory.is_symlink(), "environment_exists")
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(directory.parent),
        PIP_CONFIG_FILE=os.devnull,
        PIP_NO_INDEX="1",
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        PYTHONNOUSERSITE="1",
    )
    subprocess.run(
        [sys.executable, "-I", "-m", "venv", str(directory)],
        check=True,
        env=env,
        timeout=120,
        capture_output=True,
    )
    python = directory / "bin/python"
    for action in [
        [
            "install",
            "--no-index",
            "--only-binary=:all:",
            "--no-cache-dir",
            "--no-compile",
            "--find-links",
            str(wheels.resolve()),
            "--require-hashes",
            "-r",
            str(source / LOCK),
        ],
        ["check"],
    ]:
        subprocess.run(
            [str(python), "-I", "-m", "pip", *action],
            check=True,
            timeout=240,
            capture_output=True,
            env=env,
        )
    return python


def run(args, work, report):
    start = time.monotonic()

    def mark(step):
        nonlocal start
        report["durations_ms"][step] = round((time.monotonic() - start) * 1000, 3)
        start = time.monotonic()

    source = work / "source"
    report["stage"] = "archive"
    build = extract(args.bundle, args.sha256, source)
    mark("archive")
    report["stage"] = "preflight"
    report["environment"] = preflight(source, build, args.fonts, args.wheels)
    require(report["environment"]["ok"], "preflight_failed")
    mark("preflight")
    if args.mode == "doctor":
        return
    report["stage"] = "empty_install"
    args.empty_python = install(source, work / "empty-env", args.wheels)
    mark("empty_install")
    if args.mode == "install":
        report["stage"] = "frontend_install"
        subprocess.run(
            [
                "npm",
                "ci",
                "--offline",
                "--ignore-scripts",
                "--no-audit",
                "--no-fund",
                "--userconfig=/dev/null",
            ],
            cwd=source,
            env=dict(
                PATH=os.environ["PATH"],
                HOME=str(work),
                npm_config_cache=str(Path.home() / ".npm"),
            ),
            check=True,
            timeout=420,
            capture_output=True,
        )
        mark("frontend_install")
        return
    if args.mode == "empty":
        report["stage"] = "empty"
        empty = work / "empty"
        empty.mkdir()
        extract(args.bundle, args.sha256, empty / "source")
        data = execute(empty, args.empty_python, args.fonts, build)
        report["empty"] = dict(
            steps=data["steps"],
            external_calls=data["network_connects"] + data["memory_requests"],
            revoked_downloads=data["revoked_downloads"],
            approved_downloads=data["approved_downloads"],
        )
        mark("empty")
        return
    report["stage"] = "restore_install"
    args.restore_python = install(source, work / "restore-env", args.wheels)
    mark("restore_install")
    report["stage"] = "exercise"
    report["exercise"] = rehearse(args, work)
    mark("exercise")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["doctor", "install", "empty", "recover"])
    parser.add_argument("bundle", type=Path)
    for flag in ("fonts", "wheels", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--destination", type=Path, help="install only, must be new")
    args = parser.parse_args()
    if (args.mode == "install") != (args.destination is not None):
        parser.error(
            "install requires a new --destination. Other modes use temporary directories."
        )
    report = dict(
        mode=args.mode,
        archive_sha256=args.sha256,
        scope="isolated_engineering",
        independent_operator=False,
        release_approved=False,
        ok=False,
        durations_ms={},
        stage="prepare",
    )
    if not re.fullmatch("[0-9a-f]{64}", args.sha256):
        parser.error("invalid sha256")
    with args.output.open("x") as out:
        try:
            if args.destination:
                dest = args.destination.absolute()
                dest.mkdir(mode=0o700)
                # macOS /tmp resolves to /private/tmp. The leaf must still be exclusively created.
                run(args, dest.resolve(strict=True), report)
                (dest / "INSTALL_COMPLETE").write_text(args.sha256 + "\n")
            else:
                with TemporaryDirectory(prefix="af-native-") as tmp:
                    run(args, Path(tmp).resolve(), report)
            report.update(ok=True, stage="complete")
        except Exception as exc:
            report["reason"] = (
                str(exc)
                if type(exc) is ValueError and re.fullmatch(r"[a-z_]{1,80}", str(exc))
                else type(exc).__name__
            )
            if isinstance(exc, subprocess.CalledProcessError):
                report["return_code"] = exc.returncode
            raise
        finally:
            json.dump(report, out, indent=2, ensure_ascii=False, default=str)
            out.write("\n")


if __name__ == "__main__":
    main()
