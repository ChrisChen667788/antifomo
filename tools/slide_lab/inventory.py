"""Read-only file inventory for a private design lab; never upload paths."""

from __future__ import annotations

import json
import os
import stat
import struct
import zipfile
import zlib
from collections import Counter
from pathlib import Path

SLIDES = {"pptx", "potx", "ppsx"}
LEGACY = {"ppt", "pot", "pps", "key", "keynote", "pptm", "potm", "ppsm", "odp", "otp"}
MEDIA = {
    "ico",
    "icns",
    "svg",
    "svgz",
    "psd",
    "psb",
    "obj",
    "mtl",
    "glb",
    "gltf",
    "stl",
    "fbx",
    "blend",
    "usdz",
    "usd",
    "usda",
    "usdc",
    "dae",
    "ply",
    "c4d",
    "max",
    "ma",
    "mb",
    "abc",
    "step",
    "stp",
    "3ds",
    "eps",
    "ai",
    "sketch",
    "fig",
    "xd",
    "afdesign",
    "indd",
}
RASTER = {"png", "jpg", "jpeg", "tif", "tiff", "webp", "bmp", "gif", "avif"}
CONTAINERS = {"zip", "7z", "rar", "tar", "tgz", "gz", "xz", "bz2"}
EXCLUDE = {
    "library",
    "applications",
    "system",
    "volumes",
    "node_modules",
    "__macosx",
    "__pycache__",
    "trash",
    "backups.backupdb",
    "system volume information",
    "$recycle.bin",
    "lost+found",
    "venv",
    "site-packages",
    "cache",
    "caches",
    "mail",
    "messages",
    "secrets",
    "passwords",
    "keychains",
    "wechat",
    "weixin",
    "wecom",
    "qq",
    "dingtalk",
    "lark",
    "feishu",
    "钉钉",
    "飞书",
    "微信",
    "企业微信",
    "photos",
    "照片",
    "相册",
    "照片图库",
    "聊天记录",
    "私密",
    "private",
    "credentials",
    "聊天备份",
}
PACKAGES = (
    ".photoslibrary",
    ".photolibrary",
    ".app",
    ".framework",
    ".bundle",
    ".cache",
    ".pkg",
    ".sparsebundle",
)
DESIGN = (
    "模版",
    "模板",
    "素材",
    "图标",
    "模型库",
    "设计库",
    "渲染图",
    "矢量",
    "插画",
    "插图",
    "图形库",
    "3d资产",
    "template",
    "artwork",
    "icons",
    "iconpack",
    "clipart",
    "mockup",
    "design kit",
    "design assets",
    "ppt资源",
    "ppt库",
    "贴图",
    "纹理",
    "品牌库",
)
BLOCK = (
    "微信聊天",
    "聊天记录",
    "wechat files",
    "wechat backup",
    "qq files",
    "wechatfiles",
    "wechat data",
    "private key",
    "密钥",
    "密码",
    "身份证",
    "私密",
    "涉密",
    "保密",
    "机密",
    "个人隐私",
    "聊天备份",
    "keychain",
    "婚礼",
    "婚纱",
    "旅拍",
    "照片备份",
    "家庭照片",
    "家庭合影",
    "相机胶卷",
    "相册备份",
    "itunes backup",
)


def ignored(name):
    return (
        name.startswith((".", "~$", "._"))
        or name in EXCLUDE
        or name.endswith(PACKAGES)
        or any(t in name for t in BLOCK)
    )


