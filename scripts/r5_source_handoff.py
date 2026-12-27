"""Build an independently verifiable source snapshot from the current Anti-FOMO working tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "SOURCE-MANIFEST.json"
SOURCE_BUNDLE = "anti-fomo-source.bundle"


def git(cwd, *args, env=None):
    return subprocess.check_output(["git", "-C", str(cwd), *args], env=env)


def files_from_checkout():
    tracked = set(os.fsdecode(v) for v in git(ROOT, "ls-files", "--cached", "-z").split(b"\0") if v)
    new = set(os.fsdecode(v) for v in git(ROOT, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0") if v)
    public_work = ("src/", "scripts/", "backend/app/", "backend/tests/", "backend/alembic/", "docs/r4/", "docs/r5/", "docs/r6/", "docs/r7/")
    # Review the native handoff instructions and lock even before their first commit.
    published = {"docs/commercial-team-value.zh-CN.md", "public/licenses/fluent-system-icons-MIT.txt",
                 "docs/r15/handoff.md", "backend/requirements-r15.lock", "config/r15-native.env.example",
                 "docs/r15/runs/2.154.1/bundle/summary.json", "docs/r15/runs/2.155.1-input.md", "docs/r15/runs/2.155.1.md"}
    additions = {p for p in new if p.startswith((*public_work,"docs/r15/plan/")) or p in published}
    for name in sorted(tracked | additions):
        path = ROOT / name
        if not path.exists():
            if name in tracked:  # Deleted files are absent from the working snapshot.
                continue
            raise FileNotFoundError(path)
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Review non-regular source path before packaging: {name}")
        if ((path.name.startswith(".env") and "example" not in path.name)
            or path.suffix.lower() in {".db", ".sqlite", ".pem", ".key"}
            or path.name in {"synthetic-access.json", "local-manifest.json", "project.private.config.json"}):
            raise ValueError(f"Private runtime file in source inventory: {name}")
        yield name, path


def checksum(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def build(output, milestone=None):
    if not milestone and (ROOT / "docs/r7/2.36.1/implementation.md").is_file():
        milestone = "2.36.1"
    milestone = milestone or next((version for version, folder in (("2.36", "r7"), ("2.26", "r6")) if (ROOT / "docs" / folder / "README.md").is_file()), "2.21")
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    baseline = git(ROOT, "rev-parse", "HEAD").decode().strip()
    with tempfile.TemporaryDirectory(prefix="af-source-") as temporary:
        stage = Path(temporary) / "antifomo"
        stage.mkdir()
        manifest = {}
        for name, path in files_from_checkout():
            copied = stage / name
            copied.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copied)
            manifest[name] = checksum(copied)
        raw = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        snapshot_digest = hashlib.sha256(raw).hexdigest()
        git(stage, "-c", "init.defaultBranch=handoff", "init", "--quiet")
        git(stage, "add", "-f", ".")
        env = {**os.environ, "GIT_AUTHOR_NAME": "Anti-FOMO handoff", "GIT_COMMITTER_NAME": "Anti-FOMO handoff",
               "GIT_AUTHOR_EMAIL": "handoff@localhost.invalid", "GIT_COMMITTER_EMAIL": "handoff@localhost.invalid",
               "GIT_AUTHOR_DATE": git(ROOT, "show", "-s", "--format=%aI", baseline).decode().strip()}
        env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"]
        git(stage, "-c", "commit.gpgsign=false", "commit", "--quiet", "-m",
            f"Source snapshot through {milestone}\n\nSource SHA256: {snapshot_digest}\nCheckout base: {baseline}", env=env)
        commit = git(stage, "rev-parse", "HEAD").decode().strip()
        bundle = Path(temporary) / SOURCE_BUNDLE
        git(stage, "bundle", "create", str(bundle), "HEAD", "refs/heads/handoff")
        git(stage, "bundle", "verify", str(bundle))
        metadata = {"milestone": milestone, "checkout_base": baseline, "snapshot_commit": commit,
                    "source_sha256": snapshot_digest, "source_count": len(manifest), "files": manifest}
        staged_archive = Path(temporary) / "snapshot.zip"
        with ZipFile(staged_archive, "w", ZIP_DEFLATED) as archive:
            for name in manifest:
                archive.write(stage / name, "antifomo/" + name)
            archive.writestr("antifomo/" + MANIFEST, json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")
            archive.write(bundle, "antifomo/" + SOURCE_BUNDLE)
        with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as out:
            temp_output = Path(out.name)
            with staged_archive.open("rb") as src:
                shutil.copyfileobj(src, out)
        os.replace(temp_output, output)
    return {"archive": output.name, "archive_sha256": checksum(output), "snapshot_commit": commit,
            "source_sha256": snapshot_digest, "source_count": len(manifest)}


def verify(archive):
    with ZipFile(archive) as z:
        data = json.loads(z.read("antifomo/" + MANIFEST))
        inventory = data["files"]
        expected = {"antifomo/" + f for f in [*inventory, MANIFEST, SOURCE_BUNDLE]}
        if len(z.namelist()) != len(expected) or set(z.namelist()) != expected:
            raise ValueError("Archive inventory differs from its manifest")
        for name, digest in inventory.items():
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError("Unusable archive path")
            with z.open("antifomo/" + name) as src:
                if hashlib.file_digest(src, "sha256").hexdigest() != digest:
                    raise ValueError(f"Checksum mismatch: {name}")
        raw = json.dumps(inventory, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        if hashlib.sha256(raw).hexdigest() != data["source_sha256"]:
            raise ValueError("Source inventory hash mismatch")
        with tempfile.TemporaryDirectory(prefix="af-verify-") as tmp:
            folder = Path(tmp)
            bundle = folder / SOURCE_BUNDLE
            with z.open("antifomo/" + SOURCE_BUNDLE) as src, bundle.open("wb") as dest:
                shutil.copyfileobj(src, dest)
            git(folder, "clone", "--quiet", "--no-checkout", str(bundle), "src")
            repo = folder / "src"
            if git(repo, "rev-parse", "HEAD").decode().strip() != data["snapshot_commit"]:
                raise ValueError("The bundle references a different commit")
            git(repo, "checkout", "--quiet", "--detach", data["snapshot_commit"])
            restored = {os.fsdecode(p) for p in git(repo, "ls-files", "-z").split(b"\0") if p}
            if restored != set(inventory) or any(checksum(repo / p) != inventory[p] for p in restored):
                raise ValueError("The bundle files differ from the source manifest")
    return {"verified_files": len(inventory), "snapshot_commit": data["snapshot_commit"], "archive_sha256": checksum(archive)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "verify"))
    parser.add_argument("archive", type=Path)
    parser.add_argument("--milestone", choices=("2.21", "2.26", "2.36", "2.36.1"), help="Milestone to record when building (inferred from the checkout when omitted)")
    args = parser.parse_args()
    print(json.dumps(build(args.archive, args.milestone) if args.action == "build" else verify(args.archive), indent=2))
