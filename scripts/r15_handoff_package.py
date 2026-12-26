"""Build the R15 native candidate from reviewed paths, including new untracked source."""

from __future__ import annotations

import ast
import json
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from r15_handoff_store import digest, require, stamp

ROOT = Path(__file__).resolve().parents[1]
LOCK = "backend/requirements-r15.lock"
TEMPLATE = "config/r15-native.env.example"
PILOT = "scripts/fixtures/r15_pilot_pairs.json"
GUIDE = "docs/r15/handoff.md"
JOURNEY = "backend/tests/r15_handoff_journey.py"
MANIFEST = "CANDIDATE.json"
REQUIRED = {
    LOCK,
    TEMPLATE,
    PILOT,
    GUIDE,
    JOURNEY,
    "LICENSE",
    "README.md",
    ".env.local.example",
    "backend/README.md",
    "backend/alembic.ini",
    "backend/pytest.ini",
    "backend/requirements.txt",
    "package.json",
    "package-lock.json",
    "tsconfig.json",
    "vitest.config.ts",
    "eslint.config.mjs",
    "next.config.ts",
    "postcss.config.mjs",
    "config/competitive-source-register.json",
    "scripts/r15_handoff.py",
    "scripts/r15_handoff_worker.py",
    "scripts/r15_handoff_store.py",
    "scripts/r15_handoff_package.py",
    "scripts/r5_workspace_archive.py",
    "backend/tests/test_commercial_paired_trials.py",
    "docs/r15/plan/execution.md",
    "docs/r15/runs/2.155.1-input.md",
    "docs/r15/runs/2.155.1.md",
    "docs/r15/runs/2.154.1/bundle/summary.json",
}
# Only earlier receipts may be sealed. The run describing this very package
# lives alongside it, keeping the build digest acyclic.
RELEASES = {
    "2.156.1": set(),
    "2.156.2": {
        # Python test imports, frozen capacity references and the manifest's five UI samples.
        "docs/r3/business-route-golden.synthetic.json",
        "docs/r5/legacy-fixture-manifest.json",
        "docs/r5/2.20-capacity-30m.json",
        "docs/r5/2.21-capacity-30m.json",
        "docs/r14/questions.json",
        "docs/r15/runs/2.154.1/bundle/observations.json",
        "docs/assets/screenshots/focus-session-workspace.png",
        "docs/r4/ux/evidence/03-six-action-cards-desktop.png",
        "docs/r4/ux/evidence/04-sales-coach-desktop.png",
        "docs/r4/ux/evidence/05-presales-coach-desktop.png",
        "docs/r4/ux/evidence/06-bid-strategy-desktop.png",
        "docs/r15/questions.tsv",
        "docs/r15/holdout.tsv",
        "docs/r15/release-review.md",
        "docs/r15/roadmap.md",
        "docs/r15/start.md",
        "docs/r15/practice.md",
        "docs/r15/README.md",
        "docs/r15/admission.json",
        "docs/r15/runs/2.147.2.md",
        "docs/r15/runs/2.147.2-multi.json",
        "docs/r15/runs/2.147.2-shared.json",
        "docs/r15/runs/2.148.1.md",
        "docs/r15/runs/2.148.2.md",
        "docs/r15/runs/2.152.1.md",
        "docs/r15/runs/2.152.2.md",
        "docs/r15/runs/2.153.2.md",
        "docs/r15/runs/2.154.1/README.md",
        "docs/r15/runs/2.154.2.md",
        "docs/r15/runs/2.155.1-client.md",
        "docs/r15/runs/2.155.2-client.md",
        "docs/r15/runs/2.155.2.md",
        "docs/r15/runs/2.156.1.md",
        "docs/r15/runs/2.156.1.json",
        "docs/r15/runs/2.156.1-C.json",
        "docs/r15/runs/2.156.2-client.md",
        "docs/r15/runs/2.156.2.md",
    },
}
R16_RELEASES = ("2.157.1", "2.157.2", "2.163.2", "2.163.3")
for _v in R16_RELEASES:
    RELEASES[_v] = RELEASES["2.156.2"] | {"docs/r16/handoff.md", "scripts/r16_native.py"}

RELEASES["2.163.2"] |= {
    "docs/r16/2.163-report.json", "docs/r16/2.163-observations.json",
    "scripts/r16_recount.py", "scripts/r16_trial_cycle.py",
    "scripts/fixtures/r16_blind.json", "scripts/fixtures/r16_blind_2.json",
}
RELEASES["2.163.3"] = RELEASES["2.163.2"] | {
    "src/components/commercial/ai-software-track.json",
    "src/components/commercial/infrastructure-track.json",
}
RELEASES["2.193.2"] = RELEASES["2.163.3"] | {
    "src/components/commercial/customer-service-track.json",
    "docs/r17/README.md", "docs/r17/memory/questions.tsv", "docs/r17/memory/baseline.json",
    "docs/r15/memos/cycle.json", "docs/r15/memos/release.json",
}
RELEASES["2.218.2"] = RELEASES["2.193.2"] | {
    "docs/r18/README.md", "docs/r18/search/holdout.tsv", "docs/r18/search/seal.json",
    "docs/r18/radar/labels.json", "docs/r18/radar/recount.py",
}
RELEASES["2.243.2"] = RELEASES["2.218.2"] | {
    "docs/r19/README.md", "docs/r19/search/holdout.tsv", "docs/r19/search/seal.json",
    "docs/r19/search/boundary.tsv", "docs/r19/search/material-guard.patch",
    "docs/r19/radar/fresh.json", "docs/r19/radar/attachment-audit.json",
    "docs/r19/radar/recount.py", "docs/r18/radar/public.json",
}
RELEASES["2.246.2"] = RELEASES["2.243.2"] | {
    "docs/r20/README.md", "public/commercial-art/relay-20.webp",
}
RELEASES["2.252.2"] = RELEASES["2.246.2"] | {"docs/r21/README.md"}