def walk(base, out, stop, counts):
    stack = [(base, any(n in str(base).casefold() for n in DESIGN))]
    while stack:
        folder, design = stack.pop()
        if folder in stop or folder == out:
            continue
        try:
            with os.scandir(folder) as children:
                for entry in children:
                    name = entry.name.casefold()
                    if ignored(name):
                        counts["excluded_entries"] += 1
                        continue
                    try:
                        if entry.is_symlink():
                            counts["links"] += 1
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if name.endswith(".key"):
                                counts["keynote_packages"] += 1
                                continue
                            stack.append(
                                (
                                    Path(entry.path),
                                    design or any(n in name for n in DESIGN),
                                )
                            )
                            continue
                        counts["files"] += 1
                        if "." not in name:
                            continue
                        ext = name.rpartition(".")[2]
                        if ext in SLIDES:
                            group = "slides"
                        elif ext in LEGACY:
                            group = "legacy"
                        elif ext in MEDIA:
                            group = "media"
                        elif ext in RASTER:
                            if not (
                                design
                                or any(n in name for n in DESIGN)
                                or "icon" in name
                                or "logo" in name
                            ):
                                counts["unclassified_rasters"] += 1
                                continue
                            group = "media"
                        elif ext in CONTAINERS:
                            if not (
                                design
                                or any(n in name for n in DESIGN)
                                or any(n in name for n in ("ppt", "psd", "3d", "icons"))
                            ):
                                counts["unclassified_archives"] += 1
                                continue
                            group = "archive"
                        else:
                            continue
                        st = entry.stat(follow_symlinks=False)
                        if (
                            not stat.S_ISREG(st.st_mode)
                            or getattr(st, "st_flags", 0) & 0x40000000
                            or not st.st_size
                        ):
                            counts["empty_special_or_placeholder"] += 1
                            continue
                        yield group, [entry.path, st.st_size, ext]
                    except OSError:
                        counts["entry_errors"] += 1
        except OSError:
            counts["dir_errors"] += 1
        counts["directories"] += 1


def zip_members(path, expected_bytes):
    """List regular, unencrypted design members of a bounded single-volume ZIP.

    Never extract a named path, run an embedded file or process nested ZIPs.
    """
    from pathlib import PurePosixPath

    path = Path(path)
    if (
        path.is_symlink()
        or path.resolve() != path
        or not 22 <= expected_bytes <= 4 * 1024**3
    ):
        raise ValueError("invalid local container")
    with open(
        path,
        "rb",
        opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK),
    ) as h:
        st = os.fstat(h.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size != expected_bytes:
            raise ValueError("archive changed")
        h.seek(-min(st.st_size, 65557), os.SEEK_END)
        tail = h.read(65557)
        pos = tail.rfind(b"PK\x05\x06")
        if pos < 0 or len(tail) - pos < 22:
            raise ValueError("incomplete ZIP")
        _, part, origin, hcount, n, sz, offset, comment = struct.unpack_from(
            "<4s4H2IH", tail, pos
        )
        if (
            part
            or origin
            or n != hcount
            or n > 16000
            or sz > 8 * 1024**2
            or sz + offset > st.st_size
            or len(tail) - pos != 22 + comment
            or tail[max(0, pos - 20) : pos][:4] == b"PK\x06\x07"
        ):
            raise ValueError("unsupported directory")
        listing = []
        with zipfile.ZipFile(h) as z:
            if len(z.filelist) != n:
                raise ValueError("invalid size")
            for i, item in enumerate(z.filelist):
                name = item.filename.replace("\\", "/")
                member = PurePosixPath(name)
                if (
                    item.is_dir()
                    or item.flag_bits & 1
                    or not item.file_size
                    or member.is_absolute()
                    or not member.parts
                    or any(ignored(k.casefold()) or ":" in k for k in member.parts)
                    or len(name) > 2048
                    or name != item.orig_filename.replace("\\", "/")
                    or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG)
                ):
                    continue
                ext = member.suffix.lower()[1:]
                if ext not in SLIDES | LEGACY | MEDIA | RASTER:
                    continue
                if item.file_size > 512 * 1024**2 or item.file_size > 150 * max(
                    item.compress_size, 1
                ):
                    continue
                listing.append([i, item.file_size, ext])
        if os.fstat(h.fileno()).st_mtime_ns != st.st_mtime_ns:
            raise ValueError("archive changed")
        return listing


