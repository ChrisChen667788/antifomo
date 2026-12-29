"""Synthetic raster fixtures. No image writer is used on customer files."""

import io
import json

import numpy as np
import pytest
from PIL import Image

from .vision import inspect_image


def _frame(array, fmt="PNG"):
    buffer = io.BytesIO()
    Image.fromarray(array.astype(np.uint8)).save(buffer, fmt)
    return buffer.getvalue()


def _runs(value=14, height=17, gap=15, offset=60):
    y, x = np.indices((540, 960))
    mask = (
        (x >= offset)
        & (x < 900)
        & (x % 6 < 3)
        & (y >= 36)
        & (y < 500)
        & (y % (height + gap) < height)
    )
    return np.where(mask, value, 255)


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_relative_contrast_and_json_safety(fmt):
    readable = inspect_image(_frame(_runs(), fmt))
    pallid = inspect_image(_frame(_runs(value=198), fmt))
    assert "weak_contrast" in pallid["issues"]
    assert "weak_contrast" not in readable["issues"]
    assert readable["score"] > pallid["score"]
    assert 0.45 < readable["metrics"]["center_x"] < 0.55
    assert json.loads(json.dumps(readable, allow_nan=False)) == readable


def test_margin_off_center_and_compact_rows():
    dense = _runs(height=6, gap=3, offset=0)
    d = inspect_image(_frame(dense))
    assert {"small_detail", "tight_rows", "margin"} <= set(d["issues"])
    dense[:, 200:] = 255
    left = inspect_image(_frame(dense))
    assert "off_center" in left["issues"]
    right = inspect_image(_frame(dense[:, ::-1]))
    assert left["metrics"]["center_x"] < 0.25 and right["metrics"]["center_x"] > 0.75


def test_no_guess_when_detail_is_too_small():
    small = _runs(height=6, gap=3)[::3, ::3]
    assert "small_detail" not in inspect_image(_frame(small))["issues"]


def test_uniform_and_transparent():
    clear = np.zeros((360, 640, 4), np.uint8)
    clear[:, :, :3] = _runs()[:360, :640, None]
    assert inspect_image(_frame(clear))["score"] == 0
    assert "empty" in inspect_image(_frame(np.ones((540, 960)) * 120))["issues"]


@pytest.mark.parametrize(
    "blob",
    [b"", b"not a slide", b"x" * (12 * 1024**2 + 1), _frame(np.zeros((100, 100)))],
)
def test_no_broken_or_oversized_inputs(blob):
    with pytest.raises(ValueError):
        inspect_image(blob)
