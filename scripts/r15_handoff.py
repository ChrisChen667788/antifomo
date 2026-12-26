"""Freeze a candidate; verify, unpack and exercise it without an existing workspace."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from r15_handoff_package import RELEASES, TEMPLATE, extract, package
from r15_handoff_store import pending_writes, reader, backup, digest, readonly_control, recover, require, stamp


def execute(stage, python, fonts, build, *, inject_unknown=False):
    app = stage / "source"
    settings = (app / TEMPLATE).read_text().splitlines()
    env = dict(line.split("=", 1) for line in settings if line and not line.startswith("#"))
    for path in ("home", "tmp", "fonts"):
        (stage / path).mkdir(mode=0o700)
    font_hashes = []
    for font in sorted(fonts.iterdir()):
        if not font.is_symlink() and font.is_file() and font.suffix.lower() in {".ttf", ".otf", ".ttc"}:
            body = font.read_bytes()
            (stage / "fonts" / font.name).write_bytes(body)
            font_hashes.append(digest(body))
    require(len(set(font_hashes)) >= 2, "missing_regular_or_bold_font")
    tools = [shutil.which(name) for name in build["required_tools"]]
    require(all(tools), "missing_pdf_tools")
    path = os.pathsep.join(
        dict.fromkeys([str(python.parent), *(str(Path(p).parent) for p in tools), "/usr/bin", "/bin"])
    )
    env.update(
        HOME=str(stage / "home"),
        TMPDIR=str(stage / "tmp"),
        PATH=path,
        LANG="en_US.UTF-8",
        DATABASE_URL="sqlite:///" + str(stage / "business.sqlite"),
        COMMERCIAL_PDF_FONT_DIR=str(stage / "fonts"),
    )
    if inject_unknown:
        env["AF_REHEARSE_LOST_ACK"] = "1"
    cmd = [
        str(python),
        "-IB",
        str(app / "scripts/r15_handoff_worker.py"),
        stage.name,
        build["schema_revision"],
    ]
    result = subprocess.run(
        cmd, check=False, cwd=app / "backend", env=env, capture_output=True, text=True, timeout=180
    )
    if result.returncode:
        raise RuntimeError(f"{stage.name} failed: {result.stderr[-2200:]}")
    receipt = json.loads((stage / "receipt.json").read_text())
    receipt["font_sha256"] = font_hashes
    return receipt


def engineering_observations(paths):
    """Summarize only measured runs. A deployment attestation must come from an independent reviewer."""
    observations = {}
    for route in ("empty", "restored"):
        entry = paths[route]
        require(
            entry["path"] == route and entry["operator_role"] == "synthetic_engineering",
            "invalid_engineering_route",
        )
        observations[route] = {
            "provenance": "rehearsal",
            "evidence_sha256": stamp(entry),
            "values": {
                "steps": entry["steps_passed"],
                "independent": False,
                "signed_pair": entry["approved_downloads"] == 2
                and entry["issued_version"] == entry["issued"]["book_revision"]
                and set(entry["attachment_manifest"]) == {"issued.docx", "issued.pdf"},
                "denied_downloads": entry["revoked_downloads"]
                + (entry["previous_files"] or {}).get("revoked_downloads", 0),
                "external_calls": entry["network_connects"] + entry["memory_requests"],
                "help_count": entry["help_count"],
            },
        }
    return observations


def rehearse(args, root):
    require(
        args.empty_python.absolute().parent.resolve() != args.restore_python.absolute().parent.resolve(),
        "two_separate_environments_required",
    )
    archive = args.bundle

    def fresh(name, create=True):
        stage = root / name
        if create:
            stage.mkdir(mode=0o700)
        return stage

    initial = fresh("empty")
    build = extract(archive, args.sha256, initial / "source")
    inject = build["version"] in ("2.157.2", "2.163.2", "2.163.3", "2.193.2", "2.218.2", "2.243.2", "2.246.2", "2.252.2", "2.302.2")
    first = execute(initial, args.empty_python, args.fonts, build, inject_unknown=inject)
    case = first.copy()
    original = root / "matched"
    meta = backup(initial / "business.sqlite", initial / "issued", case, original, build, expect_unknown=inject)
    trusted = stamp(meta)
    print("empty 7/7, backup and subsequent withdrawal verified", flush=True)
    result = {
        "scope": "isolated_engineering",
        "independent_operator": False,
        "release_approved": False,
        "build": {k: v for k, v in build.items() if k != "files"},
        "files": len(build["files"]),
        "archive_sha256": args.sha256,
        "backup_manifest_sha256": trusted,
        "backup": meta,
        "paths": {"empty": first},
        "readonly": readonly_control(root, case, build),
    }

    corrupt = root / "quarantine"
    shutil.copytree(original, corrupt)
    with (corrupt / "issued.pdf").open("ab") as handle:
        handle.write(b"synthetic-corruption")
    try:
        recover(corrupt, root / "should-not-exist", meta, build, case, trusted)
    except ValueError as exc:
        require(
            str(exc) == "digest_mismatch:issued.pdf" and not (root / "should-not-exist").exists(),
            "incorrect_attachment_guard",
        )
        result["corruption"] = {"isolated": True, "business_accepted": False, "bad_files": ["issued.pdf"]}
    else:
        raise ValueError("corrupted_file_accepted")

    if inject:
        try:
            recover(original, root / "stale", {**meta,"current_acl":meta["prior_acl"]}, build, case, trusted)
        except ValueError as exc:
            require(str(exc) == "untrusted_backup_manifest" and not (root / "stale").exists(),"bad_acl_guard")
            result["stale_acl_rejected"] = True
        else:
            raise ValueError("stale_acl_accepted")

    for route in ("restored", "interruption", "rollback"):
        stage = fresh(route, False)
        # Reopen the original backup every time. Never downgrade or reopen a failed migration.
        status = recover(original, stage, meta, build, case, trusted)
        verified = extract(archive, args.sha256, stage / "source")
        require(verified == build, "application_drift")
        previous = {
            k: case[k]
            for k in ("space_id", "opportunity_id", "member_id", "issued", "word_sha256", "pdf_sha256")
        }
        (stage / "previous.json").write_text(json.dumps(previous))
        receipt = execute(stage, args.restore_python, args.fonts, build)
        if route == "interruption":
            require(receipt.get("must_isolate"), "fault_not_exercised")
            stage.rename(root / "quarantined-upgrade")
            result["fault"] = {
                **receipt,
                "help_count": 1,
                "assistance": "simulated_author_rollback",
                "upgrade_accepted": False,
                "rollback_build": build["build_digest"],
                "original_backup": trusted,
            }
            print("interruption isolated; original candidate and backup selected", flush=True)
            continue
        require(
            receipt["space_id"] != case["space_id"] and receipt["font_sha256"] == case["font_sha256"],
            "reused_space_or_changed_fonts",
        )
        if inject:
            with reader(stage / "business.sqlite") as db:
                after = pending_writes(db)
            require(after == meta["pending_writes"], "unknown_write_changed")
            require(receipt["memory_requests"] == receipt["network_connects"] == 0, "unexpected_replay")
            status.update(pending_writes=after, external_write_retries=receipt["memory_requests"])
        result["paths"][route] = {**receipt, "recovery": status}
        print(f"{route} 7/7 on verified business database", flush=True)
    for name, entry in result["paths"].items():
        entry["help_count"] = int(name == "rollback")
        entry["steps_passed"] = len(entry["steps"])
        entry["expected_steps"] = 7
        entry["build_digest"] = build["build_digest"]
        entry["fixture_digest"] = build["fixture_digest"]
        entry["attachment_manifest"] = {
            "issued.docx": entry["word_sha256"],
            "issued.pdf": entry["pdf_sha256"],
        }
    result["engineering_observations"] = engineering_observations(result["paths"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("pack")
    create.add_argument("bundle", type=Path)
    create.add_argument("--version", choices=tuple(RELEASES), default="2.156.1")
    check = commands.add_parser("verify")
    run = commands.add_parser("rehearse")
    for cli in (check, run):
        cli.add_argument("bundle", type=Path)
        cli.add_argument("--sha256", required=True)
    run.add_argument("--empty-python", required=True, type=Path)
    run.add_argument("--restore-python", required=True, type=Path)
    run.add_argument("--fonts", required=True, type=Path)
    run.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "pack":
        fingerprint, build = package(args.bundle, args.version)
        print(fingerprint, build["schema_revision"], len(build["files"]))
        return
    with TemporaryDirectory(prefix="af-r15-handoff-") as directory:
        stage = Path(directory).resolve()
        if args.command == "verify":
            build = extract(args.bundle, args.sha256, stage / "verified")
            print(build["build_digest"], build["schema_revision"], len(build["files"]))
            return
        args.empty_python = args.empty_python.absolute()
        args.restore_python = args.restore_python.absolute()
        result = rehearse(args, stage)
    with args.output.open("x") as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