def stage_members(
    path,
    expected_bytes,
    indices,
    exts,
    dest,
    manifest,
    counts,
    *,
    budget=4 * 1024**3,
    reserve=8 * 1024**3,
):
    """Optional private staging for offline parsers. No source-derived output paths."""
    import shutil
    import tempfile

    path = Path(path)
    dest = Path(dest)
    if (
        not dest.is_dir()
        or dest.resolve() != dest
        or path.resolve() != path
        or not exts
        or not set(exts) <= SLIDES | {"svg", "psd", "glb", "blend", "obj", "png", "ico"}
    ):
        raise ValueError("unsafe staging request")
    old = path.lstat()
    candidates = {
        i: (size, ext)
        for i, size, ext in zip_members(path, expected_bytes)
        if ext in exts and i in indices
    }
    with open(
        path,
        "rb",
        opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK),
    ) as h:
        st = os.fstat(h.fileno())
        if (
            (old.st_ino, old.st_dev, old.st_mtime_ns)
            != (st.st_ino, st.st_dev, st.st_mtime_ns)
            or st.st_size != expected_bytes
            or not stat.S_ISREG(st.st_mode)
        ):
            raise ValueError("archive changed")
        with zipfile.ZipFile(h) as archive:
            for i, (size, ext) in candidates.items():
                if (
                    size > budget - counts["bytes"]
                    or shutil.disk_usage(dest).free < reserve + size
                ):
                    counts["size_refused"] += 1
                    continue
                entry = archive.filelist[i]
                if entry.file_size != size or entry.compress_type not in (
                    zipfile.ZIP_STORED,
                    zipfile.ZIP_DEFLATED,
                ):
                    counts["unsupported_compression"] += 1
                    continue
                file = None
                try:
                    with (
                        archive.open(entry) as source,
                        tempfile.NamedTemporaryFile(
                            dir=dest, suffix="." + ext, delete=False
                        ) as target,
                    ):
                        file = Path(target.name)
                        total = 0
                        while blob := source.read(256 * 1024):
                            total += len(blob)
                            if total > size:
                                raise ValueError("invalid ZIP member")
                            target.write(blob)
                        if (
                            total != size
                            or os.fstat(h.fileno()).st_mtime_ns != st.st_mtime_ns
                        ):
                            raise ValueError("changed ZIP member")
                    print(
                        json.dumps([str(file), size, ext], ensure_ascii=False),
                        file=manifest,
                        flush=True,
                    )
                    file = None
                    counts["bytes"] += size
                    counts["staged"] += 1
                except (
                    EOFError,
                    zlib.error,
                    OSError,
                    zipfile.BadZipFile,
                    RuntimeError,
                    ValueError,
                    NotImplementedError,
                ):
                    counts["entry_refused"] += 1
                finally:
                    if file is not None:
                        file.unlink(missing_ok=True)


def summary(parts):
    """Merge per-directory counters into a publishable receipt; no file identities."""
    totals = {k: Counter() for k in ("counts", "groups", "types", "sizes")}
    stores = {}
    for part in parts:
        label = str(part["root"])
        if not label.isdecimal():
            raise ValueError("numeric root required")
        target = stores.setdefault(label, {k: Counter() for k in totals})
        for k, total in totals.items():
            total.update(part[k])
            target[k].update(part[k])
    return {
        "schema": "af-design-inventory-v1",
        "deduplicated": False,
        "roots": stores,
        "total": totals,
    }


def check_roots(roots):
    validated = []
    for root in roots:
        # macOS mounts external disks below /Volumes; real temp paths can
        # be under /private/var/folders or /private/tmp.
        parts = root.parts[1:]
        for prefix in (("Volumes",), ("private", "tmp"), ("private", "var", "folders")):
            if parts[: len(prefix)] == prefix:
                parts = parts[len(prefix) :]
                break
        if (
            not parts
            or not root.is_absolute()
            or root == Path(root.anchor)
            or root.resolve() != root
            or not root.is_dir()
            or any(ignored(piece.casefold()) for piece in parts)
            or root in validated
        ):
            raise ValueError("choose distinct local user folders")
        if any(root.is_relative_to(p) for p in validated):
            raise ValueError("put priority directories before their parent")
        validated.append(root)
    if not validated:
        raise ValueError("no input folders")
    return validated


STAGING = {"zip-slides": SLIDES, "zip-media": {"psd", "svg", "blend", "glb"}}
ZIP_ERRORS = (
    OSError,
    zipfile.BadZipFile,
    ValueError,
    NotImplementedError,
    struct.error,
    OverflowError,
    EOFError,
    zlib.error,
    RuntimeError,
)