RELEASES["2.302.2"] = RELEASES["2.252.2"] | {
    "docs/r22/README.md", "docs/r22/bids/README.md", "docs/r22/deals/README.md",
    "docs/r22/service/README.md", "docs/r22/coaching/README.md",
}

TREES = {
    "backend/app": {".py", ".json", ".txt"},
    "backend/alembic": {".py"},
    "backend/tests": {".py", ".json", ".html"},
    "src": {".tsx", ".ts", ".css", ".ico", ".svg"},
    "public": {".png", ".svg", ".txt", ".webp"},
    "scripts": {".py", ".mjs", ".sh", ".swift", ".json", ".html"},
    "docs/r15/plan": {".md", ".csv", ".html", ".json"},
}
DENY = {"synthetic-access.json", "local-manifest.json", "project.private.config.json", "credentials.json"}


def inventory(root, version="2.156.1"):
    require(version in RELEASES, "unknown_release")
    names = REQUIRED | RELEASES[version]
    for prefix, ext in TREES.items():
        for path in (root / prefix).rglob("*"):
            rel = path.relative_to(root)
            if any(part.startswith(".") or part == "__pycache__" for part in rel.parts):
                continue
            if path.name in DENY or path.is_symlink():
                raise ValueError("unreviewed_path:" + str(rel))
            if path.is_file() and path.suffix in ext:
                names.add(rel.as_posix())
    for name in sorted(names):
        path = root / name
        require(path.is_file() and path.resolve() == path, "missing_or_linked:" + name)
        yield name, path.read_bytes()


def describe(files, version="2.156.1"):
    require(version in RELEASES and set(files) >= REQUIRED | RELEASES[version], "incomplete_candidate")
    migrations = {}
    for name, raw in files.items():
        if not name.startswith("backend/alembic/versions/"):
            continue
        ids = {}
        for item in ast.parse(raw).body:
            if isinstance(item, (ast.Assign, ast.AnnAssign)):
                target = item.targets[0] if isinstance(item, ast.Assign) else item.target
                if isinstance(target, ast.Name) and target.id in {"revision", "down_revision"}:
                    ids[target.id] = ast.literal_eval(item.value)
        require(ids["revision"] not in migrations, "duplicate_migration")
        migrations[ids["revision"]] = ids["down_revision"]
    heads = set(migrations) - set(migrations.values())
    require(len(heads) == 1 and set(migrations.values()) - {None} <= set(migrations), "schema_chain")
    head = heads.pop()
    cursor = head
    while cursor is not None:
        cursor = migrations.pop(cursor)
    require(not migrations, "orphan_migration")
    hashes = {name: digest(body) for name, body in files.items()}
    return {
        "product": "Anti-FOMO commercial native",
        "version": version,
        "format": 1,
        "build_digest": stamp(hashes),
        "schema_revision": head,
        "fixture_digest": hashes[PILOT],
        "locks": {name: hashes[name] for name in [LOCK, "package-lock.json"]},
        "config": hashes[TEMPLATE],
        "guide": hashes[GUIDE],
        "required_tools": ["soffice", "pdftotext", "pdffonts", "pdftoppm"],
        "files": hashes,
    }


def package(archive, version="2.156.1"):
    files = dict(inventory(ROOT, version))
    meta = describe(files, version)
    files[MANIFEST] = json.dumps(meta, indent=2, ensure_ascii=False, sort_keys=True).encode()
    with ZipFile(archive, "x") as out:
        for name, body in sorted(files.items()):
            out.writestr(ZipInfo(name), body, compress_type=ZIP_DEFLATED)
    return digest(archive.read_bytes()), meta


def extract(archive, expected, destination):
    require(digest(archive.read_bytes()) == expected, "unexpected_candidate")
    with ZipFile(archive) as bundle:
        names = bundle.namelist()
        require(
            set(names) >= REQUIRED | {MANIFEST}
            and len(names) == len(set(names))
            and sum(i.file_size for i in bundle.infolist()) < 128 * 1024**2,
            "source_inventory",
        )
        for name in names:
            path = PurePosixPath(name)
            require(
                not path.is_absolute()
                and ".." not in path.parts
                and "\\" not in name
                and path.as_posix() == name,
                "unsafe_source_member",
            )
        meta = json.loads(bundle.read(MANIFEST))
        files = {name: bundle.read(name) for name in names if name != MANIFEST}
    version = meta.get("version")
    require(meta == describe(files, version), "source_digest")
    destination.mkdir(mode=0o700)
    for name, body in files.items():
        path = destination / name
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as output:
            output.write(body)
    require(files == dict(inventory(destination, version)), "unreviewed_source")
    return meta
