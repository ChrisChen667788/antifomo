"""Read-only, one-shot distribution check. Never fetch or mutate any remote."""

import argparse
import json
import os
import posixpath
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOSTS = {
    "github": ("https://github.com/ChrisChen667788/antifomo.git", "main"),
    "modelscope": (
        "https://www.modelscope.cn/models/haozi667788/antifomo.git",
        "master",
    ),
    "gitcode": ("https://gitcode.com/ChrisChen667788/antifomo.git", "main"),
    "atomgit": ("https://atomgit.com/ChrisChen667788/antifomo.git", "main"),
}
# No blanket exception for the docs tree. Only these mirrors' presentation files differ.
ADAPTED = {
    ".gitattributes",
    "CHANGELOG.md",
    "PUBLISHING.md",
    "README.en.md",
    "README.md",
    "README.zh-CN.md",
    "docs/acceptance/README.md",
    "docs/acceptance/history.md",
    "docs/acceptance/ted.md",
    "docs/current-product-status.md",
    "docs/media/commercial-team-r12/evidence.md",
    "docs/media/commercial-team-r12/gallery.md",
    "docs/media/field-notes/README.md",
    "docs/media/frontline/film.mp4",
    "docs/media/handoff-film/film.mp4",
    "docs/media/workbench-2.302.2/README.md",
    "docs/media/workbench-2.304/README.md",
    "docs/next/README.md",
    "docs/next/current.md",
    "docs/public-roadmap.md",
    "docs/r5/team-quickstart.md",
    "docs/releases/3.0.0-rc.1.md",
}
HEX = re.compile(r"[0-9a-f]{40}")


def git(*args, root=ROOT):
    proc = subprocess.run(
        ["git", *args],
        capture_output=True,
        check=False,
        cwd=root,
        timeout=35,
        env=dict(
            os.environ,
            GIT_TERMINAL_PROMPT="0",
            GIT_OPTIONAL_LOCKS="0",
            GIT_NO_LAZY_FETCH="1",
            GIT_NO_REPLACE_OBJECTS="1",
        ),
    )
    if proc.returncode:
        raise ValueError("git_read_failed")
    return proc.stdout.decode("utf8")


def refs(text):
    found = {}
    for line in text.splitlines():
        value, key = line.split("\t")
        if value.startswith("ref: ") and key == "HEAD":
            found["default"] = value[5:]
        elif HEX.fullmatch(value) and key in (
            "HEAD",
            "refs/heads/main",
            "refs/heads/master",
        ):
            found[key] = value
        else:
            raise ValueError("unexpected_ref")
    return found


GALLERY = "docs/media/rc11/gallery.md"
LOGIC_GALLERY = "docs/media/logic-24/gallery.md"
GALLERIES = frozenset((GALLERY, LOGIC_GALLERY))
MODEL_PAGE = "https://modelscope.cn/models/haozi667788/antifomo"


def modelscope_gallery(markdown: str, gallery: str = GALLERY) -> str:
    """ModelScope resolves images from repository root even in nested Markdown."""
    if gallery not in GALLERIES:
        raise ValueError("unknown_gallery")

    def resolve(match):
        url = match[1]
        if url.startswith(("#", "/")) or ":" in url:
            return match[0]
        path = posixpath.normpath(posixpath.join(posixpath.dirname(gallery), url))
        if path.startswith("../") or path == "..":
            raise ValueError("gallery_link_outside_repository")
        if path.partition("#")[0].endswith(".md"):
            return f"]({MODEL_PAGE}/file/view/master/{path})"
        return (
            "](https://modelscope.cn/api/v1/models/haozi667788/antifomo/"
            f"repo?Revision=master&FilePath={path})"
        )

    return re.sub(r"\]\(([^)\s]+)\)", resolve, markdown)


