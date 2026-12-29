"""Inspect locally rendered slides using bounded pixel features, without OCR.

Signals are for prioritizing a human review. A margin may have been deliberate,
a compact pattern may be a texture, and a good score does not certify a design.
No pixel buffers or image metadata are stored.
"""

from __future__ import annotations

import io
import zlib

import numpy as np
from PIL import Image

# A 12 px square is roughly one small body glyph on a 960 x 540 point page.
_CELL = 12
_HEIGHT = 45 * _CELL
_SRGB = np.linspace(0, 1, 256, dtype=np.float32)
_LINEAR = np.where(_SRGB <= 0.04045, _SRGB / 12.92, ((_SRGB + 0.055) / 1.055) ** 2.4)


def _samples(data):
    if not isinstance(data, bytes) or not 0 < len(data) <= 12 * 1024**2:
        raise ValueError("expected PNG or JPEG slide")
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as frame:
            w, h = frame.size
            if (
                w * h > 12_000_000
                or min(w, h) < 144
                or not 0.5 <= w / h <= 3
                or getattr(frame, "is_animated", False)
            ):
                raise ValueError("unsupported slide dimensions")
            target = (_CELL * round(w / h * 45), _HEIGHT)
            if "A" in frame.getbands() or "transparency" in frame.info:
                canvas = Image.new("RGB", frame.size, "white")
                rgba = frame.convert("RGBA")
                canvas.paste(rgba, mask=rgba.getchannel("A"))
            else:
                canvas = frame.convert("RGB")
            rgb = np.asarray(canvas.resize(target, Image.Resampling.BILINEAR))
            return rgb, h
    except (
        Image.DecompressionBombError,
        OSError,
        EOFError,
        SyntaxError,
        zlib.error,
    ) as e:
        raise ValueError("unreadable raster") from e


def _row_structure(edge):
    """Independent columns keep a large illustration from obscuring nearby lines."""
    lines = tight = small = 0
    for part in np.array_split(edge, 6, axis=1):
        activity = part.sum(axis=1) >= max(6, round(part.shape[1] * 0.055))
        # Bridge the occasional one-row gap between strokes of the same glyph.
        activity[1:-1] |= activity[:-2] & activity[2:]
        transitions = np.diff(np.r_[0, activity.astype(int), 0])
        start, end = np.flatnonzero(transitions == 1), np.flatnonzero(transitions == -1)
        last = None
        for a, b in zip(start, end, strict=True):
            if 4 <= b - a <= 34:
                lines += 1
                small += int(b - a <= 10)
                tight += int(last is not None and a - last < 4)
                last = b
            else:
                last = None
    return lines, small / max(lines, 1), tight / max(lines, 1)


def inspect_image(data: bytes) -> dict:
    """Read rendered PNG/JPEG bytes. Return a JSON-safe diagnostic, never an approval."""
    rgb, source_height = _samples(data)
    # Luminance in display space for identifying strokes, linear for local contrast.
    weights = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    y = rgb @ weights
    linear = _LINEAR[rgb] @ weights
    h, w = y.shape

    def grid(plane):
        return plane.reshape(h // _CELL, _CELL, w // _CELL, _CELL)

    axes = (1, 3)
    dx = np.abs(np.diff(y, axis=1, prepend=y[:, :1]))
    dy = np.abs(np.diff(y, axis=0, prepend=y[:1]))
    gx = grid(dx >= 12).mean(axis=axes)
    gy = grid(dy >= 12).mean(axis=axes)
    edge = grid(np.maximum(dx, dy)).mean(axis=axes)
    tiles = grid(linear)
    ratio = (tiles.max(axis=axes) + 0.05) / (tiles.min(axis=axes) + 0.05)
    # More than a single line in a tile; isolate dense strokes from broad fills.
    detail = (gx >= 0.11) & ((gy >= 0.055) | ((gx >= 0.20) & (gy >= 0.03)))
    detailed = int(detail.sum())
    soft = float(np.mean(ratio[detail] < 2.4)) if detailed else 0.0
    blank = float(np.mean(edge < 1.8))
    # Count broad colored regions as well as edges when estimating visual mass.
    means = tiles.mean(axis=axes)
    ground = np.median(np.r_[means[0], means[-1], means[:, 0], means[:, -1]])
    mass = np.clip(edge / 30, 0, 1) + 0.14 * np.sqrt(np.abs(means - ground))
    occupied = float((mass > 0.09).mean())
    mass_sum = float(mass.sum())
    if mass_sum:
        yy, xx = np.indices(mass.shape)
        cx = float(np.sum((xx + 0.5) * mass) / mass_sum / mass.shape[1])
        cy = float(np.sum((yy + 0.5) * mass) / mass_sum / mass.shape[0])
    else:
        cx = cy = 0.5
    boundary = np.zeros(detail.shape, bool)
    boundary[[0, -1], :] = True
    boundary[:, [0, -1]] = True
    near = int((detail & boundary).sum())
    runs, small, tight = _row_structure(dx >= 15)
    metrics = {
        "center_x": cx,
        "center_y": cy,
        "quiet_fraction": blank,
        "occupied_fraction": occupied,
        "detail_cells": detailed,
        "detail_fraction": float(detail.mean()),
        "weak_detail_fraction": soft,
        "edge_detail_cells": near,
        "row_segments": runs,
        "compact_fraction": small,
        "tight_fraction": tight,
        "source_height": source_height,
    }
    penalties = {}
    if float(edge.max()) < 0.8 or (detailed < 3 and occupied < 0.007):
        penalties["empty"] = 100
    else:
        # Use broad tolerances; intentional asymmetric compositions are common.
        if max(abs(cx - 0.5), abs(cy - 0.5)) > 0.22:
            penalties["off_center"] = 8
        if occupied < 0.048:
            penalties["sparse"] = 8
        if blank < 0.14 or occupied > 0.81 or detail.mean() > 0.48:
            penalties["crowded"] = 12
        if detailed >= 16 and soft > 0.40:
            penalties["weak_contrast"] = 18
        if near >= 4 and (near >= 12 or near > detailed * 0.03):
            penalties["margin"] = 10
        if source_height >= 360 and runs >= 12:
            if small > 0.5:
                penalties["small_detail"] = 12
            if tight > 0.4:
                penalties["tight_rows"] = 8
    # Keep a weak continuous signal below the attention thresholds for
    # tie-breaking only. Never promote a hard failure in the Office proof.
    pressure = 0.0
    if detailed >= 16:
        pressure += 6.0 * soft
    if source_height >= 360 and runs >= 12:
        pressure += 4.0 * small + 3.0 * tight
    pressure += 10.0 * max(0.0, abs(cx - 0.5) - 0.08, abs(cy - 0.5) - 0.08)
    return {
        "score": max(0, round(100 - sum(penalties.values()) - min(8.0, pressure), 2)),
        "issues": list(penalties),
        "metrics": {k: round(v, 5) for k, v in metrics.items()},
    }