def inventory(roots, out, *, inspect_zips=False, stage_zips=False, exclude=()):
    """Full sweep within explicit roots. The private folder must never be published."""
    from contextlib import ExitStack

    from .catalog import save

    roots = check_roots(roots)
    inspect_zips = inspect_zips or stage_zips
    if (
        out.is_symlink()
        or not out.is_absolute()
        or out.resolve() != out
        or out.exists()
        or not out.parent.is_dir()
        or out in roots
    ):
        raise ValueError("choose a fresh output on a mounted workspace")
    stop = {out}
    for skip in exclude:
        if (
            not skip.is_dir()
            or skip.resolve() != skip
            or not any(skip.is_relative_to(r) for r in roots)
        ):
            raise ValueError("unsafe exclusion")
        if any(r.is_relative_to(skip) for r in roots):
            raise ValueError("exclusion conflicts with selected root")
        stop.add(skip)
    out.mkdir(mode=0o700)
    private = out / "private"
    private.mkdir(mode=0o700)
    parts = []
    zstats = Counter()
    ztypes = Counter()
    zsizes = Counter()
    with ExitStack() as ctx:
        groups = ["slides", "media", "archive", "legacy"]
        if inspect_zips:
            groups.append("zip")
        staging = {}
        if stage_zips:
            for group in STAGING:
                (private / group).mkdir(mode=0o700)
                staging[group] = Counter()
                groups.append(group)
        handles = {
            g: ctx.enter_context(
                open(private / (g + ".jsonl"), "x", encoding="utf-8", buffering=1)
            )
            for g in groups
        }
        for j, root in enumerate(roots):
            counts = Counter()
            found = Counter()
            sizes = Counter()
            types = Counter()
            for family, entry in walk(root, out, stop, counts):
                print(json.dumps(entry), file=handles[family])
                path, size, ext = entry
                found[family] += 1
                sizes[family] += size
                types[ext] += 1
                if not inspect_zips or family != "archive":
                    continue
                if ext != "zip":
                    zstats["unsupported"] += 1
                    continue
                try:
                    members = zip_members(Path(path), size)
                except ZIP_ERRORS:
                    zstats["rejected"] += 1
                    continue
                zstats["ok"] += 1
                if members:
                    zstats["with_assets"] += 1
                for i, mbytes, mtype in members:
                    print(
                        json.dumps([path, size, i, mbytes, mtype]), file=handles["zip"]
                    )
                    ztypes[mtype] += 1
                    zsizes[mtype] += mbytes
                for group, processed in staging.items():
                    selected = {i for i, _, ext in members if ext in STAGING[group]}
                    if not selected:
                        continue
                    try:
                        stage_members(
                            Path(path),
                            size,
                            selected,
                            STAGING[group],
                            private / group,
                            handles[group],
                            processed,
                        )
                    except ZIP_ERRORS:
                        processed["container_refused"] += 1
            parts.append(
                {
                    "root": j,
                    "counts": counts,
                    "groups": found,
                    "sizes": sizes,
                    "types": types,
                }
            )
            stop.add(root)
    result = summary(parts)
    if inspect_zips:
        result["archives"] = {"counts": zstats, "types": ztypes, "sizes": zsizes}
    if staging:
        result["staging"] = staging
    save(out / "inventory.json", result)
    (private / "ready").touch(mode=0o600)
    return result


def main():
    import argparse

    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        action="append",
        required=True,
        help="Priority roots first. Use absolute, non-link paths.",
    )
    parser.add_argument("--exclude", type=Path, action="append", default=[])
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="New private output folder on a mounted disk",
    )
    parser.add_argument(
        "--inspect-zips",
        action="store_true",
        help="Count eligible members using the ZIP directory only",
    )
    parser.add_argument(
        "--stage-zips",
        action="store_true",
        help=(
            "Also write private anonymous files for offline metadata readers only. "
            "Limit 4 GiB per group and leave 8 GiB free. Never execute or publish copies."
        ),
    )
    options = parser.parse_args()
    try:
        result = inventory(
            options.root,
            options.out,
            inspect_zips=options.inspect_zips,
            stage_zips=options.stage_zips,
            exclude=options.exclude,
        )
    except (OSError, ValueError, RuntimeError):
        parser.error("check source and workspace directories; manifests are private")
    print(json.dumps(result["total"]["groups"]))


if __name__ == "__main__":
    main()
