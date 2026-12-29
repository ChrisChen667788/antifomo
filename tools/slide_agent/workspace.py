"""Constrain filenames from tools to one operator-provisioned directory on POSIX."""

import os
import stat
from contextlib import contextmanager

from .client import FILE_MAX, JSON_MAX, SlideError, _check, _json, encode


def check_name(name, suffix):
    _check(
        isinstance(name, str)
        and not name.startswith(".")
        and name.lower().endswith(suffix)
        and len(name.encode()) <= 240
        and not any(c in "/\\:" or not c.isprintable() for c in name),
        "invalid_file_name",
    )
    return name


@contextmanager
def directory():
    path = os.environ.get("AF_SLIDES_DIR", "")
    _check(
        os.name == "posix" and os.path.isabs(path), "require_private_posix_directory"
    )
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield fd
    finally:
        os.close(fd)


def read(name, *, pptx=False):
    check_name(name, ".pptx" if pptx else ".json")
    limit = FILE_MAX if pptx else JSON_MAX
    with directory() as root:
        flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
        with os.fdopen(os.open(name, flags, dir_fd=root), "rb") as stream:
            info = os.fstat(stream.fileno())
            _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "unsafe_input")
            data = stream.read(limit + 1)
    _check(0 < len(data) <= limit, "invalid_file_size")
    return data if pptx else _json(data)


def save(name, result):
    binary = isinstance(result, bytes)
    check_name(name, ".pptx" if binary else ".json")
    data = result if binary else encode(result)
    _check(len(data) <= (FILE_MAX if binary else JSON_MAX), "output_too_large")
    with directory() as root:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        try:
            fd = os.open(name, flags, 0o600, dir_fd=root)
        except FileExistsError:
            raise SlideError("output_exists") from None
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
        except OSError:
            os.unlink(name, dir_fd=root)
            raise
    return summary(result, name)


def summary(result, name=None):
    if isinstance(result, bytes):
        return {"file": name, "size": len(result)}
    info = {"slides": len(result["deck"]["slides"]), "revision": result["revision"]}
    if result["deck"].get("brand"):
        info["brand_applied"] = True
        info["has_logo"] = bool(result["deck"]["brand"].get("logo"))
    if name:
        info["file"] = name
    for key in ("engine", "route", "message", "model_pages"):
        if key in result:
            info[key] = result[key]
    craft = result.get("craft")
    if isinstance(craft, dict):
        # Keep raw slide text, source excerpts and any future diagnostic fields
        # inside the private work file, outside the CLI and MCP transcripts.
        info["craft"] = {
            key: craft[key]
            for key in ("layout", "covered", "missing", "flags")
            if key in craft
        }
    return info


def check_available(name, *, pptx=False):
    """Reject obvious mistakes before an inference request. Save still enforces O_EXCL."""
    check_name(name, ".pptx" if pptx else ".json")
    with directory() as root:
        try:
            os.stat(name, dir_fd=root, follow_symlinks=False)
        except FileNotFoundError:
            return
        raise SlideError("output_exists")
