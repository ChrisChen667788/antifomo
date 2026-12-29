"""Package a private reviewer. Match trusted, pre-rendered JPEG previews by digest and page."""

from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path

from PIL import Image

from .catalog import atomic
from .model import token


def write_review(queue, sources, out):
    """Sources is a mapping of (deck SHA-256, physical slide) to (basename, JPEG bytes or None)."""
    if out.exists() or out.is_symlink() or out.suffix != ".html":
        raise ValueError("select a new html filename")
    items = queue["items"]
    keys = [(p["id"], p["page"]) for p in items]
    if (
        not keys
        or queue["format"] != "af-design-review-1"
        or queue["confirmed_by_person"] is not False
        or queue["batch"] != token(keys)
        or len(keys) != len(set(keys))
    ):
        raise ValueError("invalid queue")
    images = []
    for key in keys:
        if (
            not re.fullmatch("[0-9a-f]{64}", key[0])
            or type(key[1]) is not int
            or key[1] < 1
        ):
            raise ValueError("invalid reference")
        name, raw = sources[key]
        if not name or "/" in name or "\\" in name:
            raise ValueError("only local basenames allowed")
        image = None
        if raw is not None:
            with Image.open(io.BytesIO(raw)) as pic:
                if (
                    pic.format != "JPEG"
                    or pic.width * pic.height > 6000000
                    or pic.getexif()
                    or pic.info.get("comment")
                ):
                    raise ValueError(
                        "expected a rendered JPEG without EXIF or comments"
                    )
                pic.verify()
            image = "data:image/jpeg;base64," + base64.b64encode(raw).decode()
        images.append({"file": name, "jpeg": image})
    data = json.dumps({"queue": queue, "previews": images}, ensure_ascii=True).replace(
        "<", "\\u003c"
    )
    source = Path(__file__).with_name("shortlist.html").read_text()
    atomic(out, source.replace("__PRIVATE_REVIEW__", data))
    return sum(bool(x["jpeg"]) for x in images)
