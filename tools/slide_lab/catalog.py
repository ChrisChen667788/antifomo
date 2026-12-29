"""Read only explicitly selected material. Store structural features on the user's work disk."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
from collections import Counter
from pathlib import Path

from . import pages

PRESENTATIONS = {".pptx", ".potx"}
MEDIA = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".svg",
    ".psd",
    ".obj",
    ".glb",
    ".stl",
    ".fbx",
    ".gltf",
    ".blend",
}


def atomic(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False
    ) as stream:
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(stream.name, path)
        finally:
            Path(stream.name).unlink(missing_ok=True)


def save(path, data):
    atomic(path, json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def digest(path):
    """Full-file fingerprint. Never use a filename as a portable identifier."""
    with open(
        path, "rb", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW | os.O_NONBLOCK)
    ) as stream:
        status = os.fstat(stream.fileno())
        if not stat.S_ISREG(status.st_mode) or not 0 < status.st_size <= 512 * 1024**2:
            raise ValueError("size")
        return hashlib.file_digest(stream, "sha256").hexdigest()


def files(roots, out, counts):
    for root in roots:
        if (
            root.is_symlink()
            or not root.is_dir()
            or root.resolve() == Path(root.anchor or "/")
        ):
            raise ValueError("select an explicit material folder")

        def skipped(_):
            counts["unreadable_directories"] += 1

        for folder, dirs, names in os.walk(root, onerror=skipped, followlinks=False):
            here = Path(folder)
            dirs[:] = sorted(
                x
                for x in dirs
                if not x.startswith(".")
                and x not in {"node_modules", "__MACOSX", "__pycache__"}
                and not x.endswith((".photoslibrary", ".app"))
                and not (here / x).is_symlink()
                and (here / x).resolve() != out.resolve()
            )
            for name in sorted(names):
                if name.startswith((".", "~$")):
                    continue
                file = here / name
                try:
                    st = file.lstat()
                    if (
                        not stat.S_ISREG(st.st_mode)
                        or getattr(st, "st_flags", 0) & 0x40000000
                    ):
                        counts["skipped_special"] += 1
                        continue
                except OSError:
                    counts["unreadable"] += 1
                    continue
                yield file, st


def scan(roots, out, group, *, refresh=False):
    if group == "pages":
        extract = pages.extract
        supported = PRESENTATIONS
    elif group == "assets":
        from . import assets

        extract = assets.extract
        supported = {x if x.startswith(".") else "." + x for x in assets.SUPPORTED}
    else:
        raise ValueError("group")
    out = Path(out)
    if out.is_symlink():
        raise ValueError("workspace")
    out.mkdir(parents=True, mode=0o700, exist_ok=True)
    dest = out / (group + ".jsonl")
    counts = Counter()
    records = {}
    if dest.exists() and not refresh:
        with dest.open() as source:
            for line in source:
                item = json.loads(line)
                records[item["id"]] = item
    seen = set()
    # A failed or interrupted refresh leaves the last complete catalog intact.
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=out, delete=False
    ) as result:
        try:
            for file, st in files(roots, out, counts):
                ext = file.suffix.lower()
                if ext not in supported:
                    if (ext in MEDIA and group == "assets") or (
                        ext in {".key", ".ppt", ".pptm"} and group == "pages"
                    ):
                        counts["unsupported"] += 1
                    continue
                counts["encountered"] += 1
                if not counts["encountered"] % 100:
                    print(group, dict(counts), flush=True)
                if not 0 < st.st_size <= 512 * 1024**2:
                    counts["oversize_or_empty"] += 1
                    continue
                try:
                    key = digest(file)
                    if key in seen:
                        counts["duplicates"] += 1
                        continue
                    if key in records:
                        item = records[key]
                        counts["reused"] += 1
                    else:
                        rows = extract(file)
                        if not rows:
                            counts["empty_or_unsupported"] += 1
                            continue
                        item = {"id": key, "data": rows}
                    now = file.lstat()
                    if (now.st_dev, now.st_ino, now.st_size, now.st_mtime_ns) != (
                        st.st_dev,
                        st.st_ino,
                        st.st_size,
                        st.st_mtime_ns,
                    ):
                        counts["changed_during_read"] += 1
                        continue
                    result.write(
                        json.dumps(item, separators=(",", ":"), allow_nan=False) + "\n"
                    )
                    seen.add(key)
                    counts["unique"] += 1
                    counts["records"] += len(item["data"]) if group == "pages" else 1
                except (OSError, ValueError, OverflowError):
                    counts["rejected"] += 1
            if not seen:
                raise ValueError("no usable " + group)
            result.flush()
            os.fsync(result.fileno())
            os.replace(result.name, dest)
        finally:
            Path(result.name).unlink(missing_ok=True)
    save(out / (group + "-scan.json"), dict(counts))
    return dict(counts)