def gallery_matches(base, mirror, root, gallery=GALLERY):
    # No wildcard media exception. Only a deterministic URL rewrite is valid.
    if gallery not in GALLERIES:
        return False
    for rev in (base, mirror):
        entry = git("ls-tree", rev, "--", gallery, root=root)
        if not entry.startswith("100644 blob "):
            return False
    before = git("show", f"{base}:{gallery}", root=root)
    after = git("show", f"{mirror}:{gallery}", root=root)
    return modelscope_gallery(before, gallery) == after


def compare(base, mirror, root=ROOT):
    if not all(HEX.fullmatch(x) for x in (base, mirror)):
        raise ValueError("invalid_commit")
    diff = git(
        "diff",
        "--no-ext-diff",
        "--no-renames",
        "-z",
        "--name-only",
        base,
        mirror,
        "--",
        root=root,
    )
    changed = set(diff.split("\0")) - {""}
    presentation = changed & ADAPTED
    for gallery in sorted(changed & GALLERIES):
        if gallery_matches(base, mirror, root, gallery):
            presentation.add(gallery)
    version = json.loads(git("show", base + ":package.json", root=root))["version"]
    return {
        "version": version,
        "presentation_changes": len(presentation),
        "unexpected_changes": len(changed - presentation),
        "aligned": not (changed - presentation),
    }


def relationship(base, head, root=ROOT):
    """Direction is relative to the expected GitHub base. No implicit fetch."""
    if not all(HEX.fullmatch(x) for x in (base, head)):
        return "unknown"
    if base == head:
        return "same"
    try:
        common = git("merge-base", "--all", base, head, root=root).splitlines()
        if not common:
            return "unknown"
        if base in common:
            return "ahead"
        if head in common:
            return "behind"
        if git("rev-parse", "--is-shallow-repository", root=root).strip() == "false":
            return "diverged"
    except (ValueError, subprocess.TimeoutExpired, OSError):
        pass
    return "unknown"


def evaluate(base, name, remote, compare_trees=compare):
    branch = "refs/heads/" + HOSTS[name][1]
    head = remote.get("HEAD")
    result = {"head": head, "default": remote.get("default"), "state": "ref_mismatch"}
    if not head or head != remote.get(branch) or remote.get("default") != branch:
        return result
    if name == "modelscope":
        if head != remote.get("refs/heads/main"):
            return result
        try:
            result.update(compare_trees(base, head))
        except (KeyError, ValueError, subprocess.TimeoutExpired, OSError):
            return dict(result, state="unverified_tree")
        return dict(result, state="aligned" if result["aligned"] else "different_tree")
    return dict(
        result,
        state="aligned" if head == base else "different_commit",
        relationship=relationship(base, head),
    )


def check(base, runner=git):
    if not HEX.fullmatch(base):
        raise ValueError("supply full commit SHA")
    if runner("rev-parse", "--verify", base + "^{commit}").strip() != base:
        raise ValueError("missing baseline")
    report = {
        "baseline": base,
        "checked_utc": datetime.now(timezone.utc).isoformat(),
        "sites": {},
    }
    for name, (url, _) in HOSTS.items():
        try:
            observed = refs(
                runner(
                    "ls-remote",
                    "--symref",
                    url,
                    "HEAD",
                    "refs/heads/main",
                    "refs/heads/master",
                )
            )
            report["sites"][name] = evaluate(base, name, observed)
        except (ValueError, OSError, subprocess.TimeoutExpired):
            report["sites"][name] = {"state": "unreachable"}
    report["aligned"] = all(
        row["state"] == "aligned" for row in report["sites"].values()
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "baseline", help="Full GitHub commit, already available locally"
    )
    parser.add_argument(
        "--output", type=Path, help="Create new JSON file without overwriting evidence"
    )
    args = parser.parse_args()
    try:
        report = check(args.baseline)
        body = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf8") as out:
                out.write(body)
        print(body, end="")
        return 0 if report["aligned"] else 1
    except (ValueError, OSError, subprocess.TimeoutExpired):
        print(
            "Read failed. Check local baseline and use a new output path.",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
