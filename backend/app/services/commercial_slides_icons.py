"""Operator-enabled review of a single illustration and title, never a whole deck."""

from __future__ import annotations

import hashlib
import os
import threading
from functools import lru_cache
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from .commercial_slides_pptx import validate_image

_guard = threading.Lock()
_MARKS = ("gate", "headset", "chip", "vault")
_DINO = "d73036b56966966d07975d696bde331762f37297e2f095de8cea0040c3aa0841"


class Unavailable(Exception):
    pass


class Busy(Exception):
    pass


def configuration():
    """Admin-owned local resources. Effective capability is opt-in per deployment."""
    model = Path(os.environ.get("AF_SLIDES_ICON_DINO", ""))
    icons = Path(os.environ.get("AF_SLIDES_ICON_GALLERY", ""))
    lang = os.environ.get("AF_SLIDES_ICON_BGE", "")
    if not model.is_absolute() or not icons.is_absolute():
        return None
    try:
        if lang and (
            not Path(lang).is_absolute()
            or not (Path(lang) / "model.safetensors").is_file()
        ):
            return None
        if not all((model / f).is_file() for f in ("config.json", "model.safetensors")):
            return None
        if any(
            not (icons / f"{key}.png").is_file() or (icons / f"{key}.png").is_symlink()
            for key in _MARKS
        ):
            return None
        if any(
            find_spec(name) is None
            for name in ("torch", "transformers", "tools.slide_lab.scene_vision")
        ):
            return None
    except (OSError, ValueError, ImportError):
        return None
    return model, icons, Path(lang) if lang else None


@lru_cache(maxsize=1)
def _local(model, icons, lang):
    with (model / "model.safetensors").open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != _DINO:
            raise Unavailable
    from tools.slide_lab.scene_vision import SceneVision

    return SceneVision(model, icons, bge_dir=lang)


def _decode(image):
    data = validate_image(image)
    try:
        with Image.open(BytesIO(data), formats=("PNG", "JPEG")) as im:
            im.thumbnail((512, 512), Image.Resampling.LANCZOS)
            normalized = ImageOps.exif_transpose(im).convert("RGBA")
            normalized.info.clear()
            if min(normalized.size) < 32:
                return None
            out = BytesIO()
            normalized.save(out, format="PNG")
            return out.getvalue()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("invalid illustration") from exc


def review(title, image):
    resources = configuration()
    if not resources:
        raise Unavailable
    if not _guard.acquire(blocking=False):
        raise Busy
    try:
        png = _decode(image)
        if png is None:
            return {
                "status": "review",
                "observed": None,
                "intent": None,
                "issues": ["low_resolution"],
            }
        try:
            data = _local(*resources).inspect(png, text=title)
        except (
            ValueError,
            RuntimeError,
            OSError,
            LookupError,
            ImportError,
            TypeError,
            AttributeError,
            ArithmeticError,
        ):
            # Neither an operator path nor a user-supplied title is a public error.
            raise Unavailable from None
        return {
            "status": data["status"],
            "observed": data["observed"],
            "intent": data["intent"]["label"],
            "issues": data["issues"],
        }
    finally:
        _guard.release()
